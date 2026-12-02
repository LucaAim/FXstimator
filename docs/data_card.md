# Data card: `fx_rates`

## Sources

| role | source | endpoint | notes |
|---|---|---|---|
| Primary | Banca d'Italia exchange-rate portal | `GET https://tassidicambio.bancaditalia.it/terzevalute-wf-web/rest/v1.0/dailyTimeSeries?startDate=…&endDate=…&baseCurrencyIsoCode=<Q>&currencyIsoCode=EUR&lang=en` (JSON) | Endpoint and parameters checked against the portal's *Operating Instructions* (REST API v1.0). In this API `baseCurrencyIsoCode` is the foreign currency and `currencyIsoCode` the reference currency. |
| Cross-check | ECB Data Portal, dataset `EXR` | `https://data-api.ecb.europa.eu/service/data/EXR/D.<Q>.EUR.SP00.A?format=csvdata&startPeriod=…&endPeriod=…` | Used only to validate the primary source on overlapping dates. |

Both publish **daily reference rates**: one fixing per business day, around 14:15 CET, from a concertation procedure among ESCB central banks. Banca d'Italia's API notice says the rates "are only indicative" and not intended as a financial benchmark, which is why this project treats them as the *fair* benchmark and models provider markups on top, never as transaction rates.

**Scope (v1):** EUR against USD, GBP, CHF, JPY, from 1999-01-04 to the latest fixing.

## Conventions

- `rate` = units of quote currency per 1 EUR (ADR 0001). Banca d'Italia rows are checked against their `exchangeConvention` text and inverted if needed; unknown conventions stop the pipeline.
- `date` = fixing date, timezone-naive (CET fixing), stored as a midnight timestamp.
- Business days come from the data (a published fixing), not a holiday library. A gap of more than one calendar day is a closure.
- Returns are log returns.

## Layers and provenance

```
data/raw/<source>/<quote>/<year>__<retrieved_at>.<json|csv>   exactly what the API returned, never edited
data/interim/<source>.parquet                                  parsed, typed, direction-normalised
data/processed/fx_rates.parquet                                validated tidy panel
data/processed/anomalies.parquet                               flagged jumps (kept, not dropped)
data/manifest.json                                             URL, params, retrieved_at, sha256, rows per raw file
```

Raw files are fetched one calendar year per request. A chunk whose end is more than 7 days before retrieval is marked `complete` and skipped on later runs unless `--force`; the current year is re-fetched into a new file, and `ingest` uses the latest file per chunk. Before parsing, every raw file's SHA-256 is checked against the manifest. `build` is a pure transform and idempotent (tested by building twice and comparing hashes).

## Schema (`fx_rates`)

| column | type | constraint |
|---|---|---|
| `date` | datetime64[ns] | not null |
| `base` | str | always `EUR` |
| `quote` | str | in {USD, GBP, CHF, JPY} |
| `rate` | float64 | > 0, finite |
| `source` | str | `bdi` or `ecb` |
| `retrieved_at` | datetime64[ns, UTC] | not null |

Primary key `(date, quote, source)`, enforced by a `pandera` schema. Analytics use `source == "bdi"` only.

## Validation

`make validate` runs five checks and writes `reports/validation.md`:

1. **Schema**: types, non-null, `rate > 0` and finite, allowed currencies.
2. **Uniqueness**: no duplicate `(date, quote, source)`.
3. **Plausibility**: daily |log return| > 10% is flagged (never dropped).
4. **Reconciliation**: on overlapping dates, |bdi − ecb| / ecb < 0.01% for at least 99.9% of rows, otherwise the command fails.
5. **Coverage**: first and last date, number of fixings and largest gap per currency.

## Results (full build, retrieved 2 Dec 2026)

| check | result |
|---|---|
| Schema | pass: 57,184 rows (28,592 per source) |
| Uniqueness | pass: 0 duplicate keys |
| Plausibility | 2 fixings flagged, kept (see below) |
| Reconciliation | pass: 99.9965% of 28,592 overlapping rows within 0.01%; max relative difference 0.54% |
| Coverage | pass: all four currencies present |

### Coverage per currency (both sources identical)

| quote | first | last | fixings | largest gap (calendar days) |
|---|---|---|---|---|
| CHF | 1999-01-04 | 2026-12-01 | 7,148 | 5 |
| GBP | 1999-01-04 | 2026-12-01 | 7,148 | 5 |
| JPY | 1999-01-04 | 2026-12-01 | 7,148 | 5 |
| USD | 1999-01-04 | 2026-12-01 | 7,148 | 5 |

The largest gap (5 calendar days) comes from TARGET closures around Easter (Good Friday and Easter Monday) and Christmas.

### Known anomalies

| date | quote | rate | log return | explanation |
|---|---|---|---|---|
| 2015-01-15 | CHF | 1.0280 | −15.6% | Swiss National Bank abandons the EUR/CHF 1.20 floor. Genuine, kept. |

It appears once per source (BdI and ECB), hence "2 fixings flagged".

### Reconciliation differences

Exactly one of 28,592 overlapping rows differs by more than 0.01%:

| date | quote | Banca d'Italia | ECB | relative difference |
|---|---|---|---|---|
| 2015-05-25 | GBP | 0.7138 | 0.71 | 0.54% |

Neither value is clearly right: the BdI value repeats the previous fixing (22 May 2015, also 0.7138) and the ECB value looks truncated to two decimals. 25 May 2015 was Whit Monday. Analytics use the BdI series as published, and the row is listed here rather than silently corrected; its effect on any statistic is negligible (one of 7,148 GBP fixings).

`make validate` writes the current version of these tables to `reports/validation.md`.
