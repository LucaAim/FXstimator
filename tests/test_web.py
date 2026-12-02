"""The browser build (index.html) and the DuckDB-free data path it relies on."""

import json
import re
import sys
from pathlib import Path

import pandas as pd
import pytest

from fxcost.data.store import PRIMARY_SOURCE, read_panel
from fxcost.web import BINARY_FILES, ENTRYPOINT, build_page, write_page

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / "app" / "data" / "fx_rates_snapshot.parquet"


def _bundle(page: str) -> dict[str, object]:
    match = re.search(r'<script id="fx-bundle" type="application/json">(.*?)</script>', page, re.S)
    assert match, "bundle script block missing"
    bundle: dict[str, object] = json.loads(match.group(1))
    return bundle


def test_committed_index_html_is_up_to_date() -> None:
    """index.html must be rebuilt (`fxcost web`) whenever the app, src or config change."""
    committed = (ROOT / "index.html").read_text(encoding="utf-8")
    assert committed == build_page(ROOT), "index.html is stale: run `uv run fxcost web`"


def test_bundle_holds_everything_the_app_imports() -> None:
    files = _bundle(build_page(ROOT))["files"]
    assert isinstance(files, dict)
    for path in (
        ENTRYPOINT,
        "app/fee_editor.py",
        "app/style.css",
        ".streamlit/config.toml",
        "config/providers.yaml",
        "src/fxcost/insights.py",
        "src/fxcost/domain/mix.py",
        *BINARY_FILES,
    ):
        assert path in files, path
    assert not any("__pycache__" in path for path in files)
    assert files[ENTRYPOINT]["text"] == (ROOT / ENTRYPOINT).read_text(encoding="utf-8")


def test_bundle_cannot_break_out_of_its_script_block() -> None:
    page = build_page(ROOT)
    block = page.split('type="application/json">', 1)[1].split("</script>", 1)[0]
    assert "<" not in block
    # and the escaping round-trips: the embedded CSS still contains its "<" free text intact
    files = _bundle(page)["files"]
    assert isinstance(files, dict)
    assert files["app/style.css"]["text"] == (ROOT / "app/style.css").read_text(encoding="utf-8")


def test_build_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "a.html", tmp_path / "b.html"
    write_page(ROOT, first)
    write_page(ROOT, second)
    assert first.read_bytes() == second.read_bytes()


def test_read_panel_without_duckdb_matches(monkeypatch: pytest.MonkeyPatch) -> None:
    """In the browser there is no DuckDB: the pandas path must return the same table."""
    with_duckdb = read_panel(SNAPSHOT, PRIMARY_SOURCE)
    monkeypatch.setitem(sys.modules, "duckdb", None)  # makes `import duckdb` raise ImportError
    without = read_panel(SNAPSHOT, PRIMARY_SOURCE)
    pd.testing.assert_frame_equal(with_duckdb, without, check_dtype=False)
    assert len(without) > 0


def test_page_template_is_fully_filled() -> None:
    """Every @@PLACEHOLDER@@ is replaced, and the loading screen is there."""
    page = build_page(ROOT)
    shell = page.split('<script id="fx-bundle"', 1)[0]
    assert "@@" not in shell
    assert 'id="fx-loader"' in shell and 'id="fx-status"' in shell
    assert page.count('<script id="fx-bundle"') == 1
