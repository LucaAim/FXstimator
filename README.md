# FX Conversion-Cost Analyser

> How much it really costs to convert euros into another currency, depending on **who you are**, **which provider you use**, **when you convert** and **whether you split the conversion**, built on 25+ years of official exchange-rate data.

**[Live app](https://YOUR-APP.streamlit.app)** · **[Product memo](docs/memo.md)** · [Methodology](docs/methodology.md) · [Data card](docs/data_card.md)

[![CI](https://github.com/YOUR-GITHUB-USERNAME/fx-conversion-cost/actions/workflows/ci.yml/badge.svg)](https://github.com/YOUR-GITHUB-USERNAME/fx-conversion-cost/actions/workflows/ci.yml)
[![coverage](https://img.shields.io/badge/coverage-97%25-brightgreen)](#testing)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![License: MIT](https://img.shields.io/badge/license-MIT-lightgrey)

Every fee is **adjustable**: start from sourced defaults and change any of them to model your own bank, a new pricing plan or a "what if". Results built on changed fees are labelled **Adjusted** and show the sourced default next to them.

The app has one tab per question (cost, splitting, weekends, timing), each starting with a short answer in euros, and works on a phone. Under **Fees** you can edit any provider, add your own bank, or compare a **mix** that sends a share of every conversion through each provider (e.g. 60% bank card, 40% fintech).

![Main view: annual cost per provider with a short answer in euros](docs/img/app_overview.jpg)

## Key findings

On Banca d'Italia reference rates for EUR/USD, GBP, CHF and JPY, 4 Jan 1999 to 1 Dec 2026 (7,148 fixings each):

- **Splitting doesn't change the average, it cuts the bad tail.** Converting €50,000 into USD over 20 business days in 12 tranches instead of all at once on an unknown day leaves the mean outcome unchanged (+0.00 pp) but moves the 5th-percentile outcome from **−2.80% to −2.30%** and halves the worst case (**−12.9% → −6.5%**). The same pattern holds for GBP, CHF and JPY.
- **Nobody can time the rate.** Across all four currencies and both horizons (1 and 20 days), neither an AR(1) model nor a momentum rule beats "tomorrow equals today" with statistical significance (Diebold–Mariano); momentum is significantly *worse*, with 39% higher RMSE at 20 days for EUR/USD.
- **Allowances matter more than markups for business volumes.** For an SME converting €50,000 a month, a plan with a €1,000 monthly no-fee allowance and 1% above it costs **€5,880 a year**; the same volume with no allowance cap costs €0 in FX fees (plus €119.88 a year in plan fees). A bank card would have to charge less than **0.98%** to beat the first plan.
- **Weekends are only slightly riskier.** EUR/USD moved more than 1% over **10.4%** of closures (weekends and holidays) versus 7.7% of ordinary days; the average closure move is 1.1× an ordinary day's. A 1% weekend surcharge exceeds the closure move nine times out of ten.

Numbers come from `make report` ([`reports/`](reports/)); the bank-card default is an **unverified placeholder**, see [honesty constraints](#honesty-constraints).

## Who it's for

| persona | behaviour | question |
|---|---|---|
| **Student** | sends €500 abroad every month | How much am I losing per year, and does the provider matter? |
| **Traveller** | spends ~€3,000 on 3 trips a year, weekends included | Does it matter if I pay at the weekend? |
| **SME** | pays a ~€50,000 USD supplier invoice every month | One conversion or tranches? What does timing risk look like? |

Why the SME: on the FX dealing desk at Banca di Credito P. Azzoaglio, working on letters of credit and supplier payments, I saw clients lose money on conversion timing and fees they couldn't see. This tool makes both visible.

## Quickstart

Requires [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you) and `make`.

```bash
make setup   # uv sync + pre-commit hooks
make demo    # build, validate and report on the committed 2019-2020 sample: no network
make app     # open the app
```

Full rebuild from the APIs (about 15 minutes, ~220 requests):

```bash
make all     # fetch -> build -> validate -> report
```

Model your own fees in reports:

```bash
uv run fxcost report --fees scenarios/my_bank.yaml
uv run fxcost report --set bank_card.markup_pct=1.5 --set fintech_standard.weekend_surcharge_pct=0
```

On Windows without `make`, run the commands in the [Makefile](Makefile) directly, e.g. `uv run fxcost demo`.

## How it works

```
data  ->  domain  ->  analytics  ->  viz  ->  app
```

| layer | what it does | IO |
|---|---|---|
| `fxcost.data` | fetch Banca d'Italia + ECB in yearly chunks, immutable raw files with a SHA-256 manifest, parse to Parquet, validate with `pandera`, reconcile the two sources | only `clients.py` touches the network |
| `fxcost.domain` | `FeeSchedule` (frozen, validated), cost engine, provider mixes, overrides and diffs, break-even by bisection, URL scenarios | none: pure |
| `fxcost.analytics` | weekend/closure risk, lump sum vs tranches, rolling-origin forecast evaluation | none: pure |
| `fxcost.viz` | Plotly figure builders, takeaway titles, one colour per provider and strategy | none |
| `fxcost.insights` | plain-language answers built from the results ("splitting won't raise your average, it cuts the bad tail") | none: pure |
| `app/` | Streamlit UI: calls the above, no business logic | reads data |

The fee schedule is passed into the cost engine as an argument ([ADR 0005](docs/decisions/0005-fee-schedule-as-function-argument.md)), so user edits, break-even search and property tests all use the same pure functions. Decisions are recorded in [`docs/decisions/`](docs/decisions/).

## Data sources & licences

- **Banca d'Italia**, exchange-rate portal ([REST API v1.0](https://tassidicambio.bancaditalia.it/terzevalute-wf-ui-web/assets/files/Operating_Instructions.pdf)): primary source, daily reference rates.
- **European Central Bank**, [ECB Data Portal](https://data.ecb.europa.eu/), dataset `EXR`: used only to cross-check the primary source. On 28,592 overlapping rows the two agree within 0.01% on 99.9965%.
- **Provider fee pages** for default fees, with access dates in [`config/providers.yaml`](config/providers.yaml).

Rates are © Banca d'Italia and © European Central Bank and are used here with attribution for non-commercial analysis; check each publisher's reuse terms before redistributing data. Code is MIT-licensed ([LICENSE](LICENSE)); the licence doesn't cover the data.

## Honesty constraints

1. **Reference rates aren't transaction rates.** Banca d'Italia and the ECB publish one indicative fixing per business day, and Banca d'Italia itself says it isn't meant for transactions. Here it's the *fair* benchmark; each provider's markup is modelled on top.
2. **Fees are adjustable assumptions with sourced defaults.** The Fintech Standard and Premium defaults are read from Revolut's Italian fee pages (accessed 2 Dec 2026). The **bank-card default (2%) is an unverified placeholder** and is labelled "Unverified" in the app and reports; replace it with your bank's figure. User-changed fees are labelled "Adjusted".
3. **There is no weekend data.** "Weekend risk" means the last fixing before a closure to the first fixing after it.
4. **Negative results are reported.** Splitting doesn't lower the average cost, and no model beats the random walk; the product says so.

## Project structure

```
config/          currencies, personas, provider fees (sourced, adjustable)
src/fxcost/      data / domain / analytics / viz, cli.py, report.py
app/             streamlit_app.py, fee_editor.py, data/ (rate snapshot for deployment)
tests/           unit, property (hypothesis), end-to-end and app smoke tests + fixtures
docs/            memo, methodology, data card, decision records
reports/         tables and figures written by `make report`
```

## Testing

`make test` runs 100+ tests (97% line coverage), including `hypothesis` property tests: cost is never negative, components sum to the total, and raising any fee never lowers the cost. There are also known-answer tests for every analysis and an idempotency test (build twice, identical bytes). `make lint` runs ruff and `mypy --strict`. CI runs lint, tests and the offline demo on every push.

## Limitations & next steps

- Real bid/ask quotes (the reference rate has no spread, so markups are modelled, not observed).
- More currencies and pre-euro lira history back to 1918 ([ADR 0003](docs/decisions/0003-exclude-pre-euro-history-from-v1.md)).
- Fixed fees per tranche in the splitting view, and intraday timing.
- An API endpoint for the cost engine.

Not financial advice. Not a trading tool.

## Author

**Luca Aimo**. Read the one-page [product memo](docs/memo.md) for the recommendation that comes out of this analysis.
