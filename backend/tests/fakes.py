"""Deterministic fake rate provider with failure injection."""
from datetime import date, timedelta
from decimal import Decimal

from app.integrations.rates_base import ProviderError, ProviderRate, RateProvider

# INR per unit
INR_PER = {"USD": Decimal("85.00"), "EUR": Decimal("92.00"), "GBP": Decimal("108.00"), "JPY": Decimal("0.57"),
           "AUD": Decimal("55.00"), "CAD": Decimal("61.00"), "SGD": Decimal("63.00"), "CHF": Decimal("96.00"),
           "INR": Decimal("1")}


class FakeRateProvider(RateProvider):
    name = "fake"
    is_demo = False
    description = "test provider"

    def __init__(self):
        self.fail = False
        self.calls = 0
        self.overrides: dict[tuple[str, str], Decimal] = {}

    def _rate(self, b: str, q: str) -> Decimal | None:
        if (b, q) in self.overrides:
            return self.overrides[(b, q)]
        if b in INR_PER and q in INR_PER:
            return (INR_PER[b] / INR_PER[q]).quantize(Decimal("0.00000001"))
        return None

    def latest(self, base, quotes):
        self.calls += 1
        if self.fail:
            raise ProviderError("simulated outage")
        out = []
        for q in quotes:
            r = self._rate(base, q)
            if r:
                out.append(ProviderRate(base, q, r, date.today()))
        return out

    def history(self, base, quote, start, end):
        self.calls += 1
        if self.fail:
            raise ProviderError("simulated outage")
        r = self._rate(base, quote)
        if r is None:
            return []
        out, d, i = [], start, 0
        while d <= end:
            if d.weekday() < 5:
                out.append(ProviderRate(base, quote, r * (Decimal(1) + Decimal(i) / 1000), d))
                i += 1
            d += timedelta(days=1)
        return out
