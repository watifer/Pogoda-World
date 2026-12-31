# Raport S1b — empiryczna weryfikacja zgodności `direct_pick_replay` z pickiem layoutu (offline)

**Status: VERIFIED WITH LIMITATIONS** (ograniczenia: §11 — głównie: miejsce wywołania alertu weekendowego nie zostało ani razu wywołane w pakiecie, więc jego równość nie ma pokrycia empirycznego; horyzont +0 i daty spoza offsetów layoutu głównego są z konstrukcji `pick_not_comparable`).

Data raportu: 2026-12-31. Zakres: wyłącznie offline’owa weryfikacja empiryczna. Bez zmian w kodzie produkcyjnym, testach i konfiguracji; bez uruchamiania `image_generator`; bez nowych fetchy (OM/Yr/Airly/OWM); bez renderowania, wysyłki i Telegrama. Faza S2 **nie** została rozpoczęta.

## 1. Źródło danych i kompletność

Źródło: Google Drive, folder **Pogoda-Dane** (`1NQ0UU06n4-eyKGykCcSj8oOwNQ2ysAb5`). Inwentaryzacja folderu głównego (zapytania `in parents`, `page_size=1000`):

| Kategoria | Liczba | Uwagi |
|---|---:|---|
| Payloady JSON (`*.json`) | 114 | pobrane 114/114, poprawne JSON-y z `location.name`, `generated_at_local`, `hours`, `daily_diag` |
| `audit_spread.jsonl` | 1 | obecny (id zgodne z S1); niepobierany w S1b — zweryfikowany już w S1, zbędny dla porównania picków |
| Karty PNG `*_day.png` | 112 | tylko inwentaryzacja + próbka (patrz §3) |
| Karty PNG `*_now.png` | 112 | jw. |
| Karty PNG `*_future.png` | 112 | jw. |
| Obrazy JPG | 8 | zinwentaryzowane, niepobrane (niepotrzebne do S1b) |
| Podfolder (`1og0ncJSOlxjfy8FLVQ6vLOML1Lj7Bige`) | 462 | sondowania po nazwach: `.log` → 462 (wszystkie), `.png` → 0, `.json` → 0, `coast` → 0, `cache` → 0 — zgodne z podfolderem logów; niepobrane |

Payloady per lokalizacja (zgodnie z pakietem S1): Algier 12, Buenos Aires 12, Hel 12, Lagos 13, Las Vegas 9, Los Angeles 9, Punta Arenas 11, Rio de Janeiro 11, São Paulo 12, Wiązowna 13. Łącznie **114 payloadów, 1710 payload-dni** (15 dat w `daily_diag` × 114). Wszystkie pliki robocze pozostały poza repozytorium (`/home/user/audit-tydzien/`); `git status` czysty przez cały czas.

Kontrola krzyżowa z S1: rozkład źródeł direct replay w S1b to `yrno` 220 / `openmeteo` 1490 / `mixed` 0 — **identyczny** z wynikiem S1, co potwierdza odtwarzalność replayu.

## 2. Czym jest porównywane (i czym nie)

Payload **nie zapisuje** wyniku DailyPick z czasu produkcji — porównanie z zapisanym polem payloadu jest z definicji niemożliwe i nie było wykonywane. Porównano empirycznie:

- **`direct_pick_replay`**: prawdziwe `daily_source.pick_hours_for_daily_summary(hours, daily_diag, date)` wywołane bezpośrednio na payloadzie (surowe `hours`),
- **pick faktycznie użyty przez layout**: funkcje layoutu (`prepare_future_layout_data`, `prepare_layout_data`) uruchomione w pamięci na kopii payloadu, z przechwyceniem każdego wywołania picka (wrapper podmieniony w `daily_source`, atrybucja miejsca wywołania po pliku:i linii wywołującego).

