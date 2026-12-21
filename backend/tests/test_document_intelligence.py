"""Phase 2 Document Intelligence & Automated Transaction Extraction tests.

Covers all 12 required scenarios using synthetic in-memory PDFs, images, and CSVs:
  1. Text-based PDF statement
  2. Scanned PDF statement (image-only PDF -> rendered -> OCR)
  3. Image-based transaction receipt (PNG/JPG -> OCR)
  4. CSV bank statement (auto-mapping + manual column remapping)
  5. Multiple transactions in one document
  6. Missing transaction information
  7. Incorrect / low-confidence OCR extraction + user correction
  8. Unsupported file type & path-traversal filename protection
  9. Corrupted PDF
  10. Duplicate transaction (intra-document + existing Phase 1 analysis)
  11. Unauthorized document access (user isolation)
  12. End-to-end confirmation & integration with Phase 1 fee detection engine
"""
from __future__ import annotations

import io
from decimal import Decimal as D

import pymupdf
import pytest
from PIL import Image

from app.services.doc_intelligence.ocr_service import OCRResult, set_ocr_backend

DOCS_API = "/api/v1/hidden-fees/documents"
HFD_API = "/api/v1/hidden-fees"


def _make_text_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    y = 60
    for line in lines:
        page.insert_text((40, y), line, fontsize=11)
        y += 18
    data = doc.tobytes()
    doc.close()
    return data


def _make_png(width: int = 200, height: int = 80) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(255, 255, 255)).save(buf, format="PNG")
    return buf.getvalue()


def _make_jpg(width: int = 200, height: int = 80) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color=(255, 255, 255)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_scanned_pdf() -> bytes:
    """Create a real image-only PDF with zero extractable text layer."""
    png = _make_png(300, 120)
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(20, 20, 320, 140), stream=png)
    data = doc.tobytes()
    doc.close()
    return data


class FakeOCR:
    name = "fake_tesseract"

    def __init__(self, text: str, confidence: float | None = 0.92):
        self._text = text
        self._conf = confidence
        self.calls = 0

    def extract(self, image_bytes: bytes) -> OCRResult:
        self.calls += 1
        words = len(self._text.split())
        return OCRResult(text=self._text, avg_confidence=self._conf, word_count=words, engine=self.name)


@pytest.fixture(autouse=True)
def _reset_ocr():
    yield
    set_ocr_backend(None)


# ----------------------------------------------------------------- Scenario 1
def test_1_text_based_pdf_statement_extraction(client, user_headers):
    pdf = _make_text_pdf(
        [
            "HDFC Bank Credit Card Statement",
            "10/12/2026 AWS CLOUD SERVICES USD 100.00 INR 8850.00 @ 86.20",
            "Forex Markup Fee INR 150.00",
            "GST INR 27.00",
        ]
    )
    r = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("hdfc_statement.pdf", pdf, "application/pdf")},
    )
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["processing_status"] == "awaiting_review"
    assert st["extraction_method"] == "pdf_text"
    assert st["transaction_count"] == 1
    stages = [s["stage"] for s in st["stage_history"]]
    assert stages == [
        "uploaded",
        "validating",
        "extracting_text",
        "extracting_transactions",
        "validating_data",
        "awaiting_review",
    ]

    txs = client.get(f"{DOCS_API}/{st['id']}/transactions", headers=user_headers).json()
    assert len(txs) == 1
    tx = txs[0]
    assert tx["bank_name"] == "HDFC Bank"
    assert tx["card_type"] == "credit"
    assert tx["foreign_currency"] == "USD"
    assert D(tx["foreign_amount"]) == D("100")
    assert D(tx["actual_inr_debit"]) == D("8850.00")
    assert D(tx["bank_exchange_rate"]) == D("86.20")
    assert D(tx["foreign_tx_fee_inr"]) == D("150.00")
    assert D(tx["gst_inr"]) == D("27.00")
    # Native text PDF does not manufacture fake numeric OCR confidence
    assert tx["field_metadata"]["foreign_amount"]["confidence"] is None
    assert tx["overall_status"] == "high_confidence"


