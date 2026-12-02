"""Cost engine: pure functions over a FeeSchedule passed in as an argument."""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, fields
from decimal import Decimal

from fxcost.domain.models import Conversion, FeeSchedule, Provider

ZERO = Decimal(0)
HUNDRED = Decimal(100)
MONTHS_PER_YEAR = 12


@dataclass(frozen=True)
class CostBreakdown:
    """Cost in EUR, split by where it comes from. `total_eur` is always their sum."""

    markup_eur: Decimal = ZERO
    weekend_eur: Decimal = ZERO
    over_allowance_eur: Decimal = ZERO
    fixed_eur: Decimal = ZERO
    plan_eur: Decimal = ZERO

    @property
    def total_eur(self) -> Decimal:
        """Sum of all components."""
        return (
            self.markup_eur
            + self.weekend_eur
            + self.over_allowance_eur
            + self.fixed_eur
            + self.plan_eur
        )

    def __add__(self, other: "CostBreakdown") -> "CostBreakdown":
        return CostBreakdown(
            **{f.name: getattr(self, f.name) + getattr(other, f.name) for f in fields(self)}
        )

    def as_dict(self) -> dict[str, Decimal]:
        """Components plus total, for tables and charts."""
        out = {f.name: getattr(self, f.name) for f in fields(self)}
        out["total_eur"] = self.total_eur
        return out


def _within_allowance_eur(amount_eur: Decimal, fees: FeeSchedule, used_eur: Decimal) -> Decimal:
    """Part of this conversion still inside the monthly allowance (0 allowance = no cap)."""
    if fees.monthly_allowance_eur == ZERO:
        return amount_eur
    remaining = max(fees.monthly_allowance_eur - used_eur, ZERO)
    return min(amount_eur, remaining)


def conversion_cost(
    amount_eur: Decimal,
    fees: FeeSchedule,
    *,
    in_closure: bool = False,
    used_allowance_eur: Decimal = ZERO,
) -> CostBreakdown:
    """Cost of one conversion: fixed + (amount - fixed) x effective markup (handoff §9.1)."""
    if amount_eur <= ZERO:
        raise ValueError(f"amount_eur must be positive, got {amount_eur}")
    fixed = min(fees.fixed_fee_eur, amount_eur)
    net = amount_eur - fixed
    within_share = _within_allowance_eur(amount_eur, fees, used_allowance_eur) / amount_eur
    net_within = net * within_share
    net_over = net - net_within
    return CostBreakdown(
        markup_eur=net_within * fees.markup_pct / HUNDRED,
        over_allowance_eur=net_over * fees.over_allowance_markup_pct / HUNDRED,
        weekend_eur=net * fees.weekend_surcharge_pct / HUNDRED if in_closure else ZERO,
        fixed_eur=fixed,
    )


def annual_cost(
    conversions: Iterable[Conversion],
    fees: FeeSchedule,
    *,
    n_months: int = MONTHS_PER_YEAR,
) -> CostBreakdown:
    """Sum of conversion costs, tracking allowance per calendar month in date order."""
    used: dict[tuple[int, int], Decimal] = defaultdict(lambda: ZERO)
    total = CostBreakdown()
    for conv in sorted(conversions, key=lambda c: c.on):
        month = (conv.on.year, conv.on.month)
        total = total + conversion_cost(
            conv.amount_eur, fees, in_closure=conv.in_closure, used_allowance_eur=used[month]
        )
        used[month] += conv.amount_eur
    if fees.include_plan_fee:
        total = total + CostBreakdown(plan_eur=fees.plan_fee_eur_month * n_months)
    return total


def cost_by_provider(
    conversions: Iterable[Conversion], providers: Mapping[str, Provider]
) -> dict[str, CostBreakdown]:
    """Annual cost of the same conversions under each provider."""
    convs = list(conversions)
    return {key: annual_cost(convs, p.fees) for key, p in providers.items()}
