# Plan shadow mode dla `daily_diag_matched` — fazy S0–S3

> **Charakter dokumentu: PLAN (S0) do osobnej akceptacji.** Niniejszy dokument
> jest podstawą decyzji o ewentualnym shadow mode. **W tej sesji shadow mode
> nie jest implementowany**: nie powstaje żaden kod produkcyjny, żadne pole
> shadow w payloadzie, żadna flaga `matched_volatility_candidate`, żaden nowy
> konsument `daily_diag_matched`, żaden próg. Jedyna zmiana w repozytorium
> w tej sesji to ten dokument.

| Pole | Wartość |
|---|---|
| Status | **zaakceptowany przez właściciela 2026-12-31 — wyłącznie plan i kontrakt S0**; nie jest zgodą na implementację, włączenie flagi, S1 ani S2 |
| Data sporządzenia | 2026-12-31 |
| Gałąź robocza | `arena/35aff360-pogoda-world` |
| Baza gałęzi | `de00d52f320c928f73fbf3faf3ed5f7eaa15e582` — merge PR #106 (stan po etapie 2), zgodny ze wskazaną bazą `staging` |
| Dokumenty nadrzędne | `raport_koncowy.md` (audyt), `dokument_decyzji_architektonicznej.md` (D-TERAZ zaakceptowane, D-SHADOW odroczone), `rejestr_etapu1.md` (bramka A zaakceptowana), `raport_etapu2.md` (163 testy charakteryzujące, 0 zmian produkcyjnych) |
| Decyzje progowe | **Żadnych progów nie zatwierdza ten dokument** — w szczególności nie ustala minimalnej liczby par, nie rozstrzyga `max_abs_spread_c` vs `mean_abs_spread_c` i nie nazywa żadnego kandydata po prostu `is_volatile` |
| Środowisko produkcyjne | Bez zmian: Oracle, Python 3.8.10 (`/usr/bin/python3.8`), bot przez `/home/ubuntu/bot_env/bin/python`. Niniejszy plan zakłada wyłącznie stdlib i zgodność źródłową z Pythonem 3.8 (por. §8) |


```text
S0: plan zaakceptowany przez właściciela 2026-12-31 (wyłącznie plan i kontrakt; bez implementacji)
S1: nierozpoczęty
S2: nierozpoczęty
S3: nierozpoczęty
produkcja: bez zmian
daily_diag_matched: nadal observation-only
```

---

## 1. Punkt startowy (potwierdzony read-only)

