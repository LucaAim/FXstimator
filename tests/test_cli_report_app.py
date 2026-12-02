"""End-to-end: CLI on fixtures, report contents, chart builders and an app smoke test."""

from pathlib import Path

import pandas as pd
import pytest
from typer.testing import CliRunner

from fxcost.cli import app
from fxcost.report import to_markdown
from fxcost.settings import Settings
from tests.conftest import ROOT

runner = CliRunner()


@pytest.fixture
def env(fixture_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Settings:
    for name in (
        "data_dir",
        "config_dir",
        "reports_dir",
        "fixtures_dir",
        "demo_dir",
        "snapshot_path",
    ):
        monkeypatch.setenv(f"FXCOST_{name.upper()}", str(getattr(fixture_settings, name)))
    return fixture_settings


def test_build_validate_report_with_overrides(env: Settings) -> None:
    assert runner.invoke(app, ["build"]).exit_code == 0
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 0, result.output
    assert "PASS" in result.output and (env.reports_dir / "validation.md").exists()
    result = runner.invoke(
        app,
        [
            "report",
            "--fees",
            str(ROOT / "scenarios" / "my_bank.yaml"),
            "--set",
            "bank_card.markup_pct=2.5",
        ],
    )
    assert result.exit_code == 0, result.output
    assert "bank_card.markup_pct: 2.0 -> 2.5" in result.output
    costs = (env.reports_dir / "annual_costs.md").read_text(encoding="utf-8")
    assert "Adjusted" in costs and "Sourced" in costs
    assert (env.reports_dir / "figures" / "splitting_USD.html").exists()
    assert "random_seed" in (env.reports_dir / "summary.json").read_text(encoding="utf-8")


def test_report_rejects_bad_override(env: Settings) -> None:
    runner.invoke(app, ["build"])
    result = runner.invoke(app, ["report", "--set", "bank_card.markup_pct=50"])
    assert result.exit_code == 1 and "markup_pct must be between 0 and 10" in result.output


def test_validate_fails_on_broken_data(env: Settings) -> None:
    runner.invoke(app, ["build"])
    panel = pd.read_parquet(env.fx_rates_path)
    panel = panel[panel["quote"] != "JPY"]
    panel.to_parquet(env.fx_rates_path, index=False)
    result = runner.invoke(app, ["validate"])
    assert result.exit_code == 1 and "coverage" in result.output


def test_build_without_raw_data(
    env: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FXCOST_DATA_DIR", str(tmp_path / "empty"))
    result = runner.invoke(app, ["build"])
    assert result.exit_code == 1 and "make fetch" in result.output


def test_demo_and_snapshot(env: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = runner.invoke(app, ["demo"])
    assert result.exit_code == 0, result.output
    assert (env.demo_dir / "reports" / "forecastability.md").exists()
    monkeypatch.setenv("FXCOST_DATA_DIR", str(env.demo_dir / "data"))
    assert runner.invoke(app, ["snapshot"]).exit_code == 0
    assert env.snapshot_path.exists()


def test_markdown_table() -> None:
    text = to_markdown(pd.DataFrame({"a": [1.23456, None], "b": ["x|y", "z"]}), digits=2)
    assert "| 1.23 |" in text and "x\\|y" in text


def test_app_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    """The app runs top to bottom on the fixture sample and a shared URL reopens a scenario."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120)
    at.query_params["f.bank_card.markup_pct"] = "2.5"
    at.query_params["f.bank_card.fixed_fee_eur"] = "not-a-number"
    at.run()
    assert not at.exception, at.exception
    assert any("Adjusted" in m.value for m in at.info)
    assert any("Ignored invalid value" in w.value for w in at.warning)
    assert at.query_params["f.bank_card.markup_pct"] == "2.5"
    assert "f.bank_card.fixed_fee_eur" not in at.query_params


def test_app_mix_from_link(monkeypatch: pytest.MonkeyPatch) -> None:
    """A shared link with a mix reopens it and keeps it in the URL."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120)
    at.query_params["mix_name"] = "Half and half"
    at.query_params["mix.bank_card"] = "50"
    at.query_params["mix.fintech_standard"] = "50"
    at.run()
    assert not at.exception, at.exception
    assert any("Half and half" in m.value for m in at.markdown)
    assert at.query_params["mix.bank_card"] == "50"
    assert "mix.fintech_premium" not in at.query_params


def test_app_fresh_load_has_no_adjusted_fees(monkeypatch: pytest.MonkeyPatch) -> None:
    """With no link parameters every fee is a default: nothing may be labelled Adjusted."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.chdir(ROOT)
    at = AppTest.from_file(str(ROOT / "app" / "streamlit_app.py"), default_timeout=120)
    at.run()
    assert not at.exception, at.exception
    assert not at.info and not at.warning
    assert not any("Adjusted]" in m.value for m in at.markdown)
    assert not any("Changed" in c.value for c in at.caption)
    assert dict(at.query_params) == {}
    assert any("Not financial advice" in m.value for m in at.markdown)
