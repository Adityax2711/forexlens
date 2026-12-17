"""DEMO exchange-rate provider. Deterministic synthetic data, NOT real market rates.

Only used when explicitly configured (RATE_PROVIDER=demo) or when
ALLOW_DEMO_RATE_FALLBACK=true. Everything it returns is flagged `is_demo`.
"""
from __future__ import annotations

import math
from datetime import date, timedelta
from decimal import Decimal

from app.integrations.rates_base import ProviderRate, RateProvider

# Illustrative anchors in INR per 1 unit. Not market data.
_DEMO_INR = {
    "USD": Decimal("85.00"), "EUR": Decimal("92.00"), "GBP": Decimal("108.00"), "JPY": Decimal("0.57"),
    "AUD": Decimal("55.00"), "CAD": Decimal("61.00"), "SGD": Decimal("63.00"), "CHF": Decimal("96.00"),
    "CNY": Decimal("11.80"), "HKD": Decimal("10.90"), "NZD": Decimal("50.00"), "THB": Decimal("2.45"),
    "INR": Decimal("1"),
}


def _inr_value(code: str, day: date) -> Decimal | None:
    anchor = _DEMO_INR.get(code)
    if anchor is None:
        return None
    wave = math.sin(day.toordinal() / 9.0 + sum(map(ord, code))) * 0.012
    return anchor * Decimal(str(round(1 + wave, 6)))


class DemoRateProvider(RateProvider):
    name = "demo"
    is_demo = True
    description = "DEMO synthetic rates for offline development. Not real market data."

    def latest(self, base: str, quotes: list[str]) -> list[ProviderRate]:
        today = date.today()
        out = []
        b = _inr_value(base, today)
        for q in quotes:
            v = _inr_value(q, today)
            if b and v:
                out.append(ProviderRate(base, q, (b / v).quantize(Decimal("0.00000001")), today))
        return out

    def history(self, base: str, quote: str, start: date, end: date) -> list[ProviderRate]:
        out, d = [], start
        while d <= end:
            if d.weekday() < 5:
                b, q = _inr_value(base, d), _inr_value(quote, d)
                if b and q:
                    out.append(ProviderRate(base, quote, (b / q).quantize(Decimal("0.00000001")), d))
            d += timedelta(days=1)
        return out
