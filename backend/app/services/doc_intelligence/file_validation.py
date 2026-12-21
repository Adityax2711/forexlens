"""Content-based file validation and secure private document storage.

Security rules:
- Never trust file extensions alone; validate magic bytes and parse headers safely.
- Strip all path components from filenames (path-traversal protection).
- Store under opaque random UUID keys inside a private directory (never publicly served).
- Never log raw document contents.
"""
from __future__ import annotations

import hashlib
import io
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from PIL import Image, UnidentifiedImageError

from app.core.config import get_settings
from app.core.errors import ValidationFailure

AllowedFileType = Literal["pdf", "jpg", "png", "csv"]

_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._ -]+")
_PDF_MAGIC = b"%PDF-"
_PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_JPG_MAGIC = b"\xff\xd8\xff"
_MAX_IMAGE_PIXELS = 40_000_000  # guard against decompression bombs
_MAX_PDF_PAGES = 50
_DISALLOWED_TEXT_MARKERS = (b"<script", b"<!doctype html", b"<html", b"<?php", b"MZ\x90\x00", b"\x7fELF")

Image.MAX_IMAGE_PIXELS = _MAX_IMAGE_PIXELS


@dataclass(frozen=True)
class ValidatedUpload:
    original_filename: str
    file_type: AllowedFileType
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    content: bytes


def sanitize_filename(raw_name: str | None) -> str:
    """Strip directory traversal and control characters from an uploaded filename."""
    name = (raw_name or "document").replace("\\", "/").split("/")[-1].strip()
    name = _SAFE_NAME_RE.sub("_", name).lstrip(".")
    if not name:
        name = "document"
    return name[:200]


def validate_upload_content(filename: str | None, content: bytes) -> ValidatedUpload:
    """Validate size, magic bytes, and structural integrity of an uploaded file."""
    settings = get_settings()
    safe_name = sanitize_filename(filename)

    if not content:
        raise ValidationFailure("Uploaded file is empty.")
    if len(content) > settings.max_upload_size_bytes:
        max_mb = settings.max_upload_size_bytes / (1024 * 1024)
        raise ValidationFailure(f"File exceeds the maximum allowed size of {max_mb:.0f} MB.")

    sha256 = hashlib.sha256(content).hexdigest()
    ext = Path(safe_name).suffix.lower()

    # 1. PDF check (magic bytes + PyMuPDF structural check)
    if content.startswith(_PDF_MAGIC):
        _validate_pdf_structure(content)
        return ValidatedUpload(safe_name, "pdf", "application/pdf", len(content), sha256, content)

    # 2. PNG check (magic bytes + Pillow verify)
    if content.startswith(_PNG_MAGIC):
        _validate_image_structure(content, expected_format="PNG")
        return ValidatedUpload(safe_name, "png", "image/png", len(content), sha256, content)

    # 3. JPEG check (magic bytes + Pillow verify)
    if content.startswith(_JPG_MAGIC):
        _validate_image_structure(content, expected_format="JPEG")
        return ValidatedUpload(safe_name, "jpg", "image/jpeg", len(content), sha256, content)

    # 4. CSV check (must be clean UTF-8/Latin-1 delimited text, never binary/HTML/executable)
    if ext == ".csv":
        _validate_csv_structure(content)
        return ValidatedUpload(safe_name, "csv", "text/csv", len(content), sha256, content)

    raise ValidationFailure(
        "Unsupported or corrupted file format. Only valid PDF, JPG, PNG, and CSV files are accepted."
    )


def _validate_pdf_structure(content: bytes) -> None:
    import pymupdf

    try:
        doc = pymupdf.open(stream=content, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise ValidationFailure("The uploaded PDF appears to be corrupted or unreadable.") from exc
    try:
        if doc.is_encrypted:
            raise ValidationFailure("Password-protected PDFs are not supported yet. Please upload an unlocked PDF.")
        if doc.page_count < 1:
            raise ValidationFailure("The uploaded PDF contains no pages.")
        if doc.page_count > _MAX_PDF_PAGES:
            raise ValidationFailure(f"PDF exceeds the {_MAX_PDF_PAGES}-page limit for Phase 2 processing.")
    finally:
        doc.close()


def _validate_image_structure(content: bytes, expected_format: str) -> None:
    try:
        with Image.open(io.BytesIO(content)) as img:
            if img.format != expected_format:
                raise ValidationFailure(f"Image content does not match expected {expected_format} format.")
            img.verify()
    except ValidationFailure:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise ValidationFailure("The uploaded image is corrupted or unsafe to process.") from exc


def _validate_csv_structure(content: bytes) -> None:
    if b"\x00" in content[:8192]:
        raise ValidationFailure("CSV file appears to contain binary data and cannot be processed.")
    head_lower = content[:4096].lower()
    for marker in _DISALLOWED_TEXT_MARKERS:
        if marker in head_lower:
            raise ValidationFailure("Uploaded CSV contains disallowed executable or HTML content.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("latin-1")
        except UnicodeDecodeError as exc:
            raise ValidationFailure("CSV file encoding could not be decoded.") from exc
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValidationFailure("CSV file must include a header row and at least one transaction row.")
    if "," not in lines[0] and ";" not in lines[0] and "\t" not in lines[0]:
        raise ValidationFailure("CSV header row does not appear to be comma-, semicolon-, or tab-delimited.")


# ----------------------------------------------------------------- storage
def _storage_root() -> Path:
    root = Path(get_settings().upload_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_encrypted_or_private_file(validated: ValidatedUpload) -> str:
    """Save file under a random opaque UUID key inside the private upload directory."""
    key = f"{uuid.uuid4().hex}.{validated.file_type}"
    root = _storage_root()
    target = (root / key).resolve()
    if target.parent != root:
        raise ValidationFailure("Invalid storage path.")
    target.write_bytes(validated.content)
    try:
        os.chmod(target, 0o600)
    except OSError:
        pass  # Windows ignores POSIX mode bits cleanly
    return key


def read_stored_file(storage_key: str) -> bytes:
    """Safely read a stored document, defending against path traversal."""
    if "/" in storage_key or "\\" in storage_key or ".." in storage_key:
        raise ValidationFailure("Invalid storage reference.")
    root = _storage_root()
    target = (root / storage_key).resolve()
    if target.parent != root or not target.exists():
        raise ValidationFailure("Stored document file is no longer available.")
    return target.read_bytes()


def delete_stored_file(storage_key: str) -> None:
    """Safely delete a stored document if present."""
    if not storage_key or "/" in storage_key or "\\" in storage_key or ".." in storage_key:
        return
    root = _storage_root()
    target = (root / storage_key).resolve()
    if target.parent == root and target.exists():
        try:
            target.unlink()
        except OSError:
            pass
