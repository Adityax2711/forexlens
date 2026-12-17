"""Reference-rate service: provider selection, caching, persistence, graceful failure.

Principles
  * Never fabricate a live rate. If live providers fail we serve the last
    stored real rate flagged `is_stale`, or (only when explicitly enabled)
    a clearly-labelled demo rate, or raise ProviderUnavailableError.
  * Rates here are *reference* rates, not card-network or settlement rates.
"""
from __future__ import annotations

import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.cache import get_cache
from app.core.config import Settings, get_settings
from app.core.errors import ProviderUnavailableError
from app.database.session import utcnow
from app.integrations.demo_rates import DemoRateProvider
from app.integrations.exchangerate_api import ExchangeRateApiProvider
from app.integrations.frankfurter import FrankfurterProvider
from app.integrations.rates_base import ProviderError, RateProvider
from app.models import ExchangeRate, HistoricalRate

log = logging.getLogger(__name__)

REFERENCE_NOTE = (
    "Reference (mid-market) rate from a data provider. It is not the rate your bank or card "
    "network will apply and is not guaranteed for any transaction."
)


@dataclass
class RateQuote:
    base: str
    quote: str
    rate: Decimal
    rate_date: date
    fetched_at: datetime
    provider: str
    is_demo: bool = False
    is_stale: bool = False
    stale_reason: str | None = None


@dataclass
class HistoryPoint:
    date: date
    rate: Decimal


@dataclass
class HistoryResult:
    base: str
    quote: str
    points: list[HistoryPoint]
    provider: str
    is_demo: bool
    is_stale: bool
    fetched_at: datetime


def build_provider(settings: Settings) -> RateProvider:
    name = settings.rate_provider.lower()
    if name == "demo":
        return DemoRateProvider()
    if name == "exchangerate_api":
        return ExchangeRateApiProvider(settings.exchangerate_api_key, settings.http_timeout_seconds)
    return FrankfurterProvider(settings.frankfurter_base_url, settings.http_timeout_seconds)


_provider_singleton: RateProvider | None = None


def get_rate_provider() -> RateProvider:
    global _provider_singleton
    if _provider_singleton is None:
        _provider_singleton = build_provider(get_settings())
    return _provider_singleton


def set_rate_provider(provider: RateProvider | None) -> None:
    """Test hook / runtime swap."""
    global _provider_singleton
    _provider_singleton = provider


def _dec_json(q: RateQuote) -> dict:
    d = asdict(q)
    d["rate"] = str(q.rate)
    d["rate_date"] = q.rate_date.isoformat()
    d["fetched_at"] = q.fetched_at.isoformat()
    return d


def _from_json(d: dict) -> RateQuote:
    return RateQuote(
        base=d["base"], quote=d["quote"], rate=Decimal(d["rate"]), rate_date=date.fromisoformat(d["rate_date"]),
        fetched_at=datetime.fromisoformat(d["fetched_at"]), provider=d["provider"], is_demo=d["is_demo"],
        is_stale=d["is_stale"], stale_reason=d.get("stale_reason"),
    )


