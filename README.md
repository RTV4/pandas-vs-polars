# Analýza fyzikálních dat – výkon solárního panelu

Repozitář obsahuje dvě řešení stejného zadání nad stejným datasetem:

- `pandas_solution.py`
- `polars_solution.py`
- `dataset.csv`

## Jak spustit

```bash
python pandas_solution.py
python polars_solution.py
```

Pro Polars je potřeba mít nainstalovaný balíček:

```bash
pip install polars
```

## Postup řešení

### 1. Načtení a první kontrola dat
Po načtení datasetu jsem zkontroloval `head()` a základní strukturu dat.

- původní dataset má **330 řádků a 15 sloupců**
- nejproblematičtější sloupce byly hlavně:
  - `lamp_distance_cm`
  - `temperature_c`
  - `voltage_v`
  - `current_a`
  - `room`
  - `weather`
  - `panel_id`
  - `team`
  - `timestamp`

Důvod: část čísel byla uložená jako text, v kategoriích byly překlepy a mezery, některé hodnoty byly fyzikálně nesmyslné a některá `measurement_id` se opakovala.

### 2. Čištění dat
Použil jsem tyto kroky:

#### Oprava datových typů
- `timestamp` -> `datetime`
- numerické sloupce -> čísla
- u sloupců jako `lamp_distance_cm`, `voltage_v`, `current_a` jsem odstranil textové přípony a opravil desetinnou čárku
  - např. `100 cm` -> `100`
  - `50cm` -> `50`
  - `4,9` -> `4.9`
  - `0,76` -> `0.76`

#### Sjednocení textových hodnot
- `Roof ` -> `Roof`
- `lab-1` -> `Lab-1`
- ` indoor-lamp`, `indoor lamp` -> `indoor-lamp`
- `suny` -> `sunny`
- `SP_201` -> `SP-201`
- odstranění přebytečných mezer u `team`, `operator`, `notes`

#### Oprava nesmyslných hodnot
Tyto hodnoty jsem označil jako chybné (`NaN`) a dál s nimi pracoval jako s chybějícími:

- záporná vzdálenost lampy
- úhel mimo interval `0–90°`
- záporný lux
- záporný výkon
- teplota mimo realistický rozsah `-10 až 60 °C`
- napětí mimo realistický rozsah `0 až 10 V`
- proud mimo realistický rozsah `0 až 2 A`

#### Chybějící hodnoty
- pokud šlo dopočítat `voltage_v` nebo `current_a` ze vztahu `P = U * I`, dopočítal jsem je
- ostatní chybějící numerické hodnoty jsem doplnil mediánem podobné skupiny:
  - podle `room`, `panel_id`, `weather`
  - pokud to nešlo, podle `room`
  - nakonec globálním mediánem
- chybějící `weather` / `room` jsem doplnil heuristicky podle toho, jestli jde o střechu nebo laboratoř

#### Duplicity
- odstranil jsem **7 přesných duplicitních řádků**
- některá `measurement_id` byla použitá vícekrát, celkem **15 duplicitních ID navíc**
- protože `measurement_id` má působit jako identifikátor měření, nechal jsem po vyčištění vždy jen jeden nejkompletnější řádek pro každé ID

### 3. Vytvoření nové veličiny
V obou skriptech vytvářím:

```python
power_calc = voltage_v * current_a
```

Dále počítám i:

- `power_diff_abs`
- `power_diff_pct`

## Odpovědi na otázky ze zadání

### Úloha 1 – Které sloupce vypadají problematicky?
Nejvíc problematicky působí `lamp_distance_cm`, `temperature_c`, `voltage_v`, `current_a`, `room`, `weather`, `panel_id`, `team`, `timestamp`, protože obsahují textové nečistoty, překlepy, mezery, chybějící hodnoty nebo nerealistické hodnoty.

### Úloha 2 – Jaké typy chyb jsem našel?
Našel jsem hlavně:

- text v numerických sloupcích (`100 cm`, `50cm`)
- desetinnou čárku místo tečky (`4,9`, `0,76`)
- překlepy a mezery v kategoriích (`suny`, `Roof `, ` indoor-lamp`, `lab-1`)
- záporné hodnoty (`-5 cm`, `-20 cm`, záporný lux, záporný výkon)
- nesmyslné úhly (`-15°`, `95°`, `120°`)
- nerealistické teploty (`82 °C`, `-18 °C`)
- nerealistické elektrické hodnoty (`15 V`, `0.01 V`)
- chybějící hodnoty
- přesné duplicity i konfliktní duplicity podle `measurement_id`

Počty nejzřejmějších chyb v původním datasetu:

- záporná vzdálenost: **2**
- neplatný úhel: **3**
- záporný lux: **3**
- záporný výkon: **3**
- nerealistická teplota: **2**
- nerealistické napětí: **2**
- přesné duplicity: **7**
- duplicitní `measurement_id`: **15**

### Úloha 3 – Jsou `power_calc` a `power_w` stejné?
Ne úplně.

Hlavní výsledky po vyčištění:

