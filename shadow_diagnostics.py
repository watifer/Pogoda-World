"""shadow_diagnostics.py — obserwacyjny shadow mode dla daily_diag_matched (S2).

Kontrakt: docs/audit/2026-11-weekly/plan_shadow_mode.md (§3.4 opcja A, §3.7,
§3.8, §4.2, §4.3). Emitter wyłącznie łączy (join) już policzone wyniki
legacy (``daily_diag``) i matched (``daily_diag_matched``) z payloadu oraz
read-only wynik ``DailyPick.source``/``DailyPick.marker`` i zapisuje rekordy
telemetrii do osobnego dziennego pliku JSONL poza payloadem.

Zasady bezpieczeństwa (naruszenie dowolnej = błąd implementacji):
- domyślnie wyłączony: flaga ``ENABLE_SHADOW_DIAGNOSTICS`` (domyślnie "0"),
  odczytywana per wywołanie;
- nie dokleja niczego do payloadu, nie mutuje godzin ani słowników wejściowych;
- nie wywołuje builderów diagnostyki ani buildera payloadu (używa wyłącznie
  gotowych wyników przekazanych przez ``weather_payload``);
- zero dodatkowych wywołań API/sieci: tylko stdlib + ``daily_source``;
- każdy błąd jest izolowany w tym module: emitter nigdy nie rzuca dalej,
  po błędzie zapisu wyłącza się na czas życia procesu;
- rekord nie zawiera godzin, współrzędnych, chat_id, języka ani sekretów;
  lokalizacja wyłącznie jako pełna nazwa (decyzja D-S0-5 wariant A).
"""

import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from daily_source import pick_hours_for_daily_summary

SHADOW_SCHEMA_VERSION = "shadow_v1"
DAILY_LIMIT_BYTES = 20 * 1024 * 1024  # 20 MB na dobę (plan §3.7)
RETENTION_DAYS = 14                   # retencja plików dziennych (plan §3.7)
SHADOW_DIR = Path(__file__).resolve().parent

_FILE_RE = re.compile(r"^diag_shadow_(\d{4}-\d{2}-\d{2})\.jsonl$")

# Ograniczony stan procesu (liczniki/flagi; celowo BEZ rosnącej listy rekordów).
_STATE = {
    "write_disabled": False,   # po błędzie zapisu: emitter cichy do końca procesu
    "error_reported": False,   # pierwszy błąd zgłoszony raz (print + ew. rekord błędu)
    "limit_reported": False,   # przekroczenie limitu dobowego zgłoszone raz
    "cleanup_date": None,      # dzień (ISO) ostatniego sprzątania retencji
    "rejected_runs": 0,        # runy odrzucone po przekroczeniu limitu dobowego
    "error_count": 0,
}


def shadow_enabled():
    """Flaga opt-in, odczytywana per wywołanie (nie stała importowa)."""
    return os.getenv("ENABLE_SHADOW_DIAGNOSTICS", "0") == "1"


