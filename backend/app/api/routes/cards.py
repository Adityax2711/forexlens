from typing import Annotated

from fastapi import APIRouter, Query

from app.api.deps import DB, Forex
from app.schemas import BankOut, CardOut, CompareIn, CompareOut
from app.services import card_service

router = APIRouter(tags=["card comparison"])


@router.get("/banks", response_model=list[BankOut], summary="Indian banks with card data")
def banks(db: DB, include_demo: bool = True):
    return card_service.list_banks(db, include_demo)


@router.get("/cards", response_model=list[CardOut], summary="Cards with their current fee rules")
def cards(
    db: DB,
    bank_id: int | None = None,
    card_type: Annotated[list[str] | None, Query(description="debit, credit and/or forex")] = None,
    include_demo: bool = True,
):
    return card_service.list_cards(db, bank_id=bank_id, card_types=card_type, include_demo=include_demo)


@router.post(
    "/cards/compare",
    response_model=CompareOut,
    summary="Rank cards by estimated total cost for the same transaction",
    description="Cards without fee data for the transaction type are listed separately, never guessed.",
)
def compare(payload: CompareIn, db: DB, forex: Forex):
    from app.services.calculator_service import ensure_currency

    ensure_currency(db, payload.source_currency)
    return card_service.compare_cards(db, forex, payload)
