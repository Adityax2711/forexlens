"""Banks, cards and fee-rule lookups, plus multi-card comparison."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.errors import MissingDataError, NotFoundError
from app.models import Bank, Card, CardFeeRule
from app.schemas import (
    BankOut,
    CardOut,
    CompareIn,
    CompareOut,
    CompareRow,
    FeeDataInfo,
    FeeRuleOut,
    LineItemOut,
    UnavailableCard,
)
from app.services.calculator_engine import ExtraCharge, FeeRule, calculate_cost
from app.services.forex_service import ForexService

DISCLAIMER = (
    "These figures are estimates based on reference exchange rates and fee data configured in ForexLens. "
    "The final amount posted by your issuing bank may differ because the card network's conversion rate, "
    "the bank's posting date, and other charges are only known at settlement."
)


# --------------------------------------------------------------------- lookups
def is_rule_stale(rule: CardFeeRule) -> bool:
    if rule.last_verified_at is None:
        return False  # freshness unknown; surfaced through verification_status instead
    limit = timedelta(days=get_settings().fee_data_stale_after_days)
    return datetime.now(timezone.utc) - rule.last_verified_at > limit


def rule_out(rule: CardFeeRule) -> FeeRuleOut:
    out = FeeRuleOut.model_validate(rule)
    out.is_stale = is_rule_stale(rule)
    return out


def card_out(card: Card, rule: CardFeeRule | None = None) -> CardOut:
    return CardOut(
        id=card.id, slug=card.slug, name=card.name, card_type=card.card_type, network=card.network,
        joining_fee_inr=card.joining_fee_inr, annual_fee_inr=card.annual_fee_inr,
        bank_id=card.bank_id, bank_name=card.bank.name, is_demo=card.is_demo, notes=card.notes,
        current_rule=rule_out(rule) if rule else None,
    )


def effective_rule(db: Session, card_id: int, applies_to: str, on: date | None = None) -> CardFeeRule | None:
    on = on or date.today()
    return db.scalars(
        select(CardFeeRule)
        .where(
            CardFeeRule.card_id == card_id,
            CardFeeRule.applies_to == applies_to,
            CardFeeRule.effective_from <= on,
            or_(CardFeeRule.effective_to.is_(None), CardFeeRule.effective_to >= on),
        )
        .order_by(CardFeeRule.effective_from.desc())
        .limit(1)
    ).first()


def to_engine_rule(r: CardFeeRule) -> FeeRule:
    return FeeRule(
        markup_pct=r.markup_pct, markup_application=r.markup_application, fee_pct=r.fee_pct,
        fee_fixed_inr=r.fee_fixed_inr, fee_min_inr=r.fee_min_inr, fee_max_inr=r.fee_max_inr, gst_pct=r.gst_pct,
    )


def fee_data_info(card: Card, rule: CardFeeRule) -> FeeDataInfo:
    return FeeDataInfo(
        card_id=card.id, card_name=card.name, bank_name=card.bank.name, card_type=card.card_type,
        verification_status=rule.verification_status, is_demo=rule.is_demo or card.is_demo,
        effective_from=rule.effective_from, last_verified_at=rule.last_verified_at,
        source_url=rule.source_url, source_reference=rule.source_reference,
        is_stale=is_rule_stale(rule), limitations=rule.limitations,
    )


def fee_warnings(card: Card, rule: CardFeeRule) -> list[str]:
    out = []
    if rule.is_demo or card.is_demo or rule.verification_status == "demo":
        out.append(
            f"{card.name}: DEMO fee values for illustration only. They are not taken from a bank document."
        )
    elif rule.verification_status != "verified":
        out.append(
            f"{card.name}: fee values come from secondary sources and have not been verified against the "
            "bank's official document. Check the bank's current schedule of charges."
        )
    if is_rule_stale(rule):
        out.append(f"{card.name}: fee data was last verified more than "
                   f"{get_settings().fee_data_stale_after_days} days ago and may be outdated.")
    return out


# ------------------------------------------------------------------- listings
def list_banks(db: Session, include_demo: bool = True) -> list[BankOut]:
    q = (
        select(Bank, func.count(Card.id))
        .join(Card, Card.bank_id == Bank.id, isouter=True)
        .where(Card.is_active.is_(True) | Card.id.is_(None))
        .group_by(Bank.id)
        .order_by(Bank.name)
    )
    if not include_demo:
        q = q.where(Card.is_demo.is_(False) | Card.id.is_(None))
    return [
        BankOut(id=b.id, slug=b.slug, name=b.name, website=b.website, card_count=n) for b, n in db.execute(q).all()
    ]


def query_cards(
    db: Session,
    *,
    bank_id: int | None = None,
    card_types: list[str] | None = None,
    card_ids: list[int] | None = None,
    include_demo: bool = True,
) -> list[Card]:
    q = select(Card).options(joinedload(Card.bank)).where(Card.is_active.is_(True))
    if bank_id:
        q = q.where(Card.bank_id == bank_id)
    if card_types:
        q = q.where(Card.card_type.in_(card_types))
    if card_ids:
        q = q.where(Card.id.in_(card_ids))
    if not include_demo:
        q = q.where(Card.is_demo.is_(False))
    return list(db.scalars(q.join(Bank).order_by(Bank.name, Card.name)).unique().all())


def list_cards(db: Session, **filters) -> list[CardOut]:
    return [card_out(c, effective_rule(db, c.id, "purchase")) for c in query_cards(db, **filters)]


def get_card(db: Session, card_id: int) -> Card:
    card = db.scalars(select(Card).options(joinedload(Card.bank)).where(Card.id == card_id)).first()
    if not card or not card.is_active:
        raise NotFoundError(f"Card {card_id} not found")
    return card


# ------------------------------------------------------------------ comparison
def compare_cards(db: Session, forex: ForexService, payload: CompareIn) -> CompareOut:
    cards = query_cards(
        db, bank_id=payload.bank_id, card_types=payload.card_types, card_ids=payload.card_ids,
        include_demo=payload.include_demo,
    )
    if not cards:
        raise NotFoundError("No cards match the selected filters")

    quote = forex.get_rate(payload.source_currency, "INR")
    rows: list[CompareRow] = []
    unavailable: list[UnavailableCard] = []
    warnings: list[str] = []
    if quote.is_stale:
        warnings.append(quote.stale_reason or "Reference rate may be outdated.")
    if quote.is_demo:
        warnings.append("DEMO reference rate: not real market data.")

    scored = []
    for card in cards:
        rule = effective_rule(db, card.id, payload.transaction_type)
        if rule is None:
            unavailable.append(
                UnavailableCard(
                    card=card_out(card),
                    reason=f"No {payload.transaction_type} fee data is configured for this card.",
                )
            )
            continue
        bd = calculate_cost(
            foreign_amount=payload.amount, reference_rate=quote.rate, rule=to_engine_rule(rule), extra_charges=[]
        )
        scored.append((card, rule, bd))

    scored.sort(key=lambda t: (t[2].total_inr, t[0].name))
    cheapest = scored[0][2].total_inr if scored else Decimal("0")
    for i, (card, rule, bd) in enumerate(scored, start=1):
        rows.append(
            CompareRow(
                rank=i, card=card_out(card, rule), total_cost=bd.total_inr, effective_rate=bd.effective_rate,
                overhead=bd.overhead_inr, overhead_pct=bd.overhead_pct, extra_vs_cheapest=bd.total_inr - cheapest,
                is_lowest=(bd.total_inr == cheapest),
                line_items=[LineItemOut(**li.__dict__ | {"amount_inr": li.amount_inr}) for li in bd.line_items],
                fee_data=fee_data_info(card, rule), warnings=fee_warnings(card, rule),
            )
        )
    max_savings = (scored[-1][2].total_inr - cheapest) if scored else Decimal("0")
    from app.services.calculator_service import rate_info  # local import avoids a cycle

    return CompareOut(
        foreign_amount=payload.amount, source_currency=payload.source_currency,
        reference_inr=scored[0][2].reference_inr if scored else Decimal("0"),
        rate=rate_info(quote), rows=rows, unavailable=unavailable, max_savings=max_savings,
        assumptions=[
            "All cards are compared for the same transaction using the same reference rate; "
            "differences come only from each card's configured markup, fees and GST.",
            "Only the card issuer's charges are modelled. Merchant-side fees and Dynamic Currency Conversion "
            "(paying in INR abroad) are not included.",
            "Annual/joining fees and rewards are not part of this comparison.",
        ],
        warnings=warnings, disclaimer=DISCLAIMER, compared_at=datetime.now(timezone.utc),
    )


def require_rule(db: Session, card: Card, applies_to: str) -> CardFeeRule:
    rule = effective_rule(db, card.id, applies_to)
    if rule is None:
        raise MissingDataError(
            f"No {applies_to} fee data is configured for {card.name}. ForexLens will not guess charges.",
            details={"card_id": card.id, "applies_to": applies_to},
        )
    return rule