def _parse_local_date(value):
    """Data z początku ISO timestampu lokalnego (``YYYY-MM-DD...``) albo None."""
    if not isinstance(value, str) or len(value) < 10:
        return None
    try:
        return datetime.strptime(value[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def _horizon_days(run_date, forecast_date_str):
    if run_date is None:
        return None
    try:
        forecast_date = datetime.strptime(forecast_date_str, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    return (forecast_date - run_date).days


def _run_key(generated_at_local, location_name, forecast_source):
    # Para grupująca runy (plan §4.2): generated_at_local | location | forecast_source.
    return "{}|{}|{}".format(generated_at_local or "", location_name or "",
                              forecast_source or "")


def _matched_unavailable(daily_diag_matched):
    """True, gdy matched to niepełny fallback błędu producenta (plan §3.1/§4.2)."""
    if not isinstance(daily_diag_matched, dict):
        return True
    if "error" in daily_diag_matched:
        return True
    return not isinstance(daily_diag_matched.get("days"), dict)


def _actual_consumer_signals():
    # Plan §4.3: w S2 sygnały layoutowe są jawnie nieprzechwycone; null znaczy
    # "nieprzechwycone", nigdy "nieaktywne". Świeży dict per rekord.
    return {
        "capture_status": "not_captured",
        "weekend_alert_day": {
            "status": "not_captured",
            "legacy_gate_fully_satisfied": None,
            "actually_present_in_layout_alerts": None,
        },
        "future_diag_tag": {
            "status": "not_captured",
            "gate_satisfied_on_summary": None,
            "present_in_final_layout": None,
        },
        "confidence_gate_temperature_scope": (
            "out_of_scope_not_a_temperature_diagnostic_consumer"
        ),
    }


def build_shadow_records(daily_diag, daily_diag_matched, hours, location_name,
                         generated_at_local, forecast_source):
    """Czysty join legacy × matched × DailyPick → rekordy per payload-dzień.

    Tylko czyta wejścia (``dict.get``); ``pick.hp`` jest odrzucane bez mutacji.
    Nie wywołuje żadnych builderów diagnostyki/payloadu.
    """
    daily_diag = daily_diag if isinstance(daily_diag, dict) else {}
    hours = hours if isinstance(hours, list) else []
    run_date = _parse_local_date(generated_at_local)
    run_key = _run_key(generated_at_local, location_name, forecast_source)

    matched_globally_unavailable = _matched_unavailable(daily_diag_matched)
    if matched_globally_unavailable:
        matched_days = {}
        diagnostics_version = None
    else:
        matched_days = daily_diag_matched.get("days") or {}
        diagnostics_version = daily_diag_matched.get("version")

    records = []
    for date_str in sorted(daily_diag.keys()):
        legacy = daily_diag.get(date_str) or {}
        matched_day = matched_days.get(date_str)
        matched_unavailable = matched_globally_unavailable or matched_day is None
        if matched_unavailable:
            matched_day = {}

        pick = pick_hours_for_daily_summary(hours, daily_diag, date_str)

        legacy_spread_max = legacy.get("spread_max", 0.0)
        legacy_spread_min = legacy.get("spread_min", 0.0)
        matched_max = None if matched_unavailable else matched_day.get("max_abs_spread_c")
        if matched_max is None:
            legacy_zero = None
        else:
            legacy_zero = bool(
                legacy_spread_max == 0 and legacy_spread_min == 0 and matched_max > 0
            )

        def _m(key):
            return None if matched_unavailable else matched_day.get(key)

        records.append({
            "shadow_schema_version": SHADOW_SCHEMA_VERSION,
            "location": location_name,
            "forecast_date": date_str,
            "generated_at_local": generated_at_local,
            "run_key": run_key,
            "horizon_days": _horizon_days(run_date, date_str),
            "forecast_source": forecast_source,
            "diagnostics_version": diagnostics_version,
            "coverage_status": _m("coverage_status"),
            "matched_unavailable": bool(matched_unavailable),
            "n_om_records": _m("n_om_records"),
            "n_yr_records": _m("n_yr_records"),
            "n_om_timestamps": _m("n_om_timestamps"),
            "n_yr_timestamps": _m("n_yr_timestamps"),
            "n_common_timestamps": _m("n_common_timestamps"),
            "matched_temperature_count": _m("matched_temperature_count"),
            "n_conflicting_om_values": _m("n_conflicting_om_values"),
            "n_conflicting_yr_values": _m("n_conflicting_yr_values"),
            "legacy_spread_max": legacy_spread_max,
            "legacy_spread_min": legacy_spread_min,
            "legacy_spread_alias": legacy.get("spread", legacy_spread_max),
            "legacy_is_volatile": bool(legacy.get("is_volatile", False)),
            "legacy_n_om": legacy.get("n_om", 0),
            "legacy_n_yr": legacy.get("n_yr", 0),
            "legacy_max_om": legacy.get("max_om"),
            "legacy_max_yr": legacy.get("max_yr"),
            "legacy_min_om": legacy.get("min_om"),
            "legacy_min_yr": legacy.get("min_yr"),
            "matched_max_abs_spread_c": matched_max,
            "matched_mean_abs_spread_c": _m("mean_abs_spread_c"),
            # Świadomie bez polityki: kandydat istnieje tylko jako null (plan §4.1).
            "matched_volatility_candidate": None,
            "matched_volatility_candidate_basis": "undefined_by_policy",
            "daily_pick_source": pick.source,
            "daily_pick_marker": pick.marker,
            "daily_pick_rule": "pick_hours_for_daily_summary",
            "legacy_zero_with_matched_positive": legacy_zero,
            "actual_consumer_signals": _actual_consumer_signals(),
            "shadow_error": None,
        })
    return records


def _shadow_path(file_date):
    return SHADOW_DIR / "diag_shadow_{}.jsonl".format(file_date.isoformat())


def _file_date(generated_at_local):
    parsed = _parse_local_date(generated_at_local)
    return parsed if parsed is not None else date.today()


def _note_error(exc):
    """Licznik błędów + co najwyżej jeden komunikat na proces. Zwraca True przy pierwszym błędzie."""
    _STATE["error_count"] += 1
    if _STATE["error_reported"]:
        return False
    _STATE["error_reported"] = True
    print("[shadow_diagnostics] Błąd shadow (typ=%s, licznik=%d); emisja pominięta."
          % (type(exc).__name__, _STATE["error_count"]))
    return True


def _append_error_record(exc, location_name, generated_at_local, forecast_source):
    """Jedna linia błędu do pliku shadow: wyłącznie typ wyjątku, bez komunikatu ani danych."""
    try:
        record = {
            "shadow_schema_version": SHADOW_SCHEMA_VERSION,
            "location": location_name,
            "generated_at_local": generated_at_local,
            "run_key": _run_key(generated_at_local, location_name, forecast_source),
            "shadow_error": {"type": type(exc).__name__},
        }
        line = json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
        path = _shadow_path(_file_date(generated_at_local))
        if path.exists() and path.stat().st_size + len(line.encode("utf-8")) > DAILY_LIMIT_BYTES:
            return
        # newline="" = brak translacji \n na platformową sekwencję (Windows
        # dopisywałby \r), żeby rozliczenie limitu bajtów było dokładne wszędzie.
        with open(path, "a", encoding="utf-8", newline="") as fh:
            fh.write(line)
    except Exception:
        pass


def _maybe_cleanup(today):
    """Retencja: co najwyżej raz dziennie (przy pierwszym udanym zapisie dnia).

    Usuwa wyłącznie pliki własnego wzorca starsze niż RETENTION_DAYS.
    Błąd sprzątania nigdy nie blokuje zapisu ani karty (plan §3.7).
    """
    if today is None:
        return
    key = today.isoformat()
    if _STATE["cleanup_date"] == key:
        return
    _STATE["cleanup_date"] = key
    try:
        cutoff = today - timedelta(days=RETENTION_DAYS)
        for path in SHADOW_DIR.glob("diag_shadow_*.jsonl"):
            match = _FILE_RE.match(path.name)
            if not match:
                continue
            try:
                file_date = datetime.strptime(match.group(1), "%Y-%m-%d").date()
            except ValueError:
                continue
            if file_date < cutoff:
                try:
                    path.unlink()
                except OSError:
                    continue
    except Exception:
        pass


def emit_shadow_diagnostics(daily_diag, daily_diag_matched, hours, location_name,
                            generated_at_local, forecast_source):
    """Emituje jeden zwarty blok rekordów na run do dziennego pliku JSONL.

    Wyłączona flaga albo wyłączony po błędzie zapisu emitter = natychmiastowy
    no-op. Nigdy nie rzuca: każdy błąd jest izolowany w tym module.
    """
    if not shadow_enabled():
        return
    if _STATE["write_disabled"]:
        return

    try:
        records = build_shadow_records(
            daily_diag, daily_diag_matched, hours, location_name,
            generated_at_local, forecast_source,
        )
        if not records:
            return
        block = "".join(
            json.dumps(record, ensure_ascii=False, separators=(",", ":")) + "\n"
            for record in records
        )
    except Exception as exc:
        if _note_error(exc):
            _append_error_record(exc, location_name, generated_at_local, forecast_source)
        return

    path = _shadow_path(_file_date(generated_at_local))
    try:
        current_size = path.stat().st_size if path.exists() else 0
    except OSError:
        current_size = 0
    if current_size + len(block.encode("utf-8")) > DAILY_LIMIT_BYTES:
        _STATE["rejected_runs"] += 1
        if not _STATE["limit_reported"]:
            _STATE["limit_reported"] = True
            print("[shadow_diagnostics] Dobowy limit %d B osiągnięty; run odrzucony "
                  "(licznik odrzuceń=%d)." % (DAILY_LIMIT_BYTES, _STATE["rejected_runs"]))
        return

    try:
        # Jedno write() na cały run minimalizuje przeplatanie linii przy
        # współbieżnych procesach appendujących do tego samego pliku
        # (długowieczny bot + scheduler). Parsery S3 muszą mimo to tolerować
        # ewentualne uszkodzone linie (kwarantanna), nigdy nie wywracać analizy.
        # newline="" jak wyżej: bajtowo dokładny zapis niezależnie od platformy.
        with open(path, "a", encoding="utf-8", newline="") as fh:
            fh.write(block)
    except Exception as exc:
        _STATE["write_disabled"] = True
        _note_error(exc)
        return

    _maybe_cleanup(_file_date(generated_at_local))
