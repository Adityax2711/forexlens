"""Database models for Phase 2: Document Intelligence & Automated Transaction Extraction."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base, UTCDateTime, utcnow

PROCESSING_STATUSES = (
    "uploaded",
    "validating",
    "extracting_text",
    "extracting_transactions",
    "validating_data",
    "awaiting_review",
    "confirmed",
    "failed",
)


class UploadedDocument(Base):
    """Securely stored financial document (PDF, JPG, PNG, CSV) owned by one user."""

    __tablename__ = "uploaded_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    original_filename: Mapped[str] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(20))  # pdf | jpg | png | csv
    mime_type: Mapped[str] = mapped_column(String(100))
    file_size_bytes: Mapped[int] = mapped_column(Integer)
    sha256_hash: Mapped[str] = mapped_column(String(64), index=True)
    storage_key: Mapped[str] = mapped_column(String(255), unique=True)

    processing_status: Mapped[str] = mapped_column(String(30), default="uploaded")
    stage_history: Mapped[list] = mapped_column(JSON, default=list)
    extraction_method: Mapped[str | None] = mapped_column(String(30))  # pdf_text | pdf_ocr | image_ocr | csv
    csv_columns: Mapped[dict | None] = mapped_column(JSON)
    extracted_data: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)

    uploaded_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)
    extracted_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    expires_at: Mapped[datetime | None] = mapped_column(UTCDateTime)

    transactions: Mapped[list[ExtractedTransaction]] = relationship(
        back_populates="document", cascade="all, delete-orphan", order_by="ExtractedTransaction.row_index"
    )

    __table_args__ = (
        CheckConstraint("file_type in ('pdf','jpg','png','csv')", name="ck_doc_file_type"),
        CheckConstraint("file_size_bytes > 0", name="ck_doc_size_pos"),
        CheckConstraint(
            "processing_status in ('uploaded','validating','extracting_text','extracting_transactions',"
            "'validating_data','awaiting_review','confirmed','failed')",
            name="ck_doc_proc_status",
        ),
        Index("ix_doc_user_uploaded", "user_id", "uploaded_at"),
    )


class ExtractedTransaction(Base):
    """One candidate international transaction extracted from an uploaded document, awaiting user review."""

    __tablename__ = "extracted_transactions"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("uploaded_documents.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    row_index: Mapped[int] = mapped_column(Integer, default=0)

    # Candidate extracted fields (left None when missing; never invented)
    description: Mapped[str | None] = mapped_column(String(250))
    transaction_date: Mapped[date | None] = mapped_column(Date)
    bank_name: Mapped[str | None] = mapped_column(String(120))
    card_type: Mapped[str | None] = mapped_column(String(10))  # debit | credit
    foreign_currency: Mapped[str | None] = mapped_column(String(3))
    foreign_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 4))
    actual_inr_debit: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    bank_exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    reference_exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    foreign_tx_fee_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    gst_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    other_charges_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    fees_included_in_bank_rate: Mapped[bool] = mapped_column(Boolean, default=False)

    # Field-level provenance, confidence, and validation
    field_metadata: Mapped[dict] = mapped_column(JSON, default=dict)
    overall_status: Mapped[str] = mapped_column(String(20), default="needs_review")
    validation_warnings: Mapped[list] = mapped_column(JSON, default=list)
    is_duplicate: Mapped[bool] = mapped_column(Boolean, default=False)
    duplicate_of_id: Mapped[int | None] = mapped_column(Integer)

    # Review & Phase 1 linkage
    user_corrections: Mapped[dict | None] = mapped_column(JSON)
    user_confirmed_data: Mapped[dict | None] = mapped_column(JSON)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    linked_analysis_id: Mapped[int | None] = mapped_column(
        ForeignKey("hidden_fee_analyses.id", ondelete="SET NULL"), index=True
    )

    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    document: Mapped[UploadedDocument] = relationship(back_populates="transactions")

    __table_args__ = (
        CheckConstraint("card_type is null or card_type in ('debit','credit')", name="ck_ext_card_type"),
        CheckConstraint(
            "overall_status in ('high_confidence','needs_review','missing','invalid')",
            name="ck_ext_overall_status",
        ),
    )
