"""interim -> processed: merge sources, de-duplicate, validate schema, flag anomalies."""

import logging
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import pandera.errors as pa_errors

from fxcost.data.ingest import COLUMNS, ingest_source
from fxcost.data.manifest import load_manifest
from fxcost.data.schemas import PRIMARY_KEY, SOURCES, fx_rates_schema
from fxcost.errors import DataValidationError

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class BuildSummary:
    """Row counts written by a build."""

    rows_by_source: dict[str, int]
    anomalies: int
    fx_rates_path: Path


def write_parquet(frame: pd.DataFrame, path: Path) -> None:
    """Deterministic Parquet write (same input -> same bytes)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_parquet(path, index=False, engine="pyarrow", compression="zstd")


def build_interim(data_dir: Path, manifest_path: Path) -> dict[str, pd.DataFrame]:
    """Parse the latest raw files of each source into interim/<source>.parquet."""
    entries = load_manifest(manifest_path)
    if not entries:
        raise DataValidationError(
            f"no raw data listed in {manifest_path}; run `make fetch` (or `make demo` offline)"
        )
    out = {}
    for source in SOURCES:
        frame = ingest_source(data_dir, entries, source)
        write_parquet(frame, data_dir / "interim" / f"{source}.parquet")
        out[source] = frame
    return out


def log_returns_by_series(panel: pd.DataFrame) -> pd.Series:
    """Log return between consecutive fixings within each (quote, source) series."""
    ordered = panel.sort_values(["source", "quote", "date"])
    log_rate = pd.Series(np.log(ordered["rate"].to_numpy()), index=ordered.index)
    return log_rate.groupby([ordered["source"], ordered["quote"]]).diff()


def find_anomalies(panel: pd.DataFrame, threshold: float) -> pd.DataFrame:
    """Rows whose |log return| from the previous fixing exceeds `threshold` (flagged, kept)."""
    log_ret = log_returns_by_series(panel)
    flagged = panel.loc[log_ret.abs() > threshold, ["date", "quote", "source", "rate"]].copy()
    flagged["log_ret"] = log_ret[flagged.index]
    return flagged.sort_values(["source", "quote", "date"]).reset_index(drop=True)


def merge_sources(frames: dict[str, pd.DataFrame], quotes: list[str]) -> pd.DataFrame:
    """Concatenate sources, keep the latest retrieval per key and check the schema."""
    non_empty = [f for f in frames.values() if not f.empty]
    if not non_empty:
        raise DataValidationError("interim data is empty; nothing to build")
    panel = pd.concat(non_empty, ignore_index=True)[COLUMNS]
    panel = panel.sort_values([*PRIMARY_KEY, "retrieved_at"]).drop_duplicates(
        PRIMARY_KEY, keep="last"
    )
    panel = panel.sort_values(["source", "quote", "date"]).reset_index(drop=True)
    try:
        return fx_rates_schema(quotes).validate(panel, lazy=True)
    except pa_errors.SchemaErrors as exc:
        raise DataValidationError(
            f"processed data failed schema checks:\n{exc.failure_cases}"
        ) from exc


def build(
    data_dir: Path, manifest_path: Path, quotes: list[str], anomaly_threshold: float
) -> BuildSummary:
    """Full pure transform raw -> interim -> processed. Idempotent."""
    frames = build_interim(data_dir, manifest_path)
    panel = merge_sources(frames, quotes)
    processed = data_dir / "processed"
    fx_path = processed / "fx_rates.parquet"
    write_parquet(panel, fx_path)
    anomalies = find_anomalies(panel, anomaly_threshold)
    write_parquet(anomalies, processed / "anomalies.parquet")
    counts = panel.groupby("source").size().to_dict()
    log.info("built %s with %s rows, %d anomalies", fx_path, counts, len(anomalies))
    return BuildSummary({str(k): int(v) for k, v in counts.items()}, len(anomalies), fx_path)
