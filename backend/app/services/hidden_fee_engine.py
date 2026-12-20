"""Deterministic Hidden Fee Detection Engine (Phase 1).

Pure Python `Decimal` arithmetic, zero I/O, zero floating-point math.

Core guarantees:
- Never uses floating-point arithmetic for monetary calculations.
- Never double-counts fees already included in the bank's conversion rate.
- Never assumes all additional differences are bank fees.
- Never invents missing fee values or assumes a GST rate without a verified rule.
- Clearly classifies every component as: verified | user_provided | estimated | unexplained.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Literal

from app.services.calculator_engine import HUNDRED, PAISE, RATE_DP, ZERO, money

ChargeCategory = Literal[
    "currency_conversion_difference",
    "foreign_transaction_fee",
    "gst",
    "other_identifiable_charges",
    "unexplained_difference",
]

ChargeStatus = Literal["verified", "user_provided", "estimated", "unexplained"]

AnalysisStatus = Literal["complete", "partial", "unverified_difference", "incomplete_data"]

ReferenceRateSource = Literal["user_provided", "provider_historical", "provider_latest", "unavailable"]

UNVERIFIED_COST_NOTICE = "Additional cost detected, but its exact source could not be verified."


@dataclass(frozen=True)
class HiddenFeeInput:
    foreign_currency: str
    foreign_amount: Decimal
    actual_inr_debit: Decimal
    reference_rate: Decimal | None = None
    reference_rate_source: ReferenceRateSource = "unavailable"
    reference_rate_date: date | None = None
    bank_exchange_rate: Decimal | None = None
    foreign_tx_fee_inr: Decimal | None = None
    gst_inr: Decimal | None = None
    other_charges_inr: Decimal | None = None
    fees_included_in_bank_rate: bool = False
    # Optional verified GST rule (ONLY populated from verified official rules; never assumed)
    verified_gst_pct: Decimal | None = None
    verified_gst_source: str | None = None


@dataclass(frozen=True)
class DetectedCharge:
    category: ChargeCategory
    label: str
    amount_inr: Decimal
    calculation_method: str
    source: str
    status: ChargeStatus
    note: str | None = None


@dataclass(frozen=True)
class DeterministicExplanation:
    summary: str
    identified_charges: list[str]
    unexplained_note: str | None
    improvement_suggestions: list[str]


@dataclass
class HiddenFeeResult:
    foreign_currency: str
    foreign_amount: Decimal
    actual_inr_debit: Decimal
    effective_exchange_rate: Decimal
    reference_exchange_rate: Decimal | None
    reference_rate_source: ReferenceRateSource
    reference_rate_date: date | None
    bank_exchange_rate: Decimal | None
    reference_inr_amount: Decimal | None
    bank_converted_inr: Decimal | None
    exchange_rate_diff: Decimal | None
    exchange_rate_diff_inr: Decimal | None
    identifiable_charges_inr: Decimal
    unexplained_difference_inr: Decimal | None
    total_additional_cost_inr: Decimal | None
    additional_cost_pct: Decimal | None
    analysis_status: AnalysisStatus
    charges: list[DetectedCharge] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    unverified_cost_notice: str | None = None
    explanation: DeterministicExplanation | None = None


def analyze_hidden_fees(inp: HiddenFeeInput) -> HiddenFeeResult:
    """Run deterministic hidden-fee detection on a single international transaction."""
    if inp.foreign_amount <= ZERO:
        raise ValueError("foreign_amount must be positive")
    if inp.actual_inr_debit <= ZERO:
        raise ValueError("actual_inr_debit must be positive")
    if inp.reference_rate is not None and inp.reference_rate <= ZERO:
        raise ValueError("reference_rate must be positive")
    if inp.bank_exchange_rate is not None and inp.bank_exchange_rate <= ZERO:
        raise ValueError("bank_exchange_rate must be positive")
    for field_name in ("foreign_tx_fee_inr", "gst_inr", "other_charges_inr", "verified_gst_pct"):
        val = getattr(inp, field_name)
        if val is not None and val < ZERO:
            raise ValueError(f"{field_name} must not be negative")

    actual_debit = money(inp.actual_inr_debit)
    effective_rate = (actual_debit / inp.foreign_amount).quantize(RATE_DP, rounding=ROUND_HALF_UP)

    charges: list[DetectedCharge] = []
    warnings: list[str] = []
    assumptions: list[str] = []

    # 1. Expected INR equivalent using reference exchange rate (if available)
    reference_inr: Decimal | None = None
    total_additional: Decimal | None = None
    additional_pct: Decimal | None = None

    if inp.reference_rate is not None:
        reference_inr = money(inp.foreign_amount * inp.reference_rate)
        total_additional = actual_debit - reference_inr
        if reference_inr > ZERO:
            additional_pct = (total_additional / reference_inr * HUNDRED).quantize(PAISE, rounding=ROUND_HALF_UP)
        if inp.reference_rate_source == "user_provided":
            assumptions.append("Reference INR equivalent is computed from the reference exchange rate you provided.")
        elif inp.reference_rate_source == "provider_historical":
            assumptions.append(
                f"Reference INR equivalent uses the published reference rate for {inp.reference_rate_date}. "
                "Reference rates are mid-market benchmarks, not guaranteed bank or card-network settlement rates."
            )
        elif inp.reference_rate_source == "provider_latest":
            assumptions.append(
                "Historical reference rate for the exact transaction date was unavailable; the latest available "
                "reference rate was used as an approximation."
            )
            warnings.append(
                "Used the latest available reference rate instead of the exact transaction-date rate. "
                "Rate movements between the transaction date and today may affect the estimated difference."
            )
    else:
        warnings.append(
            "No reference exchange rate was provided or retrieved from the rate provider, so total difference "
            "versus mid-market value could not be calculated."
        )

    # 2. Separately reported fees (user-provided; never invented)
    fx_fee = money(inp.foreign_tx_fee_inr) if inp.foreign_tx_fee_inr is not None else ZERO
    other_fee = money(inp.other_charges_inr) if inp.other_charges_inr is not None else ZERO

    # 3. GST: ONLY when user-provided OR reliably computed from a verified applicable rule
    gst_amount = ZERO
    gst_charge: DetectedCharge | None = None
    if inp.gst_inr is not None and inp.gst_inr > ZERO:
        gst_amount = money(inp.gst_inr)
        gst_charge = DetectedCharge(
            category="gst",
            label="GST on international transaction charges",
            amount_inr=gst_amount,
            calculation_method="Directly entered from bank statement",
            source="User-provided statement value",
            status="user_provided",
        )
    elif inp.gst_inr is None and inp.verified_gst_pct is not None and fx_fee > ZERO:
        gst_amount = money(fx_fee * inp.verified_gst_pct / HUNDRED)
        if gst_amount > ZERO:
            gst_charge = DetectedCharge(
                category="gst",
                label=f"GST ({_pct(inp.verified_gst_pct)}% on foreign transaction fee)",
                amount_inr=gst_amount,
                calculation_method=f"{_pct(inp.verified_gst_pct)}% x INR {fx_fee:,.2f}",
                source=inp.verified_gst_source or "Verified applicable GST rule",
                status="verified",
            )

    explicit_fees_sum = fx_fee + gst_amount + other_fee

    # 4. Exchange rate difference (only when BOTH bank rate and reference rate are available)
    bank_converted_inr: Decimal | None = None
    exchange_rate_diff: Decimal | None = None
    exchange_rate_diff_inr: Decimal | None = None

    if inp.bank_exchange_rate is not None:
        bank_converted_inr = money(inp.foreign_amount * inp.bank_exchange_rate)
        if inp.reference_rate is not None and reference_inr is not None:
            exchange_rate_diff = (inp.bank_exchange_rate - inp.reference_rate).quantize(RATE_DP, rounding=ROUND_HALF_UP)
            raw_rate_diff_inr = bank_converted_inr - reference_inr

            if inp.fees_included_in_bank_rate and explicit_fees_sum > ZERO:
                # Avoid double-counting: separate fees are already baked into the quoted bank rate.
                exchange_rate_diff_inr = raw_rate_diff_inr - explicit_fees_sum
                assumptions.append(
                    "Separately entered fees were marked as already included in the bank exchange rate, so they were "
                    "deducted from the raw rate difference to prevent double-counting."
                )
            else:
                exchange_rate_diff_inr = raw_rate_diff_inr
                if (
                    total_additional is not None
                    and total_additional >= ZERO
                    and raw_rate_diff_inr > ZERO
                    and explicit_fees_sum > ZERO
                    and (raw_rate_diff_inr + explicit_fees_sum) > total_additional
                ):
                    warnings.append(
                        "The bank exchange rate difference plus separately entered fees exceeds the total difference "
                        "between your actual INR debit and the reference value. Your bank's quoted exchange rate may "
                        "already include some of these fees. Enable 'Fees included in bank rate' to avoid double-counting."
                    )

            if exchange_rate_diff_inr != ZERO:
                method = (
                    f"({inp.foreign_amount.normalize():f} {inp.foreign_currency} x {inp.bank_exchange_rate.normalize():f}) "
                    f"- ({inp.foreign_amount.normalize():f} {inp.foreign_currency} x {inp.reference_rate.normalize():f})"
                )
                if inp.fees_included_in_bank_rate and explicit_fees_sum > ZERO:
                    method += f" - INR {explicit_fees_sum:,.2f} (embedded fees deducted)"
                charges.append(
                    DetectedCharge(
                        category="currency_conversion_difference",
                        label="Currency conversion difference (bank rate vs reference rate)",
                        amount_inr=exchange_rate_diff_inr,
                        calculation_method=method,
                        source=(
                            f"User-provided bank rate ({inp.bank_exchange_rate.normalize():f}) vs "
                            f"{_ref_source_label(inp.reference_rate_source)} ({inp.reference_rate.normalize():f})"
                        ),
                        status="estimated",
                        note=(
                            "Estimated against a reference benchmark rate; actual card-network conversion rates "
                            "depend on settlement timing."
                        ),
                    )
                )

    if fx_fee > ZERO:
        charges.append(
            DetectedCharge(
                category="foreign_transaction_fee",
                label="Foreign transaction / forex markup fee",
                amount_inr=fx_fee,
                calculation_method="Directly entered from bank statement",
                source="User-provided statement value",
                status="user_provided",
            )
        )

    if gst_charge is not None:
        charges.append(gst_charge)

    if other_fee > ZERO:
        charges.append(
            DetectedCharge(
                category="other_identifiable_charges",
                label="Other identifiable charges",
                amount_inr=other_fee,
                calculation_method="Directly entered from bank statement",
                source="User-provided statement value",
                status="user_provided",
            )
        )

    # 5. Identifiable additional charges & remaining unexplained difference
    identifiable_total = sum((c.amount_inr for c in charges), ZERO)
    unexplained: Decimal | None = None
    unverified_notice: str | None = None

    if total_additional is not None:
        unexplained = total_additional - identifiable_total
        if unexplained != ZERO:
            if unexplained > ZERO:
                unverified_notice = UNVERIFIED_COST_NOTICE
                note = (
                    f"{UNVERIFIED_COST_NOTICE} Possible causes include card-network settlement rate differences, "
                    "unreported bank forex markup, GST, dynamic currency conversion, or merchant surcharges."
                )
            else:
                note = (
                    "Your actual INR debit is lower than the reference amount plus reported charges. "
                    "This can happen due to favorable settlement-date rate movement, rounding, rebates, or "
                    "overlapping fee entries."
                )
            charges.append(
                DetectedCharge(
                    category="unexplained_difference",
                    label="Unexplained difference",
                    amount_inr=unexplained,
                    calculation_method="Actual INR debit - Reference INR equivalent - Identifiable additional charges",
                    source="Residual calculated by ForexLens fee detection engine",
                    status="unexplained",
                    note=note,
                )
            )

    # 6. Analysis status
    if reference_inr is None:
        status: AnalysisStatus = "incomplete_data"
    elif unexplained == ZERO and not any("double-counting" in w for w in warnings):
        status = "complete"
    elif total_additional is not None and total_additional > ZERO and identifiable_total == ZERO:
        status = "unverified_difference"
    else:
        status = "partial"

    result = HiddenFeeResult(
        foreign_currency=inp.foreign_currency.upper(),
        foreign_amount=inp.foreign_amount,
        actual_inr_debit=actual_debit,
        effective_exchange_rate=effective_rate,
        reference_exchange_rate=inp.reference_rate,
        reference_rate_source=inp.reference_rate_source,
        reference_rate_date=inp.reference_rate_date,
        bank_exchange_rate=inp.bank_exchange_rate,
        reference_inr_amount=reference_inr,
        bank_converted_inr=bank_converted_inr,
        exchange_rate_diff=exchange_rate_diff,
        exchange_rate_diff_inr=exchange_rate_diff_inr,
        identifiable_charges_inr=identifiable_total,
        unexplained_difference_inr=unexplained,
        total_additional_cost_inr=total_additional,
        additional_cost_pct=additional_pct,
        analysis_status=status,
        charges=charges,
        warnings=warnings,
        assumptions=assumptions,
        unverified_cost_notice=unverified_notice,
    )
    result.explanation = build_explanation(result, inp)
    return result


def build_explanation(res: HiddenFeeResult, inp: HiddenFeeInput) -> DeterministicExplanation:
    """Generate plain-language deterministic financial insights from the calculated result."""
    cur = res.foreign_currency
    amt_str = f"{res.foreign_amount.normalize():f} {cur}"

    if res.reference_inr_amount is None or res.total_additional_cost_inr is None:
        summary = (
            f"You were debited INR {res.actual_inr_debit:,.2f} for {amt_str} "
            f"(an effective rate of INR {res.effective_exchange_rate:f} per {cur}). "
            "Because no reference exchange rate was available for comparison, we cannot determine the total "
            "difference against the mid-market benchmark yet."
        )
    elif res.total_additional_cost_inr == ZERO:
        summary = (
            f"Your actual debit of INR {res.actual_inr_debit:,.2f} for {amt_str} matches the reference INR "
            f"equivalent of INR {res.reference_inr_amount:,.2f} exactly, with no additional cost detected."
        )
    elif res.total_additional_cost_inr > ZERO:
        pct_part = f" ({res.additional_cost_pct:f}%)" if res.additional_cost_pct is not None else ""
        summary = (
            f"Your bank debited INR {res.actual_inr_debit:,.2f} for {amt_str}, which is INR "
            f"{res.total_additional_cost_inr:,.2f}{pct_part} higher than the reference INR equivalent of "
            f"INR {res.reference_inr_amount:,.2f} (effective rate: INR {res.effective_exchange_rate:f} vs "
            f"reference rate: INR {res.reference_exchange_rate.normalize():f})."
        )
    else:
        saved = abs(res.total_additional_cost_inr)
        summary = (
            f"Your bank debited INR {res.actual_inr_debit:,.2f} for {amt_str}, which is INR {saved:,.2f} lower "
            f"than the reference INR equivalent of INR {res.reference_inr_amount:,.2f}. This usually happens "
            "when the exchange rate moved in your favor between the transaction date and the settlement date."
        )

    identified: list[str] = []
    for c in res.charges:
        if c.category == "unexplained_difference":
            continue
        status_label = c.status.replace("_", " ").capitalize()
        identified.append(f"{c.label}: INR {c.amount_inr:,.2f} ({status_label} — {c.source}).")

    unexplained_note: str | None = None
    if res.unexplained_difference_inr is not None and res.unexplained_difference_inr > ZERO:
        unexplained_note = (
            f"{UNVERIFIED_COST_NOTICE} INR {res.unexplained_difference_inr:,.2f} of the extra cost could not be "
            "attributed to a verified or user-provided charge. Do not assume this entire amount is a single bank fee—"
            "it may combine card-network settlement rate differences, an unreported forex markup, GST, or merchant fees."
        )
    elif res.unexplained_difference_inr is not None and res.unexplained_difference_inr < ZERO:
        unexplained_note = (
            f"There is a negative residual of INR {res.unexplained_difference_inr:,.2f}, meaning the reference "
            "amount plus your entered rate/fees is higher than the actual INR debited. Check whether any entered "
            "fee is already included in the bank's exchange rate or whether a statement discount/rounding applied."
        )

    suggestions: list[str] = []
    if inp.reference_rate is None and res.reference_exchange_rate is None:
        suggestions.append("Provide the reference exchange rate for the transaction date to measure total extra cost.")
    if inp.bank_exchange_rate is None:
        suggestions.append(
            "Add the exchange rate shown on your bank statement to separate the currency conversion spread from other charges."
        )
    if inp.foreign_tx_fee_inr is None and (res.unexplained_difference_inr or ZERO) > ZERO:
        suggestions.append(
            "Check your card statement for a separately billed foreign currency markup or cross-currency fee and enter it."
        )
    if inp.gst_inr is None and (res.unexplained_difference_inr or ZERO) > ZERO:
        suggestions.append(
            "Check if your statement lists a separate GST charge on forex markup (ForexLens never assumes GST without a verified rule)."
        )
    if not suggestions:
        suggestions.append(
            "All key fields were provided. Keep your bank statement handy in case settlement-date rate shifts explain minor rounding."
        )

    return DeterministicExplanation(
        summary=summary,
        identified_charges=identified,
        unexplained_note=unexplained_note,
        improvement_suggestions=suggestions,
    )


def _ref_source_label(source: ReferenceRateSource) -> str:
    return {
        "user_provided": "user-provided reference rate",
        "provider_historical": "historical reference rate",
        "provider_latest": "latest reference rate",
        "unavailable": "unavailable reference rate",
    }[source]


def _pct(value: Decimal) -> str:
    return f"{value.normalize():f}"