| Kontrola | Wynik |
|---|---|
| `git branch --show-current` | `arena/35aff360-pogoda-world` |
| `git log -1 --oneline --decorate` | `de00d52 (grafted, HEAD -> arena/35aff360-pogoda-world) Merge pull request #106 from watifer/arena/2dc6d83d-pogoda-world` |
| `git status` przed rozpoczęciem pracy | czyste drzewo robocze („nothing to commit, working tree clean") |
| PR #106 | scalony (commit `de00d52` jest merge'em PR #106) |
| Testy etapu 2 obecne | tak: `test_owm_nowcast.py`, `test_daily_source.py`, `test_confidence_gate.py`, `test_daily_diagnostics_legacy.py`, `test_daily_diagnostics_matched.py` (rozszerzony), `test_dead_paths.py`, `test_layer_independence.py` |
| Niezatwierdzone zmiany lokalne | brak |
| Zmiany kodu od etapu 2 | brak — HEAD jest wyłącznie merge'em PR #106 doklejonym do stanu etapu 2 |

Uwaga o odtwarzaniu bazy: lokalnie nie ma referencji `remotes/origin/staging`
(płytki graft sesji Areny pokazuje tylko `main`); baza jest identyfikowana
przez notę gałęzi sesyjnej jako `de00d52…` od `staging` i przez treść commita
(merge PR #106). Nie wykonywano żadnych operacji `fetch`/checkout poza
mechanizmem gałęzi sesyjnej.

## 2. Definicja shadow mode

Shadow mode w rozumieniu tego planu to **obserwacyjne, równoległe liczenie
i zapisywanie wyniku diagnostycznego bez żadnego wpływu na produkcję**:

- działa równolegle do obecnej diagnostyki legacy (`daily_diag`);
- liczy wynik matched wyłącznie z danych już pobranych do payloadu;
- nie zmienia zachowania produkcyjnego, kart, alertów, WK,
  `daily_source`, OWM ani coast;
- nie przełącza żadnego konsumenta na `daily_diag_matched`
  (`observation_only=True` pozostaje);
- umożliwia porównanie legacy vs matched oraz stabilność między runami;
- jest możliwy do całkowitego wyłączenia flagą;
- izoluje własne błędy (błąd shadow nigdy nie przerywa generowania karty).

Shadow mode **nie jest**: decyzją o progach, decyzją UX, nowym konsumentem,
nowym źródłem danych ani dowodem, że kandydat matched powinien cokolwiek
przełączyć. Wynik shadow odpowiada wyłącznie na pytanie „co by się różniło,
gdybyśmy patrzyli na matched" — decyzje należą do fazy po S3 (bramka E:
osobna decyzja per konsument, dokument decyzji §5).

## 3. Rozpoznanie read-only (odpowiedzi na pytania projektowe)

### 3.1 Gdzie powstają diagnostyki i `observation_only`

| Element | Miejsce | Fakty |
|---|---|---|
| Legacy `daily_diag` | `weather_payload.build_daily_diagnostics` (`weather_payload.py:38`); wywołanie `:685`; klucz payloadu `:732` | ekstrema z pól kanonicznych po fuzji; `spread=0.0` przy braku modelu (`:66-67`); `is_volatile` = `spread_max >= VOLATILITY_SPREAD_C` (env, domyślnie `5.0`, `:35`) lub `spread_min >= 4.0` (`:75`) |
| Zapis audytu legacy | `weather_payload.py:90-102`, ścieżka `AUDIT_PATH = BASE_DIR / "audit_spread.jsonl"` (`:34`), flaga `ENABLE_AUDIT_LOG` (`:32`, domyślnie `"1"`) | append JSONL **wewnątrz** buildera legacy — ponowne wywołanie buildera dopisałoby linie drugi raz |
| Matched `daily_diag_matched` | `daily_diagnostics_matched.build_daily_diagnostics_matched` (`daily_diagnostics_matched.py:214`); wywołanie w `weather_payload.py:697` pod `try/except` (`:692-705`); klucz payloadu `:733` | wyłącznie surowe `temp_c_om`/`temp_c_yr` i rekordy `source="yrno"`, dopasowanie po pełnym timestampie; lista godzin nie jest mutowana (testuje to `test_diagnostics_do_not_mutate_input_and_write_no_audit_log`) |
| `observation_only` | ustawiane dosłownie jako `True` w `daily_diagnostics_matched.py:382` | **nie występuje nigdzie indziej** w kodzie nie-testowym; pilnują go testy (`test_daily_diagnostics_matched.py:144,721`) |
| Fallback błędu matched | `weather_payload.py:700-706` | przy wyjątku powstaje dict tylko z `version/days/totals/coverage_status_counts/error` — **bez** `observation_only`, `coverage_threshold`, `unit` itd. Każdy przyszły konsument/shadow musi obsługiwać ten niepełny kształt defensywnie (`.get`, brak założeń) — fakt udokumentowany, nie naprawiany w tej sesji |

**Bezpieczny status shadow przy tym fallbacku to `matched_unavailable`:** rekord shadow powstaje, ale `coverage_status=null`, wszystkie metryki matched są `null` (nigdy fałszywe `spread=0`), `matched_volatility_candidate=null` z podstawą `undefined_by_policy` (żadnej kandydatury volatility), a `coverage_class=matched_unavailable` (§5.1). Obsługa fallbacku jest defensywna (`.get`, brak założeń o kluczach) i nigdy nie rzuca wyjątku w generowaniu payloadu ani karty.

`coverage_threshold` pozostaje `None` (`daily_diagnostics_matched.py:376`).
Wersja diagnostyki to stała `DIAGNOSTICS_VERSION = "matched_v1"` (`:24`).

### 3.2 Czy którykolwiek konsument produkcyjny czyta matched?

**Nie.** Wyszukiwanie po całym kodzie nie-testowym (`*.py`, bez katalogu
`.git`, włącznie z `tools/`, `webapp/`, `dev_preview.py`): jedyne wystąpienia
`daily_diag_matched` to budowa i włożenie do payloadu w `weather_payload.py`
oraz definicja w module diagnostyki. Żaden layout, WK, alert, `daily_source`,
`confidence_gate`, OWM, coast ani renderer go nie czyta.

Strażnik testowy istnieje i jest częścią etapu 2:
`test_consumers_do_not_reference_matched_diagnostics`
(`test_daily_diagnostics_matched.py:384-388`) sprawdza źródło pięciu modułów
(`daily_source`, `confidence_gate`, `prepare_layout`, `prepare_future_layout`,
`worth_knowing`). Uzupełniają go testy niewrażliwości layoutów/WK/gate na
obecność klucza matched (`:422-463`) oraz test dokładnego zestawu kluczy
payloadu (`test_payload_gains_only_the_new_key`, `:465`). Uwaga do S2:
strażnik z `:384` obejmuje tylko 5 modułów — przyszłe testy shadow powinny
objąć także `prepare_now_layout`, `image_generator`, `main_card`,
`location_bot` i `guest_bot_handler` (obecnie czyste według grepa, ale bez
strażnika).

### 3.3 Aktualni konsumenci diagnostyki legacy (stan zamrożony)

| Konsument | Miejsce | Co czyta z legacy | Uwagi |
|---|---|---|---|
| `daily_source.pick_hours_for_daily_summary` | `daily_source.py:16-32`; wywołania: `prepare_layout.py:1269,1612,1658-1659`, `prepare_future_layout.py:55` | `diag["n_yr"]` wobec stałej `MIN_YR_SAMPLES_FOR_DAILY_SUMMARY=18` (`daily_source.py:5,24`) oraz `len(hy_day) >= 6` | funkcja czysta: buduje nowe listy, nie mutuje godzin, nie wykonuje I/O; zwraca `DailyPick(hp, marker, source)` |
| Weekendowy alert `/day` | `prepare_layout.py:1582-1646` | `is_volatile` oraz `n_om >= 6`, `n_yr >= 3`, spread ≥ 2 °C i `\|alt − base\| >= 2` względem summary z `pick.hp`; horyzont `1..int(MAX_VOLATILITY_DAY_HORIZON=3)` | jedyny żywy konsument legacy-`is_volatile` zmieniający kartę; w tygodniu audytu: 0/114 layoutów |
| `diag_tag` `/future` | `prepare_future_layout.py:60-105` (gdy `ENABLE_VOLATILITY_UI` i bramki `n_om>=6`, `n_yr>=3`, brak złej pogody, różnica ≥ 2 °C) | `is_volatile`, `spread_max`/`spread_min`, `max_om/max_yr/min_om/min_yr`, `pick.source` | **martwa ścieżka end-to-end**: `summary["diag_tag"]` (`:104`) nie jest kopiowane do `day_entry` (`:109-118`); renderer (`image_generator.py:442-493,656-683`) czyta `diag_tag` z wierszy `next_days`, których nigdy nie dostaje. Istnieją testy charakteryzujące (`test_dead_paths.py`) |

Pozostałe znaczenia „volatility" **nie są konsumentami diagnostyki
temperatur** i shadow nie może ich dotykać ani z nimi się mieszać:

- (b) `confidence_gate.TrustReport.is_volatile` (`confidence_gate.py:107-108`)
  — rozjazdy opadów/wiatru/chmur między modelami; konsumenci w
  `prepare_layout.py:1401,1461,1473,1780`. Czyta godziny kanoniczne parami po
  gołym `time_local`, nie czyta `daily_diag`.
- (c) `is_volatile_precip` (`prepare_now_layout.py:231`) — przejścia stanów
  opadowych w oknie 4 h na `/now`.

### 3.4 Gdzie można bezpiecznie policzyć shadow (opcje)

Wszyscy producenci payloadu produkcyjnego przechodzą przez jedną funkcję:
`weather_payload.build_payload_for_location` — wołana przez scheduler
(`main_card.py:517`), raporty jednorazowe (`location_bot.py:1137`) oraz ścieżkę
gościa przez wstrzyknięty `build_payload_fn` (`location_bot.py:4192`,
`guest_bot_handler.py:621`). W tym miejscu legacy i matched są już policzone,
a pobranie OWM następuje później w tej samej funkcji (`:708-714`)
i niezależnie od shadow — shadow nie może go wywoływać.

| Opcja miejsca | Opis | Ocena |
|---|---|---|
| **A (zalecana) — czyste połączenie (join) w builderze payloadu** | Po policzonych legacy i matched (`weather_payload.py:685-705`), przed `return` (`:716`), czysta funkcja łączy per dzień: legacy[date] + matched.days[date] + `pick.source` z istniejącej `daily_source` (tylko odczyt `.source`, lista `hp` odrzucana) i emituje rekord telemetrii. Całość w osobnym `try/except` (precedens `:692-705`). Zero przeliczeń diagnostyki — w szczególności **bez drugiego obliczenia matched**: shadow używa wyłącznie istniejącego wyniku z `weather_payload.py:697`; ponowne przeliczenie wymagałoby osobnego uzasadnienia i akceptacji, których ten plan nie zawiera. Zero API, jeden punkt dla wszystkich trzech ścieżek wysyłki. Do payloadu **nie** dokleja się żadnego klucza (patrz §3.5) | **rekomendowana do akceptacji w S0**; wymaga w S2 testów równości payloadu i layoutów z shadow wł./wył. |
| B — przechwycenie po layoucie w miejscach wysyłki | 3 miejsca wysyłki (`main_card._send_card_to_user`, `location_bot._send_oneoff_report`, gość przez wstrzyknięte funkcje layoutu) wołałyby emitter po zbudowaniu layoutu, czytając np. listę alertów/day_entry | odradzana jako główna: 3 punkty zamiast 1 (dryf), wykrywanie alertu weekendowego wymagałoby dopasowania tekstu i18n (kruche), a sygnały layoutowe zależą od `card_type` i `now` layoutu. Dopuszczalna wyłącznie jako ewentualne, osobne rozszerzenie po bramce S1, jeśli symulacja okaże się niewystarczająca |
| C — przeliczenie w layoutach | layouty liczyłyby shadow | **odrzucana**: layouty są warstwą 7 i miejscem polityki; dodatkowo wołanie layoutów ma skutki uboczne (patrz niżej) |
| D — ponowne wywołanie builderów diagnostyki | shadow woła ponownie `build_daily_diagnostics` / `build_daily_diagnostics_matched` | **odrzucana**: legacy dopisałoby drugi raz linie do `audit_spread.jsonl`; matched przeliczałoby niepotrzebnie; ryzyko dryfu |

**Dlaczego nie wołać layoutów w shadow (istotne fakty z kodu):**
`prepare_layout_data` przy `DEBUG_PAYLOAD_JSON=1` zapisuje pełny payload do
`debug_pogoda.json` (`prepare_layout.py:1071-1074`), a przy braku snapshotu
może pobrać OWM sieciowo (`prepare_layout.py:1713-1718`, bramka kosztowa
`:1679-1707`). Shadow wołający layout naruszyłby zakaz dodatkowych wywołań
sieciowych i mógłby zapisać pełny payload. Dlatego sygnały zależne od layoutu
mają w S2 `capture_status="not_captured"` (decyzja D-S0-3, §4.3), a ich dokładne
wartości dostarcza offline replay w S1 (tą samą metodą, którą audyt przeliczał
layouty z archiwalnych payloadów).

Sygnały kartowo-niezależne wolno bezpiecznie przechwycić w opcji A, ponieważ
ich wejścia nie zmieniają późniejsze mutacje: `main_card` dokleja do godzin
wyłącznie pola `*_eff` (filtr opadów widmowych, `main_card.py:551-601`) po
powrocie payloadu, a `prepare_future_layout` kopiuje godziny (`safe_hours`,
`:32`) i dokleja POP do rekordów Yr (`:39-44`) — żadna z tych operacji nie
zmienia `source`, `time_local`, `n_yr` ani liczników matched, z których
`pick.source` jest liczony. Równość „pick w czasie payloadu" = „pick w
layoucie" musi być jednak zweryfikowana empirycznie w S1 (kryterium wyjścia),
nie przyjęta na słowo.

### 3.5 Zapis telemetrii: mutacja payloadu/layoutu, mechanizmy istniejące

| Pytanie | Odpowiedź z kodu |
|---|---|
| Czy zapis może mutować payload? | Może, jeśli doklei klucz — dlatego opcja A **nie dokleja nic**: rekord shadow istnieje tylko w pamięci funkcji emitującej i w pliku telemetrii. Test `test_payload_gains_only_the_new_key` zamraża dokładny zestaw kluczy payloadu; dokładanie klucza shadow wymagałoby świadomej zmiany tego kontraktu (odrzucane w tym planie) |
| Czy zapis może mutować layout? | Nie w opcji A: layouty budowane są później z payloadu, który nie zawiera shadow. W opcji B ryzyko istnieje (odczyt layoutu jest bezpieczny, ale pokusa dopisania pól do layoutu musi być wykluczona testem równości layoutów wł./wył.) |
| Mutacja godzin przez shadow? | Wykluczona kontraktem: czysta funkcja tylko czyta (`dict.get`); `pick_hours_for_daily_summary` zwraca `hp` z odwołaniami do tych samych dictów godzin — shadow wolno czytać wyłącznie `pick.source`/`pick.marker` i musi odrzucić `hp` bez mutacji. Weryfikacja wzorcem z etapu 2: `copy.deepcopy` przed/po (jak w `test_daily_diagnostics_matched.py:731-743`) |
| Istniejący mechanizm logowania/telemetrii | **Brak frameworka telemetrii.** Dominuje `print` z prefiksami do stdout (cała baza kodu); `logging` występuje tylko w `guest_bot_handler.py:4,12`. Jedyne ustrukturyzowane zapisy append: `audit_spread.jsonl` (legacy, bez rotacji, bez limitu, gitignore'owany) oraz mały licznik `owm_usage.json` (`owm_nowcast.py:22-48`, wzorzec read-modify-write całego pliku — nieprzydatny do telemetrii per dzień) |
| Dodatkowe wywołania API? | **Nie są potrzebne i są zabronione.** Matched jest już liczony w produkcji z pobranych godzin; shadow tylko łączy gotowe wyniki. Zakazane zwłaszcza: ponowne `build_payload_for_location` (fetch OM/Yr/Airly/OWM), ponowne `build_daily_diagnostics` (podwójny zapis audytu), layouty (leniwe OWM, debug-payload) |
| Google Sheets / Telegram jako sink? | Odrzucane: Sheets to mutacja produkcyjnej bazy użytkowników i dodatkowe API; Telegram to kanał do użytkowników. Telemetria shadow należy tylko do lokalnego pliku diagnostycznego |

**Rekomendowany sink S2 (PROPOZYCJA do akceptacji):** osobny, append-only
plik JSONL w katalogu bota (ten sam reżim zaufania co `audit_spread.jsonl`),
jeden wiersz na payload-dzień, nazwa dzienna np.
`diag_shadow_YYYY-MM-DD.jsonl`, wpisany do `.gitignore` dopiero w fazie S2.
Osobny plik (nie dopisywanie do `audit_spread.jsonl`), bo: inny cykl życia
i retencja, inna flaga, brak ryzyka pomylenia linii legacy z shadow,
niezależny limit rozmiaru. Jedno `write()` na cały run (linie dni połączone)
minimalizuje ryzyko przeplatania przy współbieżnych procesach
(`location_bot` działa długo, `main_card` jest osobnym procesem schedulera —
oba mogą appendować); parsery S1/S3 muszą i tak tolerować i liczyć ewentualne
uszkodzone linie (kwarantanna w raporcie), nigdy nie wywracać analizy.

### 3.6 Koszt czasowy i pamięciowy (pomiar poglądowy, read-only)

Pomiar wykonano w sandboxie (Python 3.11) na syntetycznych godzinach
o produkcyjnej skali (472 rekordy: OM −1…+15 dni, Yr), **bez wywoływania
buildera legacy** (pisałby audit log). Wynik jest wskaźnikiem rzędu wielkości,
nie pomiarem produkcyjnym:

| Operacja | Koszt | Uwaga |
|---|---|---|
| `build_daily_diagnostics_matched(472h)` — **już płacony dziś w produkcji** | mediana ≈ 2,4 ms, p95 ≈ 3,3 ms (300 przebiegów) | shadow opcji A go **ponownie nie płaci** — tylko czyta gotowy wynik |
| `pick_hours_for_daily_summary` × 15 dni (odrzucane `hp`) | mediana ≈ 0,9 ms | czysty odczyt; wejścia niezmienne (por. §3.4) |
| Join legacy×matched × 15 dni + serializacja JSONL | poniżej 1 ms (słownikowe `.get` i `json.dumps` dla ~15 małych rekordów) | rząd wielkości; zweryfikować w S1 na realnych payloadach |
| **Przyrostowy koszt shadow łącznie (opcja A)** | **rzędu 1–2 ms na run** | wobec pobrań API mierzonych w sekundach (`[PERF FETCH]`, `main_card.py:526`) — pomijalny; brak dodatkowych wywołań sieciowych |

Pamięć: matched już buduje dict slotów per timestamp (koszt istniejący).
Shadow alokuje ~15 małych dictów na run i **musi je odrzucać po zapisie** —
zakaz buforowania rekordów w pamięci procesu (globalna lista rosnąca
w długowiecznym bocie byłaby wyciekiem). Żaden nowy stan globalny.

Zgodność Python 3.8: propozycja używa wyłącznie stdlib (`json`, `os`,
`datetime`) i składni bezpiecznej dla 3.8 (bez `match`, bez runtime'owych
`X | Y`, bez nowych zależności). Sandbox ma tylko Pythona 3.11 — weryfikacja
3.8 należy do kryteriów S2 (co najmniej `py_compile`/import pod
interpreterem 3.8 bez sieci; sandbox tej sesji ma wyłącznie Pythona 3.11 —
por. §10).

### 3.7 Rozmiar logów i retencja

Szacunek dla proponowanego rekordu per dzień (§4, JSON kompaktowe):
≈ 0,65 KB na payload-dzień, ≈ 9,5 KiB na run (15 dni).

| Runy/dobę | MB/dobę | 14 dni retencji |
|---:|---:|---:|
| 50 | ≈ 0,5 | ≈ 7 MB |
| 100 | ≈ 1,0 | ≈ 14 MB |
| 500 | ≈ 4,9 | ≈ 69 MB |
| 1000 | ≈ 9,8 | ≈ 137 MB |
| 5000 | ≈ 48,9 | ≈ 685 MB |

Rzeczywista skala produkcji nie wynika z repozytorium (zamknięta beta;
scheduler wysyła maks. 2 raporty/użytkownika/dobę — `main_card.py:430-505` —
plus raporty na żądanie). Wzór do akceptacji: `MB/dobę ≈ 0,0098 × runy/dobę`.

**Retencji dziś nie ma żadnej** — `audit_spread.jsonl` rośnie bez limitu
i rotacji (jest tylko w `.gitignore`). Dlatego plan wymaga własnej retencji
dla shadow (wartości liczbowe = PROPOZYCJE do akceptacji w S0, §10):

1. pliki dzienne `diag_shadow_YYYY-MM-DD.jsonl`;
2. usuwanie plików shadow starszych niż N dni (propozycja: **14**) —
   wykonywane co najwyżej raz na dobę przy pierwszym udanym zapisie,
   wyłącznie dla plików zgodnych z własnym wzorcem nazwy, we własnym
   `try/except` (błąd sprzątania nigdy nie blokuje zapisu);
3. twardy limit na dobę (propozycja: **20 MB lub równoważna liczba runów** —
   do kalibracji po S1); po przekroczeniu: zaprzestanie zapisów tego dnia,
   jeden komunikat `print` na proces + licznik odrzuceń w pamięci (nie zapis
   do tego samego pliku); rozmiar pliku jest sprawdzany przed dopisaniem
   runu, więc przy współbieżnych procesach limit ma charakter przybliżony
   (możliwe przekroczenie o co najwyżej jeden run);
4. brak wysyłki, brak commitowania, brak kopiowania plików shadow do repo.

### 3.8 Wyłączanie i obsługa błędów

| Mechanizm | Projekt (PROPOZYCJA) |
|---|---|
| Flaga wyłączenia | env `ENABLE_SHADOW_DIAGNOSTICS`, **domyślnie `"0"` (opt-in)** — świadomie inaczej niż `ENABLE_AUDIT_LOG` (domyślnie `"1"`), bo to nowy sink; odczyt per wywołanie (`os.getenv` w miejscu użycia, wzorzec `prepare_layout.py:1582`), nie stała importowa — testy mogą toggle'ować przez `monkeypatch.setenv` bez przeładowywania modułów |
| Wyłączony = zero kosztu i zero efektów | przy fladze wyłączonej emitter w ogóle nie jest wołany: żadnych obliczeń join, żadnego pliku, payload i layout identyczne. Test S2: flag=0 ⇒ brak pliku i równość payloadu/layoutów |
| Błąd shadow | cały emitter w jednym `try/except` (precedens matched, `weather_payload.py:692-705`): wyjątek ⇒ log `print` z prefiksem (tylko typ wyjątku + licznik), **zero** nalegania na generowanie karty; opcjonalnie jedna linia błędu do pliku shadow z samym typem wyjątku (bez komunikatu ze śladami danych). Nigdy `raise` dalej |
| Błąd zapisu (dysk/permisje) | ten sam kontener błędu; komunikat `print` co najwyżej raz na proces (stały flag+licznik w module — inaczej pełny dysk zalewałby logi produkcyjne); **emitter wyłącza się na czas życia procesu** (kolejne próby pomijane, komputerowo w pamięci), a karta działa dalej. To samo zachowanie przy przekroczeniu limitu dobowego pliku |
| Niepełny matched (fallback błędu, §3.1) | rekord z `coverage_status=null`, `matched_unavailable=true`, spreadami `null`; klasyfikacja `not_comparable` (§5). Nigdy nie podsuwamy zer |
| Wyłączenie bez zmian kodu produkcyjnego | W obecnej architekturze **nie ma** mechanizmu hot-reload konfiguracji ani komendy operatorskiej przełączającej flagi — wszystkie flagi env czytane są przy starcie procesu albo per wywołanie z env tego procesu. Wyłączenie bez wdrażania kodu jest więc możliwe wyłącznie operacyjnie: ustawienie `ENABLE_SHADOW_DIAGNOSTICS=0` w env procesu i restart procesów produkcyjnych (długo żyjący `location_bot` oraz wywołania schedulera `main_card`). Do restartu nadal obowiązuje stara wartość env — bezpiecznie: sama zmiana env bez restartu niczego nie włącza ani nie wyłącza. Dodatkowy bezpiecznik bez restartu: po błędzie zapisu albo przekroczeniu limitu dobowego emitter sam przestaje pisać w danym procesie/dniu (wiersze wyżej). Włączenie w S2 wymaga tej samej procedury w drugą stronę — operacja właściciela, nie tej sesji |

## 4. Projekt wyniku shadow

### 4.1 Cztery jawnie rozdzielone warstwy wyniku

Każdy rekord shadow (jeden payload-dzień) rozdziela — nigdy nie miesza:

| Warstwa | Znaczenie | Źródło istniejącego pola | Czy wpływa dziś na produkcję |
|---|---|---|---|
| `legacy diagnostic result` | wynik zamrożonego `daily_diag[date]` przepisany ze wszystkimi polami skalarami | `weather_payload.build_daily_diagnostics` | wyłącznie przez dotychczasowych konsumentów legacy (§3.3); shadow go tylko kopiuje |
| `matched diagnostic result` | referencyjne porównanie na surowych parach | `daily_diagnostics_matched` `days[date]` | **nie** — `observation_only=True` |
| `matched_volatility_candidate` | **wyłącznie obserwacyjny kandydat** (bez zatwierdzonej polityki: `null` + podstawa `undefined_by_policy`) | — (zastrzeżona nazwa techniczna; nigdy `is_volatile`) | **nie i nie może** |
| `actual consumer signals` | wyłącznie opis telemetryczny tego, co zadziałało u konsumentów — w S2 jawnie **nieprzechwycone** (`capture_status="not_captured"`, §4.3) | w S1 wyłącznie replay offline; konsument produkcyjny sam liczy swój sygnał jak dziś | opis stanu przechwycenia, **nigdy wejście żadnego konsumenta** |

Trzy znaczenia `is_volatile` zostają rozdzielone słownie w całym planie:
(a) legacy `daily_diag.is_volatile`, (b) `confidence_gate.TrustReport.is_volatile`,
(c) `is_volatile_precip` na `/now`. Jedynie (a) występuje w rekordzie shadow,
z prefiksem `legacy_`.

**Rozdzielenie trzech rzeczy (wiążące dla całego planu):** (1) **surowe metryki
matched** — liczby par i spready z `daily_diagnostics_matched`, liczone jak
dziś, bez progów i bez nazywania ich sygnałem; (2) **`matched_volatility_candidate`**
— odrębna przyszła polityka konsumencka (warstwa 6), dziś `null` z podstawą
`undefined_by_policy`, nigdy `is_volatile` i nigdy nieudawany wynik bez polityki;
(3) **symulacja wpływu na konsumentów** — wyłącznie analiza offline/raport
S1/S3 (kolumny `sim_*` w odrębnym zbiorze analitycznym, §6), nigdy wejście
konsumenta produkcyjnego ani pole odczytywane przez layouty.

### 4.2 Kontrakt pól (PROPOZYCJA — nazwy do akceptacji w S0)

Wymagane pola ze zlecenia są zachowane; trzy wymagają doprecyzowania
(oznaczone ★): `generated_at` → rzeczywisty klucz payloadu
`generated_at_local`; `diagnostics_version` → wersja matched plus osobna
wersja schematu shadow; para `daily_source`/`daily_pick_source` →
`daily_pick_source` (+ `daily_pick_marker`, `daily_pick_rule`) bez osobnego
pola `daily_source`, bo payload nie ma takiego pola, a jedyną wartością jest
wynik `DailyPick.source`. Żadne z tych pól **nie jest dodawane do
produkcyjnego payloadu** — występują wyłącznie w rekordzie telemetrii
i w raportach offline.

| Pole rekordu shadow | Typ | Znaczenie / źródło |
|---|---|---|
| `shadow_schema_version` | str | wersja schematu shadow, propozycja `"shadow_v1"` (niezależna od `diagnostics_version`; bump przy zmianie kontraktu rekordu) |
| `location` | str | **Decyzja właściciela D-S0-5 (wariant A):** `payload.location.name`, wyłącznie do grupowania i analizy w raportach shadow. **Nie** zapisujemy `chat_id`, nazw użytkowników, współrzędnych, języka ani innych danych osobowych |
| `forecast_date` | str (`YYYY-MM-DD`) | dzień prognozy = klucz daty w `daily_diag`/`matched.days` |
| `generated_at_local` | str | verbatim z payloadu (`weather_payload.py:724`), rozdzielczość sekund, z offsetem strefy lokalizacji |
| `run_key` | str | para grupująca runy: konkatenacja `generated_at_local`, wartości pola `location` (wariant A wg D-S0-5) oraz `forecast_source` (pola już obecne w rekordzie) |
| `horizon_days` | int \| null | `(forecast_date − data generated_at_local).days`, liczony w strefie lokalizacji payloadu; `null` tylko przy nieparsowalnym `generated_at_local` (patrz `not_comparable`, §5.2) |
| `forecast_source` | str \| null | verbatim z payloadu (`:726`): np. `"OpenMeteo + Yr.no"`, `"OpenMeteo"`, `"yr.no"` |
| `diagnostics_version` | str \| null | `matched.version` (`"matched_v1"`); `null` gdy matched niedostępne (fallback błędu) |
| `coverage_status` | str \| null | enum 6 statusów z `daily_diagnostics_matched._coverage_status` (`:191`); `null` gdy `matched_unavailable` |
| `matched_unavailable` | bool | `true` tylko gdy źródłowy matched jest fallbackiem błędu / brak mu `days` (por. §3.1) |
| `n_om_records`, `n_yr_records` | int \| null | liczniki matched (rekordy sklasyfikowane per dzień; `n_yr_records` **nie** obejmuje Yr osadzonych jako `temp_c_yr` na rekordach OM — do tego służą timestampy niżej) |
| `n_om_timestamps`, `n_yr_timestamps` | int \| null | unikalne timestampy obu modeli ( Yr: także z `temp_c_yr`) |
| `n_common_timestamps` | int \| null | wspólne timestampy obu modeli |
| `matched_temperature_count` | int \| null | pary ze poprawnymi temperaturami obu modeli |
| `n_conflicting_om_values`, `n_conflicting_yr_values` | int \| null | telemetria konfliktów surowych wartości (już liczona przez matched) |
| `legacy_spread_max` | float | `daily_diag[date].spread_max` — zachowywana wartość legacy **wraz z sentinelem `0.0` przy braku modelu**; rozróżnienie daje dopiero `coverage_status`/`legacy_n_*` (nigdy nie interpretować samego zera) |
| `legacy_spread_min` | float | `spread_min` |
| `legacy_spread_alias` | float | `spread` (alias kompatybilności = `spread_max` w legacy) — zapisywany dla wiernego replayu konsumentów (`diag.get("spread_max", diag.get("spread", 0))`) |
| `legacy_is_volatile` | bool | znaczenie (a): `spread_max >= VOLATILITY_SPREAD_C \|\| spread_min >= 4.0` |
| `legacy_n_om`, `legacy_n_yr` | int | liczniki legacy (odmienne od matched: legacy liczy rekordy z nie-`None` `temp_c` per `source`) — potrzebne do wiernego replayu bramek `n_om>=6`/`n_yr>=3` |
| `legacy_max_om`, `legacy_max_yr`, `legacy_min_om`, `legacy_min_yr` | float \| null | ekstrema legacy — potrzebne do symulacji alt-temp konsumentów (§6) bez dostępu do godzin |
| `matched_max_abs_spread_c` | float \| null | `null` gdy `matched_temperature_count == 0` — **nigdy 0** |
| `matched_mean_abs_spread_c` | float \| null | jak wyżej |
| `matched_volatility_candidate` | bool \| null | zawsze `null` w S1/S2: brak zatwierdzonej polityki, podstawa `undefined_by_policy` — pole jest zarezerwowanym miejscem kontraktu, nie udawanym wynikiem. Wartości bool mogą pojawić się wyłącznie jako kolumny `sim_*` w odrębnym, offline'owym zbiorze symulacji S1/S3 per nazwany scenariusz badawczy — nigdy w rekordzie produkcyjnym S2 ani w żadnej polityce |
| `matched_volatility_candidate_basis` | str | stała `"undefined_by_policy"` do czasu odrębnej polityki konsumenckiej (bramka E, decyzja per konsument); sama zmiana tej wartości wymaga akceptacji właściciela |
| `daily_pick_source` | str | `DailyPick.source`: `"yrno"` \| `"openmeteo"` \| `"mixed"` |
| `daily_pick_marker` | str | `DailyPick.marker` (`""` lub `" *"`) — zachowany, bo przyszła decyzja UX o widoczności źródła dnia potrzebuje obu faktów; dziś marker jest niewidoczny na karcie (martwa ścieżka, rejestr §7) |
| `daily_pick_rule` | str | stały identyfikator reguły: `"pick_hours_for_daily_summary"` (zastępuje niejednoznaczne pole `daily_source` ze zlecenia; próg `18` pozostaje stałą kodu `daily_source.py:5`, nie jest parametrem rekordu) |
| `legacy_zero_with_matched_positive` | bool \| null | czysto opisowa flaga maskowania P1: `legacy_spread_max == 0 && legacy_spread_min == 0 && matched_max_abs_spread_c > 0`; `null` gdy matched `null` |
| `actual_consumer_signals` | obiekt | wyłącznie status przechwycenia w S2 (`not_captured`); nigdy wejście konsumentów — patrz §4.3 |
| `shadow_error` | null \| obiekt | `null` przy sukcesie; przy błędzie wyłącznie `{"type": "<nazwa wyjątku>"}` — bez komunikatu wyjątku (mogłby zawierać wartości), bez śladu stosu |

### 4.3 `actual_consumer_signals` (PROPOZYCJA kształtu)

`actual_consumer_signals` jest wyłącznie opisem telemetrycznym stanu
przechwycenia. **Żaden konsument produkcyjny (layouty, `daily_source`, WK,
alerty, `confidence_gate`, OWM, coast) go nie czyta i nie wolno go podłączyć
jako wejścia decyzji.** W S2 (opcja A) nie ma bezpiecznego odczytu sygnałów
powstających dopiero w layoutach (weekendowy alert `/day`, tag `/future`) —
ich policzenie w produkcji wymagałoby wołania layoutów z ich skutkami
ubocznymi (§3.4). Dlatego w S2 obowiązuje:

```text
actual_consumer_signals = {
  "capture_status": "not_captured",               // S2 produkcyjny shadow
  "weekend_alert_day": {
      "status": "not_captured",
      "legacy_gate_fully_satisfied": null,        // null = nieprzechwycone, nigdy false
      "actually_present_in_layout_alerts": null
  },
  "future_diag_tag": {
      "status": "not_captured",
      "gate_satisfied_on_summary": null,
      "present_in_final_layout": null             // zawsze sprawdzać osobno: dziś martwe (day_entry)
  },
  "confidence_gate_temperature_scope": "out_of_scope_not_a_temperature_diagnostic_consumer"
}
```

Jedyny przechwytywany fakt „aktualny" to osobne, płaskie pola telemetrii
`daily_pick_source`/`daily_pick_marker` (§4.2): odczyt read-only w czasie
budowy payloadu z tej samej czystej funkcji `daily_source`, której używają
layouty (wynik `hp` odrzucany; konsumenci produkcyjni nadal liczą `pick`
sami i shadow im niczego nie podaje). Warunkiem utrzymania nawet tego
przechwycenia jest dowód z S1, że pick w czasie payloadu jest równy pickowi
w każdym layoucie; jeśli dowód zawiedzie, także te pola wracają do decyzji
właściciela przed S2 (wówczas w pełni `not_captured`).

Wartości faktyczne sygnałów layoutowych mogą powstać wyłącznie w offline'owym
replayu S1 — w odrębnym zbiorze analitycznym z `capture_status="offline_layout_replay"`,
nigdy dopisywane do produkcyjnego rekordu ani odczytywane przez produkcję.
Symulacja legacy vs matched (§6) odbywa się wyłącznie offline albo jako
odrębne kolumny `sim_*` tego zbioru analitycznego.

Zasady: `null` oznacza wyłącznie „nieprzechwycone / nieocenione w S2", **nigdy**
„nieaktywne"; `false` wolno wyłącznie po faktycznej ocenie (replay offline).
Pole `confidence_gate_temperature_scope` jest stałą dokumentacyjną w rekordzie —
zapobiega kategorii błędu, w której matched miałby zasilać
`TrustReport.is_volatile` (b).

### 4.4 Czego rekord shadow celowo nie zawiera

Pełnych godzin ani payloadu; współrzędnych; `chat_id`; języka użytkownika;
`owm_current`; pól `*_eff`; `_cld_override`; sygnatur coast; tekstów alertów;
ekstremów temperatur spoza pól legacy powyżej; zestawu timestampów par
(tylko liczniki — patrz ograniczenie §5.2). Rozmiar rekordu jest przez to
ograniczony do ~0,65 KB (§3.7) niezależnie od rozmiaru payloadu.

## 5. Klasyfikacje

### 5.1 Per payload-dzień

Dwie niezależne osie (pełnych 8 wymaganych rozróżnień nie da się uczciwie
upchnąć w jedną oś — np. dzień może być jednocześnie `partial_coverage`
i `legacy signal only`):

**Oś A — `coverage_class`** (odwzorowanie 1:1 statusu matched; charakter
wyłącznie opisowy, D-TERAZ-3):

| `coverage_class` | z `coverage_status` | Znaczenie |
|---|---|---|
| `no_data` | `no_om_records`, `no_yr_records` | brak danych co najmniej jednego modelu; spread matched = `null` |
| `no_common_timestamps` | `no_common_hours` | oba modele mają dane, zero wspólnych godzin |
| `no_matched_temperatures` | `no_matched_temperature` | wspólne godziny istnieją, brak poprawnej pary temperatur |
| `partial_coverage` | `partial_coverage` | częściowe pokrycie |
| `matched` | `matched` | pełne dopasowanie |
| `matched_unavailable` | (brak — fallback błędu) | diagnostyka matched nie powstała; wszystkie pola matched `null` |

**Oś B — `signal_class`** (porównanie sygnatury legacy z kandydatem matched;
kolejność rozstrzygań od góry):

| Warunek | `signal_class` |
|---|---|
| `matched_unavailable` albo `matched_temperature_count == 0` | `not_comparable_no_matched_pairs` |
| `matched_volatility_candidate is null` (S1/S2: zawsze) | `not_evaluated_no_candidate` |
| `legacy_is_volatile ∧ candidate` | `both` |
| `legacy_is_volatile ∧ ¬candidate` | `legacy_signal_only` |
| `¬legacy_is_volatile ∧ candidate` | `matched_candidate_only` |
| `¬legacy_is_volatile ∧ ¬candidate` | `neither` |

W S1/S2 oś B jest więc celowo przeważnie `not_evaluated_no_candidate` —
to nie luka planu, tylko konsekwencja zakazu ustalania progów w tej fazie.
Wartości `both/legacy_signal_only/matched_candidate_only/neither` nabierają
znaczenia dopiero w symulacji S3 (per nazwany scenariusz badawczy, §6),
a `legacy_zero_with_matched_positive` (§4.2) pozwala już w S1/S2 policzyć
maskowanie bez żadnego kandydata.

### 5.2 Między kolejnymi runami tej samej lokalizacji i daty

Pary (każdy run z następnym dla tego samego `(location, forecast_date)`,
posortowane po `generated_at_local`; dogrywki tego samego dnia są
dodatkowymi obserwacjami, nie niezależnymi dniami — ustalenie audytu).

| Klasa | Definicja operacyjna (na wartościach zapisanych w rekordach) |
|---|---|
| `not_comparable` | dowolna strona: `matched_unavailable`, brak rekordu, nieparsowalny `generated_at_local`, niejednoznaczny `run_key` (duplikat w tej samej sekundzie), albo zmiana strefy/lokalizacji uniemożliwiająca utożsamienie pary |
| `stable_result` | krotka pokrycia `(coverage_status, n_om_timestamps, n_yr_timestamps, n_common_timestamps, matched_temperature_count)` identyczna **i** krotka prognozy `(matched_max_abs_spread_c, matched_mean_abs_spread_c)` identyczna (łącznie z `null == null`) |
| `coverage_only_change` | pokrycie zmienione, prognoza identyczna |
| `forecast_only_change_same_matched_pairs` | pokrycie identyczne (w tym ta sama liczba par), prognoza zmieniona |
| `coverage_and_forecast_changed` | obie krotki zmienione |

Ograniczenie do ujawnienia w S3: „te same pary" jest tu operacjonalizowane
jako te same **liczby** wspólnych timestampów/par i status — rekord nie
przechowuje zbioru timestampów, więc zamiana par przy tej samej liczbie
byłaby niewidoczna (akceptowane świadomie: przechowywanie zbioru
zwiększyłoby rekord o rząd wielkości; audyt stosował tę samą definicję
liczbową dla 1486 par runów: stabilne 877 / tylko pokrycie 271 / tylko
prognoza 202 / oba 136).

Porównania dokonuje się na wartościach zaokrąglonych do 1 miejsca po
przecinku, tak jak zapisują je oba buildery — znana czułość graniczna
(różnica < 0,05 °C niewidoczna) musi być wypisana w raporcie S3, nie
maskowana tolerancją ukrytą w kodzie. Ewentualne tolerancje lub scenariusze
analizy porównawczej należą do metodologii S3 i wymagają nazwania
w raporcie, nie do rekordu produkcyjnego.

## 6. Metryki i symulacja konsumentów

Metryki są **wyjściem raportów S1/S3**, nie polami rekordu produkcyjnego.
Wszystkie mianowniki muszą być jawne; `null` nigdy nie liczy się jako `0`
ani nie wpada do mianownika par matched. Przedziały raportowe (np. liczby par
w przedziałach audytu: 0, 1–2, 3–4, 5–9, 10–23, 24+) są wyłącznie
przedziałami **opisowymi raportu** — nie są bramkami ani progami decyzyjnymi.

**Pokrycie:** dystrybucje `coverage_class`, `matched_temperature_count`,
`n_common_timestamps`, `n_om_records`, `n_yr_records` — zawsze przecięte
przez `horizon_days`, `location`, `forecast_source` (oraz osobno przez
`generated_at_local` w podziale na sesje/dogrywki, by nie traktować dogrywek jako
niezależnych prób). Oczekiwany kształt z audytu do potwierdzenia, nie
założenia: mediana par spada z ~24 (+1/+2) do 4 (+3…+9) i 0 (+10…+14).

**Legacy vs matched:** tabela krzyżowa `signal_class × coverage_class`;
rozkład `matched_max_abs_spread_c − legacy_spread_max` i `legacy_spread_min`
(osobno, bo legacy ma dwa ekstrema); odsetek `legacy_zero_with_matched_positive`;
osobne dystrybucje `matched_max_abs_spread_c` i `matched_mean_abs_spread_c`
w przedziałach liczby par (bez rozstrzygania, który jest ważniejszy —
raport pokazuje oba i ich zgodność).

**Między runami:** macierz przejść 5 klas z §5.2, przecięta przez horyzont
i lokalizację; osobno udział par, w których zmieniło się wyłącznie
pokrycie przy niezmienionej prognozie (kluczowe dla interpretacji
„niestabilności" sygnału).

**Symulacja wpływu na konsumentów (wyłącznie hipotetyczna).** Dla każdego
konsumenta raport S3 pokazuje kolumny: *legacy aktywowałby sygnał*,
*scenariusz matched aktywowałby sygnał*, *wynik różniłby się*. Faktyczny
wynik konsumenta w produkcji nigdy się nie zmienia. Symulacja jest wykonywana
wyłącznie offline (S1/S3) albo zapisywana w odrębnym, offline'owym zbiorze
analitycznym z kolumnami `sim_*` — produkcyjny rekord S2 kolumn `sim_*` nie
zawiera i żaden konsument ich nie czyta. Scenariusze matched
nie są progami produkcyjnymi i są nazywane w raporcie wprost (np.
`sim_scenario_<id>` z jawną definicją w metodologii S3, zatwierdzaną przy
wejściu do S3 — nie w tym dokumencie).

| Konsument | Sygnał faktyczny (legacy) | Hipotetyczny matched (symulacja) | Uwaga |
|---|---|---|---|
| Wybór źródła dnia (`daily_source`) | `actual_consumer_signals.daily_pick_source` | scenariusz zamiany wejścia `n_yr` na licznik matched — wyłącznie jako badawcza podmiana w liczeniu `pick`, osobny ADR po S3 (kandydat audytu: Hel +2) | zmiana wejścia = zmiana zachowania forecastu, nie kosmetyka diagnostyki |
| Weekendowy alert `/day` | pełna bramka `prepare_layout.py:1582-1646` (w tym `\|alt−base\|>=2` — wymaga summary, więc dokładna tylko w replayu S1) | ta sama bramka z sygnałem/spreadami zastąpionymi kandydatem matched per scenariusz | w tygodniu audytu 0 aktywacji przy żadnej metodzie |
| Tag `/future` | dwie warstwy osobno: `gate_satisfied_on_summary` **oraz** `present_in_final_layout` (dziś zawsze false — martwa ścieżka) | scenariusz wyłącznie na warstwie bramki | widoczność na karcie to decyzja UX (D-SHADOW-2), nie wynik symulacji |
| `confidence_gate` (b), `is_volatile_precip` (c), WK, OWM, coast, Księżyc | bez zmian, poza zakresem symulacji matched | **brak symulacji** — nie są konsumentami diagnostyki temperatur | wpis w raporcie wyłącznie dla zamknięcia kategorii (§4.3) |

## 7. Niezmienniki bezpieczeństwa shadow

Shadow mode **nie może** (i projekt w §3–§4 jest tak skonstruowany, by
każdy zakaz miał mechanizm i testowalny dowód):

1. zmieniać wartości kanonicznych ani pól `*_eff` — shadow nie dotyka
   `hours`; `_eff` dokleja `main_card` już po payloadzie (§3.4);
2. zmieniać `owm_current` ani `_cld_override` — shadow nie woła OWM
   i nie importuje `owm_nowcast` (brak nowych wywołań sieciowych);
3. zmieniać `DailyPick`/`daily_source` — `pick` jest wyłącznie czytany
   (`pick.source`, `pick.marker`); lista `hp` odrzucana bez mutacji;
4. zmieniać `daily_diag` ani `daily_diag_matched` — oba tylko `.get`;
   shadow **nie woła ponownie** żadnego buildera (audyt legacy!);
5. zmieniać layoutów `/day`, `/now`, `/future` ani renderera — do payloadu
   nie dokleja się klucza, layouty shadow nie widzą;
6. zmieniać alertów i WK — WK/layouty nie importują modułu shadow
   (strażnik źródłowy w S2, wzorzec `test_consumers_do_not_reference…`);
7. zmieniać OWM ani coast — brak importów, brak wywołań, brak pól;
8. wykonywać dodatkowych wywołań sieciowych — zero fetchy (§3.5);
9. zapisywać pełnych payloadów — rekord to ~25 pól skalarnych (§4.4),
   ceiling rozmiaru niezależny od payloadu;
10. zapisywać sekretów ani danych osobowych ponad `location_name` —
    zakazane w rekordzie: tokeny, klucze API, `chat_id`, współrzędne,
    nazwa użytkownika, język, teksty alertów, komunikaty wyjątków.
    jedynym polem rekordu dotyczącym lokalizacji jest `location`
    według decyzji właściciela D-S0-5 (wariant A: pełna nazwa
    lokalizacji, wyłącznie do grupowania i analizy; §9). Obowiązuje
    retencja i zakaz commitowania/wynoszenia plików shadow;
11. blokować generowania karty — jeden kontener `try/except`, precedens
    matched (`weather_payload.py:692-705`); błąd = policzony w telemetrii
    (`shadow_error.type` + `print`), karta idzie dalej;
12. przełączać żadnego konsumenta na `daily_diag_matched` —
    `observation_only=True` i `coverage_threshold=None` bez zmian;
    strażnicy źródłowi z etapu 2 pozostają zieleni;
13. buforować rekordów w pamięci procesu ani trzymać stanu globalnego
    poza licznikami błędów throttle (§3.6, §3.8);
14. wymagać nowych zależności ani Pythona > 3.8 (stdlib, składnia 3.8;
    `from __future__ import annotations` jak reszta kodu).

Błąd diagnostyki shadow jest **zawsze** błędem telemetrii, nigdy błędem
użytkownika: generowanie payloadu i karty działa dalej identycznie.

## 8. Fazy S0–S3

### S0 — dokumentacja i kontrakt (ta sesja)

Zakres: niniejszy plan — kontrakt rekordu shadow (§4), klasyfikacje (§5),
metryki i symulacje (§6), niezmienniki (§7), miejsce zapisu i retencja
(§3.5, §3.7), polityka błędów i flaga (§3.8), koszt (§3.6), ochrona danych
(§7 pkt 10), decyzje do akceptacji (§9).

**Kryterium wyjścia: plan zaakceptowany pisemnie przez właściciela**
(wraz z rozstrzygnięciem punktów §9) — **spełnione 2026-12-31**.
Akceptacja dotyczy wyłącznie planu i kontraktu S0; nie jest zgodą na
implementację, włączenie flagi ani modyfikację produkcji. Bez niej nie
powstaje żaden kod shadow, offline ani produkcyjny.

### S1 — offline replay na istniejących payloadach audytu

Warunek wejścia: zaakceptowane S0. Zakres wyłącznie offline:

- wejście: archiwalne payloady tygodnia audytu (poza repozytorium,
  `manifest.md`; 114 plików — **bez zbierania nowego pakietu**);
- implementacja: skrypt analizy poza ścieżką produkcyjną (nie importowany
  przez żaden moduł produkcyjny, nie wysyła kart, nie pisze payloadów
  produkcyjnych); środowisko testowe z wzorca `conftest.py` etapu 2
  (wyłączony audit log, wyłączone sieci — `--disable-socket`);
- przeliczenie każdej komórki: legacy i matched odtworzone z godzin
  muszą być **równe** wartościom zapisanym w payloadzie (czujnik dryfu
  kontraktu), a dopiero potem łączone w rekordy shadow wg §4;
- wyłącznie offline replay sygnałów z istniejących payloadów: layouty
  `/day`, `/now`, `/future` wolno przeliczać prawdziwym kodem repo tylko
  w celu odczytu słownika layoutu w pamięci (równość `pick` payload-time
  vs layout, faktyczne sygnały konsumentów §4.3, dowód braku wpływu
  shadow na layout), **przy zneutralizowanych OWM i coast** (mock/no-op,
  cache przekierowane do katalogu tymczasowego, sieć wyłączona) oraz
  **bez** generowania i wysyłania kart (żadne `image_generator`/send),
  bez ponownych fetchy Yr/OM/Airly i bez zapisu produkcyjnych cache.
  Replay nie jest reprodukcją pikseli kart: zneutralizowane OWM/coast są
  ujawnioną granicą raportu S1 (sygnały diagnostyczne od nich nie zależą,
  ale layout jako całość może różnić się snapshotem/alertami coast);
- pełne rozliczenie: suma klas każdej osi (A i B osobno) = liczba
  payload-dni (1710), liczby par runów = 1486 albo jawne wyjaśnienie różnicy;
  jawna lista payload-dni, których nie dało się rozliczyć
  (`not_comparable` z powodem), zamiast cichego pominięcia.

Metryki S1: dystrybucje coverage i liczby par (per horyzont/lokalizacja/
źródło), różnice legacy vs matched (w tym maskowanie), stabilność
między runami (§5.2), rzeczywiste rozmiary rekordów (kalibracja §3.7),
zmierzony czas joinu na prawdziwych payloadach.

**Kryterium wyjścia: raport S1 z pełnym rozliczeniem różnic i dowodem
braku wpływu na konsumentów.** Raport powstaje jako dokument audytu;
jego liczby są jedyną podstawą ewentualnego S2.

### S2 — ograniczony shadow produkcyjny

Warunek wejścia: zaakceptowane S0 **i** zakończone S1 bez otwartych
niezgodności rozliczenia. Dopiero wtedy — osobna sesja implementacyjna
z osobną akceptacją zakresu. Wymagania twarde:

- flaga `ENABLE_SHADOW_DIAGNOSTICS` (domyślnie wyłączona, §3.8) —
  wdrożenie najpierw z flagą `0`, włączenie wyłącznie decyzją właściciela
  na Oracle z restartem procesu bota;
- czysta funkcja join (opcja A, §3.4; używa istniejącego matched z
  `weather_payload.py:697` — bez drugiego obliczenia matched) + jeden kontener błędów +
  jeden punkt wywołania w builderze payloadu; prognozowany zakres
  diffu (szacunek do zweryfikowania w S2, nie zobowiązanie): nowy moduł
  czysty, kilka linii w `weather_payload.py`, wpis `.gitignore`,
  izolacja env w `conftest.py`, nowy plik testów;
- zero wpływu na layout (test równości layoutów wł./wył. shadow dla
  `/day`, `/now`, `/future`), zero nowych API, zero zmian payloadu
  (test dokładnego zestawu kluczy), zero mutacji godzin (deepcopy);
- ograniczony zapis: plik dzienny, limit dobowy i retencja z zaakceptowanych
  wartości S0; monitoring kosztu: rozmiar pliku dziennego i licznik
  błędów przeglądane przy odbiorze S2;
- czas zbierania: propozycja minimum **14 dni** (dwa pełne tygodnie,
  obejmujące weekendowe bramki konsumenta) — do potwierdzenia przy
  wyjściu z S1 na podstawie pokrycia weekday/weekend w danych;
- wyłączenie awaryjne wyłącznie flagą (bez wdrażania kodu): flaga `0`
  + restart; po wyłączeniu plik shadow przestaje rosnąć;
- Python 3.8: import modułu i testy jednostkowe czyste składniowo dla 3.8
  (kontrola przy użyciu dostępnego interpretera 3.8, bez instalacji
  zależności — sandbox tej sesji ma wyłącznie 3.11, więc to kryterium
  S2, nie tej sesji).

**Kryterium wyjścia: shadow działa równolegle bez zmiany zachowania
widocznego dla użytkownika** — dowód: suite zielony, payload/layouty
identyczne wł./wył., plik shadow rośnie zgodnie z limitem, błędy
shadow nie pojawiają się w ścieżce kart.

### S3 — raport shadow

Warunek wejścia: zakończone S2 (lub — jeśli właściciel tak zdecyduje
przy akceptacji S0 — raport wyłącznie na danych S1, z jawną adnotacją
o braku danych produkcyjnych). Raport zawiera:

- dystrybucje per status pokrycia, horyzont, lokalizacja, źródło prognozy;
- stabilność między runami (§5.2) z macierzą przejść;
- przypadki rozbieżności legacy vs matched (w tym maskowanie i obie osie §5.1);
- symulację wpływu na konsumentów wg §6 — wyłącznie hipotetyczną,
  per scenariusz badawczy nazwany w metodologii raportu;
- ograniczenia (zaokrąglenia, pary liczone liczbowo, dogrywki,
  `not_captured` dla sygnałów layoutowych w danych S2);
- **brak decyzji** o progach, UX i przełączeniu — raport je przygotowuje,
  nie podejmuje.

**Kryterium wyjścia: osobna decyzja architektoniczna/UX dla każdego
konsumenta** (bramka E dokumentu decyzji; D-SHADOW-1…9 — przy czym
D-SHADOW-2, -3, -9 wymagają dodatkowo danych UX/prototypów, których
sam shadow nie dostarczy).

## 9. Decyzje wymagane przy akceptacji S0

**Akceptacja właściciela z 2026-12-31:** decyzje D-S0-1, D-S0-2, D-S0-3,
D-S0-4, D-S0-5, D-S0-6, D-S0-7, D-S0-8 i D-S0-9 są oznaczone poniżej jako
**zaakceptowane dla planu S0**. Akceptacja dotyczy wyłącznie planu
i kontraktu S0 — **nie jest zgodą na implementację, włączenie flagi ani
modyfikację produkcji** i żadna z decyzji nie jest nią wdrożona.
W szczególności D-S0-5 rozstrzyga wariant A (pełna nazwa lokalizacji)
jako decyzję właściciela, a kalibracja limitu i retencji z D-S0-4 nadal
zostanie wykonana po S1, przed wejściem do S2. Przy każdej decyzji
wskazano fazę, przed którą jej akceptacja jest wymagana.

| ID | Treść decyzji | Rekomendacja | Wymaga akceptacji właściciela | Wpływa na payload | Wpływa na kartę | Wpływa na alert/WK | Dotyczy wyłącznie S1 offline | Dotyczy S2 produkcyjnego shadow | Ryzyko | Proponowane kryterium akceptacji |
|---|---|---|---|---|---|---|---|---|---|---|
| D-S0-1 | Nazwy pól wyboru źródła dnia w rekordzie shadow: przyjąć `daily_pick_source`, `daily_pick_marker` i stałą `daily_pick_rule` równą nazwie funkcji, bez osobnego pola o nazwie `daily_source` (payload takiego pola nie ma, a modułem o tej nazwie jest producent reguły). Pola występują wyłącznie w telemetrii i raportach, nigdy w payloadzie produkcyjnym | Zaakceptowane dla S0 — przyjąć wariant z §4.2 | Tak — przed S1 (kontrakt rekordu) | Nie | Nie | Nie | Nie | Tak (definicja rekordu telemetrii) | Mylące zdublowanie nazwy modułu `daily_source` jako pola; ryzyko, że czytelnik weźmie pole telemetrii za nowe pole payloadu | Akceptacja nazw jako kontraktu S1/S2; w S2 test, że zestaw kluczy payloadu pozostaje bez zmian |
| D-S0-2 | Semantyka warstwy matched: (a) surowe metryki matched liczone jak dziś (pary, ekstrema, pokrycie); (b) `matched_volatility_candidate` zawsze `null` z podstawą `undefined_by_policy` do czasu odrębnej polityki — nigdy nazwa `is_volatile` i nigdy udawany wynik bez progów; (c) symulacja wpływu na konsumentów wyłącznie offline jako kolumny `sim_*` (S1/S3); (d) przy niepełnym fallbacku matched bezpieczny status `matched_unavailable`: metryki i kandydat `null`, nigdy fałszywe `spread=0`, nigdy wyjątek w generowaniu | Zaakceptowane dla S0 — przyjąć rozdzielenie trzech warstw z §4.1 oraz status `matched_unavailable`; kandydat nie jest implementowany ani liczony | Tak — rdzeń S0, przed S1 | Nie | Nie | Nie | Nie | Tak | Ciche przejęcie progów legacy jako progów matched; policzenie błędu diagnostyki jako spread zero; pomylenie kandydata z sygnałem konsumenckim | Pisemna akceptacja `undefined_by_policy`; w S2 test fallbacku: brak wyjątku, metryki `null` nie zero, kandydat `null` |
| D-S0-3 | Miejsce obliczenia i przechwycenia: S2 używa istniejącego wyniku matched z `weather_payload.py:697` i nie przelicza go bez osobnego uzasadnienia oraz akceptacji (takiego uzasadnienia plan nie zawiera); czysty join w builderze payloadu (opcja A); `actual_consumer_signals` w S2 ma `capture_status="not_captured"` dla sygnałów layoutowych i nigdy nie jest wejściem konsumentów; jedyny odczyt w czasie payloadu to płaskie pola `daily_pick_source`/`daily_pick_marker` z tej samej czystej funkcji, których konsumenci nie dostają od shadow | Zaakceptowane dla S0 — przyjąć opcję A, zakaz drugiego obliczenia matched i `not_captured` w S2 | Tak — przed S1 (metoda) i ponownie przy wejściu do S2, jeśli dowód S1 zawiedzie | Nie (bez doklejonego klucza i bez mutacji payloadu używanego przez layouty) | Nie | Nie | Nie | Tak | Drugie obliczenie i dryf wyników; mutacja godzin przez odrzuconą listę `hp`; `actual_consumer_signals` stające się ukrytym wejściem decyzji | Akceptacja opcji A i zakazu przeliczenia; kryterium S1: równość picka z czasu payloadu i z layoutów — przy niepowodzeniu powrót decyzji do właściciela przed S2 |
| D-S0-4 | Sink telemetrii: osobny, dzienny, append-only JSONL poza payloadem; bez pełnych payloadów, bez sekretów i bez danych osobowych ponad polityką lokalizacji D-S0-5; propozycja limitu 20 MB na dobę i retencji 14 dni; jedno zapisanie na run; po błędzie zapisu albo przekroczeniu limitu emitter przestaje pisać w danym procesie/dniu i karta działa dalej | Zaakceptowane dla S0 — przyjąć sink; limit 20 MB/dobę i retencja 14 dni jako wartości akceptowane do kalibracji po S1, przed wejściem do S2 | Tak — przed S2 (wzór pliku), kalibracja po S1 | Nie | Nie | Nie | Nie | Tak | Wzrost dysku na Oracle; przeplatanie linii przy dwóch procesach; zalanie logów przy powtarzającym się błędzie zapisu | Akceptacja wzorca nazwy, limitu i retencji; w S2 testy limitu dobowego, retencji i zachowania po wymuszonym błędzie zapisu |
| D-S0-5 | Polityka lokalizacji w telemetrii — wariant A: pełna nazwa lokalizacji (jak w `audit_spread.jsonl`); wariant B: stabilny pseudonim z trwałą mapą nazwa–kod; wariant C: skrócony hash SHA-256 znormalizowanej nazwy bez nazwy wprost; wariant D: brak lokalizacji (`null`). **Decyzja właściciela 2026-12-31: wariant A** (pozostałe warianty odrzucone dla tego kontraktu) | **Decyzja właściciela: wariant A — pełna nazwa lokalizacji.** Lokalizacja może służyć wyłącznie do grupowania i analizy. Nie zapisuj `chat_id`, nazw użytkowników, współrzędnych, języka ani innych danych osobowych | Tak — przed S1 (pole rekordu) i bezwzględnie przed S2; bez wyboru S2 nie rusza | Nie | Nie | Nie | Nie | Tak | A: quasi-identyfikacja małych miejscowości. B: dryf pseudonimów i bezpieczeństwo pliku mapowania. C: hash nazwy miasta da się odwrócić słownikowo oraz wymaga reguł normalizacji (np. znaki diakrytyczne). D: utrata grupowania per lokalizacja i jednoznaczności par runów | Spełnione wyborem wariantu A przez właściciela 2026-12-31; zmiana polityki lokalizacji wymaga osobnej decyzji właściciela, podbicia wersji schematu i nowego okresu/pliku (bez mieszania identyfikatorów w jednym zbiorze) |
| D-S0-6 | Flaga i wyłączenie: env `ENABLE_SHADOW_DIAGNOSTICS` domyślnie `0` (opt-in), odczyt per wywołanie; wdrożenie S2 z flagą wyłączoną; włączenie i wyłączenie operacyjnie przez env plus restart procesów, bo obecna architektura nie ma hot-reload ani komendy operatorskiej; wyłączona flaga oznacza niewołany emitter (zero kosztu, zero pliku) | Zaakceptowane dla S0 — przyjąć flagę opt-in (domyślnie `0`) i procedurę env-plus-restart | Tak — przed S2 | Nie | Nie | Nie | Nie | Tak (w S1 skrypt offline ma własny przełącznik analizy, nie produkcyjną flagę) | Pomylenie zmiany env bez restartu z faktycznym przełączeniem (bezpiecznie: bez restartu nic się nie zmienia); zapomnienie restartu po włączeniu (shadow po prostu nie zbiera) | Akceptacja domyślnego `0` i procedury restartu; w S2 test: flaga `0` daje brak pliku i identyczny payload/layouty |
| D-S0-7 | Polityka błędów shadow: do telemetrii trafia wyłącznie typ wyjątku (`shadow_error`), bez komunikatu i bez śladu stosu; błędy zapisu nie są dopisywane do niesprawnego pliku, lecz zgłaszane `print` co najwyżej raz na proces; żaden błąd shadow nie propaguje do generowania payloadu ani karty | Zaakceptowane dla S0 — przyjąć minimalny kształt błędu z §3.8 i §4.2 | Tak — przed S2 (może być zaakceptowana pakietowo z D-S0-4) | Nie | Nie | Nie | Nie | Tak | Wyciek wartości w komunikacie wyjątku; zalanie logów produkcyjnych seriami błędów zapisu | Akceptacja zakresu błędu; w S2 wymuszony błąd zapisu i serializacji bez wpływu na kartę |
| D-S0-8 | Definicja par między runami wyłącznie analityczna: klasy stabilności, tylko-pokrycie, tylko-prognoza, oba i `not_comparable` liczone na wartościach zapisanych (status i liczniki pokrycia oraz spready matched z dokładnością builderów) dla kolejnych runów tej samej lokalizacji i daty prognozy; tolerancje tylko nazwane w metodologii S3 | Zaakceptowane dla S0 — przyjąć definicję liczbową z §5.2 wraz z ograniczeniem, że „te same pary“ oznacza te same liczniki, nie identyczny zbiór timestampów | Tak — przed S1 jako definicja analizy (nie blokuje niczego produkcyjnego) | Nie | Nie | Nie | Tak | Nie (S2 tylko dostarcza pól; pary liczy analiza, nie produkcja) | Zaokrąglenie do 0,1 stopnia zmywa małe zmiany prognozy; „te same pary“ oznacza te same liczby, nie ten sam zbiór timestampów | Akceptacja definicji liczbowej i obowiązku wypisania jej ograniczeń w raporcie S1/S3 |
| D-S0-9 | Okno zbierania S2: minimum 14 dni kalendarzowych produkcyjnego shadow po włączeniu flagi (dwa pełne tygodnie z weekendami), potwierdzone po raporcie S1; wcześniejsze zakończenie okna wymaga jawnego raportu z niedoborem weekendów | Zaakceptowane dla S0 — przyjąć minimum 14 dni kalendarzowych (dwa pełne tygodnie z weekendami) jako warunek wejścia do S3 na danych S2 | Tak — przed S2 (nie blokuje akceptacji S0 ani S1) | Nie | Nie | Nie | Nie | Tak | Zbyt krótkie okno może nie objąć rzadkiego weekendowego konsumenta; zbyt długie zbieranie zwiększa tylko plik telemetrii ograniczony retencją D-S0-4 | Akceptacja minimum przy wejściu do S2 po S1; raport S3 na danych S2 wykazuje pokrycie dni tygodnia albo jawnie oznacza niedobór |

### 9.1 Rozdzielenie kategorii decyzji

Żadna z kategorii odroczonych, produkcyjnych, UX ani ADR nie jest
rozstrzygana akceptacją S0 — akceptacja planu rozstrzyga wyłącznie to,
co jest w niej wprost nazwane.

| Kategoria | Zagadnienia | Status w tym planie |
|---|---|---|
| Decyzje akceptowane w S0 | Kontrakt rekordu i nazewnictwo (D-S0-1); rozdzielenie metryk surowych, kandydata i symulacji oraz status `matched_unavailable` (D-S0-2); miejsce obliczenia bez drugiego matched i `not_captured` (D-S0-3); sink poza payloadem, limity i retencja jako propozycja (D-S0-4); polityka lokalizacji wybrana decyzją właściciela — wariant A, pełna nazwa wyłącznie do grupowania i analizy (D-S0-5); flaga opt-in domyślnie wyłączona (D-S0-6); minimalny kształt błędu (D-S0-7); analityczna definicja par runów (D-S0-8) | Obowiązują dopiero po pisemnej akceptacji niniejszego planu; żadna nie jest wdrożona tym dokumentem |
| Decyzje odroczone do S1 | Kalibracja liczbowych limitów i rzeczywistych rozmiarów na prawdziwych payloadach; dowód równości picka z czasu payloadu i z layoutów; kompletność archiwum (114 payloadów / 1710 payload-dni); zmierzony czas joinu; propozycja nazwanych scenariuszy badawczych symulacji (bez progów produkcyjnych) do zatwierdzenia metodologii przy wejściu do S3 | Rozstrzyga raport S1; niepowodzenie dowodu picka cofa D-S0-3 do właściciela przed S2 |
| Decyzje wymagające osobnego shadow S2 | Faktyczne włączenie flagi na Oracle i restart procesów; start i długość okna zbierania (D-S0-9); kalibracja limitu pod realnym ruchem; monitoring rozmiaru pliku i błędów; ewentualne przechwycenie sygnałów layoutowych (opcja B) tylko po S1 jako osobny zakres | Wymagają osobnej sesji implementacyjnej i akceptacji po S1; bez nich produkcja działa jak dziś |
| Decyzje wymagające UX | Czy i jak pokazywać źródło dnia; czy tag diagnostyczny na karcie ma istnieć i w jakiej formie słownej; treść oznaczeń przy alercie diagnostycznym; sprostowanie nazewnictwa „korekty satelitarnej“ (D-SHADOW-2, D-SHADOW-3, D-SHADOW-9 z dokumentu decyzji) | Shadow ich nie rozstrzyga; wymagają prototypów kart i testów zrozumienia |
| Decyzje wymagające osobnego ADR | Progi i minimalna liczba par per konsument; wybór roli maksimum wobec średniej; czy kandydat matched w ogóle dostanie politykę; przełączenie któregokolwiek konsumenta na matched; zmiana wejścia wyboru źródła dnia; los diagnostyki legacy i martwych ścieżek (bramka E, D-SHADOW-1, D-SHADOW-4, D-SHADOW-5) | Osobna decyzja architektoniczna per konsument po raporcie S3; brak decyzji zbiorczej „przełączamy diagnostykę“ |

## 10. Ryzyka i ograniczenia

| Ryzyko / ograniczenie | Mitygacja w planie |
|---|---|
| Niepełny kształt fallbacku matched przy błędzie (§3.1) — shadow oparty na założeniach kluczy pękałby dokładnie w najgorszym momencie | defensywne `.get`; `matched_unavailable`; testy na fallbacku |
| Sandbox sesji dysponuje wyłącznie Pythonem 3.11 (brak `pytest` i 3.8) — pomiary kosztu są poglądowe, suite nie został uruchomiony w tej sesji | S1/S2: wymiar prawdziwych payloadów + kontrola 3.8 jako kryterium wyjścia; ta sesja jest dokumentacyjna i nie zmienia kodu (kontrola końcowa §11); nie blokuje to akceptacji samego dokumentu S0 — jest to ograniczenie faz S1/S2, nie kroku decyzyjnego |
| Payloadów archiwalnych (114) nie ma w repozytorium (`manifest.md`) — S1 zależy od ich dostępności poza repo | S1 nie rusza bez potwierdzenia kompletności archiwum; rozliczenie 1710 payload-dni jako kryterium |
| Współbieżne appendy dwóch procesów produkcyjnych mogą przepleść linie | jedno `write()` na run; parser ze kwarantanną uszkodzonych linii i ich liczeniem w S1/S3 |
| Pełny dysk na Oracle przy braku rotacji dzisiejszego audytu | własny limit dobowy + retencja shadow; nie naprawiamy w tej sesji `audit_spread.jsonl` (osobna decyzja) |
| Pokusa nazwania kandydata `is_volatile` albo cichego użycia progów legacy (5,0/4,0) jako progów matched | zastrzeżona nazwa `matched_volatility_candidate`, `null` do bramki E, trzy znaczenia volatility wypisane w §4.1 |
| Sygnały layoutowe (`not_captured`) mogą okazać się potrzebne w S2 mocniej, niż przewiduje replay S1 | jawna furtka: decyzja o opcji B (§3.4) dopiero po S1, jako osobny zakres |
| Dogrywki kolektora/runy nie są niezależnymi próbami | §5.2 i §6: prezentowane jako obserwacje dodatkowe, z jawnymi mianownikami |

**Poza zakresem tego planu** (bez zmian i bez decyzji): progi produkcyjne
i minimalna liczba par; wybór `max` vs `mean`; widoczność źródła dnia
i tagu na kartach (UX); los martwych ścieżek; zapis `audit_spread.jsonl`;
korekta OWM; coast; WK; Księżyc; fuzja modeli; konfiguracja i pakiety
produkcyjne na Oracle.

## 11. Kontrola końcowa tej sesji

Wykonano po zapisaniu niniejszego dokumentu:

```bash
git diff --check
git diff --stat
git diff --name-status
git status
```

Wynik faktyczny: `git diff --check` bez błędów; jedyna zmiana to
`docs/audit/2026-11-weekly/plan_shadow_mode.md` (jeden commit
dokumentacyjny na bieżącej gałęzi sesyjnej);
kod aplikacji, testy i konfiguracja bez zmian; `daily_diag_matched`
nadal `observation_only=True`; żaden konsument nie został przełączony;
nie zatwierdzono progów; OWM, coast, WK, alerty i `daily_source` bez zmian.
Środowisko testowe w sandboxie jest niedostępne (brak `pytest`,
brak Pythona 3.8) i — zgodnie ze zleceniem — nie instalowano zależności
globalnych; zmiana jest wyłącznie dokumentacyjna, więc brak uruchomienia
suite nie wpływa na treść planu (kryteria S1/S2 wymagają uruchomień
w kolejnych sesjach). Plan S0 został zaakceptowany przez właściciela
2026-12-31 (decyzje D-S0-1…D-S0-9, w tym D-S0-5 wariant A); niniejszy
dokument jest jedyną treścią commita dokumentacyjnego, a PR do
`staging` otwarto bez automatycznego scalania.

```text
S0: plan zaakceptowany przez właściciela 2026-12-31 (wyłącznie plan i kontrakt; bez implementacji)
S1: nierozpoczęty
S2: nierozpoczęty
S3: nierozpoczęty
produkcja: bez zmian
daily_diag_matched: nadal observation-only
```

**Stop.** S0 (plan i kontrakt) zaakceptowane; dokumentacja po scaleniu
jest warunkiem osobnej sesji S1. Nie przechodzi się do S1, S2 ani S3
bez osobnej decyzji właściciela.
