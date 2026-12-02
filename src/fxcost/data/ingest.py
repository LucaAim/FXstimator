"""raw -> interim: parse, type and normalise every series to quote units per 1 EUR."""

import io
import json
import logging
from pathlib import Path

import pandas as pd

from fxcost.data.manifest import ManifestEntry, latest_per_chunk, sha256_bytes
from fxcost.errors import DataValidationError

log = logging.getLogger(__name__)

BASE = "EUR"
COLUMNS = ["date", "base", "quote", "rate", "source", "retrieved_at"]
PER_EURO_MARKER = "amount for 1 euro"
EURO_PER_FOREIGN_MARKER = "euro amount for 1"


def _empty() -> pd.DataFrame:
    return pd.DataFrame({"date": pd.Series(dtype="datetime64[ns]"), "rate": pd.Series(dtype=float)})


def _direction_factor(convention: str) -> int:
    """+1 if the rate is quote per EUR, -1 if EUR per quote (inverted)."""
    text = convention.strip().lower()
    if PER_EURO_MARKER in text and not text.startswith("euro"):
        return 1
    if text.startswith(EURO_PER_FOREIGN_MARKER):
        return -1
    raise DataValidationError(f"unrecognised exchange convention {convention!r}")


def parse_bdi(body: bytes, quote: str) -> pd.DataFrame:
    """Parse a Banca d'Italia dailyTimeSeries JSON response to (date, rate)."""
    payload = json.loads(body)
    rows = payload.get("rates") or []
    if not rows:
        return _empty()
    iso = payload.get("resultsInfo", {}).get("isoCode")
    if iso is not None and iso.upper() != quote:
        raise DataValidationError(f"asked Banca d'Italia for {quote}, got {iso}")
    dates, rates = [], []
    for row in rows:
        value = float(row["avgRate"])
        if _direction_factor(row.get("exchangeConvention", PER_EURO_MARKER)) < 0:
            value = 1.0 / value
        dates.append(row["referenceDate"])
        rates.append(value)
    return pd.DataFrame({"date": pd.to_datetime(dates, format="%Y-%m-%d"), "rate": rates})


def parse_ecb(body: bytes, quote: str) -> pd.DataFrame:
    """Parse an ECB EXR CSV response to (date, rate); EXR D.<Q>.EUR is quote per EUR."""
    if not body.strip():
        return _empty()
    frame = pd.read_csv(
        io.BytesIO(body), usecols=["CURRENCY", "CURRENCY_DENOM", "TIME_PERIOD", "OBS_VALUE"]
    )
    frame = frame[(frame["CURRENCY"] == quote) & (frame["CURRENCY_DENOM"] == BASE)]
    frame = frame.dropna(subset=["OBS_VALUE"])
    return pd.DataFrame(
        {
            "date": pd.to_datetime(frame["TIME_PERIOD"], format="%Y-%m-%d").to_numpy(),
            "rate": frame["OBS_VALUE"].astype(float).to_numpy(),
        }
    )


PARSERS = {"bdi": parse_bdi, "ecb": parse_ecb}


def parse_raw(source: str, body: bytes, quote: str) -> pd.DataFrame:
    """Dispatch to the parser for `source`."""
    try:
        parser = PARSERS[source]
    except KeyError as exc:
        raise DataValidationError(f"unknown source {source!r}") from exc
    return parser(body, quote)


def ingest_source(data_dir: Path, entries: list[ManifestEntry], source: str) -> pd.DataFrame:
    """Latest raw file per chunk of one source, parsed into the canonical columns."""
    frames = []
    for entry in latest_per_chunk(entries, source):
        body = (data_dir / entry.path).read_bytes()
        if sha256_bytes(body) != entry.sha256:
            raise DataValidationError(
                f"{entry.path} does not match its manifest hash; raw files must never be edited. "
                "Re-fetch with `fxcost fetch --force`."
            )
        parsed = parse_raw(source, body, entry.quote)
        if parsed.empty:
            continue
        parsed["base"] = BASE
        parsed["quote"] = entry.quote
        parsed["source"] = source
        parsed["retrieved_at"] = pd.Timestamp(entry.retrieved_at).tz_convert("UTC")
        frames.append(parsed)
    if not frames:
        return pd.DataFrame(columns=COLUMNS)
    out = pd.concat(frames, ignore_index=True)[COLUMNS]
    out = out.sort_values(["quote", "date", "retrieved_at"]).drop_duplicates(
        ["date", "quote"], keep="last"
    )
    log.info("ingested %d %s rows from %d raw files", len(out), source, len(frames))
    return out.reset_index(drop=True)
