# 0003: Leave pre-euro (lira) history out of v1

**Context.** Banca d'Italia has rates back to 1918 against the lira. Using them for a "EUR conversion cost" product needs a synthetic euro (fixed ITL/EUR = 1936.27) and raises questions about regime changes (Bretton Woods, EMS) that don't help the product.

**Decision.** v1 covers EUR against USD, GBP, CHF and JPY from 1999-01-04 onwards.

**Consequences.** ~28 years of daily data, enough for every analysis. Pre-euro history is listed as a next step; the clients already support any date range.
