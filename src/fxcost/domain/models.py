"""Frozen, validated domain models."""

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core.core_schema import ValidationInfo

from fxcost.settings import FEE_RANGES


class FeeSchedule(BaseModel):
    """All fees a provider charges for converting EUR; every field is adjustable."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    markup_pct: Decimal
    weekend_surcharge_pct: Decimal
    fixed_fee_eur: Decimal
    monthly_allowance_eur: Decimal
    over_allowance_markup_pct: Decimal
    plan_fee_eur_month: Decimal
    include_plan_fee: bool = False

    @field_validator(*FEE_RANGES.keys())
    @classmethod
    def _in_range(cls, value: Decimal, info: ValidationInfo) -> Decimal:
        """Reject values outside the allowed range, naming the field and the range."""
        name = info.field_name or "?"
        rng = FEE_RANGES[name]
        if not value.is_finite() or not rng.min <= value <= rng.max:
            raise ValueError(f"{name} must be between {rng.min} and {rng.max}, got {value}")
        return value


def zero_fees() -> FeeSchedule:
    """A schedule with every fee at zero (starting point for a custom provider)."""
    return FeeSchedule(
        markup_pct=Decimal(0),
        weekend_surcharge_pct=Decimal(0),
        fixed_fee_eur=Decimal(0),
        monthly_allowance_eur=Decimal(0),
        over_allowance_markup_pct=Decimal(0),
        plan_fee_eur_month=Decimal(0),
    )


class Provider(BaseModel):
    """A provider's default fees plus where they came from."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    label: str
    fees: FeeSchedule
    verified: bool
    source_url: str | None = None
    accessed_on: date | None = None
    source_note: str = ""
    provider: str | None = None
    color: str = "#7f7f7f"
    custom: bool = False


class MonthlyRule(BaseModel):
    """One conversion on the first business day of every month."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["monthly"] = "monthly"
    amount_eur: Decimal = Field(gt=0)


class TripsRule(BaseModel):
    """Trips starting on the 2nd Friday of given months, spending evenly every day."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: Literal["trips"] = "trips"
    months: tuple[int, ...]
    amount_eur: Decimal = Field(gt=0)
    trip_days: int = Field(ge=1, le=31)

    @field_validator("months")
    @classmethod
    def _valid_months(cls, months: tuple[int, ...]) -> tuple[int, ...]:
        """Months must be 1..12."""
        if not months or any(not 1 <= m <= 12 for m in months):
            raise ValueError(f"months must be a non-empty list of 1..12, got {months}")
        return months


ScheduleRule = MonthlyRule | TripsRule


class Persona(BaseModel):
    """A user type and the rule that generates their conversions."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    label: str
    description: str
    question: str
    quote: str
    schedule: ScheduleRule = Field(discriminator="kind")


class Conversion(BaseModel):
    """One EUR conversion on a calendar date; `in_closure` if no fixing that day."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    on: date
    amount_eur: Decimal = Field(gt=0)
    quote: str
    in_closure: bool
