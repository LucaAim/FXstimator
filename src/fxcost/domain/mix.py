"""A mix: every conversion split across several providers by share of volume.

Each provider applies its own fee schedule to the part it receives, so allowances are
counted per provider, fixed fees are paid once per provider and conversion, and every
provider used (share > 0) charges its plan fee if that fee is counted.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal

from fxcost.domain.costs import CostBreakdown, annual_cost
from fxcost.domain.models import Conversion, Provider

MIX_KEY = "mix"
DEFAULT_MIX_NAME = "My mix"
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class Mix:
    """A named split: provider key -> % of each conversion (adds up to 100)."""

    name: str
    shares_pct: Mapping[str, Decimal] = field(default_factory=dict)

    def used(self) -> dict[str, Decimal]:
        """Only the providers that receive part of the volume."""
        return {k: v for k, v in self.shares_pct.items() if v > 0}


def check_shares(shares_pct: Mapping[str, Decimal], providers: Mapping[str, Provider]) -> list[str]:
    """Problems that make a split unusable (empty list = fine)."""
    problems = [f"Unknown provider {k!r}." for k in shares_pct if k not in providers]
    problems += [
        f"Share for {k!r} must be between 0 and 100%."
        for k, v in shares_pct.items()
        if not Decimal(0) <= v <= HUNDRED
    ]
    total = sum(shares_pct.values(), Decimal(0))
    if total != HUNDRED:
        problems.append(f"Shares add up to {total.normalize():f}%, not 100%.")
    return problems


def mix_cost(
    conversions: Iterable[Conversion],
    providers: Mapping[str, Provider],
    shares_pct: Mapping[str, Decimal],
) -> CostBreakdown:
    """Annual cost when each conversion is split across providers by `shares_pct`."""
    problems = check_shares(shares_pct, providers)
    if problems:
        raise ValueError(" ".join(problems))
    convs = list(conversions)
    total = CostBreakdown()
    for key, share in shares_pct.items():
        if share == 0:
            continue
        part = [c.model_copy(update={"amount_eur": c.amount_eur * share / HUNDRED}) for c in convs]
        total = total + annual_cost(part, providers[key].fees)
    return total


def describe(mix: Mix, labels: Mapping[str, str]) -> str:
    """'60% Bank card + 40% Fintech Standard'."""
    return " + ".join(f"{v.normalize():f}% {labels.get(k, k)}" for k, v in mix.used().items())
