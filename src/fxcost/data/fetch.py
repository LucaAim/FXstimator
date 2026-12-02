"""Fetch orchestration: yearly chunks, immutable raw files, a manifest entry per file."""

import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

from fxcost.data.clients import BdiClient, EcbClient, RawResponse
from fxcost.data.ingest import parse_raw
from fxcost.data.manifest import ManifestEntry, load_manifest, save_manifest, sha256_bytes

log = logging.getLogger(__name__)

# A chunk is "complete" (never re-fetched without --force) once its end date is
# this far in the past at retrieval time; publication can lag by a few days.
COMPLETE_AFTER = timedelta(days=7)

Fetcher = Callable[[str, date, date], RawResponse]


@dataclass(frozen=True)
class Chunk:
    """One request window."""

    label: str
    start: date
    end: date


@dataclass(frozen=True)
class FetchSummary:
    """What a fetch run did."""

    fetched: int
    skipped: int
    rows: int


def yearly_chunks(start: date, end: date) -> list[Chunk]:
    """Split [start, end] into calendar-year windows."""
    if end < start:
        raise ValueError(f"end {end} is before start {start}")
    return [
        Chunk(str(year), max(start, date(year, 1, 1)), min(end, date(year, 12, 31)))
        for year in range(start.year, end.year + 1)
    ]


def _raw_path(data_dir: Path, response: RawResponse, chunk: Chunk) -> Path:
    stamp = response.retrieved_at.strftime("%Y%m%dT%H%M%S%fZ")
    rel = (
        Path("raw")
        / response.source
        / response.quote
        / f"{chunk.label}__{stamp}.{response.extension}"
    )
    return data_dir / rel


def store_response(data_dir: Path, response: RawResponse, chunk: Chunk) -> ManifestEntry:
    """Write a response as a new raw file (never overwriting) and describe it."""
    path = _raw_path(data_dir, response, chunk)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        raise FileExistsError(f"refusing to overwrite immutable raw file {path}")
    path.write_bytes(response.body)
    n_rows = len(parse_raw(response.source, response.body, response.quote))
    return ManifestEntry(
        path=path.relative_to(data_dir).as_posix(),
        source=response.source,
        quote=response.quote,
        chunk=chunk.label,
        url=response.url,
        params=response.params,
        retrieved_at=response.retrieved_at,
        sha256=sha256_bytes(response.body),
        n_rows=n_rows,
        complete=chunk.end <= (response.retrieved_at - COMPLETE_AFTER).date(),
    )


def _already_complete(entries: list[ManifestEntry], source: str, quote: str, label: str) -> bool:
    return any(
        e.complete and e.source == source and e.quote == quote and e.chunk == label for e in entries
    )


def fetch_source(
    data_dir: Path,
    manifest_path: Path,
    source: str,
    fetcher: Fetcher,
    quotes: Iterable[str],
    chunks: list[Chunk],
    *,
    force: bool = False,
    pause_s: float = 0.0,
) -> FetchSummary:
    """Fetch every (quote, chunk) not already complete, saving the manifest as it goes."""
    entries = load_manifest(manifest_path)
    fetched = skipped = rows = 0
    for quote in quotes:
        for chunk in chunks:
            if not force and _already_complete(entries, source, quote, chunk.label):
                skipped += 1
                continue
            entry = store_response(data_dir, fetcher(quote, chunk.start, chunk.end), chunk)
            entries.append(entry)
            save_manifest(manifest_path, entries)
            fetched += 1
            rows += entry.n_rows
            log.info("%s %s %s: %d rows", source, quote, chunk.label, entry.n_rows)
            if pause_s:
                time.sleep(pause_s)
    return FetchSummary(fetched, skipped, rows)


def fetch_all(
    data_dir: Path,
    manifest_path: Path,
    bdi: BdiClient,
    ecb: EcbClient,
    quotes: list[str],
    start: date,
    end: date | None = None,
    *,
    force: bool = False,
    pause_s: float = 0.0,
) -> dict[str, FetchSummary]:
    """Fetch the primary (BdI) and cross-check (ECB) series."""
    chunks = yearly_chunks(start, end or datetime.now().date())
    return {
        "bdi": fetch_source(
            data_dir,
            manifest_path,
            "bdi",
            bdi.daily_time_series,
            quotes,
            chunks,
            force=force,
            pause_s=pause_s,
        ),
        "ecb": fetch_source(
            data_dir,
            manifest_path,
            "ecb",
            ecb.daily_series,
            quotes,
            chunks,
            force=force,
            pause_s=pause_s,
        ),
    }
