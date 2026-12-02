"""Pack the Streamlit app into one self-contained index.html that runs in the browser.

The page loads stlite (Streamlit on Pyodide, i.e. Python compiled to WebAssembly) from a
CDN and mounts the app's own files, embedded in the page: the same code, config, theme and
rate snapshot as the Python app, so the answers are identical. No server is needed: the page
works when double-clicked and when published with GitHub Pages.
"""

import base64
import json
from pathlib import Path

STLITE_VERSION = "1.13.0"
STLITE_URL = f"https://cdn.jsdelivr.net/npm/@stlite/browser@{STLITE_VERSION}/build"
# Pyodide ships pandas, numpy, pyarrow, pydantic and pyyaml; the others come from PyPI.
REQUIREMENTS = ("pandas", "pyarrow", "pyyaml", "pydantic", "pydantic-settings", "plotly==7.2.0")
ENTRYPOINT = "app/streamlit_app.py"
TEXT_GLOBS = (
    ".streamlit/config.toml",
    "app/*.py",
    "app/*.css",
    "src/fxcost/**/*.py",
    "config/*.yaml",
)
BINARY_FILES = ("app/data/fx_rates_snapshot.parquet",)
# The theme comes from the mounted .streamlit/config.toml; these are browser-only settings
# (no "Deploy" menu, no watching files that cannot change). stlite takes only plain values.
BROWSER_CONFIG = {"client.toolbarMode": "viewer", "server.runOnSave": False}

ICON = (
    "data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'>"
    "<text y='.9em' font-size='90'>💶</text></svg>"
)
# The page around the app: head, loading screen (in the app's style) and the stlite mount.
TEMPLATE = Path(__file__).with_name("web_template.html")


def bundle_files(root: Path) -> dict[str, dict[str, str]]:
    """Every file the app needs, keyed by its path relative to the repository root."""
    files: dict[str, dict[str, str]] = {}
    for pattern in TEXT_GLOBS:
        for path in sorted(root.glob(pattern)):
            if "__pycache__" not in path.parts:
                files[path.relative_to(root).as_posix()] = {
                    "text": path.read_text(encoding="utf-8")
                }
    for name in BINARY_FILES:
        files[name] = {"base64": base64.b64encode((root / name).read_bytes()).decode("ascii")}
    return dict(sorted(files.items()))


def build_page(root: Path) -> str:
    """The complete index.html as text (deterministic: same inputs, same bytes)."""
    bundle = {
        "entrypoint": ENTRYPOINT,
        "requirements": list(REQUIREMENTS),
        "config": BROWSER_CONFIG,
        "files": bundle_files(root),
    }
    payload = json.dumps(bundle, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    # Inside an HTML <script> block "</script>" or "<!--" would end or break it: escape every
    # "<" as <, which JSON.parse turns back into "<".
    payload = payload.replace("<", "\\u003c")
    description = (
        "What converting euros really costs: provider fees, weekend risk, timing and "
        "splitting, on official exchange rates. Runs entirely in your browser."
    )
    page = (
        TEMPLATE.read_text(encoding="utf-8")
        .replace("@@STLITE@@", STLITE_URL)
        .replace("@@DESCRIPTION@@", description)
        .replace("@@ICON@@", ICON)
    )
    head, tail = page.split("@@BUNDLE@@")
    return head + payload + tail


def write_page(root: Path, out: Path) -> int:
    """Write the page; returns its size in bytes."""
    text = build_page(root)
    out.write_text(text, encoding="utf-8", newline="\n")
    return len(text.encode("utf-8"))
