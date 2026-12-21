"""Idempotent seeding of reference data, demo data and the RAG knowledge base."""
from __future__ import annotations

import json
import logging
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Bank,
    Card,
    CardFeeRule,
    Currency,
    DataSource,
    DocumentChunk,
    FinancialDocument,
)

log = logging.getLogger(__name__)
DATA_DIR = Path(__file__).resolve().parent.parent / "data"
# The date ForexLens recorded these rules. The banks' own effective dates are unknown.
RECORDED_ON = date(2026, 12, 16)


def _dec(v) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def seed_all(db: Session, force: bool = False) -> None:
    if not force:
        # Fast path for serverless cold starts: skip full re-seed when already populated.
        has_cards = db.scalar(select(Card.id).limit(1))
        has_docs = db.scalar(select(FinancialDocument.id).limit(1))
        if has_cards and has_docs:
            return

    ref = json.loads((DATA_DIR / "reference_data.json").read_text(encoding="utf-8"))
    demo = json.loads((DATA_DIR / "demo_data.json").read_text(encoding="utf-8"))

    for c in ref["currencies"]:
        if not db.get(Currency, c["code"]):
            db.add(Currency(**c))
    sources: dict[str, DataSource] = {}
    for s in ref["data_sources"]:
        row = db.scalar(select(DataSource).where(DataSource.slug == s["slug"]))
        if not row:
            row = DataSource(**s)
            db.add(row)
        sources[s["slug"]] = row
    banks: dict[str, Bank] = {}
    for b in ref["banks"]:
        row = db.scalar(select(Bank).where(Bank.slug == b["slug"]))
        if not row:
            row = Bank(**b)
            db.add(row)
        banks[b["slug"]] = row
    db.flush()

    _seed_cards(db, ref["cards"], banks, sources["secondary-web-summaries-2026-12"], is_demo=False)
    _seed_cards(db, demo["cards"], banks, sources["demo-fee-data"], is_demo=True)
    db.commit()
    seed_knowledge(db)


def _seed_cards(db: Session, cards: list[dict], banks: dict[str, Bank], source: DataSource, is_demo: bool) -> None:
    status = "demo" if is_demo else "unverified"
    for c in cards:
        card = db.scalar(select(Card).where(Card.slug == c["slug"]))
        if not card:
            card = Card(
                bank_id=banks[c["bank"]].id, slug=c["slug"], name=c["name"], card_type=c["card_type"],
                network=c.get("network"), joining_fee_inr=_dec(c.get("joining_fee_inr")),
                annual_fee_inr=_dec(c.get("annual_fee_inr")), notes=c.get("notes"), is_demo=is_demo,
            )
            db.add(card)
            db.flush()
        else:
            if c.get("joining_fee_inr") is not None and card.joining_fee_inr is None:
                card.joining_fee_inr = _dec(c.get("joining_fee_inr"))
            if c.get("annual_fee_inr") is not None and card.annual_fee_inr is None:
                card.annual_fee_inr = _dec(c.get("annual_fee_inr"))
        for r in c["rules"]:
            exists = db.scalar(
                select(CardFeeRule).where(
                    CardFeeRule.card_id == card.id, CardFeeRule.applies_to == r["applies_to"],
                    CardFeeRule.effective_from == RECORDED_ON,
                )
            )
            if exists:
                continue
            db.add(
                CardFeeRule(
                    card_id=card.id, applies_to=r["applies_to"], markup_pct=_dec(r["markup_pct"]),
                    markup_application=r.get("markup_application", "separate_line"),
                    fee_pct=_dec(r.get("fee_pct", 0)), fee_fixed_inr=_dec(r.get("fee_fixed_inr", 0)),
                    fee_min_inr=_dec(r.get("fee_min_inr")), fee_max_inr=_dec(r.get("fee_max_inr")),
                    gst_pct=_dec(r.get("gst_pct", 18)), limitations=r.get("limitations"),
                    effective_from=RECORDED_ON, verification_status=status, is_demo=is_demo, source_id=source.id,
                    source_url=r.get("source_url"), source_reference=r.get("source_reference"),
                )
            )


# ---------------------------------------------------------------- knowledge base
def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:90]


def _split_markdown(text: str) -> list[tuple[str, list[tuple[str, str]]]]:
    """Return [(doc_title, [(heading, body), ...])] from '# Title' / '## Heading' markdown."""
    docs: list[tuple[str, list[tuple[str, str]]]] = []
    for part in re.split(r"(?m)^# ", text):
        if not part.strip():
            continue
        title, _, rest = part.partition("\n")
        sections = []
        for sec in re.split(r"(?m)^## ", rest):
            if not sec.strip():
                continue
            heading, _, body = sec.partition("\n")
            sections.append((heading.strip(), body.strip()))
        docs.append((title.strip(), sections))
    return docs