Dla każdego przypadku porównano `source`, `marker` oraz zbiór wybranych godzin (`time_local`); dodatkowo kontrolnie kolejność godzin. Klasyfikacje: `pick_equal`, `pick_equal_with_explained_difference` (równe poza kolejnością), `pick_not_equal`, `pick_not_comparable` (layout nie wywołał picka dla tej daty — **nie** interpretowane jako niezgodność).

## 3. Rola kart (wyłącznie pomocnicza)

Pobrano poza repo 6 kart próbki (Hel i Wiązowna, run 2026-11-10: day/now/future) i obejrzano 4 z nich (Hel day/now/future, Wiązowna future). Obraz nie jest dowodem wewnętrznego DailyPick — służy wyłącznie potwierdzeniu lokalizacji, typu karty, daty/runu i braku sprzeczności wizualnej:

- nagłówek każdej karty: „Źródło: OpenMeteo + Yr.no” — zgodne z polem `forecast_source` payloadów;
- `/future`: dokładnie 14 wierszy dat run+1 … run+14 (Hel i Wiązowna);
- `/day` (Hel): sekcja „Najbliższe dni” = +1..+3 oraz „Przyszły weekend” = sob./niedz. — zgodne ze strukturą wywołań layoutu (§4);
- `/now` (Hel): prognoza godzinowa od godziny runu (start 10:00 przy `generated_at_local` 10:01) — zgodne z czasem replayu `now = generated_at_local`;
- przy wierszach kart **nie renderuje się** per-dzień źródła ani markera `*` — karty nie potwierdzają ani nie podważają wewnętrznego picka per dzień;
- żółta kropka przy ostatnim wierszu `/future` to dekoracja fazy Księżyca (`worth_knowing`), **nie** diagnostyka pogody i nie była klasyfikowana.

## 4. Metoda offline

Dla każdego z 114 payloadów:

1. **Direct replay** prawdziwym `pick_hours_for_daily_summary` dla wszystkich 15 dat z `daily_diag` (horyzonty +0 … +14 względem daty runu).
2. **Layout /future**: `prepare_future_layout_data(payload, now=generated_at_local)` na głębokiej kopii — pick przechwycony w `prepare_future_layout.py:55` (offsety +1..+14).
3. **Layout główny** (`/day` i `/now` współdzielą `prepare_layout_data`): `prepare_layout_data(payload, now=generated_at_local)` na głębokiej kopii — picki przechwycone w:
   - `prepare_layout.py:1269` — podsumowania `summary_offsets` (+1..+3 zależnie od dnia tygodnia),
   - `prepare_layout.py:1612` — alert weekendowy (za bramkami: data sob./niedz., `is_volatile`, `n_om>=6`, `n_yr>=3`, spread ≥ 2,0),
   - `prepare_layout.py:1658` / `:1659` — teaser weekendowy (najbliższa sob./niedz.).

Uwaga metodologiczna: `/future` woła pick na kopii godzin z przeszczepionym `precip_prob_pct` z OM do godzin Yr.no. Przeszczep nie zmienia `source` ani `time_local`, więc nie wpływa na porównywane pola picka; wynik (poniżej) to potwierdza empirycznie.

## 5. Ochrona przed siecią i skutkami ubocznymi

- Blokada sieci na poziomie socketów (`connect`/`connect_ex`/`getaddrinfo` rzucają) z licznikiem prób: **0 prób** w całym przebiegu.
- `owm_nowcast` zastąpiony stubem zliczającym wywołania: **0 wywołań** `get_current_weather` (dodatkowo wszystkie 114 payloadów ma wypełnione `owm_current`, więc produkcyjna ścieżka OWM nie miałaby powodu się uruchamiać).
- Coast (`coast_detector`/`coast_runtime`): stuby `GEO_STACK_AVAILABLE=False`, `GLOBAL_COAST_STORE=None` → blok coast pominięty w całości; bez indeksu, bez plików, bez sieci.
- `DEBUG_PAYLOAD_JSON=0` (brak zapisu `debug_pogoda.json`); katalog roboczy procesu poza repo; brakujące `requests`/`urllib3` zastąpione obojętnymi stubami modułowymi.
- Payloady wyłącznie odczytywane; layouty pracowały na głębokich kopiach; bez zapisu produkcyjnego cache, bez wysyłki, bez Telegrama, bez renderowania PNG. Wynik: 0 błędów layoutu, 0 błędów krytycznych, repo czyste (`git status` pusty po przebiegu).

