"""Turn persona rules into dated conversions using the data's own business-day calendar."""

import calendar
from collections.abc import Collection, Iterable
from datetime import date, timedelta
from decimal import Decimal

from fxcost.domain.models import Conversion, MonthlyRule, Persona, ScheduleRule, TripsRule

FRIDAY = 4
YEAR_END_DAY = 24  # last fixings of a year fall between 24 and 31 December
MONTHS = range(1, 13)


def first_business_day(year: int, month: int, fixing_dates: Collection[date]) -> date | None:
    """First date in the month with a published fixing, or None if the month has none."""
    for day in range(1, calendar.monthrange(year, month)[1] + 1):
        candidate = date(year, month, day)
        if candidate in fixing_dates:
            return candidate
    return None


def second_friday(year: int, month: int) -> date:
    """Second Friday of the month (trip start in the traveller rule)."""
    first = date(year, month, 1)
    offset = (FRIDAY - first.weekday()) % 7
    return first + timedelta(days=offset + 7)


def _monthly(rule: MonthlyRule, quote: str, year: int, dates: Collection[date]) -> list[Conversion]:
    out = []
    for month in MONTHS:
        day = first_business_day(year, month, dates)
        if day is not None:
            out.append(
                Conversion(on=day, amount_eur=rule.amount_eur, quote=quote, in_closure=False)
            )
    return out


def _trips(rule: TripsRule, quote: str, year: int, dates: Collection[date]) -> list[Conversion]:
    per_day = rule.amount_eur / Decimal(rule.trip_days)
    out = []
    for month in rule.months:
        start = second_friday(year, month)
        for offset in range(rule.trip_days):
            day = start + timedelta(days=offset)
            out.append(
                Conversion(on=day, amount_eur=per_day, quote=quote, in_closure=day not in dates)
            )
    return out


def conversions_for_year(
    rule: ScheduleRule, quote: str, year: int, fixing_dates: Collection[date]
) -> list[Conversion]:
    """All conversions a rule generates in one calendar year."""
    if isinstance(rule, MonthlyRule):
        return _monthly(rule, quote, year, fixing_dates)
    return _trips(rule, quote, year, fixing_dates)


def persona_conversions(
    persona: Persona, year: int, fixing_dates: Collection[date]
) -> list[Conversion]:
    """A persona's conversions in one year."""
    return conversions_for_year(persona.schedule, persona.quote, year, fixing_dates)


def full_years(fixing_dates: Iterable[date]) -> list[int]:
    """Complete calendar years: fixings in January and data reaching the last week of December."""
    first: dict[int, date] = {}
    last: dict[int, date] = {}
    for d in fixing_dates:
        first[d.year] = min(first.get(d.year, d), d)
        last[d.year] = max(last.get(d.year, d), d)
    return sorted(y for y in first if first[y].month == 1 and last[y] >= date(y, 12, YEAR_END_DAY))
