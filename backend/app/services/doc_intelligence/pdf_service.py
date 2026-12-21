"""PDF extraction service: PyMuPDF text extraction with automatic scanned-PDF OCR fallback."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.services.doc_intelligence.ocr_service import OCRUnavailableError, run_ocr


class PDFExtractionError(Exception):
    pass


@dataclass(frozen=True)
class PDFExtractionResult:
    text: str
    method: Literal["pdf_text", "pdf_ocr"]
    page_count: int
    ocr_confidence: float | None  # real OCR confidence for scanned PDFs; None for native text PDFs
    warnings: list[str]


_MIN_TEXT_CHARS = 20  # below this across all pages, treat PDF as scanned/image-only
_MAX_OCR_PAGES = 10  # cap OCR page count in Phase 2 to keep processing bounded


def extract_pdf(pdf_bytes: bytes) -> PDFExtractionResult:
    """Extract text from a PDF. Uses PyMuPDF directly for text PDFs; renders & OCRs scanned PDFs."""
    import pymupdf

    try:
        doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise PDFExtractionError("Failed to open PDF document; file may be corrupted.") from exc

    try:
        if doc.is_encrypted:
            raise PDFExtractionError("Password-protected PDFs cannot be extracted.")
        page_count = doc.page_count
        text_pages: list[str] = []
        for page in doc:
            text_pages.append(page.get_text("text") or "")

        combined_text = "\n".join(text_pages).strip()
        non_ws = "".join(combined_text.split())
        if len(non_ws) >= _MIN_TEXT_CHARS:
            return PDFExtractionResult(
                text=combined_text,
                method="pdf_text",
                page_count=page_count,
                ocr_confidence=None,
                warnings=[],
            )

        # Scanned / image-only PDF -> render pages to PNG and run OCR
        warnings: list[str] = []
        pages_to_ocr = min(page_count, _MAX_OCR_PAGES)
        if page_count > _MAX_OCR_PAGES:
            warnings.append(
                f"Scanned PDF has {page_count} pages; only the first {_MAX_OCR_PAGES} pages were processed with OCR."
            )

        ocr_texts: list[str] = []
        confidences: list[float] = []
        for i in range(pages_to_ocr):
            pix = doc[i].get_pixmap(dpi=200)
            png_bytes = pix.tobytes("png")
            res = run_ocr(png_bytes)
            if res.text:
                ocr_texts.append(res.text)
            if res.avg_confidence is not None:
                confidences.append(res.avg_confidence)

        merged = "\n".join(ocr_texts).strip()
        avg_conf = round(sum(confidences) / len(confidences), 4) if confidences else None
        if not merged:
            warnings.append("OCR completed on the scanned PDF, but no readable transaction text was detected.")
        return PDFExtractionResult(
            text=merged,
            method="pdf_ocr",
            page_count=page_count,
            ocr_confidence=avg_conf,
            warnings=warnings,
        )
    except (PDFExtractionError, OCRUnavailableError):
        raise
    except Exception as exc:  # noqa: BLE001
        raise PDFExtractionError(f"Error extracting content from PDF: {type(exc).__name__}") from exc
    finally:
        doc.close()
