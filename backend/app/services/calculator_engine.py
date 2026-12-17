"""Transparent forex cost calculation engine.

Pure functions, `Decimal` arithmetic only, no I/O. Fee configuration is passed
in (loaded from the database by `calculator_service`), never hardcoded here.

Model
-----
Terminology (kept distinct on purpose, see `CostBreakdown`):
  1. reference rate        - mid-market data from an exchange-rate provider
  2. estimated conversion  - the rate we assume the card network will apply
                             (= reference rate unless the user supplies one)
  3. estimated amount      - total INR we expect to be billed
  4. actual settlement     - only the issuing bank knows this; never produced here

Double-count avoidance
  * `separate_line`   : markup is billed on top of the network-converted amount
                        and appears as its own line.
  * `embedded_in_rate`: the card's quoted rate already contains the margin. The
                        margin is reported as an informational line and is
                        *not* added again to the total.
  * GST applies to the bank's markup and fees only, never to the principal.
  * Every rupee amount is rounded once (ROUND_HALF_UP, paise) and the total is
    the exact sum of the rounded lines, so the itemised breakdown always adds up.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

PAISE = Decimal("0.01")
RATE_DP = Decimal("0.000001")
HUNDRED = Decimal("100")
ZERO = Decimal("0")

LineKind = Literal["principal", "markup", "fee", "tax", "extra", "info"]


def money(value: Decimal) -> Decimal:
    """Round to paise, half-up (the convention used on Indian card statements)."""
    return value.quantize(PAISE, rounding=ROUND_HALF_UP)


def to_decimal(value: object) -> Decimal:
    """Convert safely; floats go through str() so 0.1 stays 0.1."""
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


@dataclass(frozen=True)
class FeeRule:
    markup_pct: Decimal = ZERO
    markup_application: str = "separate_line"  # or "embedded_in_rate"
    fee_pct: Decimal = ZERO
    fee_fixed_inr: Decimal = ZERO
    fee_min_inr: Decimal | None = None
    fee_max_inr: Decimal | None = None
    gst_pct: Decimal = Decimal("18")

    def __post_init__(self) -> None:
        if self.markup_application not in ("separate_line", "embedded_in_rate"):
            raise ValueError(f"unknown markup_application: {self.markup_application}")
        for name in ("markup_pct", "fee_pct", "fee_fixed_inr", "gst_pct"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} must not be negative")


@dataclass(frozen=True)
class ExtraCharge:
    label: str
    amount_inr: Decimal


@dataclass
class LineItem:
    key: str
    label: str
    amount_inr: Decimal
    kind: LineKind
    charged: bool = True  # False => informational, excluded from total
    note: str | None = None


@dataclass
class CostBreakdown:
    foreign_amount: Decimal
    reference_rate: Decimal
    conversion_rate: Decimal  # estimated network conversion rate (before bank markup)
    conversion_rate_source: str  # "reference" | "user_supplied"
    reference_inr: Decimal  # amount x reference rate: what the money is "worth" mid-market
    line_items: list[LineItem] = field(default_factory=list)
    total_inr: Decimal = ZERO
    effective_rate: Decimal = ZERO  # total_inr / foreign_amount
    overhead_inr: Decimal = ZERO  # total - reference_inr
    overhead_pct: Decimal = ZERO  # overhead as % of reference_inr
    assumptions: list[str] = field(default_factory=list)

    @property
    def charged_sum(self) -> Decimal:
        return sum((li.amount_inr for li in self.line_items if li.charged), ZERO)


def calculate_cost(
    *,
    foreign_amount: Decimal,
    reference_rate: Decimal,
    rule: FeeRule | None,
    conversion_rate_override: Decimal | None = None,
    extra_charges: list[ExtraCharge] | None = None,
) -> CostBreakdown:
    """Compute an itemised INR cost estimate for a foreign-currency transaction.

    `rule=None` returns a pure reference conversion with no bank charges.
    """
    if foreign_amount <= 0:
        raise ValueError("amount must be positive")
    if reference_rate <= 0:
        raise ValueError("reference rate must be positive")
    if conversion_rate_override is not None and conversion_rate_override <= 0:
        raise ValueError("conversion rate override must be positive")

    conv_rate = conversion_rate_override or reference_rate
    conv_source = "user_supplied" if conversion_rate_override else "reference"
    reference_inr = money(foreign_amount * reference_rate)
    network_inr = money(foreign_amount * conv_rate)

    out = CostBreakdown(
        foreign_amount=foreign_amount,
        reference_rate=reference_rate,
        conversion_rate=conv_rate,
        conversion_rate_source=conv_source,
        reference_inr=reference_inr,
    )
    items = out.line_items

    if conv_source == "reference":
        out.assumptions.append(
            "The card network's actual conversion rate is not available in advance; the reference "
            "rate is used as the estimated conversion rate."
        )
    else:
        out.assumptions.append("You supplied the network conversion rate; it is used as-is.")

    # ---- principal -------------------------------------------------------
    markup_amount = ZERO
    if rule is None:
        items.append(LineItem("converted", "Converted amount (reference rate)", network_inr, "principal"))
    else:
        base_markup = money(network_inr * rule.markup_pct / HUNDRED)
        if rule.markup_application == "embedded_in_rate":
            # Quoted card rate already contains the margin: one principal line,
            # margin shown for transparency but not charged a second time.
            quoted_inr = money(foreign_amount * conv_rate * (1 + rule.markup_pct / HUNDRED))
            markup_amount = quoted_inr - network_inr
            items.append(
                LineItem(
                    "converted",
                    "Converted amount at card's quoted rate",
                    quoted_inr,
                    "principal",
                    note="Includes the card's margin; it is not charged again below.",
                )
            )
            items.append(
                LineItem(
                    "markup_included",
                    f"of which forex margin ({_pct(rule.markup_pct)}%)",
                    markup_amount,
                    "info",
                    charged=False,
                    note="Already included in the converted amount above.",
                )
            )
            out.assumptions.append(
                "This card quotes a rate that already includes its margin, so the margin is not added again."
            )
        else:
            items.append(LineItem("converted", "Converted amount (before bank charges)", network_inr, "principal"))
            markup_amount = base_markup
            if rule.markup_pct > 0:
                items.append(
                    LineItem("markup", f"Bank forex markup ({_pct(rule.markup_pct)}%)", markup_amount, "markup")
                )

        # ---- transaction fee --------------------------------------------
        fee_amount = ZERO
        if rule.fee_pct > 0 or rule.fee_fixed_inr > 0:
            raw = network_inr * rule.fee_pct / HUNDRED + rule.fee_fixed_inr
            if rule.fee_min_inr is not None:
                raw = max(raw, rule.fee_min_inr)
            if rule.fee_max_inr is not None:
                raw = min(raw, rule.fee_max_inr)
            fee_amount = money(raw)
            parts = []
            if rule.fee_pct > 0:
                parts.append(f"{_pct(rule.fee_pct)}%")
            if rule.fee_fixed_inr > 0:
                parts.append(f"flat ₹{rule.fee_fixed_inr:,.2f}")
            items.append(
                LineItem("fee", f"Foreign transaction fee ({' + '.join(parts)})", fee_amount, "fee")
            )

        # ---- GST on bank charges only -----------------------------------
        taxable = markup_amount + fee_amount
        if taxable > 0 and rule.gst_pct > 0:
            gst = money(taxable * rule.gst_pct / HUNDRED)
            items.append(
                LineItem(
                    "gst",
                    f"GST ({_pct(rule.gst_pct)}% on markup and fees)",
                    gst,
                    "tax",
                    note="Charged on the bank's markup/fees, not on the converted principal.",
                )
            )
        out.assumptions.append(
            "GST is applied to the bank's forex markup and fees only. Other taxes (for example TCS under "
            "the Liberalised Remittance Scheme) are not included."
        )

    # ---- user-declared extra charges (not taxed, not rate-based) -----------
    for i, extra in enumerate(extra_charges or []):
        if extra.amount_inr < 0:
            raise ValueError("extra charges must not be negative")
        items.append(LineItem(f"extra_{i}", extra.label, money(extra.amount_inr), "extra"))

    # ---- totals ------------------------------------------------------------
    out.total_inr = out.charged_sum
    out.effective_rate = (out.total_inr / foreign_amount).quantize(RATE_DP, rounding=ROUND_HALF_UP)
    out.overhead_inr = out.total_inr - reference_inr
    out.overhead_pct = (
        (out.overhead_inr / reference_inr * HUNDRED).quantize(PAISE, rounding=ROUND_HALF_UP)
        if reference_inr > 0
        else ZERO
    )
    return out


def _pct(value: Decimal) -> str:
    """Format a percentage without trailing zeros (3.5000 -> 3.5)."""
    s = f"{value.normalize():f}"
    return s