# ----------------------------------------------------------------- Scenario 2
def test_2_scanned_pdf_statement_uses_ocr(client, user_headers):
    ocr = FakeOCR(
        "ICICI Bank Debit Card Statement\n"
        "12-12-2026 BOOKING.COM AMSTERDAM EUR 50.00 INR 4850.00",
        confidence=0.88,
    )
    set_ocr_backend(ocr)
    scanned = _make_scanned_pdf()

    r = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("scanned_stmt.pdf", scanned, "application/pdf")},
    )
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["extraction_method"] == "pdf_ocr"
    assert st["processing_status"] == "awaiting_review"
    assert ocr.calls == 1

    txs = client.get(f"{DOCS_API}/{st['id']}/transactions", headers=user_headers).json()
    assert len(txs) == 1
    assert txs[0]["bank_name"] == "ICICI Bank"
    assert txs[0]["card_type"] == "debit"
    assert txs[0]["foreign_currency"] == "EUR"
    assert txs[0]["field_metadata"]["foreign_amount"]["confidence"] == 0.88


# ----------------------------------------------------------------- Scenario 3
def test_3_image_receipt_ocr_extraction(client, user_headers):
    ocr = FakeOCR(
        "Axis Bank Credit Card Receipt\n"
        "Merchant: GITHUB INC\n"
        "Date: 2026-12-11\n"
        "Amount: USD 20.00\n"
        "Exchange Rate: 86.00\n"
        "Amount Debited: INR 1780.00\n"
        "Forex Markup: INR 50.00\n"
        "GST: INR 9.00",
        confidence=0.91,
    )
    set_ocr_backend(ocr)

    for fname, data, mime in (("receipt.png", _make_png(), "image/png"), ("receipt.jpg", _make_jpg(), "image/jpeg")):
        r = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": (fname, data, mime)})
        assert r.status_code == 201, r.text
        st = r.json()
        assert st["extraction_method"] == "image_ocr"
        tx = client.get(f"{DOCS_API}/{st['id']}/transactions", headers=user_headers).json()[0]
        assert tx["description"] == "GITHUB INC"
        assert tx["foreign_currency"] == "USD"
        assert D(tx["foreign_amount"]) == D("20")
        assert D(tx["actual_inr_debit"]) == D("1780.00")
        # OCR-extracted fees must NEVER be marked verified — always needs_review
        assert tx["field_metadata"]["foreign_tx_fee_inr"]["status"] == "needs_review"


# ----------------------------------------------------------------- Scenario 4
def test_4_csv_statement_auto_and_manual_column_mapping(client, user_headers):
    csv_bytes = (
        "Txn Date,Narration,Currency,Orig Amount,INR Debit,Exchange Rate,Forex Markup,GST,Bank,Card Type\n"
        "2026-12-09,DIGITALOCEAN NYC,USD,40.00,3540.00,85.50,100.00,18.00,HDFC Bank,Credit\n"
    ).encode("utf-8")
    r = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("statement.csv", csv_bytes, "text/csv")},
    )
    assert r.status_code == 201, r.text
    st = r.json()
    assert st["extraction_method"] == "csv"
    assert st["csv_columns"]["mapping"]["date"] == "Txn Date"
    tx = client.get(f"{DOCS_API}/{st['id']}/transactions", headers=user_headers).json()[0]
    assert tx["description"] == "DIGITALOCEAN NYC"
    assert D(tx["actual_inr_debit"]) == D("3540.00")

    # Non-standard CSV headers + manual remap
    weird_csv = (
        "ColA,ColB,ColC,ColD,ColE\n"
        "2026-12-08,OPENAI API,USD,25.00,2210.00\n"
    ).encode("utf-8")
    r2 = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("weird.csv", weird_csv, "text/csv")},
    )
    doc_id = r2.json()["id"]
    remapped = client.post(
        f"{DOCS_API}/{doc_id}/remap-csv",
        headers=user_headers,
        json={"mapping": {"date": "ColA", "description": "ColB", "currency": "ColC", "foreign_amount": "ColD", "debit": "ColE"}},
    )
    assert remapped.status_code == 200, remapped.text
    tx2 = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]
    assert tx2["description"] == "OPENAI API"
    assert D(tx2["foreign_amount"]) == D("25")
    assert D(tx2["actual_inr_debit"]) == D("2210.00")


# ----------------------------------------------------------------- Scenario 5
def test_5_multiple_transactions_in_one_document_stay_separate(client, user_headers):
    pdf = _make_text_pdf(
        [
            "SBI Card Credit Card Statement",
            "05/12/2026 NETFLIX INTERNATIONAL USD 15.00 INR 1340.00",
            "07/12/2026 LONDON UNDERGROUND GBP 12.50 INR 1420.00",
            "09/12/2026 TOKYO HOTEL JPY 15000 INR 8950.00",
        ]
    )
    r = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("multi.pdf", pdf, "application/pdf")})
    assert r.status_code == 201
    doc_id = r.json()["id"]
    txs = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()
    assert len(txs) == 3
    assert [t["foreign_currency"] for t in txs] == ["USD", "GBP", "JPY"]
    assert [D(t["actual_inr_debit"]) for t in txs] == [D("1340.00"), D("1420.00"), D("8950.00")]


