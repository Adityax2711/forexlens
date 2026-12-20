"""Hidden Fee Detection service: rate lookup, deterministic engine execution, DB storage & history."""
from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ProviderUnavailableError, ValidationFailure
from app.models import HiddenFeeAnalysis, User
from app.schemas.hidden_fee import (
    DetectedChargeOut,
    ExplanationOut,
    HiddenFeeAnalyzeIn,
    HiddenFeeAnalysisOut,
    HiddenFeeHistoryItem,
)
from app.services.calculator_service import ensure_currency
from app.services.forex_service import ForexService
from app.services.hidden_fee_engine import (
    HiddenFeeInput,
    ReferenceRateSource,
    analyze_hidden_fees,
)

log = logging.getLogger(__name__)


def _resolve_reference_rate(
    forex: ForexService,
    currency: str,
    tx_date: date,
    user_ref_rate: Decimal | None,
) -> tuple[Decimal | None, ReferenceRateSource, date | None]:
    """Resolve reference exchange rate without ever fabricating one.

    Priority:
      1. User-provided reference rate (highest priority).
      2. Historical reference rate on or immediately before `tx_date` from the configured provider.
      3. Latest available reference rate from the configured provider.
      4. None / 'unavailable' if offline and no stored rate exists.
    """
    if user_ref_rate is not None:
        return user_ref_rate, "user_provided", tx_date

    # Try historical rate around transaction_date (up to 365 days back)
    days_ago = (date.today() - tx_date).days
    if 0 <= days_ago <= 360:
        try:
            lookback = max(days_ago + 7, 10)
            hist = forex.get_history(currency, "INR", days=min(lookback, 365))
            candidates = [p for p in hist.points if p.date <= tx_date]
            if candidates:
                best = candidates[-1]
                return best.rate, "provider_historical", best.date
        except ProviderUnavailableError as exc:
            log.info("Historical reference rate unavailable for %s on %s: %s", currency, tx_date, exc)

    # Fallback to latest real/stored rate from ForexService
    try:
        quote = forex.get_rate(currency, "INR")
        return quote.rate, "provider_latest", quote.rate_date
    except ProviderUnavailableError as exc:
        log.warning("Latest reference rate unavailable for %s/INR: %s", currency, exc)
        return None, "unavailable", None


