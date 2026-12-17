"""Frankfurter provider (https://frankfurter.dev). Free, no API key.

Rates are reference rates published by central banks (primarily the European
Central Bank) once per working day. They are NOT card-network or bank rates.
"""
from __future__ import annotations

from datetime import date
from decimal import Decimal, InvalidOperation

import httpx

from app.integrations.rates_base import ProviderError, ProviderRate, RateProvider


class FrankfurterProvider(RateProvider):
    name = "frankfurter"
    description = "Frankfurter reference rates (central-bank data, e.g. ECB). Published once per working day."
    url = "https://frankfurter.dev"

    def __init__(self, base_url: str, timeout: float, client: httpx.Client | None = None):
        self._base_url = base_url.rstrip("/")
        self._client = client or httpx.Client(timeout=timeout)

    def _get(self, path: str, params: dict) -> dict:
        try:
            resp = self._client.get(f"{self._base_url}{path}", params=params)
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise ProviderError(f"Frankfurter request failed: {exc}") from exc

    @staticmethod
    def _dec(value: object) -> Decimal:
        try:
            d = Decimal(str(value))
        except InvalidOperation as exc:
            raise ProviderError(f"Invalid rate value: {value!r}") from exc
        if d <= 0:
            raise ProviderError(f"Non-positive rate: {value!r}")
        return d

    def latest(self, base: str, quotes: list[str]) -> list[ProviderRate]:
        data = self._get("/latest", {"base": base, "symbols": ",".join(quotes)})
        try:
            d = date.fromisoformat(data["date"])
            rates = data["rates"]
        except (KeyError, ValueError) as exc:
            raise ProviderError("Unexpected Frankfurter payload") from exc
        return [ProviderRate(base, q, self._dec(r), d) for q, r in rates.items()]

    def history(self, base: str, quote: str, start: date, end: date) -> list[ProviderRate]:
        data = self._get(f"/{start.isoformat()}..{end.isoformat()}", {"base": base, "symbols": quote})
        try:
            series = data["rates"]
            return sorted(
                (ProviderRate(base, quote, self._dec(v[quote]), date.fromisoformat(k)) for k, v in series.items()),
                key=lambda r: r.rate_date,
            )
        except (KeyError, ValueError, TypeError) as exc:
            raise ProviderError("Unexpected Frankfurter history payload") from exc
