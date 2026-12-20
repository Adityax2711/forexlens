"""Pydantic schemas for the Hidden Fee Detection module."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas import CurrencyCode


class ORMBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class HiddenFeeAnalyzeIn(BaseModel):
    description: str = Field(min_length=1, max_length=250)
    bank_name: str = Field(min_length=1, max_length=120)
    card_type: Literal["debit", "credit"]
    foreign_currency: CurrencyCode
    foreign_amount: Decimal = Field(gt=0, le=Decimal("1000000000"), max_digits=16, decimal_places=4)
    transaction_date: date
    bank_exchange_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    reference_exchange_rate: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    actual_inr_debit: Decimal = Field(gt=0, le=Decimal("100000000000"), max_digits=18, decimal_places=2)
    foreign_tx_fee_inr: Decimal | None = Field(default=None, ge=0, le=Decimal("100000000"), max_digits=14, decimal_places=2)
    gst_inr: Decimal | None = Field(default=None, ge=0, le=Decimal("100000000"), max_digits=14, decimal_places=2)
    other_charges_inr: Decimal | None = Field(default=None, ge=0, le=Decimal("100000000"), max_digits=14, decimal_places=2)
    fees_included_in_bank_rate: bool = False

    @field_validator("foreign_currency")
    @classmethod
    def _upper_cur(cls, v: str) -> str:
        return v.upper()

    @field_validator("description", "bank_name")
    @classmethod
    def _non_blank(cls, v: str) -> str:
        s = v.strip()
        if not s:
            raise ValueError("Must not be blank")
        return s

    @field_validator("transaction_date")
    @classmethod
    def _not_far_future(cls, v: date) -> date:
        if v > date.today():
            raise ValueError("Transaction date cannot be in the future")
        return v


class DetectedChargeOut(BaseModel):
    category: Literal[
        "currency_conversion_difference",
        "foreign_transaction_fee",
        "gst",
        "other_identifiable_charges",
        "unexplained_difference",
    ]
    label: str
    amount_inr: Decimal
    calculation_method: str
    source: str
    status: Literal["verified", "user_provided", "estimated", "unexplained"]
    note: str | None = None


class ExplanationOut(BaseModel):
    summary: str
    identified_charges: list[str]
    unexplained_note: str | None = None
    improvement_suggestions: list[str]


class HiddenFeeAnalysisOut(BaseModel):
    id: int
    description: str
    bank_name: str
    card_type: Literal["debit", "credit"]
    foreign_currency: str
    foreign_amount: Decimal
    transaction_date: date
    reference_exchange_rate: Decimal | None
    reference_rate_source: str
    reference_rate_date: date | None
    bank_exchange_rate: Decimal | None
    actual_inr_debit: Decimal
    reported_foreign_tx_fee_inr: Decimal | None
    reported_gst_inr: Decimal | None
    reported_other_charges_inr: Decimal | None
    fees_included_in_bank_rate: bool
    reference_inr_amount: Decimal | None
    bank_converted_inr: Decimal | None
    exchange_rate_diff: Decimal | None
    exchange_rate_diff_inr: Decimal | None
    identifiable_charges_inr: Decimal
    unexplained_difference_inr: Decimal | None
    total_additional_cost_inr: Decimal | None
    additional_cost_pct: Decimal | None
    effective_exchange_rate: Decimal
    analysis_status: Literal["complete", "partial", "unverified_difference", "incomplete_data"]
    charges: list[DetectedChargeOut]
    warnings: list[str]
    assumptions: list[str]
    unverified_cost_notice: str | None = None
    explanation: ExplanationOut
    created_at: datetime


class HiddenFeeHistoryItem(ORMBase):
    id: int
    description: str
    bank_name: str
    card_type: str
    foreign_currency: str
    foreign_amount: Decimal
    transaction_date: date
    actual_inr_debit: Decimal
    reference_inr_amount: Decimal | None
    identifiable_charges_inr: Decimal
    unexplained_difference_inr: Decimal | None
    total_additional_cost_inr: Decimal | None
    effective_exchange_rate: Decimal
    analysis_status: str
    created_at: datetime
