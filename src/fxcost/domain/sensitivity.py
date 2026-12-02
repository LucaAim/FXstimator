"""Fee sweeps and break-even points (handoff §9.5)."""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from fxcost.domain.costs import annual_cost
from fxcost.domain.fees import with_fees
from fxcost.domain.models import Conversion, FeeSchedule
from fxcost.settings import FEE_RANGES, PRICE_FIELDS

DEFAULT_TOLERANCE = Decimal("0.0001")
MAX_BISECTIONS = 200
MATCH_AT_MINIMUM = "A only matches B at the minimum of the range."


@dataclass(frozen=True)
class SweepPoint:
    """Annual cost at one value of the swept fee."""

    value: Decimal
    total_eur: Decimal


@dataclass(frozen=True)
class BreakEven:
    """Fee value at which A costs the same as B, or None with the reason."""

    field: str
    value: Decimal | None
    reason: str


def _check_field(field: str) -> None:
    if field not in PRICE_FIELDS:
        raise ValueError(f"{field} is not a price field; choose one of {', '.join(PRICE_FIELDS)}")


def _cost_at(
    conversions: Sequence[Conversion], fees: FeeSchedule, field: str, v: Decimal
) -> Decimal:
    return annual_cost(conversions, with_fees(fees, {field: v})).total_eur


def fee_sweep(
    conversions: Sequence[Conversion], fees: FeeSchedule, field: str, n_steps: int = 41
) -> list[SweepPoint]:
    """Annual cost across the allowed range of one fee, other fees fixed."""
    _check_field(field)
    if n_steps < 2:
        raise ValueError(f"n_steps must be at least 2, got {n_steps}")
    rng = FEE_RANGES[field]
    step = (rng.max - rng.min) / (n_steps - 1)
    values = [rng.min + step * i for i in range(n_steps)]
    return [SweepPoint(v, _cost_at(conversions, fees, field, v)) for v in values]


def break_even(
    conversions: Sequence[Conversion],
    fees_a: FeeSchedule,
    fees_b: FeeSchedule,
    field: str,
    tolerance: Decimal = DEFAULT_TOLERANCE,
) -> BreakEven:
    """Value of A's `field` where A's annual cost equals B's, found by bisection.

    Cost never falls when a price field rises, so the gap A - B is monotone in the
    field and bisection is enough.
    """
    _check_field(field)
    rng = FEE_RANGES[field]
    target = annual_cost(conversions, fees_b).total_eur
    lo, hi = rng.min, rng.max
    cost_lo = _cost_at(conversions, fees_a, field, lo)
    if cost_lo > target:
        return BreakEven(field, None, f"B is cheaper at any {field} between {lo} and {hi}.")
    if cost_lo == target:
        return BreakEven(field, lo, MATCH_AT_MINIMUM)
    if _cost_at(conversions, fees_a, field, hi) < target:
        return BreakEven(field, None, f"A is cheaper at any {field} between {lo} and {hi}.")
    for _ in range(MAX_BISECTIONS):
        if hi - lo <= tolerance:
            break
        mid = (lo + hi) / 2
        if _cost_at(conversions, fees_a, field, mid) < target:
            lo = mid
        else:
            hi = mid
    value = (lo + hi) / 2
    return BreakEven(field, value, "Costs are equal at this value.")


FIELD_WORDS = {
    "markup_pct": "markup",
    "weekend_surcharge_pct": "weekend surcharge",
    "over_allowance_markup_pct": "over-allowance markup",
    "fixed_fee_eur": "fixed fee",
    "plan_fee_eur_month": "plan fee",
}


def _fmt_field_value(field: str, value: Decimal) -> str:
    if field.endswith("_pct"):
        return f"{value:.2f}%"
    return f"€{value:,.2f}"


def describe(result: BreakEven, label_a: str, label_b: str, current_a: Decimal) -> str:
    """One plain sentence for the app and reports."""
    words = FIELD_WORDS.get(result.field, result.field)
    if result.value is None:
        if result.reason.startswith("A"):
            return f"{label_a} is cheaper than {label_b} at any {words} in the allowed range."
        return f"{label_b} is cheaper than {label_a} at any {words} in the allowed range."
    threshold = _fmt_field_value(result.field, result.value)
    if result.reason == MATCH_AT_MINIMUM:
        return (
            f"{label_a} is never cheaper than {label_b}: even at a {words} of {threshold} "
            "it only matches it."
        )
    if current_a > result.value:
        return (
            f"{label_a} becomes cheaper than {label_b} only if its {words} falls below {threshold}."
        )
    return f"{label_a} stays cheaper than {label_b} until its {words} rises above {threshold}."
