# Methodology

All formulas live in `src/fxcost/domain` and `src/fxcost/analytics`; this page says what they do and why.

## Conventions

- `rate[t, q]`: units of quote currency `q` per 1 EUR at the fixing of business day `t` (Banca d'Italia daily reference rate; the ECB series is used only to cross-check it).
- Business days come from the data: a day is a business day if a fixing was published. A **closure** is any gap of more than one calendar day between consecutive fixings (weekends and holidays).
- Risk statistics use **log returns** `r = ln(rate[t] / rate[t-1])`; they are shown as % (×100) only for display.
- Money is `Decimal` in the cost engine (exact sums, so the breakdown always adds up to the total) and `float64` in the vectorised analytics.

## 1. Fee model and cost engine

Each provider has a `FeeSchedule`:

| field | meaning |
|---|---|
| `markup_pct` | % over the reference rate on weekdays, within any allowance |
| `weekend_surcharge_pct` | extra % on conversions made during a closure |
| `fixed_fee_eur` | flat fee per conversion |
| `monthly_allowance_eur` | monthly volume charged at `markup_pct`; **0 means no cap** |
| `over_allowance_markup_pct` | % that replaces `markup_pct` on volume above the allowance |
| `plan_fee_eur_month` | subscription price |
| `include_plan_fee` | whether the subscription counts as an FX cost (off by default) |

For a conversion of `A` EUR on date `t`:

- fixed part `F = min(fixed_fee_eur, A)`, net amount `N = A − F`;
- the share of `A` still inside this calendar month's allowance, `s`, is computed from the volume already converted that month (conversions are processed in date order);
- `markup = N·s·markup_pct`, `over_allowance = N·(1−s)·over_allowance_markup_pct`, `weekend = N·weekend_surcharge_pct` if `t` is in a closure;
- **cost** = `F + markup + over_allowance + weekend`.

This is exactly the handoff's `cost_eur = fixed + (amount − fixed) × m(t)`: the cost in EUR doesn't depend on the rate level, because the markup is a percentage of the reference rate. Annual cost sums the year's conversions and adds `12 × plan_fee_eur_month` when `include_plan_fee` is on. A subscription buys much more than FX (cards, insurance, limits), which is why it's excluded by default.

**Weekend conversions.** A conversion on a calendar day with no fixing is "in closure". Its reference is the last fixing before it; the cost engine only needs the closure flag.

**Personas** (`config/personas.yaml`) are rules, resolved against the data's own calendar: *monthly* = first business day of each month; *trips* = start on the 2nd Friday of given months and spend evenly over N consecutive calendar days (so weekends are included). Costs use the latest complete calendar year in the data.

**Tested properties:** zero fees → zero cost; cost is linear in amount without fixed fee or allowance; never negative; components sum to the total; the allowance boundary; and **monotonicity** (raising any price field never lowers cost), checked with `hypothesis` on random schedules.

## 2. Fee sensitivity and break-even

- **Sweep:** vary one price field over its allowed range, keep the rest, recompute annual cost.
- **Break-even:** for providers A and B and one price field of A, find the value where `cost_A = cost_B`. Because cost is monotone in every price field (tested), `cost_A − cost_B` crosses zero at most once, so bisection to 0.0001 is enough. If A is cheaper (or dearer) across the whole range, the result is `None` with the reason, and the sentence says so.

`monthly_allowance_eur` is not a price (raising it lowers cost), so it's excluded from sweeps and break-even.

## 3. Closure ("weekend") risk

No weekend rates exist. For every closure, the move is `ln(first fixing after / last fixing before)`; ordinary moves are one-calendar-day gaps. We compare mean |move|, standard deviation, 95th and 99th percentiles of |move| and the share of moves above 1% and 2%.

Interpretation: this is the price risk a provider carries if it lets customers convert while it can't trade. Weekend surcharges are **consistent with** that risk; we don't claim to know any company's reasons.

## 4. Lump sum vs tranches

For every start date `t` and window of `K` business days (default 20):

- **N tranches**: `N` equal parts at offsets `floor((j + ½)·K/N)`, `j = 0..N−1`, i.e. one in the middle of each 1/N slice of the window.
- **Lump sum, random day**: everything on one day of the window, each day equally likely (all `K` days are enumerated, no random sampling).

Outcome = foreign currency received relative to converting everything at `t`'s fixing, in %. A positive outcome means more foreign currency. Every strategy has the same average timing (the middle of the window), so differences come from spreading alone, not from converting earlier. Converting everything *today* has no timing risk against today's rate by construction; the question here is for someone who will convert during the window but can't pick the day.

Fees are left out: a percentage markup costs the same however the amount is split, but a fixed fee is paid once per tranche, so splitting into many small tranches can cost more with fixed-fee providers.

**Overlapping windows.** Consecutive start dates share 19 of their 20 days, so outcomes are strongly autocorrelated. We report descriptive statistics (mean, std, quantiles, worst case), **not p-values**. `split_outcomes(..., step=K)` gives non-overlapping windows if a test is needed.

## 5. Forecastability

Rolling origin: at every origin `t` (after 250 fixings of training data), each model sees only fixings up to `t` and forecasts the cumulative log return over the next `h ∈ {1, 20}` fixings.

| model | forecast |
|---|---|
| Random walk (benchmark) | 0, i.e. "tomorrow equals today" |
| AR(1) | OLS on daily returns over an expanding window, iterated `h` steps |
| Momentum | the mean daily return of the last 20 fixings, continued `h` days |

Metrics: RMSE and MAE (in % log return) and their ratio to the random walk. The **Diebold–Mariano** test compares squared errors with a Newey–West variance using `h − 1` lags, since `h`-day targets overlap. A model "beats" the random walk only if its RMSE ratio is below 1 **and** the DM p-value is below 5%.

**Why the random walk is the benchmark.** Meese and Rogoff (1983) showed that structural and time-series models don't beat a random walk for major exchange rates out of sample, and that result has largely held since. If a simple model beat it here, the first suspect would be look-ahead bias, which is why "changing future data leaves past forecasts unchanged" is a unit test.

## Limitations

- Reference rates are one fixing per day; real providers quote continuously and have their own spreads. Markups are modelled on top of the reference rate, not observed.
- Provider fees change; defaults carry an access date and must be re-checked.
- Results use 1999 onwards only (see ADR 0003).
