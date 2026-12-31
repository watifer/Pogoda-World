"""Offline tests for the S2 shadow diagnostics emitter (shadow_diagnostics).

Covers the S2 contract (plan_shadow_mode.md §3.7/§3.8/§4.2/§4.3):
flag off = no emitter call/file/mutation; flag on = records written outside
the payload with zero payload/layout change and zero extra API calls;
matched fallback -> nulls (never fabricated zeros); error/write failures
isolated and self-limiting; daily limit + retention confined to own files;
synthetic weekend-alert gate at prepare_layout.py:1612 frozen; consumer
guards proving shadow/matched stay observational.
"""

import ast
import copy
import inspect
import json
import socket
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    from backports.zoneinfo import ZoneInfo

import pytest

import dev_preview
import shadow_diagnostics as sd
import weather_payload as weather
from daily_diagnostics_matched import build_daily_diagnostics_matched
from i18n import t as i18n_t
from prepare_future_layout import prepare_future_layout_data
from prepare_layout import prepare_layout_data
from prepare_now_layout import prepare_now_layout_data

TZ = ZoneInfo("Europe/Warsaw")
GEN = "2026-11-13T10:00:00+01:00"  # piątek 2026-11-13 10:00 +01:00

_FRESH_STATE = {
    "write_disabled": False,
    "error_reported": False,
    "limit_reported": False,
    "cleanup_date": None,
    "rejected_runs": 0,
    "error_count": 0,
}

EXPECTED_PAYLOAD_KEYS = {
    "version", "location", "generated_at_local", "model_updated_at_local",
    "forecast_source", "model_agreement", "airly", "bias_temp_c", "hours",
    "alerts", "daily_diag", "owm_current", "lang", "daily_diag_matched",
}


@pytest.fixture(autouse=True)
def _reset_shadow_state():
    sd._STATE.clear()
    sd._STATE.update(_FRESH_STATE)
    yield
    sd._STATE.clear()
    sd._STATE.update(_FRESH_STATE)


@pytest.fixture
def shadow_dir(tmp_path, monkeypatch):
    directory = tmp_path / "shadow"
    directory.mkdir()
    monkeypatch.setattr(sd, "SHADOW_DIR", directory)
    return directory


def _daily_diag():
    return {
        "2026-11-13": {
            "max_om": 12.0, "max_yr": 11.0, "min_om": 6.0, "min_yr": 5.0,
            "spread_max": 1.0, "spread_min": 1.0, "spread": 1.0,
            "is_volatile": False, "n_om": 24, "n_yr": 24,
        },
        "2026-11-14": {
            "max_om": 20.0, "max_yr": 9.0, "min_om": 10.0, "min_yr": 8.0,
            "spread_max": 11.0, "spread_min": 2.0, "spread": 11.0,
            "is_volatile": True, "n_om": 24, "n_yr": 20,
        },
    }


def _matched():
    return {
        "version": "matched_v1",
        "days": {
            "2026-11-13": {
                "coverage_status": "matched", "n_om_records": 24, "n_yr_records": 24,
                "n_om_timestamps": 24, "n_yr_timestamps": 24, "n_common_timestamps": 24,
                "matched_temperature_count": 24, "max_abs_spread_c": 1.0,
                "mean_abs_spread_c": 0.5, "n_conflicting_om_values": 0,
                "n_conflicting_yr_values": 0,
            },
            "2026-11-14": {
                "coverage_status": "partial_coverage", "n_om_records": 24,
                "n_yr_records": 20, "n_om_timestamps": 24, "n_yr_timestamps": 20,
                "n_common_timestamps": 20, "matched_temperature_count": 20,
                "max_abs_spread_c": 11.0, "mean_abs_spread_c": 5.5,
                "n_conflicting_om_values": 1, "n_conflicting_yr_values": 2,
            },
        },
        "observation_only": True,
    }


def _hours():
    rows = []
    for hour in range(24):
        rows.append({"time_local": "2026-11-13T%02d:00+01:00" % hour, "source": "openmeteo"})
        rows.append({"time_local": "2026-11-13T%02d:00+01:00" % hour, "source": "yrno"})
    for hour in range(20):
        rows.append({"time_local": "2026-11-14T%02d:00+01:00" % hour, "source": "yrno"})
    for hour in range(24):
        rows.append({"time_local": "2026-11-14T%02d:00+01:00" % hour, "source": "openmeteo"})
    return rows