# ----------------------------------------------------------------- Scenario 6
def test_6_missing_transaction_info_is_not_invented_and_blocks_confirm(client, user_headers):
    # Statement missing bank name, card type, and INR debit
    pdf = _make_text_pdf(
        [
            "International Receipt Summary",
            "10/12/2026 FIGMA SUBSCRIPTION USD 12.00",
        ]
    )
    r = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("partial.pdf", pdf, "application/pdf")})
    doc_id = r.json()["id"]
    tx = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]
    assert tx["bank_name"] is None
    assert tx["actual_inr_debit"] is None
    assert tx["field_metadata"]["bank_name"]["status"] == "missing"
    assert tx["field_metadata"]["actual_inr_debit"]["status"] == "missing"
    assert tx["overall_status"] == "missing"

    # Confirming with missing mandatory fields must fail cleanly (422)
    bad = client.post(f"{DOCS_API}/{doc_id}/confirm", headers=user_headers, json={"transaction_id": tx["id"]})
    assert bad.status_code == 422


# ----------------------------------------------------------------- Scenario 7
def test_7_incorrect_or_low_confidence_ocr_flagged_and_corrected_by_user(client, user_headers):
    # OCR drops decimal point on INR debit (885000 instead of 8850.00) with low confidence 0.55
    set_ocr_backend(
        FakeOCR(
            "HDFC Bank Credit Card\n"
            "10/12/2026 CLOUDFLARE USD 10.00 INR 885000",
            confidence=0.55,
        )
    )
    r = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("blurry.png", _make_png(), "image/png")})
    doc_id = r.json()["id"]
    tx = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]
    assert tx["overall_status"] == "needs_review"
    assert any("OCR confidence was low" in w for w in tx["validation_warnings"])
    assert any("unusual" in w for w in tx["validation_warnings"])

    # User corrects the OCR error via PUT
    fixed = client.put(
        f"{DOCS_API}/{doc_id}/transactions/{tx['id']}",
        headers=user_headers,
        json={"actual_inr_debit": "885.00"},
    )
    assert fixed.status_code == 200, fixed.text
    fb = fixed.json()
    assert D(fb["actual_inr_debit"]) == D("885.00")
    assert fb["user_corrections"]["actual_inr_debit"]["after"] == "885.00"
    assert fb["field_metadata"]["actual_inr_debit"]["source"] == "user_edited"


# ----------------------------------------------------------------- Scenario 8
def test_8_unsupported_file_types_and_path_traversal_rejected(client, user_headers):
    # Fake PDF extension with executable/plain bytes
    r1 = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("../../evil.pdf", b"MZ\x90\x00not-a-pdf", "application/pdf")},
    )
    assert r1.status_code == 422

    # HTML/XSS disguised as CSV
    r2 = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("fake.csv", b"<html><script>alert(1)</script></html>", "text/csv")},
    )
    assert r2.status_code == 422

    # Unsupported extension + binary payload
    r3 = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("archive.zip", b"PK\x03\x04hello", "application/zip")},
    )
    assert r3.status_code == 422


# ----------------------------------------------------------------- Scenario 9
def test_9_corrupted_pdf_rejected_safely(client, user_headers):
    corrupted = b"%PDF-1.7\nthis is definitely corrupted garbage bytes 0000"
    r = client.post(
        f"{DOCS_API}/upload",
        headers=user_headers,
        files={"file": ("corrupted.pdf", corrupted, "application/pdf")},
    )
    assert r.status_code == 422
    assert "corrupted" in r.json()["error"]["message"].lower()


