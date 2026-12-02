"""Read processed data with DuckDB (or pandas where DuckDB isn't installed, e.g. in the browser)."""

from pathlib import Path

import pandas as pd

PRIMARY_SOURCE = "bdi"


def read_panel(path: Path, source: str | None = None) -> pd.DataFrame:
    """The fx_rates table (optionally one source), sorted by quote and date."""
    if not path.exists():
        raise FileNotFoundError(f"{path} not found; run `make build` (or `make demo`) first")
    try:
        import duckdb  # noqa: PLC0415 (optional: absent in the browser build)
    except ImportError:
        frame = _read_with_pandas(path, source)
    else:
        query = "SELECT * FROM read_parquet(?)"
        params: list[object] = [str(path)]
        if source is not None:
            query += " WHERE source = ?"
            params.append(source)
        query += " ORDER BY quote, source, date"
        with duckdb.connect() as con:
            frame = con.execute(query, params).df()
    frame["date"] = pd.to_datetime(frame["date"]).astype("datetime64[ns]")
    return frame


def _read_with_pandas(path: Path, source: str | None) -> pd.DataFrame:
    """Same result as the DuckDB query, for runtimes without DuckDB (the browser build)."""
    frame = pd.read_parquet(path)
    if source is not None:
        frame = frame[frame["source"] == source]
    return frame.sort_values(["quote", "source", "date"], kind="stable").reset_index(drop=True)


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
