# 0001: One rate direction, quote currency per 1 EUR

**Context.** Mixing "USD per EUR" and "EUR per USD" is the classic FX bug: it silently flips signs of returns and costs. Banca d'Italia publishes some series in one convention and some in the other (the `exchangeConvention` field says which); the ECB's `EXR D.<Q>.EUR` series are quote per EUR.

**Decision.** `rate` always means units of quote currency per 1 EUR. The convention text of every Banca d'Italia row is checked at the `interim` stage: "... amount for 1 Euro" is kept, "Euro amount for 1 ..." is inverted, anything else stops the pipeline with `DataValidationError`.

**Consequences.** Every downstream function can assume one direction. A higher rate means the euro buys more. The ECB cross-check (§4.5) would catch an inverted series immediately, since the two sources would disagree by orders of magnitude.