## 6. Liczby: payloady, payload-dni, wywołania layoutu

| Wielkość | Wartość |
|---|---:|
| Payloady | 114 |
| Payload-dni (direct replay) | 1710 (114 × 15; horyzonty +0…+14) |
| Przechwycone wywołania picka layoutu | **2022** |
| — `/future` (`prepare_future_layout.py:55`) | 1596 (114 × 14; daty dokładnie run+1…run+14 w 114/114 payloadach) |
| — główny, podsumowania (`prepare_layout.py:1269`) | 274 (+1: 86, +2: 94, +3: 94) |
| — główny, teaser sob. (`:1658`) / niedz. (`:1659`) | 76 / 76 |
| — główny, alert weekendowy (`:1612`) | **0** (bramki przed pickiem nigdy nie przeszły w tym pakiecie) |
| Unikalne pary (payload, data) layoutu głównego | 426 (bez duplikatów między miejscami wywołania) |

## 7. Wynik trzech równości (i klasyfikacja)

Na wszystkich **2022** przechwyconych wywołaniach:

| Równość | Wynik |
|---|---|
| `source_equal` | 2022/2022 = **100%** |
| `marker_equal` | 2022/2022 = **100%** |
| `selected_hours_equal` | 2022/2022 = **100%** |
| (kontrolnie) równość kolejności godzin | 2022/2022 = 100% |

Klasyfikacje: `pick_equal` **2022**, `pick_equal_with_explained_difference` 0, `pick_not_equal` 0, odchyleń 0. Podział wg layoutu: `/future` 1596/1596 `pick_equal`; główny 426/426 `pick_equal`. Wszystkie rozliczalne przypadki są jednoznaczne — żaden nie wymaga interpretacji.

## 8. Przypadki nieporównywalne (`pick_not_comparable` ≠ niezgodność)

- Horyzont **+0**: 114 payload-dni — żaden layout nie robi podsumowania dnia bieżącego pickiem (z konstrukcji); dla `/future` to jedyna niepokryta data (1596/1596 dla +1…+14).
- Layout główny: 1284 z 1710 payload-dni leży poza wywoływanymi offsetami (podsumowania +1…+3, teaser sob./niedz.) — brak wywołania, nie rozbieżność.
- Alert weekendowy (`:1612`): 0 wywołań w pakiecie — równość empiryczna tego miejsca **niepokryta** (nie jest to `pick_not_equal`; po prostu brak danych). Ta sama funkcja i te same wejścia co w pozostałych miejscach, więc ryzyko rozbieżności oceniono jako pomijalne, ale nie wykazano go empirycznie (patrz status).

## 9. Przekroje (wszystkie komórki: 100% `pick_equal`, 0 odchyleń)

**Per lokalizacja** (wywołania layoutu): Algier 213, Buenos Aires 213, Hel 213, Lagos 232, Las Vegas 159, Los Angeles 159, Punta Arenas 194, Rio de Janeiro 194, São Paulo 213, Wiązowna 232.

**Per horyzont:** +1: 200, +2: 208, +3…+9: 1044, +10…+14: 570 (suma 2022).

**Per data prognozy** (22 daty docelowe, liczba przechwyconych wywołań): 2026-11-10: 12, 11-11: 32, 11-12: 52, 11-13: 66, 11-14: 72, 11-15: 90, 11-16: 132, 11-17: 158, 11-18: 164, 11-19: 144, 11-20: 126, 11-21: 164, 11-22: 164, 11-23: 114, 11-24: 108, 11-25: 98, 11-26: 88, 11-27: 78, 11-28: 68, 11-29: 50, 11-30: 30, 12-01: 12.

