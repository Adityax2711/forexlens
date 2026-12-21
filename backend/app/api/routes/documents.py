"""API routes for Phase 2: Document Intelligence & Automated Transaction Extraction."""
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, File, Query, Response, UploadFile

from app.api.deps import DB, CurrentUser, Forex
from app.core.config import get_settings
from app.core.errors import ValidationFailure
from app.schemas.document import (
    ConfirmTransactionIn,
    CsvRemapIn,
    DocumentStatusOut,
    DocumentSummaryOut,
    ExtractedTransactionOut,
    ExtractedTransactionUpdateIn,
)
from app.schemas.hidden_fee import HiddenFeeAnalysisOut
from app.services.doc_intelligence import pipeline

router = APIRouter(prefix="/hidden-fees/documents", tags=["document intelligence"])


@router.get(
    "",
    response_model=list[DocumentSummaryOut],
    summary="List uploaded financial documents for the current user",
)
def list_documents(db: DB, user: CurrentUser, limit: Annotated[int, Query(ge=1, le=100)] = 50):
    return pipeline.list_documents(db, user, limit)


@router.post(
    "/upload",
    response_model=DocumentStatusOut,
    status_code=201,
    summary="Upload a PDF, JPG, PNG, or CSV document for automated transaction extraction",
    description=(
        "Validates file content (magic bytes + structure) and size, stores the document privately, "
        "and runs the 6-stage extraction pipeline. Extracted values always await user review and "
        "are never auto-submitted to Phase 1."
    ),
)
async def upload_document(
    background_tasks: BackgroundTasks,
    db: DB,
    user: CurrentUser,
    file: UploadFile = File(...),
    async_processing: bool = Query(default=False, description="Process in FastAPI BackgroundTasks when true"),
):
    max_bytes = get_settings().max_upload_size_bytes
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise ValidationFailure(f"File exceeds the maximum allowed size of {max_bytes // (1024 * 1024)} MB.")

    doc = pipeline.create_uploaded_document(db, user, file.filename, content)

    if async_processing:
        background_tasks.add_task(pipeline.process_document_by_id, doc.id)
    else:
        pipeline.process_document(db, doc)

    return pipeline.get_status(db, user, doc.id)


@router.get(
    "/{document_id}/status",
    response_model=DocumentStatusOut,
    summary="Get document processing status and stage history",
)
def document_status(document_id: int, db: DB, user: CurrentUser):
    return pipeline.get_status(db, user, document_id)


@router.get(
    "/{document_id}/transactions",
    response_model=list[ExtractedTransactionOut],
    summary="Get extracted candidate transactions for user review",
)
def document_transactions(document_id: int, db: DB, user: CurrentUser):
    return pipeline.get_transactions(db, user, document_id)


@router.post(
    "/{document_id}/remap-csv",
    response_model=DocumentStatusOut,
    summary="Manually map CSV columns and re-extract transactions",
)
def remap_csv_columns(document_id: int, payload: CsvRemapIn, db: DB, user: CurrentUser):
    return pipeline.remap_csv(db, user, document_id, payload)


@router.put(
    "/{document_id}/transactions/{transaction_id}",
    response_model=ExtractedTransactionOut,
    summary="Edit and validate an extracted transaction before confirmation",
)
def update_extracted_transaction(
    document_id: int,
    transaction_id: int,
    payload: ExtractedTransactionUpdateIn,
    db: DB,
    user: CurrentUser,
):
    return pipeline.update_transaction(db, user, document_id, transaction_id, payload)


@router.post(
    "/{document_id}/confirm",
    response_model=HiddenFeeAnalysisOut,
    status_code=201,
    summary="Confirm a reviewed transaction and analyze it via the Phase 1 fee detection engine",
)
def confirm_transaction(
    document_id: int,
    payload: ConfirmTransactionIn,
    db: DB,
    forex: Forex,
    user: CurrentUser,
):
    return pipeline.confirm_and_analyze(db, forex, user, document_id, payload)


@router.delete(
    "/{document_id}",
    status_code=204,
    summary="Delete an uploaded document and its extracted records",
)
def delete_document(document_id: int, db: DB, user: CurrentUser):
    pipeline.delete_document(db, user, document_id)
    return Response(status_code=204)
