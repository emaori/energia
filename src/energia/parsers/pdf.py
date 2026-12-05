"""Local text extraction. No network, AI, OCR, file writes or credentials."""

from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO

from pypdf import PdfReader

from energia.model import Document
from energia.parsers.base import ParseError, PdfInput


@dataclass(frozen=True, kw_only=True)
class PdfLimits:
    max_bytes: int = 20 * 1024 * 1024
    max_pages: int = 100
    max_text_chars: int = 2_000_000
    max_page_stream_bytes: int = 10 * 1024 * 1024

    def __post_init__(self):
        if any(type(n) is not int or n < 1 for n in (
                self.max_bytes, self.max_pages, self.max_text_chars, self.max_page_stream_bytes)):
            raise ValueError("PDF limits must be positive integers")


def read_pdf(content: bytes, *, original_name: str | None = None,
             limits: PdfLimits = PdfLimits()) -> PdfInput:
    """Read uploaded bytes; the suggested archive path is derived from their hash."""
    if type(content) is not bytes or not content.startswith(b"%PDF-"):
        raise ParseError("invalid_pdf", "Expected a PDF document")
    if len(content) > limits.max_bytes:
        raise ParseError("input_limit", "PDF exceeds the byte limit")
    reader = None
    try:
        reader = PdfReader(BytesIO(content), strict=True)
        if reader.is_encrypted:
            raise ParseError("encrypted_pdf", "Encrypted PDFs are not supported")
        count = len(reader.pages)
        if count > limits.max_pages:
            raise ParseError("input_limit", "PDF exceeds the page limit")
        if count < 1:
            raise ParseError("invalid_pdf", "PDF has no pages")
        pages, layout_pages = [], []
        text_chars = 0
        for page in reader.pages:
            stream = page.get_contents()
            if stream is not None and len(stream.get_data()) > limits.max_page_stream_bytes:
                raise ParseError("input_limit", "PDF page exceeds the content stream limit")
            text = page.extract_text() or ""
            layout = page.extract_text(extraction_mode="layout") or ""
            text_chars += len(text) + len(layout)
            if text_chars > limits.max_text_chars:
                raise ParseError("input_limit", "PDF exceeds the extracted text limit")
            pages.append(text)
            layout_pages.append(layout)
        if not any(text.strip() for text in pages):
            raise ParseError("text_unavailable", "PDF has no extractable text; OCR is not available")
        digest = sha256(content).hexdigest()
        document = Document(id="document:" + digest, path=f"originals/{digest}.pdf",
                            sha256=digest, byte_size=len(content), page_count=count,
                            original_name=original_name)
        return PdfInput(document=document, content=content, pages=tuple(pages),
                        layout_pages=tuple(layout_pages))
    except ParseError:
        raise
    except Exception:
        raise ParseError("invalid_pdf", "PDF could not be read") from None
    finally:
        if reader is not None:
            reader.close()
