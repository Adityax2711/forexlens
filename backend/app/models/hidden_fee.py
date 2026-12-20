"""Hidden Fee Detection transaction analysis model."""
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
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database.session import Base, UTCDateTime, utcnow


class HiddenFeeAnalysis(Base):
    """Stores a user's manually entered international transaction and its deterministic fee analysis."""

    __tablename__ = "hidden_fee_analyses"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)

    # Transaction details
    description: Mapped[str] = mapped_column(String(250))
    bank_name: Mapped[str] = mapped_column(String(120))
    card_type: Mapped[str] = mapped_column(String(10))  # debit | credit
    foreign_currency: Mapped[str] = mapped_column(String(3))
    foreign_amount: Mapped[Decimal] = mapped_column(Numeric(20, 4))
    transaction_date: Mapped[date] = mapped_column(Date)

    # Exchange rates & actual debit
    reference_exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    reference_rate_source: Mapped[str] = mapped_column(String(40))  # user_provided | provider_historical | provider_latest | unavailable
    reference_rate_date: Mapped[date | None] = mapped_column(Date)
    bank_exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(20, 8))
    actual_inr_debit: Mapped[Decimal] = mapped_column(Numeric(20, 2))

    # Separately reported fees (user-entered, optional)
    reported_foreign_tx_fee_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reported_gst_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reported_other_charges_inr: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    fees_included_in_bank_rate: Mapped[bool] = mapped_column(Boolean, default=False)

    # Calculated summary figures (Decimal, rounded to paise / 6 dp for rates)
    reference_inr_amount: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    exchange_rate_diff_inr: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    identifiable_charges_inr: Mapped[Decimal] = mapped_column(Numeric(20, 2))
    unexplained_difference_inr: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    total_additional_cost_inr: Mapped[Decimal | None] = mapped_column(Numeric(20, 2))
    effective_exchange_rate: Mapped[Decimal] = mapped_column(Numeric(20, 6))

    # Classification & full structured analysis payload
    analysis_status: Mapped[str] = mapped_column(String(30))
    calculated_charges: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, index=True)

    __table_args__ = (
        CheckConstraint("card_type in ('debit','credit')", name="ck_hfa_card_type"),
        CheckConstraint("foreign_amount > 0", name="ck_hfa_foreign_amount"),
        CheckConstraint("actual_inr_debit > 0", name="ck_hfa_actual_debit"),
        CheckConstraint(
            "analysis_status in ('complete','partial','unverified_difference','incomplete_data')",
            name="ck_hfa_status",
        ),
        Index("ix_hfa_user_date", "user_id", "transaction_date"),
    )
