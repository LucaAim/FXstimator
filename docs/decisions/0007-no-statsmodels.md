# 0007: AR(1) and Diebold-Mariano in NumPy instead of statsmodels

**Context.** The handoff listed `statsmodels` for AR models and the Diebold-Mariano test. A rolling-origin evaluation refits the model at every origin (~7,000 per currency per horizon); refitting `AutoReg` that often is slow, and statsmodels has no DM test.

**Decision.** AR(1) is fitted by OLS with cumulative sums (an expanding window, O(n) for all origins at once). The DM test uses a Newey-West long-run variance with h-1 lags and a normal p-value. Both are tested against known answers.

**Consequences.** One dependency fewer, full evaluation in well under a second, and the no-look-ahead property is tested directly (changing future data leaves past forecasts unchanged).