def _components():
    return {
        "daily_diag": _daily_diag(),
        "daily_diag_matched": _matched(),
        "hours": _hours(),
        "location_name": "Hel",
        "generated_at_local": GEN,
        "forecast_source": "OpenMeteo + Yr.no",
    }


def _emit(monkeypatch, **overrides):
    kwargs = _components()
    kwargs.update(overrides)
    sd.emit_shadow_diagnostics(**kwargs)
    return kwargs


def _read_lines(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


# ── fake network session for build_payload_for_location (offline) ───────────

def _iso(dt):
    return dt.isoformat(timespec="minutes")


def _om_response(local):
    return {"hourly": {
        "time": [_iso(local.replace(tzinfo=None))],
        "temperature_2m": [11.0], "dewpoint_2m": [4.0], "relative_humidity_2m": [55.0],
        "wind_speed_10m": [21.0], "wind_gusts_10m": [33.0], "wind_direction_10m": [100.0],
        "precipitation": [2.5], "precipitation_probability": [70], "cloud_cover": [61.0],
        "cloud_cover_low": [31.0], "cloud_cover_mid": [21.0], "cloud_cover_high": [11.0],
        "weather_code": [63], "pressure_msl": [1001.0], "uv_index": [3.5],
    }}


def _yr_response(local):
    yr_time = _iso(local.astimezone(timezone.utc)).replace("+00:00", "Z")
    return {"properties": {
        "meta": {"updated_at": yr_time},
        "timeseries": [{
            "time": yr_time,
            "data": {
                "instant": {"details": {
                    "air_temperature": 20.0, "dew_point_temperature": 9.0,
                    "relative_humidity": 80.0, "wind_speed": 5.0,
                    "wind_speed_of_gust": 10.0, "wind_from_direction": 250.0,
                    "cloud_area_fraction": 90.0, "cloud_area_fraction_low": 70.0,
                    "cloud_area_fraction_medium": 60.0, "cloud_area_fraction_high": 50.0,
                    "air_pressure_at_sea_level": 990.0, "ultraviolet_index_clear_sky": 8.5,
                }},
                "next_1_hours": {
                    "details": {"precipitation_amount": 0.2, "probability_of_thunder": 44.0},
                    "summary": {"symbol_code": "lightrain_day"},
                },
            },
        }],
    }}


class _FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class _FakeWeatherSession:
    def __init__(self, openmeteo_payload, yrno_payload):
        self.openmeteo_payload = openmeteo_payload
        self.yrno_payload = yrno_payload

    def get(self, url, **kwargs):
        if "api.open-meteo.com" in url:
            return _FakeResponse(self.openmeteo_payload)
        if "api.met.no" in url:
            return _FakeResponse(self.yrno_payload)
        raise AssertionError("Unexpected URL in offline test: " + url)


def _configure_weather(monkeypatch):
    local = datetime.now(TZ).replace(minute=0, second=0, microsecond=0)
    session = _FakeWeatherSession(_om_response(local), _yr_response(local))
    monkeypatch.setattr(weather, "_get_retry_session", lambda: session)
    monkeypatch.setattr(weather, "_fetch_airly", lambda *args, **kwargs: None)
    monkeypatch.setattr(weather, "ENABLE_OWM_NOWCAST", False)
    monkeypatch.setattr(weather, "ENABLE_AUDIT_LOG", False)
    monkeypatch.setattr(weather, "_OPENMETEO_CACHE", {})
    monkeypatch.setattr(weather, "_OPENMETEO_DOWN_UNTIL", 0.0)


def _build_payload():
    return weather.build_payload_for_location(
        52.23, 21.01, "Europe/Warsaw", "Offline", days_ahead=1,
    )


# ── 1. flag "0": no emitter effect, no file, payload untouched ──────────────

def test_flag_off_emitter_writes_nothing(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "0")
    _emit(monkeypatch)
    assert list(shadow_dir.glob("*.jsonl")) == []

    monkeypatch.delenv("ENABLE_SHADOW_DIAGNOSTICS")
    _emit(monkeypatch)
    assert list(shadow_dir.glob("*.jsonl")) == []


def test_flag_off_hook_leaves_payload_identical(monkeypatch, shadow_dir):
    _configure_weather(monkeypatch)
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "0")
    payload = _build_payload()

    assert set(payload) == EXPECTED_PAYLOAD_KEYS
    assert list(shadow_dir.glob("*.jsonl")) == []

    frozen = copy.deepcopy(payload)
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    sd.emit_shadow_diagnostics(
        daily_diag=payload["daily_diag"],
        daily_diag_matched=payload["daily_diag_matched"],
        hours=payload["hours"],
        location_name=payload["location"]["name"],
        generated_at_local=payload["generated_at_local"],
        forecast_source=payload["forecast_source"],
    )
    assert payload == frozen


