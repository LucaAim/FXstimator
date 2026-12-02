# Validation report

| check | passed | detail |
|---|---|---|
| schema | yes | 57184 rows match the fx_rates schema |
| uniqueness | yes | 0 duplicate (date, quote, source) keys |
| plausibility | yes | 2 fixings flagged with |log return| > 10% (kept, listed in the data card) |
| reconciliation | yes | 99.9965% of 28592 overlapping rows within 0.01% (need >= 99.9%); max relative difference 5.35e-03 |
| coverage | yes | all of ['CHF', 'GBP', 'JPY', 'USD'] present in bdi |

## Coverage

| source | quote | first | last | fixings | largest_gap_days |
|---|---|---|---|---|---|
| bdi | CHF | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| bdi | GBP | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| bdi | JPY | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| bdi | USD | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| ecb | CHF | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| ecb | GBP | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| ecb | JPY | 1999-01-04 | 2026-12-01 | 7148 | 5 |
| ecb | USD | 1999-01-04 | 2026-12-01 | 7148 | 5 |

## Anomalies (|log return| above threshold, kept)

| date | quote | source | rate | log_ret |
|---|---|---|---|---|
| 2015-01-15 00:00:00 | CHF | bdi | 1.0280 | -0.1555 |
| 2015-01-15 00:00:00 | CHF | ecb | 1.0280 | -0.1555 |
