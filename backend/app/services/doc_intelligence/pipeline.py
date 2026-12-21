"""Document-processing pipeline orchestrator & Phase 1 Hidden Fee Detection bridge.

Processing stages (tracked in `stage_history`):
  1. uploaded
  2. validating
  3. extracting_text
  4. extracting_transactions
  5. validating_data
  6. awaiting_review (or 'failed' on error, 'confirmed' after user confirms)
"""
from __future__ import annotations

import logging
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.core.config import get_settings
from app.core.errors import NotFoundError, ValidationFailure
from app.database.session import SessionLocal, utcnow
from app.models import ExtractedTransaction, HiddenFeeAnalysis, UploadedDocument, User
from app.schemas.document import (
    ConfirmTransactionIn,
    CsvRemapIn,
    DocumentStatusOut,
    DocumentSummaryOut,
    ExtractedTransactionOut,
    ExtractedTransactionUpdateIn,
)
from app.schemas.hidden_fee import HiddenFeeAnalyzeIn, HiddenFeeAnalysisOut
from app.services import hidden_fee_service
from app.services.doc_intelligence.csv_service import CSVParsingError, parse_csv
from app.services.doc_intelligence.extractor import (
    CandidateTransaction,
    extract_transactions_from_csv,
    extract_transactions_from_text,
    validate_candidate,
)
from app.services.doc_intelligence.file_validation import (
    delete_stored_file,
    read_stored_file,
    save_encrypted_or_private_file,
    validate_upload_content,
)
from app.services.doc_intelligence.ocr_service import OCRProcessingError, OCRUnavailableError, run_ocr
from app.services.doc_intelligence.pdf_service import PDFExtractionError, extract_pdf
from app.services.forex_service import ForexService

log = logging.getLogger(__name__)


def _record_stage(doc: UploadedDocument, stage: str, detail: str | None = None) -> None:
    doc.processing_status = stage
    hist = list(doc.stage_history or [])
    hist.append({"stage": stage, "timestamp": utcnow().isoformat(), "detail": detail})
    doc.stage_history = hist