def _replace_chunks(db: Session, doc: FinancialDocument, sections: list[tuple[str | None, str]]) -> None:
    for old in list(doc.chunks):
        db.delete(old)
    db.flush()
    for i, (heading, body) in enumerate(sections):
        if body.strip():
            db.add(DocumentChunk(document_id=doc.id, position=i, heading=heading, content=body.strip()))


def seed_knowledge(db: Session) -> None:
    edu = db.scalar(select(DataSource).where(DataSource.slug == "forexlens-editorial"))
    for path in sorted((DATA_DIR / "knowledge").glob("*.md")):
        for title, sections in _split_markdown(path.read_text(encoding="utf-8")):
            slug = _slug(title)
            doc = db.scalar(select(FinancialDocument).where(FinancialDocument.slug == slug))
            if not doc:
                doc = FinancialDocument(
                    slug=slug, title=title, doc_type="educational", source_id=edu.id if edu else None,
                    verification_status="unverified", is_demo=False,
                )
                db.add(doc)
                db.flush()
            _replace_chunks(db, doc, sections)
    db.commit()
    _sync_card_fee_documents(db)


def _sync_card_fee_documents(db: Session) -> None:
    """One retrievable document per card, generated from the fee-rule table (the single source of truth)."""
    cards = db.scalars(select(Card).where(Card.is_active.is_(True))).all()
    for card in cards:
        rules = [r for r in card.fee_rules if r.effective_to is None]
        if not rules:
            continue
        status = "demo" if card.is_demo else min((r.verification_status for r in rules), key=_status_rank)
        slug = f"fees-{card.slug}"
        doc = db.scalar(select(FinancialDocument).where(FinancialDocument.slug == slug))
        if not doc:
            doc = FinancialDocument(
                slug=slug, title=f"{card.name}: international transaction charges", doc_type="bank_schedule",
                bank_id=card.bank_id, verification_status=status, is_demo=card.is_demo,
                source_url=rules[0].source_url,
            )
            db.add(doc)
            db.flush()
        doc.verification_status, doc.is_demo = status, card.is_demo
        doc.source_url = rules[0].source_url
        sections = []
        for r in rules:
            sections.append((f"{r.applies_to.title()} transactions", describe_rule(card, r)))
        _replace_chunks(db, doc, sections)
    db.commit()


def _status_rank(s: str) -> int:
    return {"verified": 0, "unverified": 1, "demo": 2}[s]


def describe_rule(card: Card, r: CardFeeRule) -> str:
    def n(x: Decimal) -> str:
        return f"{x.normalize():f}"

    parts = [
        f"{card.name} ({card.bank.name}) is a {card.card_type} card.",
        f"For {r.applies_to} transactions the configured forex markup is {n(r.markup_pct)}% "
        + ("and it is already included in the card's quoted rate." if r.markup_application == "embedded_in_rate"
           else "charged as a separate line on top of the network conversion."),
    ]
    if r.fee_pct > 0 or r.fee_fixed_inr > 0:
        fee = []
        if r.fee_pct > 0:
            fee.append(f"{n(r.fee_pct)}% of the transaction value")
        if r.fee_fixed_inr > 0:
            fee.append(f"a flat fee of INR {n(r.fee_fixed_inr)}")
        text = "A foreign transaction fee of " + " plus ".join(fee)
        if r.fee_min_inr is not None:
            text += f", with a minimum of INR {n(r.fee_min_inr)}"
        if r.fee_max_inr is not None:
            text += f" and a maximum of INR {n(r.fee_max_inr)}"
        parts.append(text + " applies.")
    else:
        parts.append("No separate foreign transaction fee is configured.")
    parts.append(f"GST of {n(r.gst_pct)}% applies to the markup and fees, not to the principal.")
    if r.limitations:
        parts.append(f"Limitations: {r.limitations}")
    label = {
        "verified": "Verified against an official bank document.",
        "unverified": "UNVERIFIED: taken from secondary sources and not yet checked against the bank's official document.",
        "demo": "DEMO: illustrative values that are not from any bank document.",
    }[r.verification_status]
    parts.append(f"Status: {label} Recorded effective from {r.effective_from.isoformat()}.")
    if r.source_reference:
        parts.append(f"Source reference: {r.source_reference}.")
    return " ".join(parts)
