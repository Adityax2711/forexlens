"""Transaction information extraction, normalization, confidence & validation engine.

Strict rules:
- Uses Python Decimal for all monetary parsing (no float arithmetic).
- Never manufactures confidence scores (only reports real OCR confidence when present).
- Never invents missing fields; leaves them None and marks them 'missing'.
- Redacts potential card numbers (PANs) from raw text snippets before storing metadata.
- Never labels an OCR-extracted charge as a verified bank fee.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Literal

from app.services.doc_intelligence.csv_service import ParsedCSV

FieldStatus = Literal["high_confidence", "needs_review", "missing", "invalid"]

KNOWN_FOREIGN_CURRENCIES = frozenset(
    {"USD", "EUR", "GBP", "JPY", "AUD", "CAD", "SGD", "CHF", "CNY", "HKD", "NZD", "THB", "AED"}
)
SYMBOL_TO_CURRENCY = {"$": "USD", "€": "EUR", "£": "GBP", "¥": "JPY"}

KNOWN_BANKS: tuple[tuple[str, str], ...] = (
    ("hdfc", "HDFC Bank"),
    ("icici", "ICICI Bank"),
    ("sbi card", "SBI Card"),
    ("state bank of india", "State Bank of India"),
    ("axis bank", "Axis Bank"),
    ("kotak", "Kotak Mahindra Bank"),
    ("idfc first", "IDFC FIRST Bank"),
    ("indusind", "IndusInd Bank"),
    ("yes bank", "Yes Bank"),
    ("federal bank", "Federal Bank"),
    ("standard chartered", "Standard Chartered"),
)

_PAN_RE = re.compile(r"\b(?:\d[ -]?){13,19}\b")
_DATE_RE = re.compile(
    r"\b(?:"
    r"(?P<iso>\d{4}[-/]\d{1,2}[-/]\d{1,2})"
    r"|(?P<dmy>\d{1,2}[-/]\d{1,2}[-/]\d{2,4})"
    r"|(?P<dmon>\d{1,2}[\s\-](?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s,\-]+\d{2,4})"
    r"|(?P<mond>(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*[\s\-]+\d{1,2}[\s,]+\d{2,4})"
    r")\b",
    re.IGNORECASE,
)
_FX_RE = re.compile(
    r"\b(?P<cur>USD|EUR|GBP|JPY|AUD|CAD|SGD|CHF|CNY|HKD|NZD|THB|AED)\s*(?P<amt>[+-]?\d[\d,]*(?:\.\d{1,4})?)"
    r"|(?P<amt2>[+-]?\d[\d,]*(?:\.\d{1,4})?)\s*(?P<cur2>USD|EUR|GBP|JPY|AUD|CAD|SGD|CHF|CNY|HKD|NZD|THB|AED)\b",
    re.IGNORECASE,
)
_INR_RE = re.compile(
    r"(?:INR|Rs\.?|₹)\s*(?P<amt>[+-]?\d[\d,]*(?:\.\d{1,2})?)|(?P<amt2>[+-]?\d[\d,]*(?:\.\d{1,2})?)\s*(?:INR)\b",
    re.IGNORECASE,
)
_NUM_RE = re.compile(r"[+-]?\d[\d,]*(?:\.\d+)?")

_MANDATORY_FIELDS = (
    "description",
    "transaction_date",
    "bank_name",
    "card_type",
    "foreign_currency",
    "foreign_amount",
    "actual_inr_debit",
)


@dataclass
class FieldMeta:
    value: str | None
    raw_text: str | None
    confidence: float | None  # real OCR confidence (0..1) or None; never invented
    status: FieldStatus
    source: str


@dataclass
class CandidateTransaction:
    row_index: int
    description: str | None = None
    transaction_date: date | None = None
    bank_name: str | None = None
    card_type: Literal["debit", "credit"] | None = None
    foreign_currency: str | None = None
    foreign_amount: Decimal | None = None
    actual_inr_debit: Decimal | None = None
    bank_exchange_rate: Decimal | None = None
    reference_exchange_rate: Decimal | None = None
    foreign_tx_fee_inr: Decimal | None = None
    gst_inr: Decimal | None = None
    other_charges_inr: Decimal | None = None
    fees_included_in_bank_rate: bool = False
    field_metadata: dict[str, dict] = field(default_factory=dict)
    overall_status: FieldStatus = "needs_review"
    validation_warnings: list[str] = field(default_factory=list)
    is_duplicate: bool = False
    duplicate_of_id: int | None = None


def redact_sensitive(text: str | None) -> str | None:
    if not text:
        return None
    cleaned = _PAN_RE.sub("[REDACTED]", text)
    return cleaned[:240]


def parse_decimal(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    # Remove currency symbols, commas, CR/DR markers
    is_cr = bool(re.search(r"\bCR\b", s, re.IGNORECASE))
    s = re.sub(r"(?:INR|USD|EUR|GBP|JPY|AUD|CAD|SGD|CHF|Rs\.?|₹|\$|€|£|¥|\bDR\b|\bCR\b)", "", s, flags=re.IGNORECASE)
    s = s.replace(",", "").strip()
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1].strip()
    m = _NUM_RE.search(s)
    if not m:
        return None
    try:
        val = Decimal(m.group(0).replace(",", ""))
    except InvalidOperation:
        return None
    if is_cr and val > 0:
        return -val
    return val


def parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    s = str(raw).strip()
    m = _DATE_RE.search(s)
    token = m.group(0) if m else s
    token = re.sub(r"\s+", " ", token.replace(",", " ")).strip()
    formats = (
        "%Y-%m-%d", "%Y/%m/%d",
        "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%d-%m-%y",
        "%m/%d/%Y", "%m-%d-%Y",
        "%d %b %Y", "%d-%b-%Y", "%d %B %Y", "%d-%B-%Y",
        "%d %b %y", "%d-%b-%y",
        "%b %d %Y", "%B %d %Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(token, fmt).date()
        except ValueError:
            continue
    return None


def detect_bank_and_card(text: str) -> tuple[str | None, Literal["debit", "credit"] | None]:
    low = text.lower()
    bank = None
    for needle, label in KNOWN_BANKS:
        if needle in low:
            bank = label
            break
    card_type: Literal["debit", "credit"] | None = None
    if "credit card" in low or "credit statement" in low:
        card_type = "credit"
    elif "debit card" in low or "debit statement" in low:
        card_type = "debit"
    return bank, card_type


def _meta(
    value: object,
    raw_text: str | None,
    source: str,
    confidence: float | None,
    status: FieldStatus,
) -> dict:
    return {
        "value": str(value) if value is not None else None,
        "raw_text": redact_sensitive(raw_text),
        "confidence": confidence,
        "status": status,
        "source": source,
    }


# ------------------------------------------------------------ text extraction
def extract_transactions_from_text(
    text: str,
    *,
    source_method: str,
    ocr_confidence: float | None = None,
) -> list[CandidateTransaction]:
    """Extract one or more international transactions from text PDF or OCR output."""
    if not text or not text.strip():
        return []

    doc_bank, doc_card = detect_bank_and_card(text)
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    # Pass 1: Look for multi-transaction statement rows (date + foreign currency on the same line)
    row_candidates: list[CandidateTransaction] = []
    idx = 0
    for i, line in enumerate(lines):
        dm = _DATE_RE.search(line)
        fxm = _FX_RE.search(line)
        if not (dm and fxm):
            continue
        tx = _parse_statement_row(
            line,
            next_lines=lines[i + 1 : i + 4],
            row_index=idx,
            doc_bank=doc_bank,
            doc_card=doc_card,
            source=source_method,
            ocr_conf=ocr_confidence,
        )
        if tx:
            row_candidates.append(tx)
            idx += 1

    if row_candidates:
        return row_candidates

    # Pass 2: Single transaction receipt / key-value layout
    receipt = _parse_single_receipt(
        lines,
        doc_bank=doc_bank,
        doc_card=doc_card,
        source=source_method,
        ocr_conf=ocr_confidence,
    )
    return [receipt] if receipt else []


def _parse_statement_row(
    line: str,
    *,
    next_lines: list[str],
    row_index: int,
    doc_bank: str | None,
    doc_card: Literal["debit", "credit"] | None,
    source: str,
    ocr_conf: float | None,
) -> CandidateTransaction | None:
    dm = _DATE_RE.search(line)
    fxm = _FX_RE.search(line)
    if not dm or not fxm:
        return None

    tx_date = parse_date(dm.group(0))
    cur = (fxm.group("cur") or fxm.group("cur2") or "").upper()
    fx_raw = fxm.group("amt") or fxm.group("amt2")
    fx_amt = parse_decimal(fx_raw)

    # Extract description between date and foreign amount
    desc_slice = line[dm.end() : fxm.start()].strip(" -|:\t")
    if not desc_slice:
        # Try text before date or after fx amount (excluding trailing numbers)
        after = line[fxm.end() :].strip()
        desc_slice = re.sub(r"(?:INR|Rs\.?|₹)?\s*[\d,.]+(?:\s*(?:DR|CR|INR))?$", "", after, flags=re.IGNORECASE).strip(" -|:\t")
    desc = redact_sensitive(desc_slice) if desc_slice else None

    # Extract INR debit from remainder of line (after foreign currency match)
    rest = line[fxm.end() :]
    inr_amt = None
    inr_raw = None
    im = _INR_RE.search(rest)
    if im:
        inr_raw = im.group(0)
        inr_amt = parse_decimal(im.group("amt") or im.group("amt2"))
    else:
        nums = _NUM_RE.findall(rest)
        if nums:
            inr_raw = nums[-1]
            inr_amt = parse_decimal(nums[-1])

    # Optional exchange rate on same line (e.g. @ 86.20 or Rate 86.20)
    bank_rate = None
    rate_raw = None
    rm = re.search(r"(?:@|rate[:\s]*)\s*(\d+(?:\.\d{1,6})?)", line, re.IGNORECASE)
    if rm:
        rate_raw = rm.group(0)
        bank_rate = parse_decimal(rm.group(1))

    # Check immediate follow-up lines ONLY if they are non-date fee/GST detail lines belonging to this item
    fx_fee = gst = other = None
    fx_fee_raw = gst_raw = other_raw = None
    for nxt in next_lines:
        if _DATE_RE.search(nxt) and _FX_RE.search(nxt):
            break  # next transaction row started; never combine unrelated transactions!
        if fx_fee is None and re.search(r"(?:forex|markup|cross[- ]?currency|foreign\s+txn\s+fee|fx\s+fee)", nxt, re.IGNORECASE):
            m = _INR_RE.search(nxt) or _NUM_RE.search(nxt)
            if m:
                fx_fee_raw = m.group(0)
                fx_fee = parse_decimal(m.group(0))
        elif gst is None and re.search(r"\b(?:gst|igst|cgst|sgst)\b", nxt, re.IGNORECASE):
            m = _INR_RE.search(nxt) or _NUM_RE.search(nxt)
            if m:
                gst_raw = m.group(0)
                gst = parse_decimal(m.group(0))
        elif other is None and re.search(r"(?:other\s+charge|surcharge|atm\s+fee)", nxt, re.IGNORECASE):
            m = _INR_RE.search(nxt) or _NUM_RE.search(nxt)
            if m:
                other_raw = m.group(0)
                other = parse_decimal(m.group(0))

    tx = CandidateTransaction(
        row_index=row_index,
        description=desc,
        transaction_date=tx_date,
        bank_name=doc_bank,
        card_type=doc_card,
        foreign_currency=cur if cur in KNOWN_FOREIGN_CURRENCIES else None,
        foreign_amount=fx_amt,
        actual_inr_debit=inr_amt,
        bank_exchange_rate=bank_rate,
        foreign_tx_fee_inr=fx_fee,
        gst_inr=gst,
        other_charges_inr=other,
    )
    raw_map = {
        "description": desc_slice or None,
        "transaction_date": dm.group(0),
        "bank_name": doc_bank,
        "card_type": doc_card,
        "foreign_currency": cur,
        "foreign_amount": fx_raw,
        "actual_inr_debit": inr_raw,
        "bank_exchange_rate": rate_raw,
        "foreign_tx_fee_inr": fx_fee_raw,
        "gst_inr": gst_raw,
        "other_charges_inr": other_raw,
    }
    return validate_candidate(tx, raw_map=raw_map, source=source, ocr_confidence=ocr_conf)


def _parse_single_receipt(
    lines: list[str],
    *,
    doc_bank: str | None,
    doc_card: Literal["debit", "credit"] | None,
    source: str,
    ocr_conf: float | None,
) -> CandidateTransaction | None:
    full = "\n".join(lines)
    raw_map: dict[str, str | None] = {}

    # Date
    dm = _DATE_RE.search(full)
    tx_date = parse_date(dm.group(0)) if dm else None
    raw_map["transaction_date"] = dm.group(0) if dm else None

    # Foreign currency & amount
    fxm = _FX_RE.search(full)
    cur = None
    fx_amt = None
    if fxm:
        cur = (fxm.group("cur") or fxm.group("cur2") or "").upper()
        fx_raw = fxm.group("amt") or fxm.group("amt2")
        fx_amt = parse_decimal(fx_raw)
        raw_map["foreign_currency"] = cur
        raw_map["foreign_amount"] = fx_raw

    # Description / Merchant
    desc = None
    for ln in lines:
        m = re.match(r"^(?:merchant|description|payee|vendor|paid\s+to)\s*[:\-]\s*(.+)$", ln, re.IGNORECASE)
        if m:
            desc = redact_sensitive(m.group(1).strip())
            raw_map["description"] = m.group(1).strip()
            break
    if not desc and lines:
        # Use first non-header line that isn't purely numeric or bank title
        for ln in lines[:4]:
            if len(ln) >= 3 and not re.match(r"^(?:statement|receipt|invoice|tax\s+invoice)$", ln, re.IGNORECASE):
                desc = redact_sensitive(ln)
                raw_map["description"] = ln
                break

    # Key-value numeric fields
    inr_amt = bank_rate = fx_fee = gst = other = None
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("inr debit", "amount debited", "total inr", "billed amount", "inr charged", "debited amount")):
            m = _INR_RE.search(ln) or _NUM_RE.search(ln)
            if m and inr_amt is None:
                raw_map["actual_inr_debit"] = m.group(0)
                inr_amt = parse_decimal(m.group(0))
        elif any(k in low for k in ("exchange rate", "conversion rate", "bank rate", "fx rate")):
            m = _NUM_RE.search(ln)
            if m and bank_rate is None:
                raw_map["bank_exchange_rate"] = m.group(0)
                bank_rate = parse_decimal(m.group(0))
        elif any(k in low for k in ("forex markup", "foreign transaction fee", "cross currency", "markup fee", "fx fee")):
            m = _INR_RE.search(ln) or _NUM_RE.search(ln)
            if m and fx_fee is None:
                raw_map["foreign_tx_fee_inr"] = m.group(0)
                fx_fee = parse_decimal(m.group(0))
        elif re.search(r"\b(?:gst|igst)\b", low):
            m = _INR_RE.search(ln) or _NUM_RE.search(ln)
            if m and gst is None:
                raw_map["gst_inr"] = m.group(0)
                gst = parse_decimal(m.group(0))
        elif any(k in low for k in ("other charge", "surcharge", "atm fee")):
            m = _INR_RE.search(ln) or _NUM_RE.search(ln)
            if m and other is None:
                raw_map["other_charges_inr"] = m.group(0)
                other = parse_decimal(m.group(0))

    if inr_amt is None:
        im = _INR_RE.search(full)
        if im:
            raw_map["actual_inr_debit"] = im.group(0)
            inr_amt = parse_decimal(im.group("amt") or im.group("amt2"))

    # If literally nothing financial was extracted, return None
    if not any((tx_date, cur, fx_amt, inr_amt, fx_fee, gst)):
        return None

    raw_map["bank_name"] = doc_bank
    raw_map["card_type"] = doc_card

    tx = CandidateTransaction(
        row_index=0,
        description=desc,
        transaction_date=tx_date,
        bank_name=doc_bank,
        card_type=doc_card,
        foreign_currency=cur if cur in KNOWN_FOREIGN_CURRENCIES else None,
        foreign_amount=fx_amt,
        actual_inr_debit=inr_amt,
        bank_exchange_rate=bank_rate,
        foreign_tx_fee_inr=fx_fee,
        gst_inr=gst,
        other_charges_inr=other,
    )
    return validate_candidate(tx, raw_map=raw_map, source=source, ocr_confidence=ocr_conf)


# ------------------------------------------------------------- CSV extraction
def extract_transactions_from_csv(parsed: ParsedCSV) -> list[CandidateTransaction]:
    m = parsed.mapping
    out: list[CandidateTransaction] = []
    for idx, row in enumerate(parsed.rows):
        def get(field_key: str) -> str | None:
            col = m.get(field_key)
            if not col:
                return None
            val = row.get(col, "").strip()
            return val or None

        raw_date = get("date")
        raw_desc = get("description")
        raw_debit = get("debit")
        raw_credit = get("credit")
        raw_cur = get("currency")
        raw_fx_amt = get("foreign_amount")
        raw_rate = get("exchange_rate")
        raw_fx_fee = get("fx_fee")
        raw_gst = get("gst")
        raw_other = get("other_charges")
        raw_bank = get("bank_name")
        raw_card = get("card_type")

        # Parse inline FX from description if currency/amount columns weren't separate
        cur = raw_cur.upper()[:3] if raw_cur else None
        fx_amt = parse_decimal(raw_fx_amt)
        if (not cur or fx_amt is None) and raw_desc:
            fxm = _FX_RE.search(raw_desc)
            if fxm:
                cur = cur or (fxm.group("cur") or fxm.group("cur2") or "").upper()
                if fx_amt is None:
                    fx_amt = parse_decimal(fxm.group("amt") or fxm.group("amt2"))

        debit_val = parse_decimal(raw_debit)
        credit_val = parse_decimal(raw_credit)
        if debit_val is None and credit_val is not None and credit_val > 0:
            # Credit row (refund/deposit) — store as negative so validator flags it clearly!
            debit_val = -credit_val

        card_norm: Literal["debit", "credit"] | None = None
        if raw_card:
            if "credit" in raw_card.lower():
                card_norm = "credit"
            elif "debit" in raw_card.lower():
                card_norm = "debit"

        tx = CandidateTransaction(
            row_index=idx,
            description=redact_sensitive(raw_desc),
            transaction_date=parse_date(raw_date),
            bank_name=raw_bank,
            card_type=card_norm,
            foreign_currency=cur if (cur and cur in KNOWN_FOREIGN_CURRENCIES) else None,
            foreign_amount=fx_amt,
            actual_inr_debit=debit_val,
            bank_exchange_rate=parse_decimal(raw_rate),
            foreign_tx_fee_inr=parse_decimal(raw_fx_fee),
            gst_inr=parse_decimal(raw_gst),
            other_charges_inr=parse_decimal(raw_other),
        )
        raw_map = {
            "description": raw_desc,
            "transaction_date": raw_date,
            "bank_name": raw_bank,
            "card_type": raw_card,
            "foreign_currency": raw_cur or cur,
            "foreign_amount": raw_fx_amt,
            "actual_inr_debit": raw_debit or (f"CR {raw_credit}" if raw_credit else None),
            "bank_exchange_rate": raw_rate,
            "foreign_tx_fee_inr": raw_fx_fee,
            "gst_inr": raw_gst,
            "other_charges_inr": raw_other,
        }
        out.append(validate_candidate(tx, raw_map=raw_map, source="csv", ocr_confidence=None))
    return out


# --------------------------------------------------- confidence & validation
def validate_candidate(
    tx: CandidateTransaction,
    *,
    raw_map: dict[str, str | None],
    source: str,
    ocr_confidence: float | None,
) -> CandidateTransaction:
    """Validate every extracted field and classify status honestly without inventing scores."""
    warnings: list[str] = []
    meta: dict[str, dict] = {}
    is_ocr = source in ("pdf_ocr", "image_ocr")
    low_ocr = is_ocr and (ocr_confidence is None or ocr_confidence < 0.75)

    def ok_status() -> FieldStatus:
        return "needs_review" if low_ocr else "high_confidence"

    # Description
    if tx.description and tx.description.strip():
        meta["description"] = _meta(tx.description, raw_map.get("description"), source, ocr_confidence, ok_status())
    else:
        meta["description"] = _meta(None, raw_map.get("description"), source, ocr_confidence, "missing")
        warnings.append("Transaction description is missing.")

    # Transaction date
    if tx.transaction_date is None:
        st: FieldStatus = "invalid" if raw_map.get("transaction_date") else "missing"
        meta["transaction_date"] = _meta(None, raw_map.get("transaction_date"), source, ocr_confidence, st)
        warnings.append("Transaction date could not be parsed." if st == "invalid" else "Transaction date is missing.")
    elif tx.transaction_date > date.today():
        meta["transaction_date"] = _meta(
            tx.transaction_date.isoformat(), raw_map.get("transaction_date"), source, ocr_confidence, "invalid"
        )
        warnings.append("Extracted transaction date is in the future and needs correction.")
    else:
        meta["transaction_date"] = _meta(
            tx.transaction_date.isoformat(), raw_map.get("transaction_date"), source, ocr_confidence, ok_status()
        )

    # Bank name & card type
    for fname in ("bank_name", "card_type"):
        val = getattr(tx, fname)
        if val:
            meta[fname] = _meta(val, raw_map.get(fname), source, ocr_confidence, ok_status())
        else:
            meta[fname] = _meta(None, raw_map.get(fname), source, ocr_confidence, "missing")

    # Foreign currency
    raw_cur = raw_map.get("foreign_currency")
    if tx.foreign_currency and tx.foreign_currency in KNOWN_FOREIGN_CURRENCIES:
        meta["foreign_currency"] = _meta(tx.foreign_currency, raw_cur, source, ocr_confidence, ok_status())
    elif raw_cur:
        meta["foreign_currency"] = _meta(None, raw_cur, source, ocr_confidence, "invalid")
        warnings.append(f"Unsupported or invalid foreign currency '{raw_cur}'.")
    else:
        meta["foreign_currency"] = _meta(None, None, source, ocr_confidence, "missing")
        warnings.append("Foreign currency is missing.")

    # Positive numeric fields: foreign_amount, actual_inr_debit, bank_exchange_rate, reference_exchange_rate
    for fname, mandatory in (
        ("foreign_amount", True),
        ("actual_inr_debit", True),
        ("bank_exchange_rate", False),
        ("reference_exchange_rate", False),
    ):
        val: Decimal | None = getattr(tx, fname)
        raw = raw_map.get(fname)
        if val is None:
            st = "invalid" if raw else "missing"
            meta[fname] = _meta(None, raw, source, ocr_confidence, st)
            if mandatory:
                warnings.append(f"{fname.replace('_', ' ').capitalize()} is {'invalid' if st == 'invalid' else 'missing'}.")
        elif val <= 0:
            meta[fname] = _meta(val, raw, source, ocr_confidence, "invalid")
            warnings.append(
                f"{fname.replace('_', ' ').capitalize()} must be positive (detected {val}; possible credit/refund row)."
            )
        else:
            meta[fname] = _meta(val, raw, source, ocr_confidence, ok_status())

    # Non-negative optional fee fields
    for fname in ("foreign_tx_fee_inr", "gst_inr", "other_charges_inr"):
        val = getattr(tx, fname)
        raw = raw_map.get(fname)
        if val is None:
            st = "invalid" if raw else "missing"
            meta[fname] = _meta(None, raw, source, ocr_confidence, st)
        elif val < 0:
            meta[fname] = _meta(val, raw, source, ocr_confidence, "invalid")
            warnings.append(f"{fname.replace('_', ' ').capitalize()} cannot be negative.")
        else:
            # OCR-extracted charges must NEVER be labelled verified; at best needs_review / high_confidence
            meta[fname] = _meta(val, raw, source, ocr_confidence, "needs_review" if is_ocr else "high_confidence")

    if low_ocr:
        warnings.append(
            "OCR confidence was low or unavailable; carefully review all extracted numbers before confirming."
        )

    # Sanity check: implied rate wildly unrealistic (e.g. OCR missed a decimal point)
    if tx.foreign_amount and tx.foreign_amount > 0 and tx.actual_inr_debit and tx.actual_inr_debit > 0:
        implied = tx.actual_inr_debit / tx.foreign_amount
        if implied > Decimal("5000") or implied < Decimal("0.01"):
            warnings.append(
                f"Implied exchange rate ({implied:.2f} INR per {tx.foreign_currency or 'unit'}) looks unusual — "
                "please verify the foreign amount and INR debit (OCR or parsing may have shifted a decimal)."
            )
            for k in ("foreign_amount", "actual_inr_debit"):
                if meta[k]["status"] == "high_confidence":
                    meta[k]["status"] = "needs_review"

    # Compute overall status
    statuses = [meta[f]["status"] for f in _MANDATORY_FIELDS]
    if any(s == "invalid" for s in statuses) or any(m["status"] == "invalid" for m in meta.values()):
        overall: FieldStatus = "invalid"
    elif any(s == "missing" for s in statuses):
        overall = "missing"
    elif any(m["status"] == "needs_review" for m in meta.values()) or low_ocr:
        overall = "needs_review"
    else:
        overall = "high_confidence"

    tx.field_metadata = meta
    tx.validation_warnings = warnings
    tx.overall_status = overall
    return tx
