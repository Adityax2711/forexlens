"""Pydantic schemas for Phase 2 Document Intelligence APIs."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class StageEventOut(BaseModel):
    stage: str
    timestamp: str
    detail: str | None = None


class DocumentSummaryOut(BaseModel):
    id: int
    original_filename: str
    file_type: Literal["pdf", "jpg", "png", "csv"]
    file_size_bytes: int
    processing_status: str
    extraction_method: str | None = None
    transaction_count: int = 0
    error_message: str | None = None
    uploaded_at: datetime
    extracted_at: datetime | None = None


class DocumentStatusOut(BaseModel):
    id: int
    original_filename: str
    file_type: Literal["pdf", "jpg", "png", "csv"]
    file_size_bytes: int
    processing_status: str
    extraction_method: str | None = None
    stage_history: list[StageEventOut] = Field(default_factory=list)
    csv_columns: dict | None = None
    warnings: list[str] = Field(default_factory=list)
    transaction_count: int = 0
    error_message: str | None = None
    uploaded_at: datetime
    extracted_at: datetime | None = None


class ExtractedTransactionOut(ORMBase):
    id: int
    document_id: int
    row_index: int
    description: str | None
    transaction_date: date | None
    bank_name: str | None
    card_type: Literal["debit", "credit"] | None
    foreign_currency: str | None
    foreign_amount: Decimal | None
    actual_inr_debit: Decimal | None
    bank_exchange_rate: Decimal | None
    reference_exchange_rate: Decimal | None
    foreign_tx_fee_inr: Decimal | None
    gst_inr: Decimal | None
    other_charges_inr: Decimal | None
    fees_included_in_bank_rate: bool
    field_metadata: dict
    overall_status: Literal["high_confidence", "needs_review", "missing", "invalid"]
    validation_warnings: list[str]
    is_duplicate: bool
    duplicate_of_id: int | None
    user_corrections: dict | None
    is_confirmed: bool
    linked_analysis_id: int | None
    created_at: datetime
    updated_at: datetime


class ExtractedTransactionUpdateIn(BaseModel):
    description: str | None = Field(default=None, max_length=250)
    transaction_date: date | None = None
    bank_name: str | None = Field(default=None, max_length=120)
    card_type: Literal["debit", "credit"] | None = None
    foreign_currency: str | None = Field(default=None, min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")
    foreign_amount: Decimal | None = Field(default=None, gt=0, max_digits=16, decimal_places=4)
    actual_inr_debit: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=2)
    bank_exchange_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    reference_exchange_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    foreign_tx_fee_inr: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    gst_inr: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    other_charges_inr: Decimal | None = Field(default=None, ge=0, max_digits=14, decimal_places=2)
    fees_included_in_bank_rate: bool | None = None

    @field_validator("foreign_currency")
    @classmethod
    def _upper(cls, v: str | None) -> str | None:
        return v.upper() if v else None


class CsvRemapIn(BaseModel):
    mapping: dict[str, str | None]


class ConfirmTransactionIn(BaseModel):
    transaction_id: int
    overrides: ExtractedTransactionUpdateIn | None = None
