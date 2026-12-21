"""CSV bank statement parsing and flexible column-mapping service using Pandas."""
from __future__ import annotations

import io
import re
from dataclasses import dataclass

import pandas as pd


class CSVParsingError(Exception):
    pass


# Canonical field -> candidate column name patterns (case-insensitive)
_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("transaction date", "txn date", "trans date", "date", "value date", "posting date"),
    "description": (
        "description", "narration", "merchant", "merchant name", "particulars", "transaction details", "details",
        "remarks", "payee",
    ),
    "debit": (
        "inr debit", "debit (inr)", "debit amount", "debit", "withdrawal", "withdrawal amt", "amount (inr)",
        "billed amount", "inr amount", "inr",
    ),
    "credit": ("credit", "deposit", "credit amount", "deposit amt"),
    "currency": (
        "foreign currency", "txn currency", "transaction currency", "orig currency", "original currency",
        "currency", "ccy", "curr",
    ),
    "foreign_amount": (
        "foreign amount", "foreign txn amount", "orig amount", "original amount", "txn amount",
        "transaction amount", "amount",
    ),
    "exchange_rate": ("bank exchange rate", "exchange rate", "conversion rate", "fx rate", "rate"),
    "fx_fee": (
        "foreign transaction fee", "forex markup", "forex fee", "markup fee", "markup", "fx fee",
        "cross currency fee", "fee",
    ),
    "gst": ("gst", "gst amount", "igst", "tax", "service tax"),
    "other_charges": ("other charges", "other fee", "surcharge", "charges"),
    "reference_number": ("reference number", "reference no", "ref no", "reference", "ref", "utr", "chq/ref"),
    "bank_name": ("bank name", "bank"),
    "card_type": ("card type", "card"),
}

_FORMULA_PREFIXES = ("=", "+", "@", "\t", "\r")


@dataclass
class ParsedCSV:
    headers: list[str]
    mapping: dict[str, str | None]  # canonical_field -> actual CSV column name
    rows: list[dict[str, str]]
    warnings: list[str]


def _norm_header(h: str) -> str:
    return re.sub(r"[^a-z0-9() ]+", " ", str(h).strip().lower()).strip()


def _detect_mapping(headers: list[str]) -> dict[str, str | None]:
    norm_map = {h: _norm_header(h) for h in headers}
    mapping: dict[str, str | None] = {k: None for k in _COLUMN_ALIASES}
    used: set[str] = set()

    # Exact match pass first
    for field, aliases in _COLUMN_ALIASES.items():
        for alias in aliases:
            for orig, norm in norm_map.items():
                if orig not in used and norm == alias:
                    mapping[field] = orig
                    used.add(orig)
                    break
            if mapping[field]:
                break

    # Substring match pass for remaining unmapped fields
    for field, aliases in _COLUMN_ALIASES.items():
        if mapping[field]:
            continue
        for alias in aliases:
            for orig, norm in norm_map.items():
                if orig not in used and alias in norm:
                    mapping[field] = orig
                    used.add(orig)
                    break
            if mapping[field]:
                break

    return mapping


def _safe_cell(val: object) -> str:
    if val is None or (isinstance(val, float) and pd.isna(val)):
        return ""
    s = str(val).strip()
    # Neutralize CSV formula injection prefixes on text fields
    if len(s) > 1 and s[0] in _FORMULA_PREFIXES and not re.match(r"^[+-]?\d", s):
        s = s.lstrip("=+@\t\r").strip()
    return s


def parse_csv(csv_bytes: bytes, manual_mapping: dict[str, str | None] | None = None) -> ParsedCSV:
    """Parse a CSV bank statement using Pandas, with automatic or user-supplied column mapping."""
    text: str | None = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            text = csv_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise CSVParsingError("Could not decode CSV file text.")

    try:
        df = pd.read_csv(io.StringIO(text), sep=None, engine="python", dtype=str, keep_default_na=False)
    except Exception as exc:  # noqa: BLE001
        raise CSVParsingError(f"Failed to parse CSV structure: {type(exc).__name__}") from exc

    headers = [str(c).strip() for c in df.columns if str(c).strip()]
    if not headers or df.empty:
        raise CSVParsingError("CSV file has no transaction rows.")

    auto_map = _detect_mapping(headers)
    mapping = dict(auto_map)
    if manual_mapping:
        for k, col in manual_mapping.items():
            if k in mapping:
                mapping[k] = col if (col and col in headers) else None

    warnings: list[str] = []
    if not mapping["date"]:
        warnings.append("Could not automatically identify a Date column; you can map columns manually.")
    if not mapping["description"]:
        warnings.append("Could not automatically identify a Description column; you can map columns manually.")
    if not mapping["debit"] and not mapping["foreign_amount"]:
        warnings.append("Could not automatically identify a Debit or Amount column; please map columns manually.")

    rows: list[dict[str, str]] = []
    for _, series in df.iterrows():
        row_dict = {str(k).strip(): _safe_cell(v) for k, v in series.items()}
        if any(row_dict.values()):
            rows.append(row_dict)

    return ParsedCSV(headers=headers, mapping=mapping, rows=rows, warnings=warnings)
