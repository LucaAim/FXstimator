# 0005: The cost engine takes a FeeSchedule as an argument

**Context.** If the cost engine read `providers.yaml` itself, every "what if" (user edits, scenarios, sweeps, break-even search) would need file writes or global state.

**Decision.** `FeeSchedule` is a frozen, validated pydantic model. Cost functions take it as an argument. YAML is read in one place (`fxcost/config_loader.py`); `domain/` does no IO. (The handoff named `fees.load_defaults(path)`; the loading moved to `config_loader.load_providers` to keep `domain/` pure, and `fees.py` keeps the pure parts: `apply_overrides`, `diff`, `parse_set_expressions`.)

**Consequences.** User overrides, the break-even bisection and property tests all call the same pure functions with different schedules, with no code changes.
