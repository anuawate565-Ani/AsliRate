"""Document input, ingestion, normalisation, and SHA-256 hashing (§9.1, §9.2)."""

from __future__ import annotations

import hashlib
import io
import json
import unicodedata
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Any

import pdfplumber

from asli_rate.config import (
    MAX_PDF_PAGES,
    MAX_TEXT_CHARS,
    MAX_UPLOAD_BYTES,
    SCANNED_PDF_MIN_CHARS_PER_PAGE,
)
from asli_rate.domain.enums import IngestCode, SourceKind

_PAGE_MARKER_PREFIX = "[[PAGE "
_PAGE_MARKER_SUFFIX = "]]"


class IngestError(ValueError):
    """Typed ingest failure carrying an IngestCode."""

    def __init__(self, code: IngestCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True)
class IngestedDocument:
    source_kind: SourceKind
    raw_text: str
    normalized_text: str
    text_sha256: str
    page_count: int | None
    normalized_pages: tuple[str, ...] | None  # 0-indexed tuple for PDFs


def normalize_text(raw: str) -> str:
    """NFKC-normalise, casefold, and collapse whitespace (§9.2)."""
    return " ".join(unicodedata.normalize("NFKC", raw).casefold().split())


def text_sha256(raw: str) -> str:
    """SHA-256 hex digest of normalized UTF-8 text (§9.2)."""
    return hashlib.sha256(normalize_text(raw).encode("utf-8")).hexdigest()


def _canonical_json_value(value: Any) -> Any:
    if isinstance(value, Decimal):
        return f"{value:f}"
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, StrEnum):
        return value.value
    if isinstance(value, dict):
        return {k: _canonical_json_value(v) for k, v in sorted(value.items())}
    if isinstance(value, list):
        return [_canonical_json_value(v) for v in value]
    return value


def manual_offer_fingerprint(raw_offer: dict[str, Any]) -> str:
    """Canonical SHA-256 fingerprint for manual entries without source text (§9.2)."""
    cleaned = {k: v for k, v in raw_offer.items() if k not in ("offer_id", "source")}
    canonical = json.dumps(
        _canonical_json_value(cleaned),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def strip_page_markers(text: str) -> str:
    """Remove [[PAGE n]] marker lines before hashing/matching."""
    lines: list[str] = []
    for line in text.splitlines():
        stripped = line.strip()
        if (
            stripped.startswith(_PAGE_MARKER_PREFIX)
            and stripped.endswith(_PAGE_MARKER_SUFFIX)
            and stripped[len(_PAGE_MARKER_PREFIX) : -len(_PAGE_MARKER_SUFFIX)].isdigit()
        ):
            continue
        lines.append(line)
    return "\n".join(lines)


def ingest_text(raw: str, *, source_kind: SourceKind = SourceKind.PASTE) -> IngestedDocument:
    """Validate and normalise pasted or decoded text (§9.1)."""
    if not isinstance(raw, str):
        raise IngestError(IngestCode.BAD_REQUEST, "Text input must be a string.")
    if len(raw) > MAX_TEXT_CHARS:
        raise IngestError(
            IngestCode.TOO_LARGE,
            f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.",
        )
    cleaned = strip_page_markers(raw)
    norm = normalize_text(cleaned)
    if not norm:
        raise IngestError(IngestCode.BAD_REQUEST, "Text input is empty.")
    if len(norm) > MAX_TEXT_CHARS:
        raise IngestError(
            IngestCode.TOO_LARGE,
            f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.",
        )
    digest = hashlib.sha256(norm.encode("utf-8")).hexdigest()
    return IngestedDocument(
        source_kind=source_kind,
        raw_text=cleaned,
        normalized_text=norm,
        text_sha256=digest,
        page_count=None,
        normalized_pages=None,
    )


def ingest_file(data: bytes, filename: str) -> IngestedDocument:
    """Validate and ingest .txt or text-based .pdf bytes in memory (§9.1)."""
    if not isinstance(data, (bytes, bytearray)):
        raise IngestError(IngestCode.BAD_REQUEST, "File payload must be bytes.")
    raw_bytes = bytes(data)
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        raise IngestError(
            IngestCode.TOO_LARGE,
            f"File exceeds the maximum upload size of {MAX_UPLOAD_BYTES} bytes.",
        )
    if len(raw_bytes) == 0:
        raise IngestError(IngestCode.UNSUPPORTED_FILE, "Uploaded file is empty.")

    lower_name = (filename or "").strip().lower()
    if lower_name.endswith(".txt"):
        try:
            decoded = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise IngestError(
                IngestCode.UNSUPPORTED_FILE,
                "Text file could not be decoded as UTF-8.",
            ) from exc
        if len(decoded) > MAX_TEXT_CHARS:
            raise IngestError(
                IngestCode.TOO_LARGE,
                f"Text exceeds the maximum length of {MAX_TEXT_CHARS} characters.",
            )
        return ingest_text(decoded, source_kind=SourceKind.TXT)

    if lower_name.endswith(".pdf"):
        if not raw_bytes.startswith(b"%PDF-"):
            raise IngestError(
                IngestCode.UNSUPPORTED_FILE,
                "File does not have a valid PDF header.",
            )
        try:
            with pdfplumber.open(io.BytesIO(raw_bytes)) as pdf:
                page_count = len(pdf.pages)
                if page_count == 0:
                    raise IngestError(IngestCode.UNSUPPORTED_FILE, "PDF contains no pages.")
                if page_count > MAX_PDF_PAGES:
                    raise IngestError(
                        IngestCode.TOO_LARGE,
                        f"PDF exceeds the maximum of {MAX_PDF_PAGES} pages.",
                    )
                page_texts: list[str] = []
                for page in pdf.pages:
                    extracted = page.extract_text() or ""
                    page_texts.append(extracted)
        except IngestError:
            raise
        except Exception as exc:
            raise IngestError(
                IngestCode.UNSUPPORTED_FILE,
                "PDF could not be read as a valid text-based PDF.",
            ) from exc

        total_chars = sum(len(t.strip()) for t in page_texts)
        avg_chars = total_chars / page_count
        if avg_chars < SCANNED_PDF_MIN_CHARS_PER_PAGE:
            raise IngestError(
                IngestCode.UNSUPPORTED_SCANNED_PDF,
                (
                    "This PDF has no selectable text, so it looks scanned. "
                    "AsliRate cannot read scanned PDFs yet. Paste the text or upload a text-based PDF."
                ),
            )

        norm_pages = tuple(normalize_text(t) for t in page_texts)
        joined_raw = "\n".join(page_texts)
        joined_norm = normalize_text(joined_raw)
        if len(joined_norm) > MAX_TEXT_CHARS:
            raise IngestError(
                IngestCode.TOO_LARGE,
                f"Extracted PDF text exceeds {MAX_TEXT_CHARS} characters.",
            )
        digest = hashlib.sha256(joined_norm.encode("utf-8")).hexdigest()
        return IngestedDocument(
            source_kind=SourceKind.PDF,
            raw_text=joined_raw,
            normalized_text=joined_norm,
            text_sha256=digest,
            page_count=page_count,
            normalized_pages=norm_pages,
        )

    raise IngestError(
        IngestCode.UNSUPPORTED_FILE,
        "Unsupported file type. Upload a UTF-8 .txt or text-based .pdf file.",
    )
