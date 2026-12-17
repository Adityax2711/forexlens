"""Orchestrates a calculation: validates input, loads rate + fee rule, runs the engine, persists."""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.errors import MissingDataError, NotFoundError, ValidationFailure
from app.models import Calculation, Currency, User
from app.schemas import (
    CalculateIn,
    CalculateOut,
    CalculationSummary,
    LineItemOut,
    RateConcepts,
    RateInfo,
)
from app.services import card_service
from app.services.calculator_engine import ExtraCharge, FeeRule, calculate_cost
from app.services.forex_service import REFERENCE_NOTE, ForexService, RateQuote


def rate_info(q: RateQuote) -> RateInfo:
    return RateInfo(
        base=q.base, quote=q.quote, rate=q.rate, rate_date=q.rate_date, fetched_at=q.fetched_at,
        provider=q.provider, is_demo=q.is_demo, is_stale=q.is_stale, stale_reason=q.stale_reason,
        note=REFERENCE_NOTE,
    )


def ensure_currency(db: Session, code: str) -> Currency:
    cur = db.get(Currency, code)
    if cur is None or not cur.is_active:
        raise ValidationFailure(f"Unsupported currency: {code}", details={"field": "currency", "value": code})
    return cur


def calculate(db: Session, forex: ForexService, payload: CalculateIn, user: User | None) -> CalculateOut:
    src = ensure_currency(db, payload.source_currency)
    dst = ensure_currency(db, payload.destination_currency)
    if payload.source_currency == payload.destination_currency:
        raise ValidationFailure("Source and destination currencies must differ")

    # amounts cannot carry more precision than the currency allows (e.g. JPY has no decimals)
    if payload.amount != payload.amount.quantize(Decimal(1).scaleb(-src.decimals)):
        raise ValidationFailure(f"{src.code} amounts support at most {src.decimals} decimal places")

    card = rule = None
    if payload.card_id is not None:
        if payload.destination_currency != "INR":
            raise ValidationFailure("Card fee estimates are only available for INR settlement")
        card = card_service.get_card(db, payload.card_id)
        rule = card_service.require_rule(db, card, payload.transaction_type)
    elif (payload.custom_markup_pct is not None or payload.custom_gst_pct is not None) and payload.destination_currency != "INR":
        raise ValidationFailure("Custom forex markup and GST overrides are only available for INR settlement")

    quote = forex.get_rate(payload.source_currency, payload.destination_currency)
    warnings: list[str] = []
    if quote.is_stale:
        warnings.append(quote.stale_reason or "The reference rate may be outdated.")
    if quote.is_demo:
        warnings.append("DEMO reference rate: not real market data.")
    if rule is not None:
        warnings += card_service.fee_warnings(card, rule)

    engine_rule = card_service.to_engine_rule(rule) if rule else None
    used_custom_override = False
    if payload.custom_markup_pct is not None or payload.custom_gst_pct is not None:
        used_custom_override = True
        if engine_rule is not None:
            engine_rule = FeeRule(
                markup_pct=payload.custom_markup_pct if payload.custom_markup_pct is not None else engine_rule.markup_pct,
                markup_application=engine_rule.markup_application,
                fee_pct=engine_rule.fee_pct,
                fee_fixed_inr=engine_rule.fee_fixed_inr,
                fee_min_inr=engine_rule.fee_min_inr,
                fee_max_inr=engine_rule.fee_max_inr,
                gst_pct=payload.custom_gst_pct if payload.custom_gst_pct is not None else engine_rule.gst_pct,
            )
        else:
            engine_rule = FeeRule(
                markup_pct=payload.custom_markup_pct if payload.custom_markup_pct is not None else Decimal("0"),
                gst_pct=payload.custom_gst_pct if payload.custom_gst_pct is not None else Decimal("18"),
            )

    bd = calculate_cost(
        foreign_amount=payload.amount,
        reference_rate=quote.rate,
        rule=engine_rule,
        conversion_rate_override=payload.conversion_rate_override,
        extra_charges=[ExtraCharge(c.label, c.amount_inr) for c in payload.additional_charges],
    )
    if engine_rule is None:
        bd.assumptions.append("No card selected: this is a reference conversion only, with no bank charges.")
    if used_custom_override:
        bd.assumptions.append("Custom markup and/or GST percentage supplied by you was used in this estimate.")
    if payload.conversion_rate_override:
        diff = abs(payload.conversion_rate_override - quote.rate) / quote.rate
        if diff > Decimal("0.05"):
            warnings.append(
                "The conversion rate you supplied differs from the reference rate by more than 5%. Please double-check it."
            )

    now = datetime.now(timezone.utc)
    result = CalculateOut(
        foreign_amount=payload.amount, source_currency=payload.source_currency,
        destination_currency=payload.destination_currency, reference_inr=bd.reference_inr,
        line_items=[LineItemOut(**li.__dict__) for li in bd.line_items],
        total_cost=bd.total_inr, effective_rate=bd.effective_rate, overhead=bd.overhead_inr,
        overhead_pct=bd.overhead_pct,
        concepts=RateConcepts(
            reference_rate=bd.reference_rate, estimated_conversion_rate=bd.conversion_rate,
            estimated_conversion_rate_source=bd.conversion_rate_source, estimated_total_inr=bd.total_inr,
            effective_rate=bd.effective_rate,
        ),
        rate=rate_info(quote),
        fee_data=card_service.fee_data_info(card, rule) if rule else None,
        assumptions=bd.assumptions, warnings=warnings, disclaimer=card_service.DISCLAIMER, calculated_at=now,
    )

    if user is not None:
        row = Calculation(
            user_id=user.id, card_id=card.id if card else None, source_currency=payload.source_currency,
            destination_currency=payload.destination_currency, amount=payload.amount, total_cost=bd.total_inr,
            effective_rate=bd.effective_rate, result=result.model_dump(mode="json"),
        )
        db.add(row)
        db.commit()
        result.id = row.id
    return result


def recent_calculations(db: Session, user: User, limit: int = 10) -> list[CalculationSummary]:
    rows = db.scalars(
        select(Calculation)
        .options(joinedload(Calculation.card))
        .where(Calculation.user_id == user.id)
        .order_by(Calculation.created_at.desc())
        .limit(limit)
    ).all()
    out = []
    for r in rows:
        s = CalculationSummary.model_validate(r)
        s.card_name = r.card.name if r.card else None
        out.append(s)
    return out


def get_calculation(db: Session, user: User, calc_id: int) -> CalculateOut:
    row = db.get(Calculation, calc_id)
    if not row or row.user_id != user.id:
        raise NotFoundError("Calculation not found")
    return CalculateOut.model_validate(row.result)
