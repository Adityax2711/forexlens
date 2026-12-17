"""ExchangeRate-API provider (https://www.exchangerate-api.com). Requires an API key.

Historical endpoints are only available on paid plans, so `history` reports
that it is unsupported and the service falls back to stored data.
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

import httpx

from app.integrations.rates_base import ProviderError, ProviderNotSupported, ProviderRate, RateProvider


class ExchangeRateApiProvider(RateProvider):
    name = "exchangerate_api"
    description = "ExchangeRate-API (requires API key). Reference rates updated daily on the free plan."
    url = "https://www.exchangerate-api.com"

    def __init__(self, api_key: str | None, timeout: float, client: httpx.Client | None = None):
        if not api_key:
            raise ProviderError("EXCHANGERATE_API_KEY is not configured")
        self._key = api_key
        self._client = client or httpx.Client(timeout=timeout)

    def latest(self, base: str, quotes: list[str]) -> list[ProviderRate]:
        url = f"https://v6.exchangerate-api.com/v6/{self._key}/latest/{base}"
        try:
            resp = self._client.get(url)
            resp.raise_for_status()
            data = resp.json()
            if data.get("result") != "success":
                raise ProviderError(f"ExchangeRate-API error: {data.get('error-type', 'unknown')}")
            updated = datetime.fromtimestamp(int(data["time_last_update_unix"]), tz=timezone.utc).date()
            conv = data["conversion_rates"]
            return [ProviderRate(base, q, Decimal(str(conv[q])), updated) for q in quotes if q in conv]
        except (httpx.HTTPError, ValueError, KeyError, InvalidOperation) as exc:
            # Never include the URL (it contains the key) in the error text.
            raise ProviderError(f"ExchangeRate-API request failed: {type(exc).__name__}") from exc

    def history(self, base: str, quote: str, start: date, end: date) -> list[ProviderRate]:
        raise ProviderNotSupported("ExchangeRate-API history requires a paid plan")
