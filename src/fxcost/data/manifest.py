"""Provenance record for every raw file: URL, params, retrieval time, hash, row count."""

import hashlib
import json
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, TypeAdapter


class ManifestEntry(BaseModel):
    """One raw file and how it was obtained."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    path: str  # relative to the data dir, POSIX separators
    source: str
    quote: str
    chunk: str
    url: str
    params: dict[str, str]
    retrieved_at: datetime
    sha256: str
    n_rows: int
    complete: bool


_ENTRIES = TypeAdapter(list[ManifestEntry])


def sha256_bytes(payload: bytes) -> str:
    """Hex SHA-256 of a byte string."""
    return hashlib.sha256(payload).hexdigest()


def load_manifest(path: Path) -> list[ManifestEntry]:
    """Read the manifest, or an empty list if it doesn't exist yet."""
    if not path.exists():
        return []
    return _ENTRIES.validate_json(path.read_bytes())


def save_manifest(path: Path, entries: list[ManifestEntry]) -> None:
    """Write the manifest sorted by path so diffs stay readable."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(entries, key=lambda e: e.path)
    payload = [e.model_dump(mode="json") for e in ordered]
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def latest_per_chunk(entries: list[ManifestEntry], source: str) -> list[ManifestEntry]:
    """The most recent raw file for each (quote, chunk) of one source."""
    best: dict[tuple[str, str], ManifestEntry] = {}
    for entry in entries:
        if entry.source != source:
            continue
        key = (entry.quote, entry.chunk)
        if key not in best or entry.retrieved_at > best[key].retrieved_at:
            best[key] = entry
    return [best[k] for k in sorted(best)]