**Per `forecast_source`:** jedyna wartość w pakiecie — „OpenMeteo + Yr.no” (2022/2022).

**Per typ layoutu / miejsce wywołania:** `/future` 1596, główny-podsumowania 274, główny-teaser sob. 76, główny-teaser niedz. 76, główny-alert weekendowy 0 — wszędzie tam, gdzie wywołanie wystąpiło: `pick_equal`.

**Podzbiory:** fallback Open-Meteo (direct `source=openmeteo`, marker `" *"`): 1628 wywołań, wszystkie zgodne; dni bez Yr.no (`n_yr=0`): 546, wszystkie zgodne; dni z pickiem Yr.no: 394, wszystkie zgodne; gałąź `mixed`: 0 przypadków w pakiecie (po obu stronach).

## 10. Ocena Hel +2

Przypadek wrażliwy wskazany w S1 (Hel, horyzont +2, granica `MIN_YR_SAMPLES_FOR_DAILY_SUMMARY=18`) występuje w pakiecie w obu wariantach: runy poranne mają `n_yr=15` → direct pick `openmeteo` z markerem `" *"` (8 runów), runy popołudniowe `n_yr=20` → `yrno` bez markera (4 runy). Layout przechwycił dla Hel +2 łącznie 22 wywołania (12 × `/future` + 10 × podsumowania główne) — **wszystkie 22 `pick_equal`** (źródło, marker i zbiór godzin zgodne z direct replay), w tym dokładnie na granicy przełączania źródła.

## 11. Ograniczenia

1. **Alert weekendowy (`prepare_layout.py:1612`)**: 0 wywołań w pakiecie — równość dla tego miejsca wywołania nie ma pokrycia empirycznego. Pozostałe miejsca (w tym obie gałęzie teasera i podsumowania) pokryto w pełni.
2. **+0 i offsety spoza `summary_offsets`**: `pick_not_comparable` z konstrukcji layoutów — porównanie jest puste, nie negatywne.
3. **Replay na payloadach po serializacji**: produkcyjny layout działał przed zapisem JSON; pick zależy wyłącznie od `source`/`time_local` (stringi) i `n_yr` (int), stabilnych przy round-trip JSON — w odróżnieniu od przypadku brzegowego floatów w matched z S1. Założenie `now = generated_at_local` w replayu potwierdza zgodność dat wywołanych z oczekiwanymi run+1…run+14 w 114/114 payloadach oraz karty (§3).
4. **Gałąź `mixed`**: niewystępująca w pakiecie — brak danych empirycznych (po obu stronach symetrycznie 0).
5. Porównanie dotyczy pakietu audytowego (listopad 2026, 10 lokalizacji); nie jest dowodem dla przyszłych payloadów o innej strukturze (S2 nadal wymaga własnego, produkcyjnego przechwytywania).

## 12. Status

**VERIFIED WITH LIMITATIONS.**

Uzasadnienie: wszystkie rozliczalne przypadki (2022 przechwycone wywołania picka layoutu na 114 payloadach) są jednoznacznie zgodne z `direct_pick_replay` — `source_equal`, `marker_equal` i `selected_hours_equal` wynoszą 100% dla każdego przekroju (lokalizacja, horyzont, data prognozy, `forecast_source`, typ layoutu), łącznie z wrażliwym Hel +2 po obu stronach granicy źródła. Ograniczenia z §11 (w szczególności zerowe pokrycie miejsca alertu weekendowego) uniemożliwiają status bezwarunkowy; nie stwierdzono natomiast żadnej rozbieżności. Różnic nie naprawiano (nie wystąpiły). Kod produkcyjny, `daily_source` i próg `MIN_YR_SAMPLES_FOR_DAILY_SUMMARY=18` pozostały bez zmian; S2 nie rozpoczęte.