# ── 2. flag "1": records written, no payload key, no mutation ───────────────

def test_flag_on_writes_records_without_mutating_inputs(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    components = _components()
    frozen = copy.deepcopy(components)

    sd.emit_shadow_diagnostics(**components)

    assert components == frozen  # diag, matched i godziny identyczne
    files = list(shadow_dir.glob("diag_shadow_*.jsonl"))
    assert len(files) == 1
    assert files[0].name == "diag_shadow_2026-11-13.jsonl"

    records = _read_lines(files[0])
    assert [r["forecast_date"] for r in records] == ["2026-11-13", "2026-11-14"]
    by_date = {r["forecast_date"]: r for r in records}

    sat = by_date["2026-11-14"]
    assert sat["shadow_schema_version"] == "shadow_v1"
    assert sat["location"] == "Hel"
    assert sat["horizon_days"] == 1
    assert sat["run_key"] == GEN + "|Hel|OpenMeteo + Yr.no"
    assert sat["diagnostics_version"] == "matched_v1"
    assert sat["coverage_status"] == "partial_coverage"
    assert sat["matched_unavailable"] is False
    assert sat["matched_max_abs_spread_c"] == 11.0
    assert sat["matched_mean_abs_spread_c"] == 5.5
    assert sat["matched_volatility_candidate"] is None
    assert sat["matched_volatility_candidate_basis"] == "undefined_by_policy"
    assert sat["daily_pick_source"] == "yrno"
    assert sat["daily_pick_marker"] == ""
    assert sat["daily_pick_rule"] == "pick_hours_for_daily_summary"
    assert sat["legacy_is_volatile"] is True
    assert sat["legacy_zero_with_matched_positive"] is False
    assert sat["actual_consumer_signals"]["capture_status"] == "not_captured"
    assert sat["shadow_error"] is None

    today = by_date["2026-11-13"]
    assert today["horizon_days"] == 0
    assert today["coverage_status"] == "matched"


def test_flag_on_hook_writes_file_and_keeps_payload_keys(monkeypatch, shadow_dir):
    _configure_weather(monkeypatch)
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    payload = _build_payload()

    assert set(payload) == EXPECTED_PAYLOAD_KEYS
    files = list(shadow_dir.glob("diag_shadow_*.jsonl"))
    assert len(files) == 1
    assert files[0].name == "diag_shadow_{}.jsonl".format(payload["generated_at_local"][:10])

    records = _read_lines(files[0])
    assert len(records) == len(payload["daily_diag"]) >= 1
    for record in records:
        assert record["shadow_schema_version"] == "shadow_v1"
        assert record["daily_pick_source"] in ("yrno", "openmeteo", "mixed")
        assert record["matched_volatility_candidate"] is None
        assert record["shadow_error"] is None


# ── 3. layout equality: shadow off vs on (/day, /now, /future) ──────────────

def test_layouts_identical_with_shadow_off_and_on(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_VOLATILITY_UI", "1")
    scen = dev_preview.SCENARIOS["clear"]
    now = datetime(2026, 11, 13, 9, 0, tzinfo=TZ)
    base_payload = dev_preview.build_payload(scen, "pl", now, 84)
    base_payload["daily_diag"] = weather.build_daily_diagnostics(
        base_payload["hours"], "Wiązowna", fetched_at_local=None)
    base_payload["daily_diag_matched"] = build_daily_diagnostics_matched(base_payload["hours"])

    plain = copy.deepcopy(base_payload)
    shadowed = copy.deepcopy(base_payload)

    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    sd.emit_shadow_diagnostics(
        daily_diag=shadowed["daily_diag"],
        daily_diag_matched=shadowed["daily_diag_matched"],
        hours=shadowed["hours"],
        location_name=shadowed["location"]["name"],
        generated_at_local="2026-11-13T09:00:00+01:00",
        forecast_source=shadowed["forecast_source"],
    )
    assert shadowed == plain  # emitter nie mutuje payloadu (w tym godzin)

    for layout_fn in (prepare_layout_data, prepare_now_layout_data, prepare_future_layout_data):
        out_plain = layout_fn(copy.deepcopy(plain), now=now)
        out_shadowed = layout_fn(copy.deepcopy(shadowed), now=now)
        assert out_shadowed == out_plain


# ── 4. no additional API calls from shadow ──────────────────────────────────

def test_emitter_makes_no_network_or_api_calls(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    import owm_nowcast

    def _boom(*args, **kwargs):
        raise AssertionError("shadow must not call external APIs")

    monkeypatch.setattr(owm_nowcast, "get_current_weather", _boom)
    monkeypatch.setattr(socket.socket, "connect", _boom)
    monkeypatch.setattr(socket.socket, "connect_ex", _boom)

    _emit(monkeypatch)  # nie rzuca: emitter nie dotyka sieci ani OWM/coast

    files = list(shadow_dir.glob("diag_shadow_*.jsonl"))
    assert len(files) == 1
    assert len(_read_lines(files[0])) == 2


# ── 5. matched fallback: unavailable, nulls, no fabricated zeros ────────────

@pytest.mark.parametrize("bad_matched", [
    {"version": "matched_v1", "days": {}, "totals": {},
     "coverage_status_counts": {}, "error": "ValueError: boom"},  # kształt fallbacku z weather_payload
    None,
    {},
    {"version": "matched_v1"},  # brak days
])
def test_matched_fallback_records_unavailable(bad_matched):
    records = sd.build_shadow_records(
        _daily_diag(), bad_matched, _hours(), "Hel", GEN, "OpenMeteo + Yr.no")

    assert len(records) == 2
    for record in records:
        assert record["matched_unavailable"] is True
        assert record["coverage_status"] is None
        assert record["diagnostics_version"] is None
        assert record["matched_max_abs_spread_c"] is None
        assert record["matched_mean_abs_spread_c"] is None
        assert record["matched_temperature_count"] is None
        assert record["matched_volatility_candidate"] is None
        assert record["matched_volatility_candidate_basis"] == "undefined_by_policy"
        assert record["legacy_zero_with_matched_positive"] is None
        # legacy nadal przepisane wiernie
        assert isinstance(record["legacy_spread_max"], float)


def test_matched_day_missing_is_unavailable_for_that_day_only():
    matched = _matched()
    del matched["days"]["2026-11-14"]
    records = sd.build_shadow_records(
        _daily_diag(), matched, _hours(), "Hel", GEN, "OpenMeteo + Yr.no")
    by_date = {r["forecast_date"]: r for r in records}
    assert by_date["2026-11-13"]["matched_unavailable"] is False
    assert by_date["2026-11-14"]["matched_unavailable"] is True
    assert by_date["2026-11-14"]["matched_max_abs_spread_c"] is None


# ── 6. serialization error isolated ─────────────────────────────────────────

def test_serialization_error_is_isolated_and_reported_once(monkeypatch, shadow_dir, capsys):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    bad_diag = _daily_diag()
    bad_diag["2026-11-14"] = dict(bad_diag["2026-11-14"], spread_max=object())

    sd.emit_shadow_diagnostics(
        daily_diag=bad_diag, daily_diag_matched=_matched(), hours=_hours(),
        location_name="Hel", generated_at_local=GEN,
        forecast_source="OpenMeteo + Yr.no",
    )  # nie rzuca

    files = list(shadow_dir.glob("diag_shadow_*.jsonl"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8")
    assert "object object" not in text
    error_records = [json.loads(line) for line in text.splitlines() if line.strip()]
    assert error_records == [rec for rec in error_records if rec.get("shadow_error")]
    assert error_records[0]["shadow_error"] == {"type": "TypeError"}
    assert set(error_records[0]) == {
        "shadow_schema_version", "location", "generated_at_local", "run_key", "shadow_error"}
    assert sd._STATE["error_count"] == 1

    # błąd budowy NIE wyłącza emittera: kolejny poprawny run zapisuje normalnie
    _emit(monkeypatch)
    records = _read_lines(files[0])
    assert len([r for r in records if not r.get("shadow_error")]) == 2


# ── 7. write error: card survives, emitter self-disables, no stdout flood ───

def test_write_error_disables_emitter_once(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    not_a_dir = tmp_path / "afile"
    not_a_dir.write_text("x", encoding="utf-8")
    monkeypatch.setattr(sd, "SHADOW_DIR", not_a_dir)

    for _ in range(3):
        _emit(monkeypatch)  # nigdy nie propaguje

    assert sd._STATE["write_disabled"] is True
    assert sd._STATE["error_count"] == 1
    assert capsys.readouterr().out.count("[shadow_diagnostics]") == 1


# ── 8. daily limit ──────────────────────────────────────────────────────────

def test_daily_limit_stops_writing(monkeypatch, shadow_dir, capsys):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")

    _emit(monkeypatch)
    path = shadow_dir / "diag_shadow_2026-11-13.jsonl"
    written = path.stat().st_size
    assert written > 0

    sd._STATE.clear()
    sd._STATE.update(_FRESH_STATE)
    path.unlink()

    monkeypatch.setattr(sd, "DAILY_LIMIT_BYTES", written)  # dokładnie bloczek -> mieści się
    _emit(monkeypatch)
    assert path.exists()

    sd._STATE.clear()
    sd._STATE.update(_FRESH_STATE)
    path.unlink()
    monkeypatch.setattr(sd, "DAILY_LIMIT_BYTES", written - 1)  # o bajt za mało -> odrzut
    _emit(monkeypatch)
    _emit(monkeypatch)
    assert not path.exists()
    assert sd._STATE["rejected_runs"] == 2
    assert capsys.readouterr().out.count("[shadow_diagnostics]") == 1


# ── 9. retention ────────────────────────────────────────────────────────────

def test_cleanup_removes_only_old_shadow_files(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    names = {
        "diag_shadow_2026-10-29.jsonl": False,  # 15 dni przed 2026-11-13 -> usuń
        "diag_shadow_2026-10-30.jsonl": True,   # dokładnie 14 dni -> zostaje
        "diag_shadow_2026-11-12.jsonl": True,
        "diag_shadow_broken.jsonl": True,       # niezgodny wzorzec -> zostaje
        "audit_spread.jsonl": True,
        "other.txt": True,
    }
    for name in names:
        (shadow_dir / name).write_text("x\n", encoding="utf-8")

    _emit(monkeypatch)

    for name, stays in names.items():
        assert (shadow_dir / name).exists() is stays, name

    # sprzątanie co najwyżej raz dziennie: nowy stary plik nie znika przy drugim runie
    late = shadow_dir / "diag_shadow_2026-10-01.jsonl"
    late.write_text("x\n", encoding="utf-8")
    _emit(monkeypatch)
    assert late.exists()


def test_cleanup_error_does_not_block_write(monkeypatch, shadow_dir):
    monkeypatch.setenv("ENABLE_SHADOW_DIAGNOSTICS", "1")
    (shadow_dir / "diag_shadow_2026-10-01.jsonl").write_text("x\n", encoding="utf-8")

    def _failing_unlink(self, *args, **kwargs):
        raise OSError("read-only fs")

    monkeypatch.setattr(Path, "unlink", _failing_unlink)
    _emit(monkeypatch)

    records = _read_lines(shadow_dir / "diag_shadow_2026-11-13.jsonl")
    assert len(records) == 2


# ── 10. synthetic weekend-alert gate (prepare_layout.py:1612), frozen ───────

def _weekend_payload():
    scen = dev_preview.SCENARIOS["clear"]
    now = datetime(2026, 11, 13, 9, 0, tzinfo=TZ)  # piątek
    payload = dev_preview.build_payload(scen, "pl", now, 84)
    # godziny Yr.no na sobotę/niedzielę o znanej temperaturze 9°C
    extra = []
    for day in (14, 15):
        for hour in range(24):
            extra.append(dev_preview._base_hour(
                datetime(2026, 11, day, hour, tzinfo=TZ), source="yrno", temp_c=9.0))
    payload["hours"] = list(payload["hours"]) + extra
    return payload, now


def _weekend_diag(sat_max_om=20.0, sun_max_yr=0.0, volatile=True):
    return {
        "2026-11-14": {
            "max_om": sat_max_om, "max_yr": 9.0, "min_om": 12.0, "min_yr": 4.0,
            "spread_max": 6.0, "spread_min": 1.0, "spread": 6.0,
            "is_volatile": volatile, "n_om": 24, "n_yr": 20,
        },
        "2026-11-15": {
            "max_om": 18.0, "max_yr": sun_max_yr, "min_om": 10.0, "min_yr": 2.0,
            "spread_max": 6.0, "spread_min": 1.0, "spread": 6.0,
            "is_volatile": volatile, "n_om": 24, "n_yr": 5,
        },
    }


def test_weekend_alert_gate_fires_and_stays_frozen(monkeypatch):
    monkeypatch.setenv("ENABLE_VOLATILITY_UI", "1")
    payload, now = _weekend_payload()

    om_sun = [h for h in payload["hours"]
              if h["source"] == "openmeteo" and h["time_local"].startswith("2026-11-15")]
    assert om_sun, "fixture musi mieć godziny OM w niedzielę"
    sun_alt = round(max(h["temp_c"] for h in om_sun)) - 10

    payload["daily_diag"] = _weekend_diag(sat_max_om=20.0, sun_max_yr=float(sun_alt))
    payload["daily_diag_matched"] = build_daily_diagnostics_matched(payload["hours"])

    sender = i18n_t("pl", "alert_diag_sender")
    layout = prepare_layout_data(copy.deepcopy(payload), now=now)
    diag_alerts = [a for a in layout["alerts"] if sender in a]
    assert len(diag_alerts) == 2
    assert any("20" in a for a in diag_alerts)          # sobota: alt = max_om (pick yrno)
    assert any(str(sun_alt) in a for a in diag_alerts)  # niedziela: alt = max_yr (pick OM)

    # zamrożone zachowanie: matched (nawet sprzeczne) nie zmienia alertów
    without_matched = copy.deepcopy(payload)
    del without_matched["daily_diag_matched"]
    layout_b = prepare_layout_data(without_matched, now=now)
    assert layout_b["alerts"] == layout["alerts"]

    # bramka jak dziś: bez is_volatile alert diagnostyczny nie powstaje
    calm = copy.deepcopy(payload)
    calm["daily_diag"] = _weekend_diag(volatile=False)
    layout_c = prepare_layout_data(calm, now=now)
    assert [a for a in layout_c["alerts"] if sender in a] == []


# ── 11. consumer guards ─────────────────────────────────────────────────────

CONSUMER_MODULE_NAMES = [
    "daily_source", "confidence_gate", "prepare_layout", "prepare_future_layout",
    "prepare_now_layout", "worth_knowing", "owm_nowcast", "coast_detector",
    "coast_runtime", "image_generator", "main_card", "location_bot",
    "guest_bot_handler",
]


@pytest.mark.parametrize("module_name", CONSUMER_MODULE_NAMES)
def test_consumers_do_not_reference_matched_or_shadow(module_name):
    module = __import__(module_name)
    source = inspect.getsource(module)
    assert "daily_diag_matched" not in source
    assert "shadow_diagnostics" not in source
    assert "diag_shadow" not in source


def test_shadow_module_imports_only_safe_modules_and_calls_no_builders():
    tree = ast.parse(inspect.getsource(sd))
    imported = set()
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Name):
                called.add(func.id)
            elif isinstance(func, ast.Attribute):
                called.add(func.attr)
    assert imported <= {"__future__", "json", "os", "re", "datetime", "pathlib", "daily_source"}
    forbidden = {
        "build_daily_diagnostics", "build_daily_diagnostics_matched",
        "build_payload_for_location", "get_current_weather",
        "prepare_layout_data", "prepare_future_layout_data", "prepare_now_layout_data",
    }
    assert called.isdisjoint(forbidden)


def test_weather_payload_hook_is_flag_gated():
    source = inspect.getsource(weather)
    assert source.count("from shadow_diagnostics import emit_shadow_diagnostics") == 1
    assert source.count("emit_shadow_diagnostics(") == 1
    assert 'os.getenv("ENABLE_SHADOW_DIAGNOSTICS", "0") == "1"' in source
