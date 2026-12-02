.PHONY: setup fetch build validate report app test lint all demo snapshot web

setup:
	uv sync && uv run pre-commit install

fetch:
	uv run fxcost fetch --start 1999-01-04 --currencies USD,GBP,CHF,JPY

build:
	uv run fxcost build

validate:
	uv run fxcost validate

# writes figures + tables used by docs/memo.md
# fee overrides (both optional, can be combined; --set wins over --fees):
#   uv run fxcost report --fees scenarios/my_bank.yaml
#   uv run fxcost report --set bank_card.markup_pct=2.5 --set fintech_standard.weekend_surcharge_pct=0
report:
	uv run fxcost report

app:
	uv run streamlit run app/streamlit_app.py

test:
	uv run pytest --cov=fxcost --cov-report=term-missing --cov-report=xml

lint:
	uv run ruff check . && uv run ruff format --check . && uv run mypy src

all: fetch build validate report

# build/validate/report on tests/fixtures only, no network
demo:
	uv run fxcost demo

# refresh the compact dataset the deployed app ships with (see ADR 0006)
snapshot:
	uv run fxcost snapshot

# pack the app into index.html, which runs in the browser with no server (stlite);
# rerun after changing app/, src/ or config/ (a test fails while index.html is stale)
web:
	uv run fxcost web
