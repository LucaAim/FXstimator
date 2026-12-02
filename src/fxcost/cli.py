"""Typer CLI: fetch / build / validate / report / demo / snapshot / web."""

import logging
import shutil
from datetime import date, datetime
from pathlib import Path
from typing import Annotated

import typer

from fxcost.config_loader import load_currencies, load_fee_overrides, load_personas, load_providers
from fxcost.data.build import build as run_build
from fxcost.data.build import write_parquet
from fxcost.data.clients import BdiClient, EcbClient
from fxcost.data.fetch import fetch_all
from fxcost.data.store import PRIMARY_SOURCE, read_panel
from fxcost.data.validate import ValidationReport, validate_panel
from fxcost.domain.fees import (
    Overrides,
    apply_overrides,
    diff,
    merge_overrides,
    parse_set_expressions,
)
from fxcost.errors import FxCostError
from fxcost.report import build_report, validation_markdown, write_report
from fxcost.settings import Settings, get_settings
from fxcost.web import write_page

app = typer.Typer(add_completion=False, help=__doc__, no_args_is_help=True)
log = logging.getLogger("fxcost")


@app.callback()
def _setup(verbose: Annotated[bool, typer.Option("--verbose", "-v")] = False) -> None:
    """Configure logging once for every command."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def _fail(exc: Exception) -> typer.Exit:
    typer.secho(f"error: {exc}", fg=typer.colors.RED, err=True)
    return typer.Exit(code=1)


@app.command()
def fetch(
    start: Annotated[str | None, typer.Option(help="First date, YYYY-MM-DD.")] = None,
    end: Annotated[str | None, typer.Option(help="Last date, default today.")] = None,
    currencies: Annotated[str | None, typer.Option(help="Comma-separated quotes.")] = None,
    force: Annotated[bool, typer.Option(help="Re-fetch chunks already complete.")] = False,
) -> None:
    """Download BdI (primary) and ECB (cross-check) rates into data/raw, one file per year."""
    settings = get_settings()
    cfg = load_currencies(settings.config_dir)
    quotes = currencies.split(",") if currencies else cfg.quotes
    first = date.fromisoformat(start) if start else cfg.start_date
    last = date.fromisoformat(end) if end else datetime.now().date()
    bdi, ecb = (
        BdiClient(
            settings.bdi_base_url,
            timeout_s=settings.http_timeout_s,
            max_attempts=settings.http_max_attempts,
        ),
        EcbClient(
            settings.ecb_base_url,
            timeout_s=settings.http_timeout_s,
            max_attempts=settings.http_max_attempts,
        ),
    )
    try:
        summary = fetch_all(
            settings.data_dir,
            settings.manifest_path,
            bdi,
            ecb,
            quotes,
            first,
            last,
            force=force,
            pause_s=settings.http_pause_s,
        )
    except FxCostError as exc:
        raise _fail(exc) from exc
    finally:
        bdi.close()
        ecb.close()
    for source, s in summary.items():
        typer.echo(f"{source}: fetched {s.fetched} chunks ({s.rows} rows), skipped {s.skipped}")


def _build(settings: Settings) -> None:
    quotes = load_currencies(settings.config_dir).quotes
    try:
        result = run_build(
            settings.data_dir, settings.manifest_path, quotes, settings.anomaly_abs_log_ret
        )
    except FxCostError as exc:
        raise _fail(exc) from exc
    typer.echo(
        f"built {result.fx_rates_path}: {result.rows_by_source} rows, "
        f"{result.anomalies} anomalies flagged"
    )


@app.command()
def build() -> None:
    """raw -> interim -> processed (pure, idempotent)."""
    _build(get_settings())


def _validate(settings: Settings) -> ValidationReport:
    quotes = load_currencies(settings.config_dir).quotes
    panel = read_panel(settings.fx_rates_path)
    result = validate_panel(
        panel,
        quotes,
        anomaly_threshold=settings.anomaly_abs_log_ret,
        rel_tol=settings.reconciliation_rel_tol,
        min_share=settings.reconciliation_min_share,
    )
    settings.reports_dir.mkdir(parents=True, exist_ok=True)
    (settings.reports_dir / "validation.md").write_text(
        validation_markdown(result), encoding="utf-8"
    )
    for check in result.checks:
        mark = (
            typer.style("PASS", fg=typer.colors.GREEN)
            if check.passed
            else typer.style("FAIL", fg=typer.colors.RED)
        )
        typer.echo(f"[{mark}] {check.name}: {check.detail}")
    if not result.passed:
        names = ", ".join(c.name for c in result.failures())
        typer.secho(f"validation failed: {names}", fg=typer.colors.RED, err=True)
        raise typer.Exit(code=1)
    return result


@app.command()
def validate() -> None:
    """Schema, uniqueness, plausibility, ECB reconciliation, coverage. Exits 1 on failure."""
    _validate(get_settings())


def _overrides(fees: Path | None, set_: list[str]) -> Overrides:
    from_file = load_fee_overrides(fees) if fees else {}
    return merge_overrides(from_file, parse_set_expressions(set_))


def _report(settings: Settings, fees: Path | None = None, set_: list[str] | None = None) -> None:
    try:
        defaults = load_providers(settings.config_dir)
        current = apply_overrides(defaults, _overrides(fees, set_ or []))
        personas = load_personas(settings.config_dir)
    except (FxCostError, ValueError) as exc:
        raise _fail(exc) from exc
    changes = diff(defaults, current)
    panel = read_panel(settings.fx_rates_path, source=PRIMARY_SOURCE)
    report = build_report(panel, current, personas, changes, settings)
    paths = write_report(report, settings.reports_dir)
    typer.echo(f"wrote {len(paths)} files to {settings.reports_dir}")
    if changes:
        typer.secho("Adjusted fees (sourced default -> current):", fg=typer.colors.YELLOW)
        for c in changes:
            typer.echo(f"  {c.provider}.{c.field}: {c.default} -> {c.current}")
    for sentence in report.sentences.values():
        typer.echo(f"- {sentence}")


@app.command()
def report(
    fees: Annotated[Path | None, typer.Option(help="YAML file of fee overrides.")] = None,
    set_: Annotated[
        list[str] | None, typer.Option("--set", help="Override one fee: provider.field=value.")
    ] = None,
) -> None:
    """Write tables, figures and summary.json used by the docs and memo."""
    _report(get_settings(), fees, set_)


@app.command()
def demo() -> None:
    """build/validate/report on the committed fixtures in .demo/, no network."""
    settings = get_settings()
    demo_dir = settings.demo_dir
    if demo_dir.exists():
        shutil.rmtree(demo_dir)
    shutil.copytree(settings.fixtures_dir, demo_dir / "data")
    demo_settings = settings.model_copy(
        update={"data_dir": demo_dir / "data", "reports_dir": demo_dir / "reports"}
    )
    _build(demo_settings)
    _validate(demo_settings)
    _report(demo_settings)
    typer.secho(f"demo OK: see {demo_dir / 'reports'}", fg=typer.colors.GREEN)


@app.command()
def snapshot() -> None:
    """Copy the primary-source rates into the compact file the deployed app ships with."""
    settings = get_settings()
    panel = read_panel(settings.fx_rates_path, source=PRIMARY_SOURCE)
    write_parquet(panel, settings.snapshot_path)
    typer.echo(f"wrote {len(panel)} rows to {settings.snapshot_path}")


@app.command()
def web(
    out: Annotated[Path, typer.Option(help="Where to write the page.")] = Path("index.html"),
) -> None:
    """Pack the app into one index.html that runs in the browser (stlite), no server."""
    root = Path(__file__).resolve().parents[2]
    size = write_page(root, out)
    typer.echo(f"wrote {out} ({size / 1024:.0f} KB): open it, or publish it with GitHub Pages")


if __name__ == "__main__":  # pragma: no cover
    app()
