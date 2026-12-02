# FXSTIMATOR — FX conversion-cost analyser

**What converting euros into another currency really costs, in euros: provider fees, weekend risk, timing and splitting, on 28 years of official exchange rates.**
One Streamlit app answers four questions with a short verdict and one chart each. It also ships as **one self-contained HTML file**, [`index.html`](index.html), that runs the same Python code in your browser: no install, no server. Every fee is sourced and adjustable, and the whole pipeline (fetch, validate, analyse, report) is reproducible from the command line.

**▶ Live: [lucaaim.github.io/FXstimator](https://lucaaim.github.io/FXstimator/)** · or download [`index.html`](index.html) and double-click it

[![CI](https://github.com/LucaAim/FXstimator/actions/workflows/ci.yml/badge.svg)](https://github.com/LucaAim/FXstimator/actions/workflows/ci.yml)
![Python 3.12](https://img.shields.io/badge/python-3.12-2E5BFF)
![Streamlit](https://img.shields.io/badge/app-Streamlit%20%C2%B7%20runs%20in%20the%20browser-7B5CFF)
![Tests](https://img.shields.io/badge/tests-124-2ea043)
![Coverage](https://img.shields.io/badge/coverage-97%25-2ea043)
![Data](https://img.shields.io/badge/data-Banca%20d%27Italia%20%C2%B7%20ECB-c9a227)
![Code: MIT](https://img.shields.io/badge/code-MIT-blue)

<table>
<tr>
<td width="68%"><img src="docs/screenshots/app_overview.png" alt="Cost tab: a student sending €500 a month saves €120 a year by switching from a bank card"></td>
<td width="32%"><img src="docs/screenshots/app_phone.png" alt="The same view on a phone"></td>
</tr>
</table>

> 🇮🇹 *Quanto costa davvero cambiare euro in un'altra valuta: la commissione nascosta nel tasso, il rischio del weekend, conviene frazionare un pagamento o aspettare un cambio migliore? Su 28 anni di cambi ufficiali Banca d'Italia, con commissioni documentate e modificabili.*

---

## The idea

The fee for converting currency is rarely a line on the bill: it is hidden in the exchange rate, and the rate itself moves every day. FXSTIMATOR measures both against the **official reference rate**, the fairest benchmark available, and turns the result into euros for your situation: how much a provider costs you a year, whether paying at the weekend matters, whether splitting a large payment helps, and whether waiting for a better rate is worth it.

Each answer comes first as one sentence and one number ("Splitting into 12 parts won't improve your average rate, but it protects you from a bad day: €247 less lost in a bad month"), then the chart behind it.

## How it works

- **Your situation.** Start from *Custom* (your currency and monthly amount) or a preset: Student, Traveller, SME. Every tab recalculates for it.
- **Fees you can see and change.** The *Fees* panel shows each provider's sourced defaults, with the source link and access date. Change any value to model your own bank or a new plan: results built on changed fees are labelled **Adjusted** and show the default next to them.
- **A fourth option.** Add your own bank's fees, or a **mix** that sends a share of every conversion through each provider (for example 60% bank card, 40% fintech), and compare it with the others.
- **Shareable state.** The address bar records the scenario (changed fees, your option, your mix), so a link reopens exactly what you see.
- **Works on a phone.** One column, no sidebar, the same answers.

### Four questions

| Tab | Question | What it shows |
|---|---|---|
| **Cost** | What will converting cost me in a year? | Annual cost per provider, split into markup, weekend surcharge, fixed and plan fees; which fee would change the answer (break-even) |
| **Splitting** | Should I convert a big payment in one go or in parts? | Range of outcomes for a lump sum on a random day versus 2 to 20 tranches, over every historical window |
| **Weekends** | Is it riskier to convert at the weekend? | How often the rate moved more than a given amount over weekends and holidays versus ordinary days, against the provider's weekend surcharge |
| **Timing** | Can I wait for a better rate? | How far the rate typically drifts while you wait, and whether any forecasting rule beats "tomorrow equals today" |

<table>
<tr>
<td width="50%"><img src="docs/screenshots/app_split.png" alt="Splitting: 12 tranches cut the bad tail without changing the average"><br><sub><b>Splitting</b>: €50,000 into USD, one go versus 12 parts over 20 business days</sub></td>
<td width="50%"><img src="docs/screenshots/app_weekends.png" alt="Weekends: share of EUR/USD moves larger than x, closures versus ordinary days"><br><sub><b>Weekends</b>: EUR/USD moves over closures versus ordinary days, 1999–2026</sub></td>
</tr>
<tr>
<td><img src="docs/screenshots/app_timing.png" alt="Timing: no rule beats the random walk"><br><sub><b>Timing</b>: neither an AR(1) model nor a trend rule beats "no change"</sub></td>
<td><img src="docs/screenshots/app_fees.png" alt="Fees panel: compare a 50/50 mix of bank card and fintech"><br><sub><b>Fees</b>: sourced defaults per provider, plus your own bank or a mix</sub></td>
</tr>
</table>

## Key findings

On Banca d'Italia reference rates for EUR/USD, GBP, CHF and JPY, 4 Jan 1999 to 1 Dec 2026 (7,148 fixings each):

- **Splitting doesn't change the average, it cuts the bad tail.** Converting €50,000 into USD over 20 business days in 12 tranches instead of all at once on an unknown day leaves the mean outcome unchanged (+0.00 pp) but moves the 5th-percentile outcome from **−2.80% to −2.30%** and halves the worst case (**−12.9% → −6.5%**). The same pattern holds for GBP, CHF and JPY.
- **Nobody can time the rate.** Across all four currencies and both horizons (1 and 20 days), neither an AR(1) model nor a momentum rule beats "tomorrow equals today" with statistical significance (Diebold–Mariano); momentum is significantly *worse*, with 39% higher RMSE at 20 days for EUR/USD.
- **Allowances matter more than markups for business volumes.** For an SME converting €50,000 a month, a plan with a €1,000 monthly no-fee allowance and 1% above it costs **€5,880 a year**; the same volume with no allowance cap costs €0 in FX fees (plus €119.88 a year in plan fees). A bank card would have to charge less than **0.98%** to beat the first plan.
- **Weekends are only slightly riskier.** EUR/USD moved more than 1% over **10.4%** of closures (weekends and holidays) versus 7.7% of ordinary days; the average closure move is 1.1× an ordinary day's. A 1% weekend surcharge exceeds the closure move nine times out of ten.

Numbers come from `make report` ([`reports/`](reports/)). The one-page [product memo](docs/memo.md) turns them into a recommendation.

### Who it's for

| Persona | Behaviour | Question |
|---|---|---|
| **Student** | sends €500 abroad every month | How much am I losing per year, and does the provider matter? |
| **Traveller** | spends ~€3,000 on 3 trips a year, weekends included | Does it matter if I pay at the weekend? |
| **SME** | pays a ~€50,000 USD supplier invoice every month | One conversion or tranches? What does timing risk look like? |

Why the SME: on the FX dealing desk at Banca di Credito P. Azzoaglio, working on letters of credit and supplier payments, I saw clients lose money on conversion timing and fees they couldn't see. This tool makes both visible.

## Honest about the numbers

1. **Reference rates aren't transaction rates.** Banca d'Italia and the ECB publish one indicative fixing per business day, and Banca d'Italia itself says it isn't meant for transactions. Here it is the *fair* benchmark; each provider's markup is modelled on top.
2. **Fees are adjustable assumptions with sourced defaults.** The Fintech Standard and Premium defaults are read from Revolut's Italian fee pages (accessed 2 Dec 2026). The **bank-card default (2%) is an unverified placeholder**, labelled **Unverified** in the app and reports: replace it with your bank's figure. Changed fees are labelled **Adjusted**.
3. **There is no weekend data.** "Weekend risk" means the last fixing before a closure to the first fixing after it.
4. **Negative results are reported.** Splitting doesn't lower the average cost, and no model beats the random walk; the app says so.

Not financial advice. Not a trading tool.

## How it's built

```
data  ->  domain  ->  analytics  ->  viz  ->  app
```

| Layer | What it does | IO |
|---|---|---|
| `fxcost.data` | fetch Banca d'Italia + ECB in yearly chunks, immutable raw files with a SHA-256 manifest, parse to Parquet, validate with `pandera`, reconcile the two sources | only `clients.py` touches the network |
| `fxcost.domain` | `FeeSchedule` (frozen, validated), cost engine, provider mixes, overrides and diffs, break-even by bisection, URL scenarios | none: pure |
| `fxcost.analytics` | weekend/closure risk, lump sum vs tranches, rolling-origin forecast evaluation | none: pure |
| `fxcost.insights` | the plain-language verdicts shown above each chart | none: pure |
| `fxcost.viz` | Plotly figure builders, one colour per provider and strategy | none |
| `app/` | Streamlit UI: calls the above, no business logic | reads data |
| `fxcost.web` | packs the app, its config and the rate snapshot into `index.html` | writes one file |

- **Fees as an argument.** The fee schedule is passed into the cost engine ([ADR 0005](docs/decisions/0005-fee-schedule-as-function-argument.md)), so user edits, break-even search and property tests all run the same pure functions.
- **Two sources, reconciled.** Banca d'Italia is primary; the ECB is used only as a cross-check. On 28,592 overlapping rows they agree within 0.01% on 99.9965%.
- **Reproducible.** Building twice gives identical bytes; the app ships a rate snapshot so it runs without network ([ADR 0006](docs/decisions/0006-ship-a-rate-snapshot-with-the-app.md)).
- **One file, in the browser.** `index.html` loads [stlite](https://github.com/whitphx/stlite) (Streamlit on Pyodide, Python compiled to WebAssembly) and mounts the app's own files, embedded in the page. The answers are computed by the same code as the Python app; where DuckDB isn't available, the data is read with pandas, and a test checks both paths return the same table. Another test fails whenever `index.html` is older than the code.
- **Tested.** 124 tests (97% line coverage), including `hypothesis` property tests: cost is never negative, components sum to the total, and raising any fee never lowers the cost. `mypy --strict` and ruff run in CI on every push, with the offline demo.

Decisions are recorded in [`docs/decisions/`](docs/decisions/); the method is in [`docs/methodology.md`](docs/methodology.md) and the data in the [data card](docs/data_card.md).

## Run it

**In the browser:** open [lucaaim.github.io/FXstimator](https://lucaaim.github.io/FXstimator/), or double-click [`index.html`](index.html). The first visit downloads Python and the libraries (10 to 30 seconds), then everything runs on your device; the rates are inside the file.

**From source:** requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you) and `make`.

```bash
make setup   # uv sync + pre-commit hooks
make demo    # build, validate and report on the committed 2019-2020 sample: no network
make app     # open the app at http://localhost:8501
make web     # rebuild index.html after changing app/, src/ or config/
```

Full rebuild from the APIs (about 15 minutes, ~220 requests):

```bash
make all     # fetch -> build -> validate -> report
```

Model your own fees in the reports:

```bash
uv run fxcost report --fees scenarios/my_bank.yaml
uv run fxcost report --set bank_card.markup_pct=1.5 --set fintech_standard.weekend_surcharge_pct=0
```

On Windows without `make`, run the commands in the [Makefile](Makefile) directly, e.g. `uv run fxcost demo`.

## Project structure

```
.
├── index.html                # the whole app in one file, runs in the browser (built by `make web`)
├── app/
│   ├── streamlit_app.py      # page layout: situation, fees panel, one tab per question
│   ├── fee_editor.py         # fees panel: sourced defaults, your own bank, mixes
│   ├── style.css             # visual layer
│   └── data/                 # rate snapshot shipped with the app
├── config/                   # currencies, personas, provider fees (sourced, adjustable)
├── src/fxcost/               # data / domain / analytics / insights / viz, cli.py, report.py, web.py
├── tests/                    # unit, property (hypothesis), end-to-end and app smoke tests + fixtures
├── scenarios/                # example fee files for `fxcost report --fees`
├── reports/                  # tables and figures written by `make report`
└── docs/                     # memo, methodology, data card, decision records, screenshots
```

## Data and attributions

- **Banca d'Italia**, exchange-rate portal ([REST API v1.0](https://tassidicambio.bancaditalia.it/terzevalute-wf-ui-web/assets/files/Operating_Instructions.pdf)): primary source, daily reference rates.
- **European Central Bank**, [ECB Data Portal](https://data.ecb.europa.eu/), dataset `EXR`: cross-check only.
- **Provider fee pages** for the default fees, with access dates in [`config/providers.yaml`](config/providers.yaml).

Rates are © Banca d'Italia and © European Central Bank and are used here with attribution for non-commercial analysis; check each publisher's reuse terms before redistributing data.

## Limitations and next steps

- Real bid/ask quotes (the reference rate has no spread, so markups are modelled, not observed).
- More currencies and pre-euro lira history back to 1918 ([ADR 0003](docs/decisions/0003-exclude-pre-euro-history-from-v1.md)).
- Fixed fees per tranche in the splitting view, and intraday timing.
- An API endpoint for the cost engine.

## License

- **Code**: [MIT](LICENSE)
- **Data**: not covered by the code licence; rates remain under Banca d'Italia's and the ECB's terms.

**Luca Aimo**
