"""Persona schedules resolved against the data's own calendar."""

from datetime import date

import pytest
from pydantic import ValidationError

from fxcost.domain.models import MonthlyRule, Persona, TripsRule
from fxcost.domain.schedules import (
    conversions_for_year,
    first_business_day,
    full_years,
    persona_conversions,
    second_friday,
)
from tests.conftest import daterange


def weekdays(year: int) -> set[date]:
    return {d for d in daterange(date(year, 1, 1), 366) if d.weekday() < 5 and d.year == year}


def test_first_business_day_skips_holidays() -> None:
    dates = weekdays(2020) - {date(2020, 1, 1)}
    assert first_business_day(2020, 1, dates) == date(2020, 1, 2)
    assert first_business_day(2020, 1, set()) is None


def test_second_friday() -> None:
    assert second_friday(2020, 5) == date(2020, 5, 8)
    assert second_friday(2021, 1) == date(2021, 1, 8)


def test_monthly_rule() -> None:
    convs = conversions_for_year(MonthlyRule(amount_eur=500), "GBP", 2020, weekdays(2020))  # type: ignore[arg-type]
    assert len(convs) == 12 and not any(c.in_closure for c in convs)


def test_trips_include_weekends() -> None:
    rule = TripsRule(months=(4,), amount_eur=700, trip_days=7)  # type: ignore[arg-type]
    convs = conversions_for_year(rule, "USD", 2020, weekdays(2020))
    assert len(convs) == 7
    assert sum(c.in_closure for c in convs) == 2
    assert sum(c.amount_eur for c in convs) == 700


def test_persona_conversions(personas: dict[str, Persona]) -> None:
    assert len(persona_conversions(personas["traveller"], 2020, weekdays(2020))) == 21


def test_full_years() -> None:
    dates = weekdays(2019) | {date(2020, 1, 2), date(2020, 12, 1)}
    assert full_years(dates) == [2019]  # 2020 stops on 1 December: incomplete


def test_bad_months_rejected() -> None:
    with pytest.raises(ValidationError, match="months"):
        TripsRule(months=(13,), amount_eur=1, trip_days=1)  # type: ignore[arg-type]
