"""Pydantic request/response schemas. Money and rates are Decimals, serialised as strings."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

CurrencyCode = Annotated[str, Field(min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")]
Verification = Literal["verified", "unverified", "demo"]


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ----------------------------------------------------------------------- auth
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=1, max_length=120)

    @field_validator("password")
    @classmethod
    def _strength(cls, v: str) -> str:
        if not (any(c.isalpha() for c in v) and any(c.isdigit() for c in v)):
            raise ValueError("Password must contain at least one letter and one number")
        return v

    @field_validator("full_name")
    @classmethod
    def _name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name must not be blank")
        return v


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class UserOut(ORM):
    id: int
    email: EmailStr
    full_name: str
    default_currency: str
    preferred_bank_id: int | None
    preferred_card_id: int | None
    theme: str
    notify_in_app: bool
    created_at: datetime


class UserUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=1, max_length=120)
    default_currency: CurrencyCode | None = None
    preferred_bank_id: int | None = None
    preferred_card_id: int | None = None
    theme: Literal["light", "dark", "system"] | None = None
    notify_in_app: bool | None = None


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


# ------------------------------------------------------------------ reference
class CurrencyOut(ORM):
    code: str
    name: str
    symbol: str | None
    decimals: int
    is_major: bool


class DataSourceOut(ORM):
    slug: str
    name: str
    kind: str
    url: str | None
    verification_status: Verification
    is_demo: bool
    last_checked_at: datetime | None


class BankOut(ORM):
    id: int
    slug: str
    name: str
    website: str | None
    card_count: int = 0


class FeeRuleOut(ORM):
    id: int
    applies_to: str
    markup_pct: Decimal
    markup_application: str
    fee_pct: Decimal
    fee_fixed_inr: Decimal
    fee_min_inr: Decimal | None
    fee_max_inr: Decimal | None
    gst_pct: Decimal
    limitations: str | None
    effective_from: date
    effective_to: date | None
    verification_status: Verification
    is_demo: bool
    source_url: str | None
    source_reference: str | None
    last_verified_at: datetime | None
    updated_at: datetime
    is_stale: bool = False


class CardOut(BaseModel):
    id: int
    slug: str
    name: str
    card_type: Literal["debit", "credit", "forex"]
    network: str | None
    joining_fee_inr: Decimal | None = None
    annual_fee_inr: Decimal | None = None
    bank_id: int
    bank_name: str
    is_demo: bool
    notes: str | None
    current_rule: FeeRuleOut | None = None


# ----------------------------------------------------------------- calculator
class ExtraChargeIn(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    amount_inr: Decimal = Field(ge=0, le=Decimal("10000000"), max_digits=14, decimal_places=2)


class CalculateIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"), max_digits=16, decimal_places=4)
    source_currency: CurrencyCode
    destination_currency: CurrencyCode = "INR"
    card_id: int | None = None
    transaction_type: Literal["purchase", "atm"] = "purchase"
    custom_markup_pct: Decimal | None = Field(default=None, ge=0, le=Decimal("100"), max_digits=8, decimal_places=4)
    custom_gst_pct: Decimal | None = Field(default=None, ge=0, le=Decimal("100"), max_digits=6, decimal_places=3)
    conversion_rate_override: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=8)
    additional_charges: list[ExtraChargeIn] = Field(default_factory=list, max_length=10)

    @field_validator("source_currency", "destination_currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class RateInfo(BaseModel):
    base: str
    quote: str
    rate: Decimal
    rate_date: date
    fetched_at: datetime
    provider: str
    is_demo: bool
    is_stale: bool
    stale_reason: str | None = None
    note: str


class LineItemOut(BaseModel):
    key: str
    label: str
    amount_inr: Decimal
    kind: str
    charged: bool
    note: str | None = None


class FeeDataInfo(BaseModel):
    card_id: int
    card_name: str
    bank_name: str
    card_type: str
    verification_status: Verification
    is_demo: bool
    effective_from: date
    last_verified_at: datetime | None
    source_url: str | None
    source_reference: str | None
    is_stale: bool
    limitations: str | None


class RateConcepts(BaseModel):
    """The four distinct concepts that must never be conflated."""

    reference_rate: Decimal
    estimated_conversion_rate: Decimal
    estimated_conversion_rate_source: Literal["reference", "user_supplied"]
    estimated_total_inr: Decimal | None
    effective_rate: Decimal | None
    actual_settlement_amount: None = None  # only the issuing bank knows this


class CalculateOut(BaseModel):
    id: int | None = None
    foreign_amount: Decimal
    source_currency: str
    destination_currency: str
    reference_inr: Decimal | None
    line_items: list[LineItemOut]
    total_cost: Decimal
    effective_rate: Decimal
    overhead: Decimal
    overhead_pct: Decimal
    concepts: RateConcepts
    rate: RateInfo
    fee_data: FeeDataInfo | None
    assumptions: list[str]
    warnings: list[str]
    disclaimer: str
    calculated_at: datetime


class CalculationSummary(ORM):
    id: int
    source_currency: str
    destination_currency: str
    amount: Decimal
    total_cost: Decimal
    effective_rate: Decimal
    card_id: int | None
    card_name: str | None = None
    created_at: datetime


class ReportedTransactionIn(BaseModel):
    calculation_id: int | None = None
    card_id: int | None = None
    source_currency: CurrencyCode
    amount: Decimal = Field(gt=0, max_digits=16, decimal_places=4)
    actual_inr_charged: Decimal = Field(gt=0, max_digits=16, decimal_places=2)
    transaction_date: date
    notes: str | None = Field(default=None, max_length=500)


class ReportedTransactionOut(ORM):
    id: int
    calculation_id: int | None
    card_id: int | None
    source_currency: str
    amount: Decimal
    actual_inr_charged: Decimal
    transaction_date: date
    notes: str | None
    created_at: datetime
    estimated_inr: Decimal | None = None
    difference_inr: Decimal | None = None


# ---------------------------------------------------------------------- cards
class CompareIn(BaseModel):
    amount: Decimal = Field(gt=0, le=Decimal("1000000000"), max_digits=16, decimal_places=4)
    source_currency: CurrencyCode
    transaction_type: Literal["purchase", "atm"] = "purchase"
    card_ids: list[int] | None = Field(default=None, max_length=50)
    bank_id: int | None = None
    card_types: list[Literal["debit", "credit", "forex"]] | None = None
    include_demo: bool = True

    @field_validator("source_currency")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class CompareRow(BaseModel):
    rank: int
    card: CardOut
    total_cost: Decimal
    effective_rate: Decimal
    overhead: Decimal
    overhead_pct: Decimal
    extra_vs_cheapest: Decimal
    is_lowest: bool
    line_items: list[LineItemOut]
    fee_data: FeeDataInfo
    warnings: list[str]


class UnavailableCard(BaseModel):
    card: CardOut
    reason: str


class CompareOut(BaseModel):
    foreign_amount: Decimal
    source_currency: str
    reference_inr: Decimal
    rate: RateInfo
    rows: list[CompareRow]
    unavailable: list[UnavailableCard]
    max_savings: Decimal
    assumptions: list[str]
    warnings: list[str]
    disclaimer: str
    compared_at: datetime


# -------------------------------------------------------------------- tracker
class RateOut(BaseModel):
    base: str
    quote: str
    rate: Decimal
    rate_date: date
    fetched_at: datetime
    provider: str
    is_demo: bool
    is_stale: bool
    stale_reason: str | None = None
    change_1d_pct: Decimal | None = None
    change_7d_pct: Decimal | None = None
    change_30d_pct: Decimal | None = None


class RatesResponse(BaseModel):
    rates: list[RateOut]
    errors: list[dict]
    note: str
    provider: str
    provider_description: str
    as_of: datetime


class HistoryPointOut(BaseModel):
    date: date
    rate: Decimal


class HistoryResponse(BaseModel):
    base: str
    quote: str
    days: int
    points: list[HistoryPointOut]
    provider: str
    is_demo: bool
    is_stale: bool
    fetched_at: datetime
    change_pct: Decimal | None
    high: Decimal | None
    low: Decimal | None
    note: str


class FeeChangeOut(BaseModel):
    card_id: int
    card_name: str
    bank_name: str
    applies_to: str
    effective_from: date
    markup_pct: Decimal
    previous_markup_pct: Decimal | None
    fee_pct: Decimal
    fee_fixed_inr: Decimal
    verification_status: Verification
    is_demo: bool
    last_verified_at: datetime | None
    updated_at: datetime
    source_url: str | None
    source_reference: str | None = None
    change_type: Literal["initial", "changed", "unchanged"]


class FeesResponse(BaseModel):
    changes: list[FeeChangeOut]
    latest_verified_update: datetime | None
    note: str


class WatchlistIn(BaseModel):
    base: CurrencyCode
    quote: CurrencyCode = "INR"
    alert_above: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    alert_below: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)

    @field_validator("base", "quote")
    @classmethod
    def _upper(cls, v: str) -> str:
        return v.upper()


class WatchlistUpdate(BaseModel):
    alert_above: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)
    alert_below: Decimal | None = Field(default=None, gt=0, max_digits=18, decimal_places=6)


class WatchlistOut(ORM):
    id: int
    base: str
    quote: str
    alert_above: Decimal | None
    alert_below: Decimal | None
    created_at: datetime
    current_rate: Decimal | None = None
    rate_date: date | None = None
    change_1d_pct: Decimal | None = None
    is_stale: bool = False
    is_demo: bool = False


class NotificationOut(ORM):
    id: int
    kind: str
    title: str
    body: str
    is_read: bool
    created_at: datetime


# ------------------------------------------------------------------ assistant
class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    conversation_id: int | None = None
    calculation_id: int | None = None  # lets the assistant explain a specific result


class Citation(BaseModel):
    document_slug: str
    title: str
    heading: str | None
    verification_status: Verification
    source_url: str | None
    snippet: str


class ChatOut(BaseModel):
    conversation_id: int
    answer: str
    citations: list[Citation]
    grounded: bool
    provider: str
    disclaimer: str


class ConversationOut(ORM):
    id: int
    title: str
    created_at: datetime


class MessageOut(ORM):
    id: int
    role: str
    content: str
    citations: list | None
    created_at: datetime
