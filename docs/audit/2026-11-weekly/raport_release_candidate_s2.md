# Post-merge release check (S2) — kandydat do promocji `staging` → `main`

Data kontroli: 2026-12-31. Zakres: wyłącznie odczyt (kod, konfiguracja, testy); bez zmian w kodzie, bez włączania shadow, bez zmian na Oracle.

## Baza i punkty odniesienia

| Element | Wartość |
|---|---|
| `staging` (tip) | `807a5be` — merge PR #110 (S2) |
| Merge commit S2 | `807a5be6ffa51e881c330596551abc37325cb6b3` (potwierdzony w HEAD gałęzi kontrolnej) |
| `main` (tip) | `acf605b` |
| Merge-base `main`/`staging` | `9a0d919` (#93) |
| Commity wyłącznie na `main` | 5 (`acf605b` #104, `f5316cf` #102, `e440e94` #100, `66223d8` #98, `9b7ad6f` #96 — historyczne squash-promocje staging→main) |
| Commity wyłącznie na `staging` | 28 (m.in. audyt etapów 1–2, S0/S1/S1b/S2) |

Diff S2 (`ebd4dad..807a5be`, dokładnie implementacja od PR #110): `.gitignore`, `conftest.py`, `weather_payload.py` (M) + `shadow_diagnostics.py`, `test_shadow_diagnostics.py`, `raport_s2.md` (A) — 6 plików, nic więcej.

Porównanie `main`↔`staging`: diff trzypunktowy (widok PR) to 33 pliki (+8984/−111) — obejmuje też treści już obecne na `main` przez squash-promocje #96–#104 (merge-base poprzedza squash). Diff dwupunktowy (rzeczywista różnica drzew) to **24 pliki (+6299/−1)**: dokumentacja `docs/audit/**` (w tym raporty S0/S1/S1b/S2), testy etapów 1–2 niepromowane jeszcze na `main`, `shadow_diagnostics.py` + `test_shadow_diagnostics.py` (S2), hook +18 linii w `weather_payload.py`, wpisy `.gitignore`/`conftest.py`. Skład zgodny z oczekiwaną listą (wcześniejsze zmiany projektu, dokumentacja audytu, testy etapów 1–2, raporty S0–S2, opt-in shadow); nowych zmian nie dodano. W obu diffach **brak plików konfiguracji wdrożenia** (brak `*.service`, skryptów deploy, zmian środowiska Oracle).

## Wyniki testów

Środowisko: venv poza repo (`/home/user/venv-s2`, Python 3.11.2, `requirements-dev.txt`, pytest 9.2.0, `--disable-socket`); pakietów globalnych nie instalowano.

- testy shadow osobno: **32 passed**;
- pełny suite: **4126 passed, 3 skipped** — wynik referencyjny po S2 odtworzony co do liczby; po testach drzewo czyste.

## Kontrola S2 (15 punktów, read-only)

1. **Domyślna flaga `"0"`** — TAK. Jedyne odczyty produkcyjne: `weather_payload.py:712` i `shadow_diagnostics.py:50`, oba `os.getenv("ENABLE_SHADOW_DIAGNOSTICS", "0") == "1"`. `conftest.py` wymusza `"0"` w testach.
2. **Przy wyłączonej fladze emitter nie działa** — TAK. Hook woła emitter wyłącznie wewnątrz bramki `== "1"` (leniwe importowanie wewnątrz warunku); testy flagi `0` (brak pliku, payload identyczny) zielone.
3. **Brak nowych kluczy w payloadzie** — TAK. Hook przekazuje gotowe komponenty lokalne; emitter nic nie zwraca do payloadu. Istniejący test dokładnego zestawu kluczy + testy S2 zielone.
4. **Brak mutacji godzin/`daily_diag`/`daily_diag_matched`** — TAK (deepcopy przed/po w testach; emitter tylko czyta).
5. **Brak wpływu na layouty `/day`, `/now`, `/future`** — TAK (test równości wł./wył. przy ustalonym `now` zielony; pliki layoutów identyczne między `main` a `staging` w diffie dwupunktowym).
6. **Brak wpływu na alerty i WK** — TAK (testy równości + zamrożony syntetyczny test bramki alertu weekendowego; `worth_knowing.py` identyczny w końcówkach).
7. **Brak zmian `daily_source`** — TAK (plik nieobecny w żadnym diffie; drzewa identyczne).
8. **Brak dodatkowych API (OWM/coast/OM/Yr/Airly)** — TAK. Moduł shadow importuje wyłącznie stdlib + `daily_source`; AST-strażnik zerowych wywołań builderów/layoutów/OWM; test z zablokowanymi entrypointami sieciowymi zielony; hook używa wyłącznie wartości już policzonych.
9. **Sink poza payloadem** — TAK wg zatwierdzonego projektu: plik `diag_shadow_YYYY-MM-DD.jsonl` w katalogu bota (katalog modułu, ten sam reżim co `audit_spread.jsonl`, plan §3.5) — **nie w payloadzie**; fizycznie nie jest kopiowany do repozytorium kodu jako artefakt (patrz pkt 10). Uwaga formalna: domyślny katalog to katalog plików źródłowych; w checkoutcie git pliki trafiają do drzewa roboczego, lecz są ignorowane (pkt 10) i obecnie żadne nie występują. Nie uznano za blocker (świadomy, zaakceptowany w S0 projekt), do wiadomości właściciela przy promocji.
10. **`.gitignore`** — TAK: wpis `diag_shadow_*.jsonl` (linia 12). Lista plików shadow ignorowanych przez Git: `diag_shadow_*.jsonl` (wzorzec); w repo kontrolnym obecnie **zero** takich plików na dysku.
11. **Limit i retencja** — TAK: `DAILY_LIMIT_BYTES = 20 * 1024 * 1024`, `RETENTION_DAYS = 14` (`shadow_diagnostics.py:31-32`); zachowanie przetestowane (granica ±1 bajt; sprzątanie ≤1×/dobę tylko własnych plików).
12. **Izolacja błędów** — TAK: emitter w całości w kontenerze błędów (nigdy nie rzuca), hook z własnym `try/except`; po błędzie zapisu samowyłączenie na proces, co najwyżej jeden komunikat; testy błędów serializacji/zapisu zielone, stdout bez zalania.
13. **Składnia Python 3.8** — TAK: `ast.parse(feature_version=(3,8))` OK dla `shadow_diagnostics.py`, `test_shadow_diagnostics.py`, `weather_payload.py`, `conftest.py`; moduł używa wyłącznie API ≤3.8.
14. **Brak zmian konfiguracji wdrożenia Oracle** — TAK: diff S2 = 6 plików kodu/testów/dokumentacji; w pełnym zakresie promocji brak plików serwisowych/deploy; w repo brak `*.service`/`*.sh`.
15. **Brak instrukcji auto-włączających** — TAK: wszystkie wystąpienia `ENABLE_SHADOW_DIAGNOSTICS` w kodzie to odczyty z domyślnym `"0"` (produkcja) lub `monkeypatch` w testach; jedyny opis włączenia to ręczna, właścicielska procedura w `raport_s2.md` §14 — bez automatyzacji.

## Blockery

**Brak.** Żadna z kontroli 1–8 i 10–15 nie wykazała problemu; punkt 9 spełnia zatwierdzony projekt (sink w katalogu bota poza payloadem, ignorowany przez Git) — odnotowana uwaga formalna bez wpływu na bezpieczeństwo promocji. Shadow pozostaje domyślnie wyłączony, bez konsumenta dla `daily_diag_matched`, bez wdrożenia na Oracle.

## Rekomendacja

**READY_FOR_MAIN**

Uzasadnienie: `staging` (tip `807a5be`) zawiera audyt, etapy 1–2, S0, S1, S1b i S2; pełny suite odtworzony (4126 passed, 3 skipped); shadow domyślnie wyłączony i w pełni izolowany od payloadu, layoutów, alertów, WK i API; brak zmian konfiguracji Oracle. Rekomendowana promocja PR-em `staging` → `main` (patrz raport — PR otwierany po tej kontroli, bez automatycznego scalania).
