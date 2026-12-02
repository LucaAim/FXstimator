"""HTTP clients for Banca d'Italia and the ECB. The only module that touches the network."""

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime

import httpx
from tenacity import (
    RetryError,
    Retrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from fxcost.errors import SourceUnavailableError

log = logging.getLogger(__name__)

RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
HTTP_NOT_FOUND = 404
BDI_PATH = "/dailyTimeSeries"
ECB_BASE = "EUR"


class _RetryableStatusError(Exception):
    """A response status worth retrying."""


@dataclass(frozen=True)
class RawResponse:
    """Exactly what a source returned, plus how it was requested."""

    source: str
    quote: str
    url: str
    params: dict[str, str]
    body: bytes
    retrieved_at: datetime
    extension: str


class _Client:
    """Shared GET with retries and exponential backoff."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 60.0,
        max_attempts: int = 5,
        backoff_s: float = 1.0,
        http: httpx.Client | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._max_attempts = max_attempts
        self._backoff_s = backoff_s
        self._http = http or httpx.Client(timeout=timeout_s, follow_redirects=True)

    def close(self) -> None:
        """Release the connection pool."""
        self._http.close()

    def _get_once(
        self, url: str, params: dict[str, str], headers: dict[str, str]
    ) -> httpx.Response:
        response = self._http.get(url, params=params, headers=headers)
        if response.status_code in RETRYABLE_STATUS:
            raise _RetryableStatusError(f"HTTP {response.status_code} from {response.url}")
        return response

    def _get(self, url: str, params: dict[str, str], headers: dict[str, str]) -> httpx.Response:
        retrying = Retrying(
            stop=stop_after_attempt(self._max_attempts),
            wait=wait_exponential(multiplier=self._backoff_s, max=30),
            retry=retry_if_exception_type((httpx.TransportError, _RetryableStatusError)),
            reraise=False,
        )
        try:
            return retrying(self._get_once, url, params, headers)
        except RetryError as exc:
            cause = exc.last_attempt.exception()
            raise SourceUnavailableError(
                f"{url} failed after {self._max_attempts} attempts ({cause}). "
                "The service may be down; try again later or run `make demo` to work offline."
            ) from exc


class BdiClient(_Client):
    """Banca d'Italia exchange-rate REST API v1.0 (`dailyTimeSeries`)."""

    source = "bdi"

    def daily_time_series(self, quote: str, start: date, end: date) -> RawResponse:
        """Daily reference rates for `quote` against EUR (quote units per 1 EUR)."""
        # In this API `baseCurrencyIsoCode` is the foreign currency and
        # `currencyIsoCode` is the reference currency (EUR), per the operating instructions.
        params = {
            "startDate": start.isoformat(),
            "endDate": end.isoformat(),
            "baseCurrencyIsoCode": quote,
            "currencyIsoCode": ECB_BASE,
            "lang": "en",
        }
        url = f"{self._base_url}{BDI_PATH}"
        response = self._get(url, params, {"Accept": "application/json"})
        if response.status_code != httpx.codes.OK:
            raise SourceUnavailableError(
                f"Banca d'Italia returned HTTP {response.status_code} for {quote} "
                f"{start}..{end}: {response.text[:200]}"
            )
        return RawResponse(
            self.source, quote, url, params, response.content, datetime.now(UTC), "json"
        )


class EcbClient(_Client):
    """ECB Data Portal, dataset EXR (daily reference rates)."""

    source = "ecb"

    def daily_series(self, quote: str, start: date, end: date) -> RawResponse:
        """Daily reference rates as CSV; an empty body when the period has no data."""
        url = f"{self._base_url}/D.{quote}.{ECB_BASE}.SP00.A"
        params = {
            "format": "csvdata",
            "startPeriod": start.isoformat(),
            "endPeriod": end.isoformat(),
        }
        response = self._get(url, params, {"Accept": "text/csv"})
        if response.status_code == HTTP_NOT_FOUND:
            body = b""
        elif response.status_code == httpx.codes.OK:
            body = response.content
        else:
            raise SourceUnavailableError(
                f"ECB returned HTTP {response.status_code} for {quote} {start}..{end}: "
                f"{response.text[:200]}"
            )
        return RawResponse(self.source, quote, url, params, body, datetime.now(UTC), "csv")