def create_uploaded_document(
    db: Session,
    user: User,
    filename: str | None,
    content: bytes,
) -> UploadedDocument:
    """Validate file content, store privately, and create the DB tracking record."""
    validated = validate_upload_content(filename, content)
    storage_key = save_encrypted_or_private_file(validated)
    now = utcnow()
    expires = now + timedelta(days=get_settings().document_retention_days)

    doc = UploadedDocument(
        user_id=user.id,
        original_filename=validated.original_filename,
        file_type=validated.file_type,
        mime_type=validated.mime_type,
        file_size_bytes=validated.file_size_bytes,
        sha256_hash=validated.sha256_hash,
        storage_key=storage_key,
        processing_status="uploaded",
        stage_history=[{"stage": "uploaded", "timestamp": now.isoformat(), "detail": "Document uploaded"}],
        uploaded_at=now,
        expires_at=expires,
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    return doc


def process_document_by_id(document_id: int, manual_csv_mapping: dict[str, str | None] | None = None) -> None:
    """Background-safe entry point: opens its own DB session and runs the pipeline."""
    with SessionLocal() as db:
        doc = db.get(UploadedDocument, document_id)
        if not doc:
            return
        process_document(db, doc, manual_csv_mapping=manual_csv_mapping)


def process_document(
    db: Session,
    doc: UploadedDocument,
    manual_csv_mapping: dict[str, str | None] | None = None,
) -> UploadedDocument:
    """Execute validation -> text/CSV/OCR extraction -> transaction extraction -> validation."""
    try:
        _record_stage(doc, "validating", "Validating stored document integrity")
        db.commit()
        raw_bytes = read_stored_file(doc.storage_key)

        _record_stage(doc, "extracting_text", f"Processing {doc.file_type.upper()} content")
        db.commit()

        candidates: list[CandidateTransaction] = []
        pipeline_warnings: list[str] = []

        if doc.file_type == "pdf":
            pdf_res = extract_pdf(raw_bytes)
            doc.extraction_method = pdf_res.method
            pipeline_warnings.extend(pdf_res.warnings)

            _record_stage(doc, "extracting_transactions", f"Parsing transactions ({pdf_res.method})")
            db.commit()
            candidates = extract_transactions_from_text(
                pdf_res.text,
                source_method=pdf_res.method,
                ocr_confidence=pdf_res.ocr_confidence,
            )

        elif doc.file_type in ("jpg", "png"):
            ocr_res = run_ocr(raw_bytes)
            doc.extraction_method = "image_ocr"
            if not ocr_res.text:
                pipeline_warnings.append("OCR did not detect readable text in the uploaded image.")

            _record_stage(doc, "extracting_transactions", "Parsing transactions from OCR output")
            db.commit()
            candidates = extract_transactions_from_text(
                ocr_res.text,
                source_method="image_ocr",
                ocr_confidence=ocr_res.avg_confidence,
            )

        elif doc.file_type == "csv":
            parsed = parse_csv(raw_bytes, manual_mapping=manual_csv_mapping)
            doc.extraction_method = "csv"
            doc.csv_columns = {"headers": parsed.headers, "mapping": parsed.mapping}
            pipeline_warnings.extend(parsed.warnings)

            _record_stage(doc, "extracting_transactions", f"Extracting {len(parsed.rows)} CSV row(s)")
            db.commit()
            candidates = extract_transactions_from_csv(parsed)

        _record_stage(doc, "validating_data", "Checking formats, missing fields, and duplicates")
        db.commit()

        # Replace existing extracted rows (important when user remaps CSV columns)
        for old in list(doc.transactions):
            db.delete(old)
        db.flush()

        _flag_duplicates(db, doc.user_id, candidates)

        for cand in candidates:
            db.add(
                ExtractedTransaction(
                    document_id=doc.id,
                    user_id=doc.user_id,
                    row_index=cand.row_index,
                    description=cand.description,
                    transaction_date=cand.transaction_date,
                    bank_name=cand.bank_name,
                    card_type=cand.card_type,
                    foreign_currency=cand.foreign_currency,
                    foreign_amount=cand.foreign_amount,
                    actual_inr_debit=cand.actual_inr_debit,
                    bank_exchange_rate=cand.bank_exchange_rate,
                    reference_exchange_rate=cand.reference_exchange_rate,
                    foreign_tx_fee_inr=cand.foreign_tx_fee_inr,
                    gst_inr=cand.gst_inr,
                    other_charges_inr=cand.other_charges_inr,
                    fees_included_in_bank_rate=cand.fees_included_in_bank_rate,
                    field_metadata=cand.field_metadata,
                    overall_status=cand.overall_status,
                    validation_warnings=cand.validation_warnings,
                    is_duplicate=cand.is_duplicate,
                    duplicate_of_id=cand.duplicate_of_id,
                )
            )

        doc.extracted_at = utcnow()
        doc.extracted_data = {
            "transaction_count": len(candidates),
            "warnings": pipeline_warnings,
            "extraction_method": doc.extraction_method,
        }
        doc.error_message = None
        _record_stage(doc, "awaiting_review", f"Extracted {len(candidates)} transaction(s); awaiting user review")
        db.commit()
        db.refresh(doc)
        return doc

    except (PDFExtractionError, OCRUnavailableError, OCRProcessingError, CSVParsingError, ValidationFailure) as exc:
        db.rollback()
        doc = db.get(UploadedDocument, doc.id) or doc
        doc.error_message = str(exc)
        _record_stage(doc, "failed", str(exc))
        db.commit()
        return doc
    except Exception as exc:  # noqa: BLE001
        log.exception("Unexpected document processing failure for doc_id=%s", doc.id)
        db.rollback()
        doc = db.get(UploadedDocument, doc.id) or doc
        doc.error_message = f"Processing failed unexpectedly ({type(exc).__name__})."
        _record_stage(doc, "failed", doc.error_message)
        db.commit()
        return doc


def _flag_duplicates(db: Session, user_id: int, candidates: list[CandidateTransaction]) -> None:
    """Detect duplicates both within the uploaded document and against existing Phase 1 analyses."""
    existing = db.scalars(
        select(HiddenFeeAnalysis).where(HiddenFeeAnalysis.user_id == user_id)
    ).all()
    existing_keys = {
        (r.transaction_date, r.foreign_currency, r.foreign_amount, r.actual_inr_debit): r.id for r in existing
    }

    seen_in_doc: dict[tuple, int] = {}
    for cand in candidates:
        if not (cand.transaction_date and cand.foreign_currency and cand.foreign_amount and cand.actual_inr_debit):
            continue
        key = (cand.transaction_date, cand.foreign_currency, cand.foreign_amount, cand.actual_inr_debit)
        if key in existing_keys:
            cand.is_duplicate = True
            cand.duplicate_of_id = existing_keys[key]
            cand.validation_warnings.append(
                f"Possible duplicate of already analyzed transaction #{existing_keys[key]}."
            )
            if cand.overall_status == "high_confidence":
                cand.overall_status = "needs_review"
        elif key in seen_in_doc:
            cand.is_duplicate = True
            cand.validation_warnings.append(
                f"Duplicate transaction detected within this document (matches row #{seen_in_doc[key] + 1})."
            )
            if cand.overall_status == "high_confidence":
                cand.overall_status = "needs_review"
        else:
            seen_in_doc[key] = cand.row_index


# --------------------------------------------------------------- accessors
def _own_document(db: Session, user: User, document_id: int) -> UploadedDocument:
    doc = db.scalars(
        select(UploadedDocument)
        .options(joinedload(UploadedDocument.transactions))
        .where(UploadedDocument.id == document_id)
    ).first()
    if not doc or doc.user_id != user.id:
        raise NotFoundError("Document not found")
    return doc


def list_documents(db: Session, user: User, limit: int = 50) -> list[DocumentSummaryOut]:
    docs = db.scalars(
        select(UploadedDocument)
        .where(UploadedDocument.user_id == user.id)
        .order_by(UploadedDocument.uploaded_at.desc(), UploadedDocument.id.desc())
        .limit(limit)
    ).all()
    out = []
    for d in docs:
        tx_count = (d.extracted_data or {}).get("transaction_count", 0)
        out.append(
            DocumentSummaryOut(
                id=d.id,
                original_filename=d.original_filename,
                file_type=d.file_type,
                file_size_bytes=d.file_size_bytes,
                processing_status=d.processing_status,
                extraction_method=d.extraction_method,
                transaction_count=tx_count,
                error_message=d.error_message,
                uploaded_at=d.uploaded_at,
                extracted_at=d.extracted_at,
            )
        )
    return out


def get_status(db: Session, user: User, document_id: int) -> DocumentStatusOut:
    doc = _own_document(db, user, document_id)
    return DocumentStatusOut(
        id=doc.id,
        original_filename=doc.original_filename,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        processing_status=doc.processing_status,
        extraction_method=doc.extraction_method,
        stage_history=doc.stage_history or [],
        csv_columns=doc.csv_columns,
        warnings=(doc.extracted_data or {}).get("warnings", []),
        transaction_count=len(doc.transactions),
        error_message=doc.error_message,
        uploaded_at=doc.uploaded_at,
        extracted_at=doc.extracted_at,
    )


def get_transactions(db: Session, user: User, document_id: int) -> list[ExtractedTransactionOut]:
    doc = _own_document(db, user, document_id)
    return [ExtractedTransactionOut.model_validate(t) for t in doc.transactions]


def remap_csv(db: Session, user: User, document_id: int, payload: CsvRemapIn) -> DocumentStatusOut:
    doc = _own_document(db, user, document_id)
    if doc.file_type != "csv":
        raise ValidationFailure("Manual column mapping is only supported for CSV documents.")
    process_document(db, doc, manual_csv_mapping=payload.mapping)
    return get_status(db, user, document_id)


def update_transaction(
    db: Session,
    user: User,
    document_id: int,
    transaction_id: int,
    payload: ExtractedTransactionUpdateIn,
) -> ExtractedTransactionOut:
    doc = _own_document(db, user, document_id)
    tx = db.get(ExtractedTransaction, transaction_id)
    if not tx or tx.document_id != doc.id or tx.user_id != user.id:
        raise NotFoundError("Extracted transaction not found")

    updates = payload.model_dump(exclude_unset=True)
    corrections = dict(tx.user_corrections or {})
    meta = dict(tx.field_metadata or {})

    for k, new_val in updates.items():
        old_val = getattr(tx, k)
        if old_val != new_val:
            corrections[k] = {"before": str(old_val) if old_val is not None else None, "after": str(new_val) if new_val is not None else None}
        setattr(tx, k, new_val)

    # Re-run deterministic validator on updated fields
    cand = CandidateTransaction(
        row_index=tx.row_index,
        description=tx.description,
        transaction_date=tx.transaction_date,
        bank_name=tx.bank_name,
        card_type=tx.card_type,
        foreign_currency=tx.foreign_currency,
        foreign_amount=tx.foreign_amount,
        actual_inr_debit=tx.actual_inr_debit,
        bank_exchange_rate=tx.bank_exchange_rate,
        reference_exchange_rate=tx.reference_exchange_rate,
        foreign_tx_fee_inr=tx.foreign_tx_fee_inr,
        gst_inr=tx.gst_inr,
        other_charges_inr=tx.other_charges_inr,
        fees_included_in_bank_rate=tx.fees_included_in_bank_rate,
    )
    raw_map = {k: (meta.get(k) or {}).get("raw_text") for k in meta}
    validated = validate_candidate(cand, raw_map=raw_map, source="user_reviewed", ocr_confidence=None)
    # Mark user-edited valid fields cleanly as high_confidence from user_edited source
    for edited_field in corrections:
        if edited_field in validated.field_metadata and validated.field_metadata[edited_field]["status"] != "invalid":
            if getattr(tx, edited_field) is not None:
                validated.field_metadata[edited_field]["source"] = "user_edited"
                validated.field_metadata[edited_field]["status"] = "high_confidence"

    tx.field_metadata = validated.field_metadata
    tx.validation_warnings = validated.validation_warnings
    tx.overall_status = validated.overall_status
    tx.user_corrections = corrections
    db.commit()
    db.refresh(tx)
    return ExtractedTransactionOut.model_validate(tx)


def confirm_and_analyze(
    db: Session,
    forex: ForexService,
    user: User,
    document_id: int,
    payload: ConfirmTransactionIn,
) -> HiddenFeeAnalysisOut:
    """Validate user-confirmed transaction with Phase 1 schema and invoke the Phase 1 engine."""
    doc = _own_document(db, user, document_id)
    tx = db.get(ExtractedTransaction, payload.transaction_id)
    if not tx or tx.document_id != doc.id or tx.user_id != user.id:
        raise NotFoundError("Extracted transaction not found")

    # Apply any final edits submitted at confirmation time
    if payload.overrides is not None:
        update_transaction(db, user, document_id, tx.id, payload.overrides)
        db.refresh(tx)

    # Ensure all mandatory fields are present before handing off to Phase 1
    missing = [
        f
        for f in (
            "description",
            "bank_name",
            "card_type",
            "foreign_currency",
            "foreign_amount",
            "transaction_date",
            "actual_inr_debit",
        )
        if getattr(tx, f) is None
    ]
    if missing:
        raise ValidationFailure(
            f"Please complete all mandatory fields before confirming: {', '.join(missing)}.",
            details={"missing_fields": missing},
        )

    # Convert into the exact Phase 1 Pydantic schema (single source of truth!)
    try:
        phase1_input = HiddenFeeAnalyzeIn(
            description=tx.description,
            bank_name=tx.bank_name,
            card_type=tx.card_type,
            foreign_currency=tx.foreign_currency,
            foreign_amount=tx.foreign_amount,
            transaction_date=tx.transaction_date,
            bank_exchange_rate=tx.bank_exchange_rate,
            reference_exchange_rate=tx.reference_exchange_rate,
            actual_inr_debit=tx.actual_inr_debit,
            foreign_tx_fee_inr=tx.foreign_tx_fee_inr,
            gst_inr=tx.gst_inr,
            other_charges_inr=tx.other_charges_inr,
            fees_included_in_bank_rate=tx.fees_included_in_bank_rate,
        )
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailure(f"Confirmed transaction failed Phase 1 validation: {exc}") from exc

    # Call the EXISTING Phase 1 calculation & storage service — never a duplicate engine!
    analysis = hidden_fee_service.analyze_and_save(db, forex, user, phase1_input)

    tx.is_confirmed = True
    tx.linked_analysis_id = analysis.id
    tx.user_confirmed_data = phase1_input.model_dump(mode="json")
    _record_stage(doc, "confirmed", f"Transaction #{tx.id} confirmed and analyzed (report #{analysis.id})")
    db.commit()
    return analysis


def delete_document(db: Session, user: User, document_id: int) -> None:
    doc = _own_document(db, user, document_id)
    storage_key = doc.storage_key
    db.delete(doc)
    db.commit()
    delete_stored_file(storage_key)