def analyze_and_save(
    db: Session,
    forex: ForexService,
    user: User,
    payload: HiddenFeeAnalyzeIn,
) -> HiddenFeeAnalysisOut:
    cur = ensure_currency(db, payload.foreign_currency)
    if cur.code == "INR":
        raise ValidationFailure("Transaction currency must be a foreign currency (not INR)")

    # Validate decimal precision against currency rules (e.g., JPY has 0 decimals)
    if payload.foreign_amount != payload.foreign_amount.quantize(Decimal(1).scaleb(-cur.decimals)):
        raise ValidationFailure(f"{cur.code} amounts support at most {cur.decimals} decimal places")

    ref_rate, ref_source, ref_date = _resolve_reference_rate(
        forex, cur.code, payload.transaction_date, payload.reference_exchange_rate
    )

    engine_input = HiddenFeeInput(
        foreign_currency=cur.code,
        foreign_amount=payload.foreign_amount,
        actual_inr_debit=payload.actual_inr_debit,
        reference_rate=ref_rate,
        reference_rate_source=ref_source,
        reference_rate_date=ref_date,
        bank_exchange_rate=payload.bank_exchange_rate,
        foreign_tx_fee_inr=payload.foreign_tx_fee_inr,
        gst_inr=payload.gst_inr,
        other_charges_inr=payload.other_charges_inr,
        fees_included_in_bank_rate=payload.fees_included_in_bank_rate,
    )
    res = analyze_hidden_fees(engine_input)

    charges_out = [
        DetectedChargeOut(
            category=c.category,
            label=c.label,
            amount_inr=c.amount_inr,
            calculation_method=c.calculation_method,
            source=c.source,
            status=c.status,
            note=c.note,
        )
        for c in res.charges
    ]
    explanation_out = ExplanationOut(
        summary=res.explanation.summary,
        identified_charges=res.explanation.identified_charges,
        unexplained_note=res.explanation.unexplained_note,
        improvement_suggestions=res.explanation.improvement_suggestions,
    )

    stored_payload = {
        "bank_converted_inr": str(res.bank_converted_inr) if res.bank_converted_inr is not None else None,
        "exchange_rate_diff": str(res.exchange_rate_diff) if res.exchange_rate_diff is not None else None,
        "additional_cost_pct": str(res.additional_cost_pct) if res.additional_cost_pct is not None else None,
        "charges": [c.model_dump(mode="json") for c in charges_out],
        "warnings": res.warnings,
        "assumptions": res.assumptions,
        "unverified_cost_notice": res.unverified_cost_notice,
        "explanation": explanation_out.model_dump(mode="json"),
    }

    row = HiddenFeeAnalysis(
        user_id=user.id,
        description=payload.description,
        bank_name=payload.bank_name,
        card_type=payload.card_type,
        foreign_currency=cur.code,
        foreign_amount=payload.foreign_amount,
        transaction_date=payload.transaction_date,
        reference_exchange_rate=res.reference_exchange_rate,
        reference_rate_source=res.reference_rate_source,
        reference_rate_date=res.reference_rate_date,
        bank_exchange_rate=res.bank_exchange_rate,
        actual_inr_debit=res.actual_inr_debit,
        reported_foreign_tx_fee_inr=payload.foreign_tx_fee_inr,
        reported_gst_inr=payload.gst_inr,
        reported_other_charges_inr=payload.other_charges_inr,
        fees_included_in_bank_rate=payload.fees_included_in_bank_rate,
        reference_inr_amount=res.reference_inr_amount,
        exchange_rate_diff_inr=res.exchange_rate_diff_inr,
        identifiable_charges_inr=res.identifiable_charges_inr,
        unexplained_difference_inr=res.unexplained_difference_inr,
        total_additional_cost_inr=res.total_additional_cost_inr,
        effective_exchange_rate=res.effective_exchange_rate,
        analysis_status=res.analysis_status,
        calculated_charges=stored_payload,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _to_out(row)


def list_history(db: Session, user: User, limit: int = 100) -> list[HiddenFeeHistoryItem]:
    rows = db.scalars(
        select(HiddenFeeAnalysis)
        .where(HiddenFeeAnalysis.user_id == user.id)
        .order_by(HiddenFeeAnalysis.transaction_date.desc(), HiddenFeeAnalysis.id.desc())
        .limit(limit)
    ).all()
    return [HiddenFeeHistoryItem.model_validate(r) for r in rows]


def get_analysis(db: Session, user: User, transaction_id: int) -> HiddenFeeAnalysisOut:
    row = db.get(HiddenFeeAnalysis, transaction_id)
    if not row or row.user_id != user.id:
        raise NotFoundError("Transaction analysis not found")
    return _to_out(row)


def delete_analysis(db: Session, user: User, transaction_id: int) -> None:
    row = db.get(HiddenFeeAnalysis, transaction_id)
    if not row or row.user_id != user.id:
        raise NotFoundError("Transaction analysis not found")
    db.delete(row)
    db.commit()


def _to_out(row: HiddenFeeAnalysis) -> HiddenFeeAnalysisOut:
    blob = row.calculated_charges or {}
    return HiddenFeeAnalysisOut(
        id=row.id,
        description=row.description,
        bank_name=row.bank_name,
        card_type=row.card_type,
        foreign_currency=row.foreign_currency,
        foreign_amount=row.foreign_amount,
        transaction_date=row.transaction_date,
        reference_exchange_rate=row.reference_exchange_rate,
        reference_rate_source=row.reference_rate_source,
        reference_rate_date=row.reference_rate_date,
        bank_exchange_rate=row.bank_exchange_rate,
        actual_inr_debit=row.actual_inr_debit,
        reported_foreign_tx_fee_inr=row.reported_foreign_tx_fee_inr,
        reported_gst_inr=row.reported_gst_inr,
        reported_other_charges_inr=row.reported_other_charges_inr,
        fees_included_in_bank_rate=row.fees_included_in_bank_rate,
        reference_inr_amount=row.reference_inr_amount,
        bank_converted_inr=Decimal(blob["bank_converted_inr"]) if blob.get("bank_converted_inr") is not None else None,
        exchange_rate_diff=Decimal(blob["exchange_rate_diff"]) if blob.get("exchange_rate_diff") is not None else None,
        exchange_rate_diff_inr=row.exchange_rate_diff_inr,
        identifiable_charges_inr=row.identifiable_charges_inr,
        unexplained_difference_inr=row.unexplained_difference_inr,
        total_additional_cost_inr=row.total_additional_cost_inr,
        additional_cost_pct=Decimal(blob["additional_cost_pct"]) if blob.get("additional_cost_pct") is not None else None,
        effective_exchange_rate=row.effective_exchange_rate,
        analysis_status=row.analysis_status,
        charges=[DetectedChargeOut.model_validate(c) for c in blob.get("charges", [])],
        warnings=blob.get("warnings", []),
        assumptions=blob.get("assumptions", []),
        unverified_cost_notice=blob.get("unverified_cost_notice"),
        explanation=ExplanationOut.model_validate(blob["explanation"]),
        created_at=row.created_at,
    )
