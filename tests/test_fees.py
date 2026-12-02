"""Fee defaults, overrides, diff, scenarios and sensitivity (handoff §9.0, §9.5)."""

import itertools
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from fxcost.config_loader import load_fee_overrides, load_providers
from fxcost.domain.fees import (
    CUSTOM_KEY,
    adjusted_providers,
    apply_overrides,
    custom_provider,
    diff,
    merge_overrides,
    normalise_overrides,
    parse_personas,
    parse_providers,
    parse_set_expressions,
)
from fxcost.domain.mix import Mix
from fxcost.domain.models import Provider
from fxcost.domain.scenario import from_query, to_query
from fxcost.domain.sensitivity import break_even, describe, fee_sweep
from fxcost.errors import ConfigError
from tests.conftest import ROOT, conv, fees


def test_every_verified_default_is_sourced(providers: dict[str, Provider]) -> None:
    for p in providers.values():
        if p.verified:
            assert p.source_url and p.source_url.startswith("https://")
            assert p.accessed_on is not None
        else:
            assert p.source_note, f"{p.key} needs a note explaining it's a placeholder"


def test_no_overrides_returns_defaults(providers: dict[str, Provider]) -> None:
    assert apply_overrides(providers, {}) == providers
    assert diff(providers, providers) == []


def test_set_expressions_and_diff(providers: dict[str, Provider]) -> None:
    overrides = parse_set_expressions(
        ["bank_card.markup_pct=2.5", "fintech_standard.include_plan_fee=true"]
    )
    current = apply_overrides(providers, overrides)
    changes = diff(providers, current)
    assert {(c.provider, c.field) for c in changes} == {
        ("bank_card", "markup_pct"),
        ("fintech_standard", "include_plan_fee"),
    }
    assert adjusted_providers(changes) == {"bank_card", "fintech_standard"}
    assert current["bank_card"].fees.markup_pct == Decimal("2.5")


def test_set_wins_over_file(tmp_path: Path, providers: dict[str, Provider]) -> None:
    path = tmp_path / "over.yaml"
    path.write_text("bank_card:\n  markup_pct: '1.5'\n  fixed_fee_eur: 1\n", encoding="utf-8")
    merged = merge_overrides(
        load_fee_overrides(path), parse_set_expressions(["bank_card.markup_pct=3"])
    )
    assert merged["bank_card"] == {"markup_pct": Decimal(3), "fixed_fee_eur": Decimal(1)}


def test_example_scenario_file_applies(providers: dict[str, Provider]) -> None:
    current = apply_overrides(providers, load_fee_overrides(ROOT / "scenarios" / "my_bank.yaml"))
    assert current["bank_card"].fees.fixed_fee_eur == Decimal("1.0")


