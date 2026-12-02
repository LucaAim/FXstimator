"""Splitting volume across providers."""

from datetime import date
from decimal import Decimal

import pytest

from fxcost.domain.costs import annual_cost
from fxcost.domain.mix import Mix, check_shares, describe, mix_cost
from fxcost.domain.models import Provider
from tests.conftest import conv, fees

D = Decimal


def provider(key: str, **changes: str) -> Provider:
    return Provider(key=key, label=key.title(), fees=fees(**changes), verified=True)


@pytest.fixture
def two() -> dict[str, Provider]:
    return {
        "bank": provider("bank", markup_pct="2"),
        "fintech": provider(
            "fintech",
            monthly_allowance_eur="1000",
            over_allowance_markup_pct="1",
            plan_fee_eur_month="5",
            include_plan_fee="true",
        ),
    }


def test_all_in_one_equals_that_provider(two: dict[str, Provider]) -> None:
    convs = [conv(date(2025, m, 1), "3000") for m in range(1, 13)]
    one = mix_cost(convs, two, {"bank": D(100), "fintech": D(0)})
    assert one == annual_cost(convs, two["bank"].fees)


def test_split_applies_each_schedule_to_its_part(two: dict[str, Provider]) -> None:
    convs = [conv(date(2025, 1, 2), "3000")]
    cost = mix_cost(convs, two, {"bank": D(50), "fintech": D(50)})
    # bank: 2% of 1500 = 30; fintech: 1000 free, 1% of 500 = 5, plus 12 x 5 plan fee
    assert cost.markup_eur == D(30)
    assert cost.over_allowance_eur == D(5)
    assert cost.plan_eur == D(60)
    assert cost.total_eur == D(95)


def test_fixed_fee_paid_per_provider() -> None:
    both = {"a": provider("a", fixed_fee_eur="1"), "b": provider("b", fixed_fee_eur="1")}
    cost = mix_cost([conv(date(2025, 1, 2), "100")], both, {"a": D(50), "b": D(50)})
    assert cost.fixed_eur == D(2)


def test_check_shares(two: dict[str, Provider]) -> None:
    assert check_shares({"bank": D(60), "fintech": D(40)}, two) == []
    assert check_shares({"bank": D(60), "fintech": D(30)}, two) == [
        "Shares add up to 90%, not 100%."
    ]
    assert "Unknown provider 'x'." in check_shares({"x": D(100)}, two)
    bad = check_shares({"bank": D(-10), "fintech": D(110)}, two)
    assert any("between 0 and 100" in p for p in bad)
    with pytest.raises(ValueError, match="not 100%"):
        mix_cost([conv(date(2025, 1, 2), "100")], two, {"bank": D(10)})


def test_describe() -> None:
    mix = Mix("Split", {"bank": D(60), "fintech": D(40), "other": D(0)})
    assert describe(mix, {"bank": "Bank card", "fintech": "Fintech"}) == (
        "60% Bank card + 40% Fintech"
    )
