# Raport S1 — offline replay shadow mode (audyt tygodniowy 2026-11)

Sesja **S1** wg zaakceptowanego planu S0 (`plan_shadow_mode.md`, decyzje D-S0-1…D-S0-9).
Zakres: wyłącznie offline replay istniejącego pakietu audytowego prawdziwymi modułami
repozytorium. Bez zbierania nowych danych, bez produkcyjnego shadow, bez wywołań API
i bez wpływu na produkcję, Oracle, karty, alerty, WK, OWM ani coast.

---

## 1. Status S1

**Wykonano.** Odtworzono legacy `daily_diag` i `daily_diag_matched` dla każdego
payload-dnia, zbudowano offline'owe rekordy shadow zgodne z S0, policzono metryki
pokrycia, zgodności, różnic legacy vs matched, stabilności między runami, DailyPick
oraz koszt replayu. Jedyny artefakt w repozytorium to niniejszy raport; skrypty
i dane robocze pozostały poza repo (katalog `/home/user/audit-tydzien/`).

Wynik końcowy zgodności (szczegóły w sekcjach 7–8 i 16):

- legacy: **1710/1710 payload-dni zgodnych co do wartości**;
- matched: **1706/1710 zgodnych co do wartości**; 4 payload-dnie różnią się wyłącznie
  o 0,1 °C w `mean_abs_spread_c` na granicy zaokrąglenia (wyjaśnione, sekcja 16).

## 2. Wersja kodu i baza

