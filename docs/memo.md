# Memo: automatic tranche conversion for business invoices

*Luca Aimo · December 2026 · based on Banca d'Italia reference rates, 1999–2026*

## Problem

A small business that pays a foreign-currency supplier invoice every month faces two costs. The visible one is the provider's fee. The invisible one is timing: the euro can move a few percent between the day the invoice arrives and the day it's paid, and a treasurer who converts everything in one go on whatever day they get to it takes the full swing. Most businesses don't hedge, and they can't tell a bad fee from a bad day.

## What the data shows

**Nobody can time the rate.** On 7,148 daily fixings per currency, neither an AR(1) model nor a momentum rule forecasts EUR/USD, GBP, CHF or JPY better than "tomorrow equals today" at 1 or 20 days with statistical significance; momentum is significantly worse (39% higher error at 20 days for USD). This matches the Meese–Rogoff result and means "convert on a good day" is not advice anyone can follow.

**Splitting doesn't change the average but cuts the bad tail.** For a €50,000 USD payment converted over 20 business days, 12 equal tranches give the same mean outcome as a single conversion on an unknown day (+0.00 pp), but the 5th-percentile outcome improves from −2.80% to −2.30% (about €250 less lost in a bad month) and the worst case halves, from −12.9% to −6.5%. The same holds for GBP, CHF and JPY.

**For business volumes, the allowance structure dominates the price.** A plan with a €1,000 monthly no-fee allowance and 1% above it costs this SME €5,880 a year; a plan without a cap costs €119.88 in subscription fees. Volume-based pricing, not the headline markup, decides what a business pays.

## Recommendation

Offer **automatic tranche conversion for business invoices above €20,000**: when a customer schedules a foreign-currency payment with a due date, offer to convert it in equal tranches between now and the due date. Show a preview built from the historical distribution before they accept, for example: "Converting in one go: in 1 month out of 20 you'd lose €1,400 or more. In 12 tranches: €1,150 or more." The pitch isn't that splitting beats the market, since the data says it doesn't. It's that splitting makes outcomes predictable, which is what a business budgeting in euros actually needs. Keep a percentage-based fee so tranches don't multiply fixed fees.

## How to measure it

Run an **A/B test on eligible business accounts** (those with at least one foreign-currency payment above €20,000 in the last quarter), randomised at account level. Treatment sees the tranche option and preview when scheduling a payment; control sees the current flow.

- **Primary metric:** foreign-currency payment volume per account over 90 days, the retention-and-growth signal for an FX product.
- **Secondary:** adoption (share of eligible payments converted in tranches) and dispersion of realised rate versus the rate on the scheduling day. Dispersion should fall for adopters, as the backtest predicts.
- **Guardrails:** scheduled payments cancelled or paid late, support contacts about FX, and FX revenue per account (tranches shouldn't cut revenue if the fee is percentage-based).

At a 5% significance level and 80% power, detecting a 5% lift in volume per account needs a few thousand accounts per arm, depending on volume variance; if eligible accounts are fewer, run for longer or use pre-period volume as a covariate (CUPED) to cut the variance.

## Risks and open questions

Backtests use daily reference rates, not executable quotes; live spreads and intraday timing will add noise. A customer who converts in tranches during a strong euro rally will see that one conversion would have been better, so the preview has to show the range, not just a single best guess. Tranches hold balances in two currencies before the due date, which raises treasury and regulatory questions for the provider. Finally, the recommendation depends on a fee model in which splitting is free; any per-transaction fee changes the trade-off and should be modelled before launch.

*Not financial advice. Fee defaults are adjustable assumptions sourced from public fee pages; see the [README](../README.md).*
