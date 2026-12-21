"""Pluggable OCR service backed by Tesseract (pytesseract) with honest confidence reporting.

Never fabricates OCR text or confidence scores. If the Tesseract binary is not installed
on the host, raises OCRUnavailableError with clear installation guidance.
"""
from __future__ import annotations

import io
import shutil
from dataclasses import dataclass
from typing import Protocol

from PIL import Image, ImageOps

from app.core.config import get_settings


class OCRUnavailableError(Exception):
    """Raised when the OCR engine binary is not installed or accessible."""


class OCRProcessingError(Exception):
    """Raised when OCR fails on an image."""


@dataclass(frozen=True)
class OCRResult:
    text: str
    avg_confidence: float | None  # 0.0..1.0 real engine confidence, or None if unavailable
    word_count: int
    engine: str


class OCRBackend(Protocol):
    name: str

    def extract(self, image_bytes: bytes) -> OCRResult: ...


class TesseractOCRBackend:
    name = "tesseract"

    def _configure(self) -> str:
        import pytesseract

        custom = get_settings().ocr_tesseract_cmd
        if custom:
            pytesseract.pytesseract.tesseract_cmd = custom
            return custom
        found = shutil.which("tesseract")
        if found:
            pytesseract.pytesseract.tesseract_cmd = found
            return found
        # Common Windows install location
        win_path = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if shutil.which(win_path):
            pytesseract.pytesseract.tesseract_cmd = win_path
            return win_path
        raise OCRUnavailableError(
            "Tesseract OCR is not installed on this server. Install tesseract-ocr (or run via Docker) "
            "to process scanned PDFs and image receipts, or upload a text-based PDF / CSV."
        )

    def extract(self, image_bytes: bytes) -> OCRResult:
        import pytesseract
        from pytesseract import Output

        self._configure()
        try:
            with Image.open(io.BytesIO(image_bytes)) as img:
                # Preprocess: EXIF orientation fix + grayscale for cleaner OCR
                img = ImageOps.exif_transpose(img).convert("L")
                data = pytesseract.image_to_data(img, output_type=Output.DICT)
                raw_text = pytesseract.image_to_string(img)
        except Exception as exc:  # noqa: BLE001
            raise OCRProcessingError(f"OCR failed: {type(exc).__name__}") from exc

        confs: list[float] = []
        words = 0
        for txt, conf_raw in zip(data.get("text", []), data.get("conf", [])):
            if not str(txt).strip():
                continue
            words += 1
            try:
                c = float(conf_raw)
                if c >= 0:
                    confs.append(min(max(c / 100.0, 0.0), 1.0))
            except (TypeError, ValueError):
                pass

        avg_conf = round(sum(confs) / len(confs), 4) if confs else None
        return OCRResult(text=raw_text.strip(), avg_confidence=avg_conf, word_count=words, engine=self.name)


_ocr_backend: OCRBackend | None = None


def get_ocr_backend() -> OCRBackend:
    global _ocr_backend
    if _ocr_backend is None:
        _ocr_backend = TesseractOCRBackend()
    return _ocr_backend


def set_ocr_backend(backend: OCRBackend | None) -> None:
    """Test hook / custom OCR provider override."""
    global _ocr_backend
    _ocr_backend = backend


def run_ocr(image_bytes: bytes) -> OCRResult:
    return get_ocr_backend().extract(image_bytes)
