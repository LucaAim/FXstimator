"""Clients (recorded responses, no live calls), fetch, ingest and build idempotency."""

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pandas as pd
import pytest

from fxcost.data.build import build, build_interim, merge_sources
from fxcost.data.clients import BdiClient, EcbClient, RawResponse
from fxcost.data.fetch import fetch_all, fetch_source, store_response, yearly_chunks
from fxcost.data.ingest import ingest_source, parse_bdi, parse_ecb, parse_raw
from fxcost.data.manifest import latest_per_chunk, load_manifest, save_manifest, sha256_bytes
from fxcost.errors import DataValidationError, SourceUnavailableError
from tests.conftest import FIXTURES

QUOTES = ["USD", "GBP", "CHF", "JPY"]


def recorded(source: str, quote: str, year: str = "2020") -> bytes:
    entries = load_manifest(FIXTURES / "data" / "manifest.json")
    entry = next(e for e in entries if e.source == source and e.quote == quote and e.chunk == year)
    return (FIXTURES / "data" / entry.path).read_bytes()


def mock_client(handler: httpx.MockTransport) -> httpx.Client:
    return httpx.Client(transport=handler)


# --- clients -----------------------------------------------------------------


def test_bdi_client_parses_recorded_response() -> None:
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen.update(dict(request.url.params))
        return httpx.Response(200, content=recorded("bdi", "USD"))

    client = BdiClient("https://bdi.test/rest/v1.0", http=mock_client(httpx.MockTransport(handler)))
    resp = client.daily_time_series("USD", date(2020, 1, 1), date(2020, 12, 31))
    assert seen["baseCurrencyIsoCode"] == "USD" and seen["currencyIsoCode"] == "EUR"
    frame = parse_raw("bdi", resp.body, "USD")
    assert len(frame) > 250 and frame["rate"].between(1.0, 1.3).all()
    client.close()


def test_ecb_client_handles_404_as_empty() -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(404, text="No results"))
    client = EcbClient("https://ecb.test", http=mock_client(transport))
    resp = client.daily_series("USD", date(1990, 1, 1), date(1990, 12, 31))
    assert resp.body == b"" and parse_ecb(resp.body, "USD").empty


def test_retries_then_succeeds() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=recorded("ecb", "GBP"))

    client = EcbClient(
        "https://ecb.test", backoff_s=0, http=mock_client(httpx.MockTransport(handler))
    )
    resp = client.daily_series("GBP", date(2020, 1, 1), date(2020, 12, 31))
    assert calls["n"] == 3 and len(parse_ecb(resp.body, "GBP")) > 250


def test_gives_up_with_actionable_error() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom")

    client = BdiClient(
        "https://bdi.test",
        max_attempts=2,
        backoff_s=0,
        http=mock_client(httpx.MockTransport(handler)),
    )
    with pytest.raises(SourceUnavailableError, match=r"failed after 2 attempts.*make demo"):
        client.daily_time_series("USD", date(2020, 1, 1), date(2020, 1, 31))


@pytest.mark.parametrize("cls", [BdiClient, EcbClient])
def test_non_retryable_error_status(cls: type) -> None:
    transport = httpx.MockTransport(lambda r: httpx.Response(400, text="bad"))
    client = cls("https://x.test", http=mock_client(transport))
    fetch = client.daily_time_series if cls is BdiClient else client.daily_series
    with pytest.raises(SourceUnavailableError, match="HTTP 400"):
        fetch("USD", date(2020, 1, 1), date(2020, 1, 31))


# --- parsing -----------------------------------------------------------------


def test_bdi_inverted_convention_is_normalised() -> None:
    body = json.dumps(
        {
            "resultsInfo": {"isoCode": "USD"},
            "rates": [
                {
                    "referenceDate": "2020-01-02",
                    "avgRate": "0.8",
                    "exchangeConvention": "Euro amount for 1 unit of foreign currency",
                }
            ],
        }
    ).encode()
    assert parse_bdi(body, "USD")["rate"].iloc[0] == pytest.approx(1.25)


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        (
            {
                "resultsInfo": {"isoCode": "GBP"},
                "rates": [{"referenceDate": "2020-01-02", "avgRate": "1"}],
            },
            "asked",
        ),
        (
            {
                "rates": [
                    {
                        "referenceDate": "2020-01-02",
                        "avgRate": "1",
                        "exchangeConvention": "Dollar amount for 1 Yen",
                    }
                ]
            },
            "unrecognised",
        ),
    ],
)
def test_bdi_bad_payloads(payload: dict, message: str) -> None:  # type: ignore[type-arg]
    with pytest.raises(DataValidationError, match=message):
        parse_bdi(json.dumps(payload).encode(), "USD")


def test_empty_and_unknown_source() -> None:
    assert parse_bdi(b'{"rates": []}', "USD").empty
    with pytest.raises(DataValidationError, match="unknown source"):
        parse_raw("nope", b"", "USD")


# --- fetch & manifest ----------------------------------------------------------


