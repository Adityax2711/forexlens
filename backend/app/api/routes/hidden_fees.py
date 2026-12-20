"""API routes for the Hidden Fee Detection module."""
from typing import Annotated

from fastapi import APIRouter, Query, Response

from app.api.deps import DB, CurrentUser, Forex
from app.schemas.hidden_fee import (
    HiddenFeeAnalyzeIn,
    HiddenFeeAnalysisOut,
    HiddenFeeHistoryItem,
)
from app.services import hidden_fee_service

router = APIRouter(prefix="/hidden-fees", tags=["hidden fee detection"])


@router.post(
    "/analyze",
    response_model=HiddenFeeAnalysisOut,
    status_code=201,
    summary="Analyze an international transaction for hidden or additional fees",
    description=(
        "Deterministically compares the actual INR debit against the reference exchange rate, isolates "
        "identifiable charges without double-counting, classifies each component, and persists the report "
        "for the authenticated user."
    ),
)
def analyze_transaction(payload: HiddenFeeAnalyzeIn, db: DB, forex: Forex, user: CurrentUser):
    return hidden_fee_service.analyze_and_save(db, forex, user, payload)


@router.get(
    "/history",
    response_model=list[HiddenFeeHistoryItem],
    summary="List previously analyzed transactions for the current user",
)
def get_history(db: DB, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=200)] = 100):
    return hidden_fee_service.list_history(db, user, limit)


@router.get(
    "/{transaction_id}",
    response_model=HiddenFeeAnalysisOut,
    summary="Retrieve a single hidden-fee analysis report",
)
def get_transaction_report(transaction_id: int, db: DB, user: CurrentUser):
    return hidden_fee_service.get_analysis(db, user, transaction_id)


@router.delete(
    "/{transaction_id}",
    status_code=204,
    summary="Delete a saved hidden-fee analysis record",
)
def delete_transaction_report(transaction_id: int, db: DB, user: CurrentUser):
    hidden_fee_service.delete_analysis(db, user, transaction_id)
    return Response(status_code=204)
