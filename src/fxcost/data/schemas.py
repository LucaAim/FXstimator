"""pandera schema for the processed `fx_rates` table (handoff §4.4)."""

from collections.abc import Iterable

import numpy as np
import pandera.pandas as pa

SOURCES = ("bdi", "ecb")
PRIMARY_KEY = ["date", "quote", "source"]


def fx_rates_schema(quotes: Iterable[str]) -> pa.DataFrameSchema:
    """Schema: types, non-null, rate > 0 and finite, allowed currencies, unique key."""
    return pa.DataFrameSchema(
        {
            "date": pa.Column("datetime64[ns]", nullable=False),
            "base": pa.Column(str, pa.Check.eq("EUR"), nullable=False),
            "quote": pa.Column(str, pa.Check.isin(sorted(quotes)), nullable=False),
            "rate": pa.Column(
                float,
                [pa.Check.gt(0), pa.Check(np.isfinite, element_wise=True, name="finite")],
                nullable=False,
            ),
            "source": pa.Column(str, pa.Check.isin(list(SOURCES)), nullable=False),
            "retrieved_at": pa.Column("datetime64[ns, UTC]", nullable=False),
        },
        unique=PRIMARY_KEY,
        strict=True,
        coerce=True,
        name="fx_rates",
    )
