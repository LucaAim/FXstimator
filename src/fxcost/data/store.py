"""Read processed data with DuckDB."""

from pathlib import Path

import duckdb
import pandas as pd

PRIMARY_SOURCE = "bdi"


def read_panel(path: Path, source: str | None = None) -> pd.DataFrame:
    """The fx_rates table (optionally one source), sorted by quote and date."""
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run `make build` (or `make demo`) first")
    query = "SELECT * FROM read_parquet(?)"
    params: list[object] = [str(path)]
    if source is not None:
        query += " WHERE source = ?"
        params.append(source)
    query += " ORDER BY quote, source, date"
    with duckdb.connect() as con:
        frame: pd.DataFrame = con.execute(query, params).df()
    frame["date"] = pd.to_datetime(frame["date"]).astype("datetime64[ns]")
    return frame


def rates_wide(panel: pd.DataFrame, source: str = PRIMARY_SOURCE) -> pd.DataFrame:
    """Date x quote matrix of rates for one source (NaN where a quote has no fixing)."""
    one = panel[panel["source"] == source]
    wide = one.pivot(index="date", columns="quote", values="rate").sort_index()
    wide.columns.name = None
    return wide


def series(panel: pd.DataFrame, quote: str, source: str = PRIMARY_SOURCE) -> pd.Series:
    """One currency's rate series indexed by fixing date."""
    one = panel[(panel["source"] == source) & (panel["quote"] == quote)]
    if one.empty:
        raise KeyError(f"no {source} data for {quote}")
    return one.set_index("date")["rate"].sort_index()