class ForexService:
    def __init__(self, db: Session, provider: RateProvider | None = None, settings: Settings | None = None):
        self.db = db
        self.settings = settings or get_settings()
        self.provider = provider or get_rate_provider()
        self.cache = get_cache()

    # ------------------------------------------------------------------ latest
    def get_rate(self, base: str, quote: str) -> RateQuote:
        base, quote = base.upper(), quote.upper()
        if base == quote:
            now = utcnow()
            return RateQuote(base, quote, Decimal("1"), now.date(), now, "identity")

        key = f"rate:{self.provider.name}:{base}:{quote}"
        cached = self.cache.get(key)
        if cached:
            return self._flag_age(_from_json(cached))

        try:
            pr = next((r for r in self.provider.latest(base, [quote]) if r.quote == quote), None)
            if pr is None:
                raise ProviderError(f"{self.provider.name} has no rate for {base}/{quote}")
            fetched = utcnow()
            self._store_latest(pr.base, pr.quote, pr.rate, pr.rate_date, fetched)
            q = RateQuote(base, quote, pr.rate, pr.rate_date, fetched, self.provider.name, self.provider.is_demo)
            self.cache.set(key, _dec_json(q), self.settings.rate_cache_ttl_seconds)
            return self._flag_age(q)
        except ProviderError as exc:
            log.warning("Rate provider failure for %s/%s: %s", base, quote, exc)
            return self._fallback(base, quote, str(exc))

    def get_rates(self, pairs: list[tuple[str, str]]) -> tuple[list[RateQuote], list[dict]]:
        """Fetch many pairs concurrently. Returns (quotes, errors); partial failures do not abort.

        Network calls run in worker threads; every DB read/write stays on the request thread.
        """

        def live(p: tuple[str, str]):
            base, quote = p[0].upper(), p[1].upper()
            if base == quote:
                now = utcnow()
                return RateQuote(base, quote, Decimal("1"), now.date(), now, "identity")
            cached = self.cache.get(f"rate:{self.provider.name}:{base}:{quote}")
            if cached:
                return _from_json(cached)
            try:
                pr = next((r for r in self.provider.latest(base, [quote]) if r.quote == quote), None)
                if pr is None:
                    return ProviderError(f"{self.provider.name} has no rate for {base}/{quote}")
                return RateQuote(base, quote, pr.rate, pr.rate_date, utcnow(), self.provider.name, self.provider.is_demo)
            except ProviderError as exc:
                return exc

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(live, pairs))

        quotes: list[RateQuote] = []
        errors: list[dict] = []
        for (base, quote), res in zip(pairs, results):
            if isinstance(res, RateQuote):
                key = f"rate:{self.provider.name}:{res.base}:{res.quote}"
                if res.provider == self.provider.name and res.base != res.quote and not self.cache.get(key):
                    self._store_latest(res.base, res.quote, res.rate, res.rate_date, res.fetched_at)
                    self.cache.set(key, _dec_json(res), self.settings.rate_cache_ttl_seconds)
                quotes.append(self._flag_age(res))
                continue
            log.warning("Rate provider failure for %s/%s: %s", base, quote, res)
            try:
                quotes.append(self._fallback(base.upper(), quote.upper(), str(res)))
            except ProviderUnavailableError as exc:
                errors.append({"pair": f"{base.upper()}/{quote.upper()}", "message": exc.message})
        return quotes, errors
    def _flag_age(self, q: RateQuote) -> RateQuote:
        age = datetime.now(timezone.utc).date() - q.rate_date
        if age > timedelta(hours=self.settings.rate_stale_after_hours) and not q.is_stale and not q.is_demo:
            q.is_stale = True
            q.stale_reason = f"Latest published reference rate is dated {q.rate_date.isoformat()}."
        return q

    def _store_latest(self, base: str, quote: str, rate: Decimal, rate_date: date, fetched: datetime) -> None:
        row = self.db.scalar(
            select(ExchangeRate).where(
                ExchangeRate.base == base, ExchangeRate.quote == quote, ExchangeRate.provider == self.provider.name
            )
        )
        if row:
            row.rate, row.rate_date, row.fetched_at, row.is_demo = rate, rate_date, fetched, self.provider.is_demo
        else:
            self.db.add(
                ExchangeRate(
                    base=base, quote=quote, rate=rate, rate_date=rate_date, provider=self.provider.name,
                    is_demo=self.provider.is_demo, fetched_at=fetched,
                )
            )
        self.db.commit()

    def _fallback(self, base: str, quote: str, reason: str) -> RateQuote:
        row = self.db.scalar(
            select(ExchangeRate)
            .where(ExchangeRate.base == base, ExchangeRate.quote == quote, ExchangeRate.is_demo.is_(False))
            .order_by(ExchangeRate.fetched_at.desc())
        )
        if row:
            return RateQuote(
                base, quote, row.rate, row.rate_date, row.fetched_at, row.provider, False, True,
                f"Live provider unavailable; showing last stored rate. ({reason})",
            )
        if self.settings.allow_demo_rate_fallback:
            demo = DemoRateProvider()
            pr = next(iter(demo.latest(base, [quote])), None)
            if pr:
                return RateQuote(
                    base, quote, pr.rate, pr.rate_date, utcnow(), "demo", True, True,
                    "DEMO rate: live provider unavailable and no stored rate exists. Not real market data.",
                )
        raise ProviderUnavailableError(
            f"No reference rate available for {base}/{quote}: the exchange-rate provider is unreachable "
            "and no previously stored rate exists.",
            details={"reason": reason},
        )

    # ----------------------------------------------------------------- history
    def get_history(self, base: str, quote: str, days: int = 30) -> HistoryResult:
        res = self.get_histories([(base, quote)], days)[(base.upper(), quote.upper())]
        if isinstance(res, Exception):
            raise res
        return res

    def get_histories(
        self, pairs: list[tuple[str, str]], days: int = 30
    ) -> dict[tuple[str, str], HistoryResult | ProviderUnavailableError]:
        """Concurrent provider calls; persistence and DB fallback stay on the request thread."""
        end = date.today()
        start = end - timedelta(days=days)
        pairs = [(b.upper(), q.upper()) for b, q in pairs]
        out: dict[tuple[str, str], HistoryResult | ProviderUnavailableError] = {}
        todo: list[tuple[str, str]] = []
        for b, q in pairs:
            cached = self.cache.get(self._hist_key(b, q, days))
            if cached:
                out[(b, q)] = HistoryResult(
                    b, q, [HistoryPoint(date.fromisoformat(p[0]), Decimal(p[1])) for p in cached["points"]],
                    cached["provider"], cached["is_demo"], cached["is_stale"],
                    datetime.fromisoformat(cached["fetched_at"]),
                )
            else:
                todo.append((b, q))

        def live(p: tuple[str, str]):
            try:
                rows = self.provider.history(p[0], p[1], start, end)
                return rows if rows else ProviderError("provider returned no history")
            except ProviderError as exc:
                return exc

        with ThreadPoolExecutor(max_workers=6) as pool:
            results = list(pool.map(live, todo))

        for (b, q), res in zip(todo, results):
            if isinstance(res, list):
                self._store_history(res)
                fetched = utcnow()
                hr = HistoryResult(
                    b, q, [HistoryPoint(r.rate_date, r.rate) for r in res], self.provider.name,
                    self.provider.is_demo, False, fetched,
                )
                self.cache.set(
                    self._hist_key(b, q, days),
                    {
                        "points": [[p.date.isoformat(), str(p.rate)] for p in hr.points],
                        "provider": hr.provider, "is_demo": hr.is_demo, "is_stale": False,
                        "fetched_at": fetched.isoformat(),
                    },
                    self.settings.rate_cache_ttl_seconds * 4,
                )
                out[(b, q)] = hr
                continue
            log.warning("History provider failure %s/%s: %s", b, q, res)
            stored = self.db.scalars(
                select(HistoricalRate)
                .where(
                    HistoricalRate.base == b, HistoricalRate.quote == q, HistoricalRate.rate_date >= start,
                    HistoricalRate.is_demo.is_(False),
                )
                .order_by(HistoricalRate.rate_date)
            ).all()
            if stored:
                out[(b, q)] = HistoryResult(
                    b, q, [HistoryPoint(r.rate_date, r.rate) for r in stored], stored[-1].provider, False, True,
                    max(r.fetched_at for r in stored),
                )
            else:
                out[(b, q)] = ProviderUnavailableError(
                    f"Historical rates for {b}/{q} are unavailable right now.", details={"reason": str(res)}
                )
        return out

    def _hist_key(self, base: str, quote: str, days: int) -> str:
        return f"hist:{self.provider.name}:{base}:{quote}:{days}:{date.today().isoformat()}"

    def _store_history(self, rows) -> None:
        if not rows:
            return
        first = rows[0]
        existing = set(
            self.db.scalars(
                select(HistoricalRate.rate_date).where(
                    HistoricalRate.base == first.base, HistoricalRate.quote == first.quote,
                    HistoricalRate.provider == self.provider.name,
                    HistoricalRate.rate_date >= rows[0].rate_date, HistoricalRate.rate_date <= rows[-1].rate_date,
                )
            ).all()
        )
        for r in rows:
            if r.rate_date not in existing:
                self.db.add(
                    HistoricalRate(
                        base=r.base, quote=r.quote, rate_date=r.rate_date, rate=r.rate,
                        provider=self.provider.name, is_demo=self.provider.is_demo,
                    )
                )
        self.db.commit()
