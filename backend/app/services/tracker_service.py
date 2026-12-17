"""Rate tracker: overview with % changes, history stats, fee-change feed, watchlist + alerts."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.core.errors import ConflictError, NotFoundError, ValidationFailure
from app.models import Card, CardFeeRule, Notification, User, WatchlistItem
from app.schemas import (
    FeeChangeOut,
    FeesResponse,
    HistoryPointOut,
    HistoryResponse,
    RateOut,
    RatesResponse,
    WatchlistIn,
    WatchlistOut,
    WatchlistUpdate,
)
from app.services.calculator_service import ensure_currency
from app.services.forex_service import REFERENCE_NOTE, ForexService, HistoryPoint, HistoryResult

DEFAULT_TRACKED = ["USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD", "CHF"]
PCT = Decimal("0.01")


def pct_change(new: Decimal, old: Decimal) -> Decimal | None:
    if old <= 0:
        return None
    return ((new - old) / old * 100).quantize(PCT, rounding=ROUND_HALF_UP)


def changes_from_points(points: list[HistoryPoint], latest: Decimal | None = None) -> dict[str, Decimal | None]:
    """1d = previous published rate; 7d/30d = last rate on or before latest_date - N days."""
    if not points:
        return {"change_1d_pct": None, "change_7d_pct": None, "change_30d_pct": None}
    pts = sorted(points, key=lambda p: p.date)
    last = pts[-1]
    cur = latest if latest is not None else last.rate

    def at_or_before(d: date) -> HistoryPoint | None:
        cands = [p for p in pts if p.date <= d]
        return cands[-1] if cands else None

    prev = pts[-2] if len(pts) > 1 else None
    p7 = at_or_before(last.date - timedelta(days=7))
    p30 = at_or_before(last.date - timedelta(days=30))
    return {
        "change_1d_pct": pct_change(cur, prev.rate) if prev else None,
        "change_7d_pct": pct_change(cur, p7.rate) if p7 else None,
        "change_30d_pct": pct_change(cur, p30.rate) if p30 else None,
    }


def rates_overview(
    db: Session, forex: ForexService, currencies: list[str] | None, include_changes: bool = True
) -> RatesResponse:
    codes = [c.upper() for c in (currencies or DEFAULT_TRACKED) if c.upper() != "INR"]
    for c in codes:
        ensure_currency(db, c)
    quotes, errors = forex.get_rates([(c, "INR") for c in codes])
    hist: dict = {}
    if include_changes and quotes:
        hist = forex.get_histories([(q.base, "INR") for q in quotes], days=35)
    rates = []
    for q in quotes:
        ch: dict = {"change_1d_pct": None, "change_7d_pct": None, "change_30d_pct": None}
        h = hist.get((q.base, "INR"))
        if isinstance(h, HistoryResult):
            ch = changes_from_points(h.points, q.rate)
        rates.append(
            RateOut(
                base=q.base, quote=q.quote, rate=q.rate, rate_date=q.rate_date, fetched_at=q.fetched_at,
                provider=q.provider, is_demo=q.is_demo, is_stale=q.is_stale, stale_reason=q.stale_reason, **ch,
            )
        )
    return RatesResponse(
        rates=rates, errors=errors, note=REFERENCE_NOTE, provider=forex.provider.name,
        provider_description=forex.provider.description, as_of=datetime.now(timezone.utc),
    )


def history_response(db: Session, forex: ForexService, base: str, quote: str, days: int) -> HistoryResponse:
    ensure_currency(db, base.upper())
    ensure_currency(db, quote.upper())
    if base.upper() == quote.upper():
        raise ValidationFailure("Base and quote currencies must differ")
    h = forex.get_history(base, quote, days)
    rates = [p.rate for p in h.points]
    return HistoryResponse(
        base=h.base, quote=h.quote, days=days, points=[HistoryPointOut(date=p.date, rate=p.rate) for p in h.points],
        provider=h.provider, is_demo=h.is_demo, is_stale=h.is_stale, fetched_at=h.fetched_at,
        change_pct=pct_change(h.points[-1].rate, h.points[0].rate) if len(h.points) > 1 else None,
        high=max(rates) if rates else None, low=min(rates) if rates else None, note=REFERENCE_NOTE,
    )


# ------------------------------------------------------------------------ fees
def fee_changes(db: Session, include_demo: bool = True, limit: int = 50) -> FeesResponse:
    rules = db.scalars(
        select(CardFeeRule)
        .options(joinedload(CardFeeRule.card).joinedload(Card.bank))
        .order_by(CardFeeRule.updated_at.desc())
    ).all()
    by_key: dict[tuple[int, str], list[CardFeeRule]] = {}
    for r in sorted(rules, key=lambda r: r.effective_from):
        by_key.setdefault((r.card_id, r.applies_to), []).append(r)

    out: list[FeeChangeOut] = []
    for r in rules:
        if not include_demo and (r.is_demo or r.card.is_demo):
            continue
        history = by_key[(r.card_id, r.applies_to)]
        idx = history.index(r)
        prev = history[idx - 1] if idx > 0 else None
        if prev is None:
            ctype = "initial"
        elif prev.markup_pct != r.markup_pct or prev.fee_pct != r.fee_pct or prev.fee_fixed_inr != r.fee_fixed_inr:
            ctype = "changed"
        else:
            ctype = "unchanged"
        out.append(
            FeeChangeOut(
                card_id=r.card_id, card_name=r.card.name, bank_name=r.card.bank.name, applies_to=r.applies_to,
                effective_from=r.effective_from, markup_pct=r.markup_pct,
                previous_markup_pct=prev.markup_pct if prev else None, fee_pct=r.fee_pct,
                fee_fixed_inr=r.fee_fixed_inr, verification_status=r.verification_status,
                is_demo=r.is_demo or r.card.is_demo, last_verified_at=r.last_verified_at,
                updated_at=r.updated_at, source_url=r.source_url, source_reference=r.source_reference,
                change_type=ctype,
            )
        )
    verified = [r.last_verified_at for r in rules if r.verification_status == "verified" and r.last_verified_at]
    return FeesResponse(
        changes=out[:limit], latest_verified_update=max(verified) if verified else None,
        note=(
            "Only records marked 'verified' were checked against an official bank document. "
            "Unverified and demo records must not be relied on for financial decisions."
        ),
    )


# ------------------------------------------------------------------- watchlist
def _watch_out(item: WatchlistItem, quote=None, change_1d=None) -> WatchlistOut:
    out = WatchlistOut.model_validate(item)
    if quote:
        out.current_rate, out.rate_date = quote.rate, quote.rate_date
        out.is_stale, out.is_demo = quote.is_stale, quote.is_demo
    out.change_1d_pct = change_1d
    return out


def list_watchlist(db: Session, forex: ForexService, user: User) -> list[WatchlistOut]:
    items = db.scalars(
        select(WatchlistItem).where(WatchlistItem.user_id == user.id).order_by(WatchlistItem.created_at)
    ).all()
    if not items:
        return []
    pairs = [(i.base, i.quote) for i in items]
    quotes, _ = forex.get_rates(pairs)
    qmap = {(q.base, q.quote): q for q in quotes}
    hist = forex.get_histories(pairs, days=10)
    result = []
    for i in items:
        h = hist.get((i.base, i.quote))
        ch = changes_from_points(h.points, qmap[(i.base, i.quote)].rate if (i.base, i.quote) in qmap else None)[
            "change_1d_pct"
        ] if isinstance(h, HistoryResult) and (i.base, i.quote) in qmap else None
        result.append(_watch_out(i, qmap.get((i.base, i.quote)), ch))
    return result


def add_watch(db: Session, user: User, payload: WatchlistIn) -> WatchlistItem:
    ensure_currency(db, payload.base)
    ensure_currency(db, payload.quote)
    if payload.base == payload.quote:
        raise ValidationFailure("Base and quote currencies must differ")
    _check_thresholds(payload.alert_above, payload.alert_below)
    item = WatchlistItem(
        user_id=user.id, base=payload.base, quote=payload.quote, alert_above=payload.alert_above,
        alert_below=payload.alert_below,
    )
    db.add(item)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(f"{payload.base}/{payload.quote} is already on your watchlist") from exc
    return item


def _check_thresholds(above: Decimal | None, below: Decimal | None) -> None:
    if above is not None and below is not None and below >= above:
        raise ValidationFailure("'Alert below' must be lower than 'alert above'")


def _own_item(db: Session, user: User, item_id: int) -> WatchlistItem:
    item = db.get(WatchlistItem, item_id)
    if not item or item.user_id != user.id:
        raise NotFoundError("Watchlist item not found")
    return item


def update_watch(db: Session, user: User, item_id: int, payload: WatchlistUpdate) -> WatchlistItem:
    item = _own_item(db, user, item_id)
    _check_thresholds(payload.alert_above, payload.alert_below)
    item.alert_above, item.alert_below, item.last_alert_state = payload.alert_above, payload.alert_below, None
    db.commit()
    return item


def delete_watch(db: Session, user: User, item_id: int) -> None:
    db.delete(_own_item(db, user, item_id))
    db.commit()


def evaluate_alerts(db: Session, forex: ForexService, user: User) -> list[Notification]:
    """Create an in-app notification when a rate crosses a threshold (once per crossing)."""
    items = db.scalars(
        select(WatchlistItem).where(
            WatchlistItem.user_id == user.id,
            (WatchlistItem.alert_above.is_not(None)) | (WatchlistItem.alert_below.is_not(None)),
        )
    ).all()
    if not items:
        return []
    quotes, _ = forex.get_rates([(i.base, i.quote) for i in items])
    qmap = {(q.base, q.quote): q for q in quotes}
    created: list[Notification] = []
    for item in items:
        q = qmap.get((item.base, item.quote))
        if q is None or q.is_demo:
            continue
        state = None
        if item.alert_above is not None and q.rate >= item.alert_above:
            state = "above"
        elif item.alert_below is not None and q.rate <= item.alert_below:
            state = "below"
        if state and state != item.last_alert_state and user.notify_in_app:
            thr = item.alert_above if state == "above" else item.alert_below
            n = Notification(
                user_id=user.id, kind="rate_alert",
                title=f"{item.base}/{item.quote} is {state} {thr.normalize():f}",
                body=(
                    f"Reference rate {q.rate.normalize():f} as of {q.rate_date.isoformat()} "
                    f"({q.provider}). This is a reference rate, not a guaranteed transaction rate."
                ),
            )
            db.add(n)
            created.append(n)
        item.last_alert_state = state
    db.commit()
    return created