def test_yearly_chunks() -> None:
    chunks = yearly_chunks(date(1999, 1, 4), date(2001, 3, 1))
    assert [c.label for c in chunks] == ["1999", "2000", "2001"]
    assert chunks[0].start == date(1999, 1, 4) and chunks[-1].end == date(2001, 3, 1)
    with pytest.raises(ValueError, match="before"):
        yearly_chunks(date(2001, 1, 1), date(2000, 1, 1))


def _fake_fetcher(source: str) -> object:
    def fetch(quote: str, start: date, end: date) -> RawResponse:
        return RawResponse(
            source,
            quote,
            "https://x.test",
            {"q": quote},
            recorded(source, quote),
            datetime.now(UTC),
            "json" if source == "bdi" else "csv",
        )

    return fetch


def test_fetch_skips_complete_chunks(tmp_path: Path) -> None:
    manifest = tmp_path / "manifest.json"
    chunks = yearly_chunks(date(2020, 1, 1), date(2020, 12, 31))
    first = fetch_source(tmp_path, manifest, "bdi", _fake_fetcher("bdi"), ["USD"], chunks)  # type: ignore[arg-type]
    again = fetch_source(tmp_path, manifest, "bdi", _fake_fetcher("bdi"), ["USD"], chunks)  # type: ignore[arg-type]
    forced = fetch_source(
        tmp_path, manifest, "bdi", _fake_fetcher("bdi"), ["USD"], chunks, force=True
    )  # type: ignore[arg-type]
    assert (first.fetched, again.fetched, again.skipped, forced.fetched) == (1, 0, 1, 1)
    entries = load_manifest(manifest)
    assert len(entries) == 2  # raw files are added, never replaced
    assert len(latest_per_chunk(entries, "bdi")) == 1
    assert all(sha256_bytes((tmp_path / e.path).read_bytes()) == e.sha256 for e in entries)


def test_fetch_all_with_mock_transport(tmp_path: Path) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "bdi" in request.url.host:
            return httpx.Response(
                200, content=recorded("bdi", request.url.params["baseCurrencyIsoCode"])
            )
        return httpx.Response(200, content=recorded("ecb", request.url.path.split(".")[1]))

    http = mock_client(httpx.MockTransport(handler))
    summary = fetch_all(
        tmp_path,
        tmp_path / "manifest.json",
        BdiClient("https://bdi.test", http=http),
        EcbClient("https://ecb.test", http=http),
        ["USD", "GBP"],
        date(2020, 1, 1),
        date(2020, 12, 31),
    )
    assert summary["bdi"].fetched == 2 and summary["ecb"].rows > 500


def test_store_refuses_overwrite(tmp_path: Path) -> None:
    resp = RawResponse(
        "bdi", "USD", "u", {}, recorded("bdi", "USD"), datetime(2026, 1, 1, tzinfo=UTC), "json"
    )
    chunk = yearly_chunks(date(2020, 1, 1), date(2020, 12, 31))[0]
    store_response(tmp_path, resp, chunk)
    with pytest.raises(FileExistsError):
        store_response(tmp_path, resp, chunk)


def test_manifest_round_trip(tmp_path: Path) -> None:
    entries = load_manifest(FIXTURES / "data" / "manifest.json")
    save_manifest(tmp_path / "m.json", entries)
    assert load_manifest(tmp_path / "m.json") == sorted(entries, key=lambda e: e.path)
    assert load_manifest(tmp_path / "missing.json") == []


# --- ingest & build ------------------------------------------------------------


def test_ingest_detects_edited_raw_file(fixture_data_dir: Path) -> None:
    entries = load_manifest(fixture_data_dir / "manifest.json")
    target = fixture_data_dir / latest_per_chunk(entries, "bdi")[0].path
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(DataValidationError, match="does not match its manifest hash"):
        ingest_source(fixture_data_dir, entries, "bdi")


def test_build_is_idempotent(fixture_data_dir: Path) -> None:
    manifest = fixture_data_dir / "manifest.json"
    first = build(fixture_data_dir, manifest, QUOTES, 0.10)
    hash_1 = sha256_bytes(first.fx_rates_path.read_bytes())
    second = build(fixture_data_dir, manifest, QUOTES, 0.10)
    assert sha256_bytes(second.fx_rates_path.read_bytes()) == hash_1
    panel = pd.read_parquet(first.fx_rates_path)
    assert set(panel["source"]) == {"bdi", "ecb"} and set(panel["quote"]) == set(QUOTES)
    assert (fixture_data_dir / "interim" / "bdi.parquet").exists()


def test_build_without_data_fails_clearly(tmp_path: Path) -> None:
    with pytest.raises(DataValidationError, match="make fetch"):
        build_interim(tmp_path, tmp_path / "manifest.json")
    with pytest.raises(DataValidationError, match="empty"):
        merge_sources({"bdi": pd.DataFrame()}, QUOTES)


def test_build_rejects_schema_violations(fixture_data_dir: Path) -> None:
    frames = build_interim(fixture_data_dir, fixture_data_dir / "manifest.json")
    frames["bdi"].loc[0, "rate"] = -1.0
    with pytest.raises(DataValidationError, match="schema"):
        merge_sources(frames, QUOTES)