- Gałąź sesji: `arena/75b78cb4-pogoda-world`, baza `staging` = `431c16e`
  (merge PR #107 z planem S0).
- Replay wołał prawdziwe funkcje repo w tej wersji:
  `weather_payload.build_daily_diagnostics`, `daily_diagnostics_matched.build_daily_diagnostics_matched`,
  `daily_source.pick_hours_for_daily_summary`, `confidence_gate.compute_trust_report`.
- Python lokalny sandboxa: 3.11.2 (pomocniczy). Produkcyjnego Pythona 3.8.10 nie używano
  i nie zmieniano. Wszystkie wołane funkcje są czyste i deterministyczne; zaokrąglenie
  `round()` (half-even) jest identyczne w 3.8 i 3.11 — różnice zaobserwowane w sekcji 16
  dotyczą reprezentacji floatów, nie wersji interpretera.
- Żadnego pliku kodu, testów ani konfiguracji nie zmieniono.

## 3. Źródła danych

Pakiet audytowy pobrano z Google Drive (folder `Pogoda-Dane`) do katalogu roboczego
poza repo:

- **114 payloadów** (JSON, ~810–823 KB każdy) dla 10 lokalizacji
  (Algier, Buenos Aires, Hel, Lagos, Las Vegas, Los Angeles, Punta Arenas,
  Rio de Janeiro, São Paulo, Wiązowna) z runów 2026-11-09…2026-11-17;
- **`audit_spread.jsonl`** — 7955 linii (produkcyjny log audytu; patrz sekcja 6);
- plików `debug_pogoda*.json` w pakiecie nie ma (nie występują w folderze źródłowym).

Nazwa pliku payloadu jest informacyjna; jedyną podstawą grupowania jest
`location.name` z treści payloadu (D-S0-5 wariant A: pełna nazwa wyłącznie do
grupowania/analizy). W danych roboczych i w niniejszym raporcie nie zapisano
`chat_id`, nazw użytkowników, współrzędnych, języka ani pełnych payloadów.

## 4. Metoda replayu

Dla każdego payloadu (wczytanie JSON lokalnie):

1. `replayed_legacy = build_daily_diagnostics(hours, name, fetched_at_local=generated_at_local)`
   — ta sama lista `hours`, którą produkcyjnie widziały obie diagnostyki
   (`weather_payload.py`: diagnostyki liczone na `forecast_hours`, a payload zapisuje
   dokładnie tę listę jako `hours`).
2. `replayed_matched = build_daily_diagnostics_matched(hours)`.
3. Porównanie pól per payload-dzień z zapisanymi wynikami:
   - legacy: `max_om, max_yr, spread_max, min_om, min_yr, spread, is_volatile, n_om, n_yr`;
   - matched: `version` (poziom payloadu) oraz per dzień `coverage_status, n_om_records,
     n_yr_records, n_om_timestamps, n_yr_timestamps, n_common_timestamps,
     matched_temperature_count, max_abs_spread_c, mean_abs_spread_c, max_abs_spread_at_local`.
4. Odtworzony `pick_hours_for_daily_summary(hours, daily_diag_zapisany, date)` per dzień.
5. Rekord shadow per payload-dzień wg kontraktu S0 (sekcja 9–10): wynik legacy,
   wynik matched (lub `matched_unavailable`), `matched_volatility_candidate = null`
   z podstawą `"undefined_by_policy"`, odtworzony pick, `actual_consumer_signals`
   z `capture_status="not_captured"` plus jawnie nazwane symulacje bramek (`sim_*`).

**Nazwane tolerancje porównania** (jedyna tolerancja liczbowa w S1):

- `exact`: równość wartościowa (`None` ≠ `0`; `bool` tylko `==`);
- `rounding`: `|a − b| ≤ 0,05` **i** `round(a, 1) == round(b, 1)`.

Status payload-dnia per oś (legacy/matched): `matched_exact`,
`matched_with_rounding`, `not_equal_explained`, `not_comparable`.
Różnice = 0,1 °C w polu `round(·, 1)` przy różnych wartościach po zaokrągleniu
**nie** mieszczą się w `rounding` i są raportowane jako `not_equal_explained`
z klasyfikacją przyczyny (sekcja 16).

## 5. Ochrona przed siecią i skutkami ubocznymi

Replay wykonano z izolacją na poziomie procesu (skrypt poza repo):

- `ENABLE_AUDIT_LOG=0`, `ENABLE_OWM_NOWCAST=0`, `ENABLE_VOLATILITY_UI=0`,
  `VOLATILITY_SPREAD_C=5.0` ustawione **przed** importem `weather_payload`
  (flagi env czytane są w czasie importu modułu);
- po imporcie defensywnie wymuszono `weather_payload.ENABLE_AUDIT_LOG = False`
  i przekierowano `AUDIT_PATH` poza repo — builder legacy nie dopisuje więc nic
  do produkcyjnego `audit_spread.jsonl` (potwierdzono: w repo nie istnieje plik
  `audit_spread.jsonl`);
- `requests`/`urllib3` niedostępne lokalnie podstawiono pustymi stubami
  (funkcje sieciowe nie były wołane — replay woła wyłącznie czyste buildery);
- `socket.socket.connect` i `socket.create_connection` zablokowano wyjątkiem —
  żadna próba połączenia nie wystąpiła;
- OWM i coast nie były uruchamiane (nie ma ich w ścieżce replayu);
  cache kierowne nie wystąpiły (brak zapisu do katalogów produkcyjnych);
- `image_generator` nie był uruchamiany; nie renderowano kart;
  nie wołano ścieżek Telegrama; nie zapisano produkcyjnych `debug_pogoda.json`
  ani `audit_spread.jsonl`. Drzewo repo pozostało czyste przez cały replay.

## 6. Rozliczenie kompletności

| Pozycja | Oczekiwane (manifest audytu) | Znalezione / rozliczone |
|---|---|---|
| Payloady | 114 | **114/114** |
| Payload-dni | 1710 (114 × 15) | **1710/1710** |
| Lokalizacje | 10 | 10 |
| Godziny per payload | — | 443–451 (zakres) |
| Pary kolejnych runów (ta sama lokalizacja + data prognozy) | 1486 | **1486/1486 sklasyfikowanych** |
| Linie `audit_spread.jsonl` | 7955 | 7955, z czego **1710 dopasowanych** do payloadów pakietu (114 × 15: lokalizacja + `fetched_at_local` + data), 6245 spoza pakietu (inne runy produkcyjne z tego samego pliku), 0 błędnych JSON, 0 duplikatów kluczy |

Sumy kontrolne klas (każda suma = rozliczona liczba payload-dni = 1710):

- legacy: 1710 `matched_exact`;
- matched: 1706 `matched_exact` + 4 `not_equal_explained` (sekcja 16);
- coverage: 998 `partial_coverage` + 166 `matched` + 546 `no_yr_records` = 1710;
- stabilność: 526 + 553 + 407 + 0 + 0 = 1486 par.

Liczby pokrycia (998/546/166) odtwarzają raport końcowy audytu co do sztuki, co
potwierdza, że pakiet jest tym samym pakietem, na którym liczono audyt.

Dopasowanie `audit_spread.jsonl`: dla 1710 dopasowanych linii wszystkie pola
(`max_om, max_yr, spread_max, min_om, min_yr, spread_min, n_om, n_yr`) są zgodne
co do wartości z zapisanym `daily_diag` w payloadzie (1710/1710 per pole).

## 7. Zgodność legacy

Replay `build_daily_diagnostics` na zapisanych `hours` vs zapisany `daily_diag`:

- `matched_exact`: **1710/1710** (wszystkie pola: `max_om, max_yr, spread_max,
  min_om, min_yr, spread, is_volatile, n_om, n_yr`);
- `matched_with_rounding`: 0; `not_equal_explained`: 0; `not_comparable`: 0.

Wniosek: zapisane `hours` są wiernym wejściem diagnostyki legacy (późniejsze
modyfikacje godzin przez konsumentów — pola `*_eff` — nie dotykają pól używanych
przez builder). Zero maskowania różnic przez tolerancję.

## 8. Zgodność matched

Replay `build_daily_diagnostics_matched` na zapisanych `hours` vs zapisany
`daily_diag_matched.days`:

- `matched_exact`: **1706/1710**;
- `matched_with_rounding`: 0 (przy nazwanej tolerancji z sekcji 4);
- `not_equal_explained`: **4/1710** — wyłącznie `mean_abs_spread_c`, różnica 0,1 °C
  na granicy zaokrąglenia (sekcja 16);
- `not_comparable`: 0 — żaden payload nie ma wadliwego kształtu matched
  (brak klucza `error`, `days` kompletne 15/15, `version=matched_v1` wszędzie).

Dodatkowo informacyjnie: pola spoza zakresu porównania (`totals`,
`coverage_status_counts`) nie wchodziły w statusy; odtwarzane są deterministycznie
tą samą funkcją.

## 9. Statusy coverage

Rozkład klas matched (zapisane wyniki; replay zgodny wg sekcji 8), mianownik 1710:

- `matched` (pełne dopasowanie): 166 (9,7%);
- `partial_coverage` (częściowe pokrycie): 998 (58,4%);
- `no_yr_records` (brak danych Yr): 546 (31,9%);
- `no_om_records`, `no_common_hours`, `no_matched_temperature`: po 0;
- `matched_unavailable` (fallback błędu / brak matched): **0** — w pakiecie nie
  występuje niepełny kształt produkcyjny; klasa obsłużona w rekordach shadow
  wyłącznie definicyjnie.

**Wg lokalizacji** (wiersze sumują się do 1710):

| Lokalizacja | matched | partial | no_yr | razem |
|---|---:|---:|---:|---:|
| Algier | 24 | 100 | 56 | 180 |
| Buenos Aires | 15 | 105 | 60 | 180 |
| Hel | 12 | 120 | 48 | 180 |
| Lagos | 26 | 108 | 61 | 195 |
| Las Vegas | 10 | 80 | 45 | 135 |
| Los Angeles | 10 | 80 | 45 | 135 |
| Punta Arenas | 14 | 96 | 55 | 165 |
| Rio de Janeiro | 14 | 96 | 55 | 165 |
| São Paulo | 15 | 105 | 60 | 180 |
| Wiązowna | 26 | 108 | 61 | 195 |

**Wg horyzontu** (dni od daty generacji; każdy horyzont: 114 payload-dni):

| Horyzont | matched | partial | no_yr |
|---|---:|---:|---:|
| +0 | 0 | 114 | 0 |
| +1 | 114 | 0 | 0 |
| +2 | 52 | 62 | 0 |
| +3…+9 | 0 | po 114 | 0 |
| +10 | 0 | 24 | 90 |
| +11…+14 | 0 | 0 | po 114 |

Czyli: pełne dopasowanie tylko na +1 (i częściowo +2); +11…+14 wyłącznie brak Yr
(zasięg Yr w fuzji kończy się przed horyzontem OM).

**Wg `forecast_source`**: wszystkie 114 payloadów mają `"OpenMeteo + Yr.no"` —
jedna wartość (998/166/546 jak wyżej). Brak payloadów jednmodelowych w pakiecie,
więc pokrycia dla `forecast_source` innego niż pełna fuzja nie da się z S1 policzyć.

**Wg daty generacji (runu)**: 2026-11-09: 8/52/30 (90); 10…13.11: po 13/88/49 (150);
14.11: 28/157/85 (270); 15.11: 32/173/95 (300); 16.11: 28/157/85 (270);
17.11: 18/107/55 (180) — kolejność matched/partial/no_yr. Suma 1710.
Pełny podział per pojedynczy run (`generated_at_local`, 114 runów) znajduje się
w pliku roboczym poza repo; sumy dzienne wyżej są jego rozliczeniem w raporcie.

**Wg daty prognozy**: 2026-11-09…12-01 (23 daty). Wczesne daty mają tylko runy
późniejsze (np. 2026-11-09: 6 payload-dni); od 2026-11-17 każda data ma komplet
114. Charakterystyczne: +1 dzień od każdej generacji to `matched`×114
(2026-11-17: 30 matched przy 114 razem — reszta to runy z wcześniejszą datą
generacji). Pełny rozkład per datę znajduje się w pliku roboczym poza repo.

## 10. Legacy vs matched

Mianownik: 1710 payload-dni (matched dostępny wszędzie).

- `legacy_zero_with_matched_positive` (zapisane legacy `spread_max == 0.0`
  przy matched `max_abs_spread_c > 0`): **554/1710 (32,4%)** — odtwarza liczbę
  z audytu końcowego; w tych dniach legacy raportuje zerowy spread maksymalny,
  mimo że dopasowane pary wykazują dodatni rozrzut (efekt `0.0` przy braku par
  kanonicznych w legacy). Ta sama wartość 554 dla wariantu „przy
  `matched_temperature_count > 0`”.
- Legacy `is_volatile=true` w symulacji bramek: patrz sekcja 13 (35 payload-dni
  spełnia cząstkową bramkę `is_volatile ∧ n_om≥6 ∧ n_yr≥3`).
- Brak par nie jest spreadem 0: w matched 546 dni `no_yr_records`
  (`max_abs_spread_c = None`); legacy w tych dniach pokazuje `spread_max = 0.0`
  (domyślny fallback buildera). Rekordy shadow S1 rozdzielają te znaczenia:
  `coverage_class`, jawne `None` w metrykach matched i kandydat ustawiany
  wyłącznie na `null`/`undefined_by_policy`.
- **Nie zatwierdzono żadnego progu** i nie wybrano max vs mean — niniejsza sekcja
  wyłącznie opisuje (zgodnie z S0). Żaden konsument nie przełącza się na matched
  (sekcja 13).

## 11. Stabilność między runami

Definicja (D-S0-8): grupy = (lokalizacja, data prognozy); runy sortowane po
`generated_at_local` (pełny timestamp z offsetem); porównywane **kolejne** runy.
„Te same pary” = te same liczniki (nie identyczny zbiór timestampów).
Dogrywki (14:15/19:15/23:00) są kolejnymi runami tej samej grupy, nie niezależnymi
dniami. Mianownik: **1486 par** (1486/1486 sklasyfikowanych).

Klasy główne (definicja D-S0-8: pokrycie = status + liczniki rekordów/timestampów;
prognoza = licznik par, max, mean, timestamp maksimum):

| Klasa | Pars | Udział |
|---|---:|---:|
| `stable_result` | 526 | 35,4% |
| `coverage_only_change` | 0 | 0% |
| `forecast_only_change_same_matched_pairs` | 553 | 37,2% |
| `coverage_and_forecast_changed` | 407 | 27,4% |
| `not_comparable` | 0 | 0% |

Suma kontrolna: 526 + 553 + 0 + 407 + 0 = **1486** (pełny mianownik;
526 + 553 + 0 + 407 = 1486 przy pustej klasie `not_comparable`).

Obowiązującą definicją stabilności jest wyłącznie definicja zaakceptowana
w **D-S0-8** (klasy powyżej). Liczby raportu końcowego audytu —
**877 / 271 / 202 / 136** — są historycznymi wynikami innej metodologii
(wcześniejsza, odmienna definicja zmian pokrycia i prognozy). Nie porównuje
się ich bezpośrednio z klasyfikacją wg D-S0-8 i nie zmienia to zaakceptowanej
definicji; do S2 rekomenduję definicję D-S0-8 z niniejszej sekcji (sekcja 18).

## 12. Weryfikacja DailyPick

Trzy fakty należy rozdzielić:

1. **Payloady nie zapisują wyniku DailyPick** — `payload_pick_persisted=false`.
   W pakiecie nie ma kluczy `daily_pick*`/`pick_hours*` (zweryfikowano grepem
   po surowych plikach i inspekcją struktury).
2. **Bezpośrednie porównanie z zapisanym polem payloadu jest niemożliwe**:
   **1710/1710 payload-dni = `pick_not_comparable`**
   (przyczyna: `payload_contains_no_stored_pick`). `pick_not_comparable`
   **nie jest dowodem niezgodności** — nie istnieje zapisana strona porównania.
3. **Offline’owe porównanie `direct_pick_replay` vs wynik picka użyty przez
   layout: `DailyPick/layout equality: not verified in S1`** (stan na koniec
   S1; patrz akapit ograniczenia niżej).

Odtworzony pick (`direct_pick_replay`) prawdziwą funkcją
`pick_hours_for_daily_summary` (z zapisanym `daily_diag`):

- `source="yrno"`, `marker=""`: 220/1710 (12,9%) — reguła główna
  (`n_yr ≥ 18 ∧ len(hy_day) ≥ 6`);
- `source="openmeteo"`, `marker=" *"` (fallback): 1490/1710 (87,1%);
- `source="mixed"`: 0.

Rekordy shadow trzymają wyłącznie bezpieczny spis picka: `source`, `marker`,
liczbę godzin i zakres pierwszej/ostatniej godziny (bez rekordów godzinowych).

**Ograniczenie porównania layoutowego.** Inspekcja kodu wykazała, że ścieżka
`prepare_future_layout_data` woła tę samą czystą funkcję
`daily_source.pick_hours_for_daily_summary` na kopiach godzin payloadu
i zapisanym `daily_diag`, bez sieci, OWM, coast, renderowania, wysyłki
ani zapisu produkcyjnego cache — porównanie da się więc wykonać bezpiecznie
offline przez przechwycenie wywołań picka w layout replayu na prawdziwych
payloadach. W bieżącym środowisku sesji poprawkowej dane robocze S1
(payloady poza repo) są niedostępne, dlatego empirycznego porównania
per payload/run **nie wykonano** i pozostaje ono oznaczone jako
`not verified in S1`. Analityczny zbieg ścieżek w jednej deterministycznej
funkcji na wejściach równych co do wartości nie zastępuje empirycznej
weryfikacji i nie jest tu raportowany jako dowód równości.

## 13. Niezależność konsumentów

Metoda: (a) analiza statyczna kodu repo (grep po plikach `.py` poza testami);
(b) offline ewaluacja sygnałów prawdziwymi funkcjami tam, gdzie są czyste;
(c) jawnie nazwane symulacje bramek (`sim_*`) odtworzone 1:1 z warunków kodu.
Pełnego layout replayu **nie** wykonywano (leniwe OWM/coast i zapis debug
payloadu w layoutach czynią go nieproporcjonalnie ryzykownym dla zysku);
dlatego `actual_consumer_signals.capture_status="not_captured"`, a sygnały
layoutowe oznaczone `sim_*` są symulacją, nie pomiarem layoutu.

**Statycznie**: poza producentem (`weather_payload.py`: import i zapis klucza
payloadu) i definicją (`daily_diagnostics_matched.py`) żaden moduł produkcyjny
nie odwołuje się do `daily_diag_matched` ani `build_daily_diagnostics_matched`
(grep: wyłącznie te dwa pliki; `matched_volatility*` nie występuje w kodzie).
Żaden konsument nie czyta matched — niezależność zachowana. (Strażnik etapu 2
`test_consumers_do_not_reference_matched_diagnostics` nie został uruchomiony —
lokalnie brak pytest; weryfikacja S1 jest równoważnym grepem, sekcja 15.)

**Sygnały per warstwa** (mianownik 1710 payload-dni, o ile nie zaznaczono):

- **`/future` `diag_tag`** (`prepare_future_layout.py`): warunek konieczny bramki
  (`ENABLE_VOLATILITY_UI ∧ is_volatile ∧ n_om≥6 ∧ n_yr≥3`) jako
  `sim_future_diag_gate`: spełniony w **35/1710 (2,0%)**.
  `present_in_final_layout`: **False zawsze** — `day_entry` nigdy nie zawiera
  `diag_tag` (martwa ścieżka potwierdzona w kodzie tej wersji).
- **`/day` alert weekendowy** (`prepare_layout.py`): `sim_day_alert_gate`
  (warunek jw. + horyzont 1…`MAX_VOLATILITY_DAY_HORIZON`=3):
  spełniony w **1/1710**. Faktyczna obecność w layoucie: `not_captured`.
- **`confidence_gate.is_volatile`** — policzony prawdziwą funkcją
  `compute_trust_report` per payload (mianownik 114 runów): **True w 11/114**,
  False w 103/114. Sygnał liczony wyłącznie z godzin bieżącego dnia
  (okno 6–22 h); niezależny od `daily_diag` i od matched.
- **`is_volatile_precip`** (`/now`, `prepare_now_layout.py`): `not_captured` —
  lokalna zmienna layoutu, nie czysta funkcja; wymagałaby pełnego layout replay.
- **Faza Księżyca**: `not_captured` w replayu; statycznie brak odczytu
  `daily_diag` w kodzie fazy (niezależna od diagnostyki; audyt końcowy:
  108/108 layoutów zgodnych).

Trzy znaczenia „volatility” pozostają rozdzielone: legacy `daily_diag.is_volatile`
(użyte w bramkach wyżej), `confidence_gate` (11/114 runów) i `is_volatile_precip`
(`not_captured`). Kandydat matched nie istnieje (`null`/`undefined_by_policy`).

## 14. Pomiar kosztu

Pomiary na pakiecie S1 (Python 3.11.2 lokalny; wyłącznie offline replay —
liczby opisują koszt odtworzenia, **nie** są progiem produkcyjnym):

| Operacja | Mediana | p95 | Max |
|---|---:|---:|---:|
| Wczytanie + parsowanie payloadu | 4,77 ms | 7,45 ms | 8,75 ms |
| Replay legacy (builder) | 0,26 ms | 0,40 ms | 1,04 ms |
| Replay matched (builder) | 2,00 ms | 3,14 ms | 13,31 ms |
| Pick ×15 dni (odtworzenie) | 0,88 ms | 1,31 ms | 1,68 ms |
| Serializacja rekordu shadow (per payload-dzień) | ~12 µs | ~15 µs | ~53 µs |

Rozmiary:

- rekord shadow (JSONL, per payload-dzień): mediana **1534 B** (zakres do 1603 B);
  suma pakietu: 2 618 737 B; średnio per run (15 dni): **~23,0 KB**;
- zapisany wynik legacy per payload: mediana 2671 B; matched: mediana 6456 B
  (próbka 20 payloadów);
- pamięć: szczyt `tracemalloc` przy replayu pierwszego payloadu ~202 KB
  (przyrost śledzenia alokacji — rząd wielkości, nie pomiar produkcyjny).

Kalibracja limitu S0 (20 MB/dobę): przy **~1,5 KB na payload-dzień**
i **~23 KB na run** limit odpowiada orientacyjnie **~880 runom/dobę**
(20 MB ÷ ~23 KB/run) — znacznie powyżej skali pakietu audytowego
(~13 runów/dobę). Doprecyzowanie statusu liczb: limit 20 MB i retencja
14 dni są **zaakceptowanym planem S0** (D-S0-4); ich kalibracja operacyjna
nastąpi dopiero przed S2; obecne dane **nie określają rzeczywistej liczby
runów produkcyjnych na Oracle** — „~880 runów/dobę” jest wyłącznie
równoważnością rozmiaru rekordu, nie pomiarem ruchu produkcyjnego.

## 15. Ograniczenia

1. **Brak zapisanego picka w payloadach** — DailyPick nieporównywalny wszędzie
   (sekcja 12); nie da się z pakietu dowieść payload-time `source`/`marker`.
2. **Brak pełnego layout replay** — `actual_consumer_signals` to `not_captured`
   + symulacje bramek `sim_*`; faktyczna obecność alertu `/day` w layoucie
   i `is_volatile_precip` nieujęte. Decyzja świadoma (sekcja 13).
3. **Brak lokalnego pytest** — suite testów (w tym strażnik niezależności etapu 2)
   nie został uruchomiony w sandboxie; niezależność zweryfikowano równoważnym
   grepem. Produkcyjne środowisko 3.8.10 nietknięte.
4. **Python 3.11.2 zamiast 3.8.10** — replay pomocniczy; wołane funkcje czyste.
   Jedyne różnice liczbowe (4 × mean) wyjaśniono reprezentacją floatów (sekcja 16),
   nie wersją interpretera.
5. **`forecast_source` jednolity** — pakiet zawiera wyłącznie pełne fuzje
   „OpenMeteo + Yr.no”; pokrycia dla źródeł częściowych nie da się policzyć.
6. **Liczby stabilności raportu końcowego audytu (877/271/202/136)** oznaczone
   jako historyczne wyniki innej metodologii; obowiązuje wyłącznie definicja
   D-S0-8 (sekcja 11), bez bezpośredniego porównywania liczb.
7. **Pełne tabele per-run i per data prognozy** pozostały w pliku roboczym poza
   repo; raport zawiera agregacje z mianownikami i sumy kontrolne. Pliki robocze
   nie są artefaktem repo i nie są deklarowane ich retencję.

## 16. Lista niezgodności i klasyfikacja

Wszystkie niezgodności S1 (4 payload-dnie; legacy: brak niezgodności):

| Payload | Data prognozy | Pole | Odtworzone | Zapisane | Klasyfikacja |
|---|---|---|---:|---:|---|
| 20261110_100002_771268_wiazowna | 2026-11-18 | `mean_abs_spread_c` | 7,0 | 7,1 | różnica zapisu |
| 20261111_190002_268814_los_angeles | 2026-11-19 | `mean_abs_spread_c` | 5,7 | 5,8 | różnica zapisu |
| 20261114_141502_197641_wiazowna | 2026-11-16 | `mean_abs_spread_c` | 1,0 | 0,9 | różnica zapisu |
| 20261115_141502_170592_wiazowna | 2026-11-21 | `mean_abs_spread_c` | 1,0 | 1,1 | różnica zapisu |

Wyjaśnienie (udowodnione przeliczeniem w pojemności dziesiętnej): prawdziwa
średnia bezwzględnych różnic w tych dniach to dokładnie granica
7,05 / 5,75 / 0,95 / 1,05. Wynik `round(·, 1)` (half-even na reprezentacji
binarnej) zależy od ULP-owych różnic między floatami produkcyjnymi
(przed serializacją JSON) a floatami po round-trip JSON. Wszystkie pozostałe
pola tych dni (w tym liczniki i `max_abs_spread_c`) są zgodne co do wartości.
Przy tolerancji nazwanej „|Δ| = 0,1 wyłącznie w polach `round(·, 1)`” dni te
byłyby `matched_with_rounding`; przy ścisłej tolerancji z sekcji 4 — słusznie
raportowane jako `not_equal_explained` z przyczyną powyżej. Żadnej niezgodności
nie sklasyfikowano jako czas/dane wejściowe/wersja kodu/odświeżenie prognozy/
nieznaną — nie wystąpiły.

Statusy pozostałych osi: `not_comparable` = 0 wszędzie poza DailyPick
(sekcja 12, przyczyna: brak zapisanego picka — klasyfikacja ograniczenia danych,
nie błąd replayu).

## 17. Decyzja: czy warunki S1 spełnione

**S1 spełnione:**

- kompletność danych — rozliczona w 100% (114/114 payloadów,
  1710/1710 payload-dni, sumy kontrolne klas zgodne);
- replay legacy — odtworzony co do wartości w 1710/1710 dni;
- replay matched — odtworzony w 1706/1710 dni; 4 różnice wyjaśnione jako
  granica zaokrąglenia średniej (sekcja 16) — dane wejściowe pakietu są wierne;
- zgodność wartości — wg nazwanych tolerancji (sekcja 4), bez maskowania;
- coverage — policzone wg lokalizacji, horyzontu, `forecast_source`,
  daty prognozy i runu (sekcja 9);
- rozliczenie 1486 par — 1486/1486 sklasyfikowanych wg D-S0-8 (sekcja 11),
  z sumą kontrolną 526 + 553 + 0 + 407 = 1486;
- metryki różnic — legacy vs matched policzone bez zatwierdzania progów
  i bez wyboru max vs mean; kandydat pozostaje `null`/`undefined_by_policy`;
- niezależność konsumentów potwierdzona statycznie; sygnały rozdzielone
  (`gate_satisfied` jako `sim_*`, `present_in_final_layout`, `not_captured`);
- koszt zmierzony (mediany z sekcji 14) — wystarczający do kalibracji limitu
  z D-S0-4 w decyzji przed S2;
- zero zmian kodu/testów/konfiguracji; zero sieci; zero zapisu produkcyjnego.

**S1 ograniczone:**

- brak zapisanego DailyPick w payloadach (`payload_pick_persisted=false`) —
  bezpośrednie porównanie payload-time picka niemożliwe;
- brak zweryfikowanej równości picka layoutowego —
  `DailyPick/layout equality: not verified in S1` (sekcja 12);
- brak suite pytest w sandboxie — strażnik niezależności etapu 2
  zastąpiono równoważnym grepem (sekcja 15).

**S2 nie rozpoczęte.** Powyższe ograniczenia są ograniczeniami danych/metody,
nie blokują rozliczenia S1 powyżej — i należy je rozważyć w decyzji o zakresie S2.

## 18. Rekomendacja osobnej sesji S2

Rekomenduję **osobną sesję S2 po przeglądzie niniejszego raportu** przez
właściciela, z decyzjami do podjęcia przed jej startem:

1. **Kalibracja D-S0-4** na pomiarach S1: rekord ~1,5 KB/payload-dzień,
   ~23 KB/run — limit 20 MB/dobę odpowiada rzędowi ~880 runów/dobę; potwierdzić
   lub zawęzić limit i retencję 14 dni przed implementacją emitera.
2. **Rozstrzygnąć definicję stabilności** do monitorowania w S2: rekomenduję
   definicję D-S0-8 z sekcji 11 (status + liczniki; prognoza = licznik par,
   max, mean, timestamp maksimum) jako wyłącznie obowiązującą; liczby
   877/271/202/136 z raportu końcowego audytu pozostają historycznymi
   wynikami innej metodologii i nie są podstawą definicji S2.
3. **DailyPick w S2**: skoro payload produkcyjny nie zapisuje picka
   (`payload_pick_persisted=false`), shadow w S2 powinno zapisywać wyłącznie
   odtworzony `source`/`marker` picka (realnie produkcyjny, bo liczony
   z tego samego `daily_diag`) — bez nowych wywołań API i bez doklejania pól
   do payloadu, zgodnie z D-S0-3. Empiryczna równość picka layoutowego
   pozostaje `not verified in S1` (sekcja 12) — do ewentualnej weryfikacji
   offline w S2, nie jako założenie.
4. **Sygnały layoutowe**: w S2 pozostać przy `capture_status="not_captured"`
   (D-S0-3) albo świadomie dopisać przechwycenie offline — nie w tym zakresie.
5. S2 pozostaje wyłącznie telemetrią obserwacyjną: `observation_only`,
   kandydat `null`/`undefined_by_policy`, flaga opt-in `ENABLE_SHADOW_DIAGNOSTICS=0`
   domyślnie, osobny dzienny JSONL poza payloadem, minimum 14 dni kalendarzowych
   z dwoma pełnymi tygodniami/weekendami (D-S0-9). Bez progów, bez przełączania
   konsumentów, bez zmian `is_volatile`/`daily_source`/WK/alertów/OWM/coast.

**Stop po S1.** Kod produkcyjny, testy i konfiguracja bez zmian; niniejszy raport
jest jedynym nowym plikiem repozytorium z tej sesji.
