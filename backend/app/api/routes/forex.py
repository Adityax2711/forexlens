from datetime import date
from typing import Annotated

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, Forex, OptionalUser
from app.core.errors import NotFoundError
from app.models import Calculation, Card, Currency, ReportedTransaction
from app.schemas import (
    CalculateIn,
    CalculateOut,
    CalculationSummary,
    CurrencyOut,
    HistoryResponse,
    RatesResponse,
    ReportedTransactionIn,
    ReportedTransactionOut,
)
from app.services import calculator_service, tracker_service

router = APIRouter(prefix="/forex", tags=["forex calculator"])

CodeQ = Annotated[str, Query(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")]


@router.get("/currencies", response_model=list[CurrencyOut], summary="Supported currencies")
def currencies(db: DB):
    return db.scalars(select(Currency).where(Currency.is_active.is_(True)).order_by(Currency.code)).all()


@router.post(
    "/calculate",
    response_model=CalculateOut,
    summary="Estimate the INR cost of an international transaction",
    description=(
        "Returns an itemised estimate. Works anonymously; when a bearer token is supplied the result is saved "
        "to the user's calculation history. Rates are reference rates, not guaranteed transaction rates."
    ),
)
def calculate(payload: CalculateIn, db: DB, forex: Forex, user: OptionalUser):
    return calculator_service.calculate(db, forex, payload, user)


@router.get("/rates", response_model=RatesResponse, summary="Latest reference rates for a base currency")
def rates(
    db: DB, forex: Forex, base: CodeQ = "INR", quotes: Annotated[str | None, Query(max_length=60)] = None
):
    base = base.upper()
    calculator_service.ensure_currency(db, base)
    wanted = [q.strip().upper() for q in quotes.split(",")] if quotes else ["USD", "EUR", "GBP"]
    wanted = [q for q in wanted if q and q != base][:12]
    for q in wanted:
        calculator_service.ensure_currency(db, q)
    found, errors = forex.get_rates([(base, q) for q in wanted])
    from datetime import datetime, timezone

    from app.schemas import RateOut
    from app.services.forex_service import REFERENCE_NOTE

    return RatesResponse(
        rates=[
            RateOut(
                base=r.base, quote=r.quote, rate=r.rate, rate_date=r.rate_date, fetched_at=r.fetched_at,
                provider=r.provider, is_demo=r.is_demo, is_stale=r.is_stale, stale_reason=r.stale_reason,
            )
            for r in found
        ],
        errors=errors, note=REFERENCE_NOTE, provider=forex.provider.name,
        provider_description=forex.provider.description, as_of=datetime.now(timezone.utc),
    )


@router.get("/history", response_model=HistoryResponse, summary="Historical reference rates")
def history(db: DB, forex: Forex, base: CodeQ, quote: CodeQ = "INR", days: Annotated[int, Query(ge=2, le=365)] = 30):
    return tracker_service.history_response(db, forex, base, quote, days)


@router.get("/calculations", response_model=list[CalculationSummary], summary="Your recent calculations")
def my_calculations(db: DB, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 10):
    return calculator_service.recent_calculations(db, user, limit)


@router.get("/calculations/{calc_id}", response_model=CalculateOut, summary="A saved calculation")
def get_calculation(calc_id: int, db: DB, user: CurrentUser):
    return calculator_service.get_calculation(db, user, calc_id)


@router.post(
    "/transactions", response_model=ReportedTransactionOut, status_code=201,
    summary="Report the actual INR amount a bank charged",
    description="Lets you compare the estimate with what was actually posted. Never send card numbers, CVV or PIN.",
)
def report_transaction(payload: ReportedTransactionIn, db: DB, user: CurrentUser):
    calculator_service.ensure_currency(db, payload.source_currency.upper())
    if payload.calculation_id is not None:
        calc = db.get(Calculation, payload.calculation_id)
        if not calc or calc.user_id != user.id:
            raise NotFoundError("Calculation not found")
    if payload.card_id is not None and not db.get(Card, payload.card_id):
        raise NotFoundError("Card not found")
    row = ReportedTransaction(user_id=user.id, **payload.model_dump() | {"source_currency": payload.source_currency.upper()})
    db.add(row)
    db.commit()
    return _reported_out(db, row)


@router.get("/transactions", response_model=list[ReportedTransactionOut], summary="Your reported transactions")
def list_reported(db: DB, user: CurrentUser):
    rows = db.scalars(
        select(ReportedTransaction)
        .where(ReportedTransaction.user_id == user.id)
        .order_by(ReportedTransaction.transaction_date.desc(), ReportedTransaction.id.desc())
        .limit(100)
    ).all()
    return [_reported_out(db, r) for r in rows]


def _reported_out(db, row: ReportedTransaction) -> ReportedTransactionOut:
    out = ReportedTransactionOut.model_validate(row)
    if row.calculation_id:
        calc = db.get(Calculation, row.calculation_id)
        if calc:
            out.estimated_inr = calc.total_cost
            out.difference_inr = row.actual_inr_charged - calc.total_cost
    return out
