"""Reference data: sources, banks, cards, fee rules, currencies.

Every financial record carries source information, a verification status and
timestamps. `is_demo` marks illustrative data that is kept apart from verified
production data and is always labelled as such in the API and UI.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.session import Base, UTCDateTime, utcnow

VERIFICATION_STATUSES = ("verified", "unverified", "demo")


class DataSource(Base):
    __tablename__ = "data_sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(40))  # rate_provider | bank_document | secondary | demo
    url: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    last_checked_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    __table_args__ = (
        CheckConstraint("verification_status in ('verified','unverified','demo')", name="ck_source_verif"),
    )


class Bank(Base):
    __tablename__ = "banks"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(60), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    website: Mapped[str | None] = mapped_column(String(300))
    country: Mapped[str] = mapped_column(String(2), default="IN")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    cards: Mapped[list[Card]] = relationship(back_populates="bank", cascade="all, delete-orphan")


class Card(Base):
    __tablename__ = "cards"

    id: Mapped[int] = mapped_column(primary_key=True)
    bank_id: Mapped[int] = mapped_column(ForeignKey("banks.id", ondelete="CASCADE"), index=True)
    slug: Mapped[str] = mapped_column(String(100), unique=True)
    name: Mapped[str] = mapped_column(String(160))
    card_type: Mapped[str] = mapped_column(String(10))  # debit | credit | forex
    network: Mapped[str | None] = mapped_column(String(20))  # Visa | Mastercard | RuPay | ...
    joining_fee_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    annual_fee_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    notes: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)

    bank: Mapped[Bank] = relationship(back_populates="cards")
    fee_rules: Mapped[list[CardFeeRule]] = relationship(
        back_populates="card", cascade="all, delete-orphan", order_by="CardFeeRule.effective_from.desc()"
    )

    __table_args__ = (
        CheckConstraint("card_type in ('debit','credit','forex')", name="ck_card_type"),
        Index("ix_cards_type", "card_type"),
    )


class CardFeeRule(Base):
    """A versioned, effective-dated fee configuration for one card.

    The calculator reads these values; nothing about fees is hardcoded in code.
    `markup_application` controls double-count avoidance:
      - separate_line: markup is billed on top of the network conversion
      - embedded_in_rate: the card's quoted rate already contains the margin;
        the margin is reported for transparency but not charged twice.
    """

    __tablename__ = "card_fee_rules"

    id: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[int] = mapped_column(ForeignKey("cards.id", ondelete="CASCADE"), index=True)
    applies_to: Mapped[str] = mapped_column(String(10), default="purchase")  # purchase | atm
    markup_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0"))
    markup_application: Mapped[str] = mapped_column(String(20), default="separate_line")
    fee_pct: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("0"))
    fee_fixed_inr: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0"))
    fee_min_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    fee_max_inr: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    gst_pct: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=Decimal("18"))
    limitations: Mapped[str | None] = mapped_column(Text)
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)  # null = currently effective
    verification_status: Mapped[str] = mapped_column(String(20), default="unverified")
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("data_sources.id"))
    source_url: Mapped[str | None] = mapped_column(String(500))
    source_reference: Mapped[str | None] = mapped_column(String(300))
    last_verified_at: Mapped[datetime | None] = mapped_column(UTCDateTime)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)

    card: Mapped[Card] = relationship(back_populates="fee_rules")
    source: Mapped[DataSource | None] = relationship()

    __table_args__ = (
        CheckConstraint("markup_pct >= 0 and markup_pct <= 100", name="ck_rule_markup"),
        CheckConstraint("fee_pct >= 0 and fee_pct <= 100", name="ck_rule_feepct"),
        CheckConstraint("gst_pct >= 0 and gst_pct <= 100", name="ck_rule_gst"),
        CheckConstraint("fee_fixed_inr >= 0", name="ck_rule_fixed"),
        CheckConstraint("markup_application in ('separate_line','embedded_in_rate')", name="ck_rule_app"),
        CheckConstraint("applies_to in ('purchase','atm')", name="ck_rule_applies"),
        CheckConstraint("verification_status in ('verified','unverified','demo')", name="ck_rule_verif"),
        CheckConstraint("effective_to is null or effective_to >= effective_from", name="ck_rule_dates"),
        UniqueConstraint("card_id", "applies_to", "effective_from", name="uq_rule_version"),
        Index("ix_rule_lookup", "card_id", "applies_to", "effective_from"),
    )


class Currency(Base):
    __tablename__ = "currencies"

    code: Mapped[str] = mapped_column(String(3), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    symbol: Mapped[str | None] = mapped_column(String(8))
    decimals: Mapped[int] = mapped_column(Integer, default=2)
    is_major: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
