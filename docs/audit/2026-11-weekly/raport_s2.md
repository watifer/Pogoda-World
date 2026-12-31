# Raport S2 — ograniczony shadow mode dla `daily_diag_matched`

Status: **zaimplementowany, domyślnie wyłączony, niewłączony na Oracle** (patrz §14–§16). Data: 2026-12-31. Kontrakt: `plan_shadow_mode.md` §3.4 (opcja A), §3.7, §3.8, §4.2, §4.3; decyzje D-S0-1…D-S0-9. Poprzedniczki: S1 (replay, PR #108), S1b (równość picka layoutu 2022/2022, PR #109).

## 1. Zakres implementacji

S2 dodaje wyłącznie obserwacyjny emitter telemetrii: łączy już policzone `daily_diag` i `daily_diag_matched` z `DailyPick.source`/`marker` (read-only; wynik S1b uprawnia do liczenia picka w czasie payloadu) i zapisuje rekordy per payload-dzień do osobnego dziennego pliku JSONL poza payloadem. Bez wpływu na payload używany przez konsumentów, `/day`, `/now`, `/future`, alerty, WK, `daily_source`, OWM, coast. Bez przełączania konsumentów na matched, bez progów, bez dodatkowych wywołań API, bez drugiego wywołania builderów diagnostyki lub buildera payloadu. Shadow robi wyłącznie `join` istniejących wyników.

## 2. Lista zmienionych plików

| Plik | Zmiana |
|---|---|
| `shadow_diagnostics.py` (nowy, 320 linii) | czysty emitter: `build_shadow_records` (join) + `emit_shadow_diagnostics` (sink, limit, retencja, izolacja błędów) |
| `weather_payload.py` (+18) | jeden hook opt-in w `build_payload_for_location` po policzonym matched (przed OWM): przy fladze `"1"` woła emitter z gotowymi komponentami; własny `try/except` |
| `conftest.py` (+3/−1) | izolacja testowa: `ENABLE_SHADOW_DIAGNOSTICS=0` w `pytest_configure`; `SHADOW_DIR` przekierowany do tmp w fixture sesyjnej |
| `.gitignore` (+1) | `diag_shadow_*.jsonl` |
| `test_shadow_diagnostics.py` (nowy, 32 testy) | testy kontraktu S2 (§8) |

Zero zmian w: `daily_source.py`, `daily_diagnostics_matched.py`, layoutach, `worth_knowing`, `confidence_gate`, OWM, coast, alertach, progach, `is_volatile`.

## 3. Kontrakt emitera

`emit_shadow_diagnostics(daily_diag, daily_diag_matched, hours, location_name, generated_at_local, forecast_source)` — czysta funkcja łącząca, wołana wyłącznie z hooka w `weather_payload.build_payload_for_location` (jedyny punkt dla wszystkich trzech ścieżek wysyłki). Per payload-dzień buduje rekord `shadow_v1` o polach z planu §4.2: `shadow_schema_version`, `location` (pełna nazwa, D-S0-5 wariant A), `forecast_date`, `generated_at_local`, `run_key` (`generated_at_local|location|forecast_source`), `horizon_days`, `forecast_source`, `diagnostics_version`, `coverage_status`, `matched_unavailable`, liczniki matched (`n_om_records`, `n_yr_records`, `n_om_timestamps`, `n_yr_timestamps`, `n_common_timestamps`, `matched_temperature_count`, `n_conflicting_om_values`, `n_conflicting_yr_values`), pola legacy (`legacy_spread_max/min`, `legacy_spread_alias`, `legacy_is_volatile`, `legacy_n_om/n_yr`, `legacy_max_om/yr`, `legacy_min_om/yr`), `matched_max_abs_spread_c`, `matched_mean_abs_spread_c`, `matched_volatility_candidate = null`, `matched_volatility_candidate_basis = "undefined_by_policy"`, `daily_pick_source`, `daily_pick_marker`, `daily_pick_rule = "pick_hours_for_daily_summary"`, `legacy_zero_with_matched_positive`, `actual_consumer_signals` dokładnie w kształcie §4.3 (`capture_status="not_captured"`, pola layoutowe `null` = nieprzechwycone), `shadow_error = null`. Bez `is_volatile` dla matched; bez pól `sim_*` w produkcyjnym pliku; bez godzin, współrzędnych, `chat_id`, języka, sekretów/tokenów, tekstów alertów i tracebacków. Fallback matched (kształt błędu producenta, brak `days`, `None`): `matched_unavailable=true`, `coverage_status=null`, wszystkie metryki matched `null` (nigdy fabrykowane `0`), `diagnostics_version=null`, kandydat nadal `null`/`undefined_by_policy`; brak rekordu dla dnia bez wpisu w matched.

## 4. Opis flagi

`ENABLE_SHADOW_DIAGNOSTICS`, domyślnie `"0"` (opt-in), odczytywana per wywołanie przez `os.getenv` w hooku (i ponownie w emitterze). Przy `"0"` emitter w ogóle nie jest wołany: brak importu modułu shadow z hooka, brak pliku, brak obliczeń join, payload i layout identyczne. Flagi nie włączano na Oracle; środowisko Oracle bez zmian.

## 5. Opis sinka

Osobny plik dzienny `diag_shadow_YYYY-MM-DD.jsonl` w katalogu bota (ten sam reżim co `audit_spread.jsonl`; lokalizacja katalogu modułu, nadpisywalna w testach przez `SHADOW_DIR`). Nie używa `audit_spread.jsonl`. Zapis: jeden zwarty blok na run (linie dni połączone `\n`) jednym `write()` w trybie append — komentarz w kodzie dokumentuje współbieżność (bot + scheduler mogą appendować; parsery S3 muszą tolerować ewentualne uszkodzone linie, kwarantanna zamiast wywracania analizy). Brak globalnej rosnącej listy: stan procesu to wyłącznie ograniczone liczniki/flagi; rekordy są odrzucane po zapisie.

## 6. Polityka retencji

Pliki wyłącznie według własnego wzorca `diag_shadow_YYYY-MM-DD.jsonl` (regex z datą). Sprzątanie: co najwyżej raz dziennie, przy pierwszym udanym zapisie dnia; usuwa pliki starsze niż 14 dni (`file_date < today − 14 dni`, tj. plik dokładnie 14-dniowy zostaje); wyłącznie we własnym `try/except`, błędy per plik i całościowo połykane — sprzątanie nigdy nie blokuje zapisu ani karty. Limit dobowy **20 MB**: rozmiar pliku sprawdzany przed dopisaniem runu; po przekroczeniu emitter przestaje pisać tego dnia (karta działa dalej), jeden komunikat na proces + licznik odrzuceń w pamięci (nie zapis do tego samego pliku). Przy współbieżnych procesach limit ma charakter przybliżony (możliwe przekroczenie o co najwyżej jeden run) — zgodnie z planem §3.7.

## 7. Polityka błędów

Cały emitter w jednym kontenerze błędów; nigdy nie rzuca do payloadu/karty/wysyłki. Błąd budowy/serializacji rekordów: co najwyżej jeden komunikat `print` na proces (prefiks + typ wyjątku + licznik, bez komunikatu wyjątku), opcjonalnie jedna linia błędu do pliku shadow wyłącznie z `{"shadow_error": {"type": "<typ>"}}` (bez śladu stosu i bez danych) — i to co najwyżej raz na proces; błąd budowy **nie** wyłącza emittera (kolejny poprawny run zapisuje). Błąd zapisu (dysk/permisje): emitter wyłącza się na czas życia procesu (kolejne wywołania natychmiastowy no-op, bez zalewania stdout), karta działa dalej. Hook w `weather_payload` ma dodatkowy własny `try/except` (precedens matched).

## 8. Wyniki testów

Środowisko: venv poza repo (`/home/user/venv-s2`, Python 3.11.2, `requirements-dev.txt`: pytest 9.2.0 + pytest-socket `--disable-socket`). Lokalny sandbox nie ma Pythona 3.8 (Oracle) — zgodność 3.8 wykazano gramatyką `ast` z `feature_version=(3,8)` dla wszystkich zmienionych plików + zasadami API ≤3.8 (§12); globalnych pakietów nie instalowano.

| Suite | Wynik |
|---|---|
| `test_shadow_diagnostics.py` (nowy) | **32 passed** |
| `test_daily_diagnostics_matched.py`, `test_daily_diagnostics_legacy.py`, `test_daily_source.py`, `test_weather_payload_raw_sources.py`, `test_layer_independence.py`, `test_dead_paths.py` | 100 passed |
| `test_card_invariants.py`, `test_trend_moon_icons.py`, `test_integration.py` | 658 passed |
| **Cały suite** | **4126 passed, 3 skipped** (baseline 4094 + 32 nowych) |

Pokrycie wymaganych grup: (1) flaga 0 — brak pliku, payload identyczny; (2) flaga 1 — rekordy zapisane, brak klucza w payloadzie, brak mutacji godzin/`daily_diag`/`daily_diag_matched` (deepcopy przed/po); (3) równość layoutów `/day`+`/now`+`/future` wł./wył. przy ustalonym `now`; (4) brak API — OWM/coast-entrypointy-socket zablokowane jako `AssertionError`, emitter zapisuje; (5) fallback matched — `matched_unavailable`, metryki `null` (parametrycznie: fallback producenta, `None`, `{}`, brak `days`); (6) błąd serializacji — izolowany, jeden rekord `{"type": ...}` bez komunikatu/danych; (7) błąd zapisu — samowyłączenie po pierwszym błędzie, jeden komunikat na proces; (8) limit dobowy — stop zapisu po przekroczeniu (test graniczny ±1 bajt); (9) retencja — usuwane tylko pliki własnego wzorca starsze niż 14 dni, sprzątanie ≤1×/dobę, błąd sprzątania nie blokuje zapisu; (10) syntetyczny alert weekendowy `prepare_layout.py:1612` — patrz §9; (11) strażnicy konsumentów — podłańcuchy `daily_diag_matched`/`shadow_diagnostics`/`diag_shadow` nieobecne w 13 modułach konsumentów, AST modułu shadow: importy tylko stdlib+`daily_source`, zero wywołań builderów/layoutów/OWM.

## 9. Dowód braku zmian layoutów

`test_layouts_identical_with_shadow_off_and_on`: payload z `dev_preview` + prawdziwe `daily_diag`/`daily_diag_matched`; kopia z uruchomionym emitterem (flaga 1) jest bajtowo równa kopii bez niego, a wyniki `prepare_layout_data`, `prepare_now_layout_data` i `prepare_future_layout_data` (ustalone `now`) są identyczne. Osobny test syntetyczny bramki alertu weekendowego (`:1612`, luka pokrycia S1b) utrwala bieżące zachowanie: dla soboty z pickiem Yr.no alert używa `max_om` jako alternatywy, dla niedzieli z pickiem OM — `max_yr`; usunięcie/zastąpienie `daily_diag_matched` sprzecznymi danymi nie zmienia listy alertów (matched nie jest konsultowane); przy `is_volatile=False` alert diagnostyczny nie powstaje. Bramki niezmienione.

## 10. Dowód braku dodatkowych API

AST strażnik: moduł shadow importuje wyłącznie `json/os/re/datetime/pathlib` + `daily_source`; zero wywołań `build_daily_diagnostics*`, `build_payload_for_location`, `get_current_weather`, funkcji layoutów. Test sieciowy: `owm_nowcast.get_current_weather` i `socket.connect/connect_ex` podmienione na `AssertionError` — emitter zapisuje rekordy bez żadnego wywołania (suite dodatkowo pod `--disable-socket`). Hook używa wyłącznie komponentów już policzonych w `build_payload_for_location`; matched nie jest liczony drugi raz.

## 11. Dowód braku mutacji payloadu

Flaga 1: deepcopy komponentów (diag/matched/godziny) przed/po `emit_shadow_diagnostics` — równe; zestaw kluczy payloadu z hooka bez zmian (istniejący `test_payload_gains_only_the_new_key` nadal zielony w pełnym suite); emitter tylko czyta (`dict.get`, `pick.hp` odrzucane), nie dokleja kluczy. Flaga 0: emitter nie jest wołany.

## 12. Zgodność z Pythonem 3.8

Kod zgodny z 3.8.10 (Oracle bez zmian wersji): stdlib only, bez `match`, bez runtime'owych `X | Y`, bez API ≥3.9 (`removeprefix` itp.). Kontrola: `ast.parse(..., feature_version=(3,8))` dla `shadow_diagnostics.py`, `test_shadow_diagnostics.py`, `weather_payload.py`, `conftest.py` — OK; import modułu nie wymaga sieci ani nowych zależności (venv bez `requests` dla samego modułu shadow działa — importuje tylko stdlib + `daily_source`).

## 13. Znane ograniczenia

- Sygnały konsumentów layoutowych w S2 świadomie `not_captured` (dokładne wartości dopiero S3/offline replay) — zgodnie z planem §4.3.
- Limit 20 MB przy współbieżnych procesach przybliżony (± jeden run); nazwa pliku dziennego z daty `generated_at_local`.
- `run_key` może się powtórzyć przy dwóch runach w tej samej sekundzie — klasyfikacja S3 oznacza takie pary `not_comparable` (plan §5.2).
- Pokrycie empiryczne alertu `:1612` w S2 jest syntetyczne (fixture), nie pakietowe — pakiet audytowy nadal go nie wywołuje.

## 14. Procedura wdrożenia z flagą `0`

1. Wdrożyć kod na Oracle przy istniejącym środowisku (bez zmian env) — flaga domyślnie `"0"`, emitter martwy.
2. Restart procesów produkcyjnych (`location_bot`, scheduler `main_card`) wg standardowej procedury właściciela — bez tego kroku zmiana kodu/env nie działa (brak hot-reload).
3. Weryfikacja: brak plików `diag_shadow_*.jsonl` w katalogu bota, karty/alerty bez zmian, suite zielony.

## 15. Procedura awaryjnego wyłączenia

Wyłącznie flagą, bez wdrażania kodu: ustawić `ENABLE_SHADOW_DIAGNOSTICS=0` w env procesu i zrestartować procesy produkcyjne (do restartu obowiązuje stara wartość env — sama zmiana env niczego nie włącza ani nie wyłącza). Po wyłączeniu plik shadow przestaje rosnąć; istniejące pliki można usunąć ręcznie. Dodatkowy bezpiecznik bez restartu: po błędzie zapisu emitter sam wyłącza się w procesie; po przekroczeniu limitu dobowego przestaje pisać tego dnia.

## 16. Oświadczenie o Oracle

**Shadow nie został włączony na Oracle.** W tej sesji nie wdrożono kodu na Oracle, nie zmieniono środowiska ani usługi produkcyjnej, nie uruchomiono zbierania danych produkcyjnych. Włączenie wymaga osobnej decyzji właściciela (§14) i restartu procesów. S3 nie rozpoczęte.