# ---------------------------------------------------------------- Scenario 10
def test_10_duplicate_transactions_flagged(client, user_headers):
    # First create a Phase 1 analysis
    p1 = client.post(
        f"{HFD_API}/analyze",
        headers=user_headers,
        json={
            "description": "AWS Cloud",
            "bank_name": "HDFC Bank",
            "card_type": "credit",
            "foreign_currency": "USD",
            "foreign_amount": "100",
            "transaction_date": "2026-12-10",
            "actual_inr_debit": "8850.00",
        },
    )
    assert p1.status_code == 201
    existing_id = p1.json()["id"]

    # Now upload a CSV with BOTH a duplicate of existing Phase 1 record AND an intra-document duplicate
    csv_bytes = (
        "Date,Description,Currency,Foreign Amount,INR Debit,Bank,Card Type\n"
        "2026-12-10,AWS Cloud,USD,100.00,8850.00,HDFC Bank,Credit\n"
        "2026-12-11,STRIPE,EUR,30.00,2900.00,HDFC Bank,Credit\n"
        "2026-12-11,STRIPE,EUR,30.00,2900.00,HDFC Bank,Credit\n"
    ).encode("utf-8")
    r = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("dups.csv", csv_bytes, "text/csv")})
    txs = client.get(f"{DOCS_API}/{r.json()['id']}/transactions", headers=user_headers).json()
    assert txs[0]["is_duplicate"] is True and txs[0]["duplicate_of_id"] == existing_id
    assert txs[1]["is_duplicate"] is False
    assert txs[2]["is_duplicate"] is True


# ---------------------------------------------------------------- Scenario 11
def test_11_unauthorized_document_access_blocked(client, user_headers):
    csv_bytes = b"Date,Description,Currency,Foreign Amount,INR Debit\n2026-12-10,TEST,USD,10,900\n"
    up = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("priv.csv", csv_bytes, "text/csv")})
    doc_id = up.json()["id"]
    tx_id = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]["id"]

    other = client.post(
        "/api/v1/auth/register",
        json={"email": "doc_intruder@example.com", "password": "Passw0rdPassw0rd", "full_name": "Intruder"},
    ).json()
    oh = {"Authorization": f"Bearer {other['access_token']}"}

    assert client.get(f"{DOCS_API}/{doc_id}/status", headers=oh).status_code == 404
    assert client.get(f"{DOCS_API}/{doc_id}/transactions", headers=oh).status_code == 404
    assert client.put(f"{DOCS_API}/{doc_id}/transactions/{tx_id}", headers=oh, json={"bank_name": "X"}).status_code == 404
    assert client.post(f"{DOCS_API}/{doc_id}/confirm", headers=oh, json={"transaction_id": tx_id}).status_code == 404
    assert client.delete(f"{DOCS_API}/{doc_id}", headers=oh).status_code == 404

    # Owner can delete cleanly
    assert client.delete(f"{DOCS_API}/{doc_id}", headers=user_headers).status_code == 204
    assert client.get(f"{DOCS_API}/{doc_id}/status", headers=user_headers).status_code == 404


# ---------------------------------------------------------------- Scenario 12
def test_12_confirm_integrates_with_phase_1_engine_and_persists_report(client, user_headers):
    pdf = _make_text_pdf(
        [
            "HDFC Bank Credit Card Statement",
            "10/12/2026 VERCEL PRO USD 100.00 INR 8850.00 @ 86.00",
            "Forex Markup INR 150.00",
            "GST INR 27.00",
        ]
    )
    up = client.post(f"{DOCS_API}/upload", headers=user_headers, files={"file": ("vercel.pdf", pdf, "application/pdf")})
    doc_id = up.json()["id"]
    tx = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]

    confirmed = client.post(
        f"{DOCS_API}/{doc_id}/confirm",
        headers=user_headers,
        json={
            "transaction_id": tx["id"],
            "overrides": {"reference_exchange_rate": "85.00"},
        },
    )
    assert confirmed.status_code == 201, confirmed.text
    report = confirmed.json()
    # Verified Phase 1 Decimal calculations:
    # Ref = 8500, Bank rate diff = 100, FX fee = 150, GST = 27 -> Identifiable = 277, Unexplained = 73
    assert D(report["reference_inr_amount"]) == D("8500.00")
    assert D(report["exchange_rate_diff_inr"]) == D("100.00")
    assert D(report["identifiable_charges_inr"]) == D("277.00")
    assert D(report["unexplained_difference_inr"]) == D("73.00")
    assert report["analysis_status"] == "partial"

    # Report is accessible in Phase 1 history & linked on the extracted transaction
    hist = client.get(f"{HFD_API}/history", headers=user_headers).json()
    assert any(h["id"] == report["id"] for h in hist)
    tx_after = client.get(f"{DOCS_API}/{doc_id}/transactions", headers=user_headers).json()[0]
    assert tx_after["is_confirmed"] is True and tx_after["linked_analysis_id"] == report["id"]
