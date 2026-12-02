"""Cost engine: unit and property tests (handoff §9.1)."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from fxcost.domain.costs import CostBreakdown, annual_cost, conversion_cost, cost_by_provider
from fxcost.domain.fees import with_fees
from fxcost.domain.models import FeeSchedule
from fxcost.settings import FEE_RANGES, PRICE_FIELDS
from tests.conftest import conv, fees


def pct(field: str) -> st.SearchStrategy[Decimal]:
    rng = FEE_RANGES[field]
    return st.decimals(
        min_value=rng.min, max_value=rng.max, places=2, allow_nan=False, allow_infinity=False
    )


fee_schedules = st.builds(
    FeeSchedule,
    markup_pct=pct("markup_pct"),
    weekend_surcharge_pct=pct("weekend_surcharge_pct"),
    fixed_fee_eur=pct("fixed_fee_eur"),
    monthly_allowance_eur=st.decimals(min_value=0, max_value=5000, places=0),
    over_allowance_markup_pct=pct("over_allowance_markup_pct"),
    plan_fee_eur_month=pct("plan_fee_eur_month"),
    include_plan_fee=st.booleans(),
)
amounts = st.decimals(min_value=Decimal("0.01"), max_value=Decimal("200000"), places=2)
conversion_lists = st.lists(
    st.tuples(
        st.dates(min_value=date(2020, 1, 1), max_value=date(2020, 12, 31)), amounts, st.booleans()
    ),
    min_size=1,
    max_size=15,
).map(lambda xs: [conv(d, str(a), closure=c) for d, a, c in xs])


def test_zero_fees_zero_cost() -> None:
    assert conversion_cost(Decimal(1000), fees()).total_eur == 0


def test_formula_matches_handoff() -> None:
    f = fees(markup_pct="2", fixed_fee_eur="5")
    # fixed + (amount - fixed) x m
    assert conversion_cost(Decimal(1000), f).total_eur == Decimal(5) + Decimal(995) * Decimal(
        "0.02"
    )


def test_weekend_surcharge_only_in_closure() -> None:
    f = fees(weekend_surcharge_pct="1")
    assert conversion_cost(Decimal(100), f).total_eur == 0
    assert conversion_cost(Decimal(100), f, in_closure=True).weekend_eur == 1


def test_allowance_boundary() -> None:
    f = fees(monthly_allowance_eur="1000", over_allowance_markup_pct="1")
    convs = [
        conv(date(2020, 1, 2), "600"),
        conv(date(2020, 1, 3), "600"),
        conv(date(2020, 2, 3), "600"),
    ]
    result = annual_cost(convs, f)
    assert result.over_allowance_eur == Decimal(2)  # 200 over in Jan, Feb resets
    assert result.markup_eur == 0


def test_zero_allowance_means_no_cap() -> None:
    f = fees(markup_pct="1", over_allowance_markup_pct="5")
    assert conversion_cost(Decimal(100), f, used_allowance_eur=Decimal(10**6)).total_eur == 1


def test_fixed_fee_larger_than_amount_is_capped() -> None:
    result = conversion_cost(Decimal(3), fees(fixed_fee_eur="5", markup_pct="1"))
    assert result.total_eur == 3


def test_non_positive_amount_rejected() -> None:
    with pytest.raises(ValueError, match="positive"):
        conversion_cost(Decimal(0), fees())


def test_plan_fee_only_when_included() -> None:
    convs = [conv(date(2020, 1, 2), "100")]
    assert annual_cost(convs, fees(plan_fee_eur_month="9.99")).plan_eur == 0
    f = with_fees(fees(plan_fee_eur_month="9.99"), {"include_plan_fee": True})
    assert annual_cost(convs, f).plan_eur == Decimal("119.88")


@pytest.mark.parametrize("field", list(FEE_RANGES))
def test_out_of_range_names_field(field: str) -> None:
    too_big = FEE_RANGES[field].max + 1
    with pytest.raises(ValidationError, match=field):
        with_fees(fees(), {field: too_big})


def test_negative_fee_rejected() -> None:
    with pytest.raises(ValidationError, match="markup_pct must be between 0 and 10"):
        fees(markup_pct="-0.1")


def test_cost_by_provider_uses_each_schedule(providers: dict) -> None:  # type: ignore[type-arg]
    convs = [conv(date(2020, 1, 4), "2000", closure=True)]
    costs = cost_by_provider(convs, providers)
    assert set(costs) == set(providers)
    assert costs["fintech_standard"].weekend_eur == Decimal(20)
    assert costs["fintech_standard"].over_allowance_eur == Decimal(10)


def test_breakdown_add_and_dict() -> None:
    total = CostBreakdown(markup_eur=Decimal(1)) + CostBreakdown(fixed_eur=Decimal(2))
    assert total.as_dict()["total_eur"] == 3


@given(amount=amounts, scale=st.integers(min_value=1, max_value=50), f=fee_schedules)
def test_linear_in_amount_without_fixed_fee_or_allowance(
    amount: Decimal, scale: int, f: FeeSchedule
) -> None:
    f = with_fees(f, {"fixed_fee_eur": 0, "monthly_allowance_eur": 0})
    one = conversion_cost(amount, f, in_closure=True).total_eur
    many = conversion_cost(amount * scale, f, in_closure=True).total_eur
    assert many == pytest.approx(one * scale)


@given(convs=conversion_lists, f=fee_schedules)
def test_never_negative_and_components_sum(convs: list, f: FeeSchedule) -> None:  # type: ignore[type-arg]
    result = annual_cost(convs, f)
    parts = result.as_dict()
    assert all(v >= 0 for v in parts.values())
    assert sum(v for k, v in parts.items() if k != "total_eur") == result.total_eur


@settings(max_examples=150)
@given(
    convs=conversion_lists,
    f=fee_schedules,
    field=st.sampled_from(PRICE_FIELDS),
    bump=st.decimals(min_value=0, max_value=10, places=2),
)
def test_monotonic_in_every_price(convs: list, f: FeeSchedule, field: str, bump: Decimal) -> None:  # type: ignore[type-arg]
    raised = min(getattr(f, field) + bump, FEE_RANGES[field].max)
    before = annual_cost(convs, f).total_eur
    after = annual_cost(convs, with_fees(f, {field: raised})).total_eur
    assert after >= before


@given(
    allowance=st.decimals(min_value=1, max_value=5000, places=0),
    amounts_=st.lists(amounts, min_size=1, max_size=10),
    over=pct("over_allowance_markup_pct"),
)
def test_allowance_property(allowance: Decimal, amounts_: list[Decimal], over: Decimal) -> None:
    """Over-allowance cost equals over% x the volume above the allowance in one month."""
    f = fees(monthly_allowance_eur=str(allowance), over_allowance_markup_pct=str(over))
    convs = [conv(date(2020, 3, 1 + i), str(a)) for i, a in enumerate(amounts_)]
    expected = max(sum(amounts_) - allowance, Decimal(0)) * over / 100
    assert annual_cost(convs, f).over_allowance_eur == pytest.approx(expected)