@pytest.mark.parametrize(
    ("expr", "message"),
    [
        ("bank_card.markup_pct", "provider.field=value"),
        ("markup_pct=1", "provider.field=value"),
        ("bank_card.nope=1", "unknown fee field"),
        ("bank_card.markup_pct=abc", "must be a number"),
        ("bank_card.markup_pct=nan", "finite"),
        ("bank_card.include_plan_fee=maybe", "true or false"),
    ],
)
def test_bad_set_expressions(expr: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        parse_set_expressions([expr])


def test_unknown_provider_and_out_of_range(providers: dict[str, Provider]) -> None:
    with pytest.raises(ConfigError, match="unknown provider"):
        apply_overrides(providers, {"nobody": {"markup_pct": Decimal(1)}})
    with pytest.raises(ValueError, match="markup_pct must be between"):
        apply_overrides(providers, normalise_overrides({"bank_card": {"markup_pct": 11}}))


def test_bad_config_raises() -> None:
    with pytest.raises(ConfigError, match="providers config"):
        parse_providers({"x": {"label": "X"}})
    with pytest.raises(ConfigError, match="personas config"):
        parse_personas({"x": {"label": "X"}})
    with pytest.raises(ConfigError, match="not found"):
        load_providers(Path("does-not-exist"))


def test_custom_provider(providers: dict[str, Provider]) -> None:
    blank = custom_provider("  ")
    assert blank.label == "My bank" and blank.fees.markup_pct == 0 and blank.custom
    copy = custom_provider("Mine", base=providers["bank_card"])
    assert copy.fees == providers["bank_card"].fees and "copied" in copy.source_note


def test_query_round_trip(providers: dict[str, Provider]) -> None:
    overrides = parse_set_expressions(
        ["bank_card.markup_pct=2.35", "fintech_premium.include_plan_fee=1"]
    )
    current = apply_overrides(providers, overrides)
    custom = custom_provider("Intesa", fees=fees(markup_pct="1.5", fixed_fee_eur="2"))
    params = to_query(diff(providers, current), custom, "bank_card", providers["bank_card"].fees)
    assert len(params) < 10  # short URLs: only changed fields
    assert to_query([], custom_provider("Blank")) == {"custom_name": "Blank"}
    scenario = from_query(params, providers)
    assert scenario.warnings == []
    assert (
        apply_overrides(providers, {k: v for k, v in scenario.overrides.items() if k != CUSTOM_KEY})
        == current
    )
    assert scenario.overrides[CUSTOM_KEY]["markup_pct"] == Decimal("1.5")
    assert scenario.custom_name == "Intesa" and scenario.custom_base == "bank_card"


def test_query_invalid_values_ignored(providers: dict[str, Provider]) -> None:
    params = {
        "f.bank_card.markup_pct": "99",
        "f.bank_card.fixed_fee_eur": "abc",
        "f.nobody.markup_pct": "1",
        "f.bank_card.include_plan_fee": "yes",
        "f.fintech_standard.markup_pct": "0.5",
        "f.custom.markup_pct": "inf",
        "other": "x",
    }
    scenario = from_query(params, providers)
    assert scenario.overrides == {"fintech_standard": {"markup_pct": Decimal("0.5")}}
    assert len(scenario.warnings) == 5
    assert scenario.custom_name is None


def test_custom_only_query_gets_default_name(providers: dict[str, Provider]) -> None:
    assert from_query({"f.custom.markup_pct": "1"}, providers).custom_name == "My bank"


MONTHLY = [conv(date(2020, m, 3), "1000") for m in range(1, 13)]


def test_break_even_known_answer() -> None:
    # A: m% on 12k; B: flat 1% on 12k = 120 -> break-even at m = 1%
    result = break_even(MONTHLY, fees(markup_pct="2"), fees(markup_pct="1"), "markup_pct")
    assert result.value is not None
    assert abs(result.value - Decimal(1)) < Decimal("0.001")
    text = describe(result, "Bank", "Fintech", Decimal(2))
    assert "becomes cheaper than Fintech only if its markup falls below 1.00%" in text
    assert "stays cheaper" in describe(result, "Bank", "Fintech", Decimal("0.5"))


def test_break_even_fixed_fee() -> None:
    result = break_even(MONTHLY, fees(fixed_fee_eur="3"), fees(markup_pct="0.5"), "fixed_fee_eur")
    assert result.value is not None
    assert abs(result.value - Decimal(5)) < Decimal("0.001")  # 12 x 5 = 60 = 0.5% of 12k
    assert "€5.00" in describe(result, "A", "B", Decimal(3))


def test_break_even_no_crossing() -> None:
    always_cheaper = break_even(
        MONTHLY, fees(), fees(markup_pct="10", fixed_fee_eur="50"), "markup_pct"
    )
    assert always_cheaper.value is None and "A is cheaper" in always_cheaper.reason
    assert "at any markup" in describe(always_cheaper, "A", "B", Decimal(0))
    never = break_even(MONTHLY, fees(fixed_fee_eur="50"), fees(), "markup_pct")
    assert never.value is None and "B is cheaper" in never.reason
    assert describe(never, "A", "B", Decimal(0)).startswith("B is cheaper")


def test_break_even_tie_at_minimum() -> None:
    result = break_even(MONTHLY, fees(markup_pct="2"), fees(), "markup_pct")
    assert result.value == 0
    assert "never cheaper" in describe(result, "Bank", "Fintech", Decimal(2))


def test_sweep_is_monotone_and_validates() -> None:
    points = fee_sweep(MONTHLY, fees(), "markup_pct", 11)
    assert len(points) == 11 and points[0].total_eur == 0
    assert all(a.total_eur <= b.total_eur for a, b in itertools.pairwise(points))
    with pytest.raises(ValueError, match="not a price field"):
        fee_sweep(MONTHLY, fees(), "monthly_allowance_eur")
    with pytest.raises(ValueError, match="at least 2"):
        fee_sweep(MONTHLY, fees(), "markup_pct", 1)


def test_mix_query_round_trip(providers: dict[str, Provider]) -> None:
    mix = Mix("Split", {"bank_card": Decimal(60), "fintech_standard": Decimal(40)})
    params = to_query([], mix=mix)
    assert params == {"mix_name": "Split", "mix.bank_card": "60", "mix.fintech_standard": "40"}
    decoded = from_query(params, providers).mix
    assert decoded is not None and decoded.name == "Split"
    assert decoded.used() == {"bank_card": Decimal(60), "fintech_standard": Decimal(40)}
    assert decoded.shares_pct["fintech_premium"] == 0


def test_mix_query_problems_warn(providers: dict[str, Provider]) -> None:
    short = from_query({"mix.bank_card": "60"}, providers)
    assert short.mix is None and "not 100%" in short.warnings[0]
    bad = from_query({"mix.bank_card": "abc", "mix.unknown": "100"}, providers)
    assert bad.mix is None
    assert any("Ignored invalid value 'abc'" in w for w in bad.warnings)
    assert any("Unknown provider 'unknown'" in w for w in bad.warnings)
    named = from_query({"mix_name": "Mine", "mix.bank_card": "100"}, providers).mix
    assert named is not None and named.name == "Mine"