- korelace `light_intensity_lux` vs. `power_w`: přibližně **0.4783**
- asi **56.2 %** řádků má rozdíl mezi `power_w` a `power_calc` do **10 %**
- medián relativní odchylky je přibližně **7.8 %**

Fyzikálně by mělo platit `P = U * I`, takže hodnoty by si měly být blízké. Rozdíly pravděpodobně vznikly kvůli:

- zaokrouhlení
- ručnímu přepisu dat
- měřicí chybě
- nekonzistenci mezi zaznamenaným výkonem a zaznamenaným napětím/proudem

### Úloha 4 – Jak úhel ovlivňuje výkon? Dává to fyzikální smysl?
Průměrný výkon podle úhlu po vyčištění:

- `0°` -> **1.261 W**
- `10°` -> **1.478 W**
- `15°` -> **1.427 W**
- `20°` -> **1.517 W**
- `25°` -> **1.272 W**
- `30°` -> **1.316 W**
- `40°` -> **1.096 W**
- `45°` -> **0.821 W**
- `60°` -> **0.522 W**

Z výsledků je vidět, že výkon obecně s rostoucím úhlem klesá. Nejlepší oblast je přibližně kolem **10–20°**, zatímco při **45–60°** už je pokles výrazný.

To fyzikální smysl dává: čím kolměji dopadá světlo na panel, tím větší je účinná dopadající složka záření.

### Úloha 5 – Jak silná je závislost mezi luxy a výkonem? Je lineární?
Pearsonova korelace vyšla asi **0.4783**, tedy **středně silná kladná závislost**.

Není to dokonale lineární vztah, protože výkon ovlivňuje i:

- úhel dopadu
- počasí / prostředí
- konkrétní panel
- teplota
- chyby měření

### Úloha 6 – Kde panel funguje lépe a proč?
Průměrný výkon podle prostředí:

- `sunny` -> **3.195 W**
- `partly-cloudy` -> **2.306 W**
- `cloudy` -> **0.941 W**
- `indoor-lamp` -> **0.552 W**

Panel funguje nejlépe venku na slunci, protože tam dostává výrazně vyšší intenzitu záření než v učebně pod lampou.

### Úloha 7 – Kde je výkon nejvyšší? Jak bych optimalizoval experiment?
Nejlepší realistické kombinace po odfiltrování zjevných extrémů byly například:

1. `SP-301`, `sunny`, `15°`, **6.763 W**
2. `SP-301`, `sunny`, `0°`, **5.958 W**
3. `SP-301`, `sunny`, `25°`, **5.614 W**
4. `SP-301`, `sunny`, `25°`, **5.567 W**
5. `SP-201`, `sunny`, `10°`, **5.263 W**

Experiment bych optimalizoval takto:

- více opakování pro každý úhel
- oddělit indoor a outdoor měření
- měřit ve stejných časových blocích
- lépe hlídat orientaci panelu a vzdálenost lampy
- zapisovat data přes formulář s validací jednotek
- kalibrovat luxmetr a elektrické měření

### Úloha 8 – Podezřelé hodnoty: chyba nebo zajímavý jev?
Nejpodezřelejší hodnoty jsou hlavně:

- **19.8 W** při `indoor-lamp` a asi **2576 lux**
- **15.5 W** při `indoor-lamp` a asi **2553 lux**
- extrém **250000 lux** v konfliktu duplicitního záznamu
- extrémní nebo neplatné elektrické hodnoty jako **15 V** nebo **0.01 V**

To spíš vypadá na chyby v datech než na zajímavý fyzikální jev. U indoor měření by takto vysoký výkon nedával vzhledem ke zbytku datasetu smysl.

### Úloha 9 – Vlastní analýza
Zvolená otázka:

**Který panel je v průměru nejvýkonnější?**

Použité operace:

- `groupby(panel_id)`
- `mean()`
- `sort_values()` / `sort()`

Výsledek po vyčištění:

- `SP-301` -> **1.476 W**
- `SP-201` -> **1.276 W**
- `SP-101` -> **1.132 W**
- `SP-102` -> **1.104 W**
- `SP-202` -> **1.000 W**

Nejvýkonnější vyšel **SP-301**.

## Stručné porovnání pandas vs polars

### Pandas – co mi přišlo lepší
- intuitivnější pro běžnou školní analýzu
- jednodušší na ladění krok po kroku
- většina návodů na internetu používá právě pandas

### Pandas – co mi přišlo horší
- u delšího čištění vzniká víc mezikroků
- člověk si musí dát pozor na práci s kopiemi DataFrame

### Polars – co mi přišlo lepší
- čistý pipeline styl
- konzistentní práce přes `pl.col()`
- transformace jsou často stručnější a přehlednější
- působí vhodněji pro větší datasety

### Polars – co mi přišlo horší
- pro začátečníka je méně intuitivní
- některé operace jsem si musel víc dohledávat než u pandas
- menší ekosystém příkladů než u pandas

## Výsledek po vyčištění
- původní dataset: **330 řádků**
- po vyčištění a deduplikaci: **315 řádků**

