"""Provider contract; independent from persistence, calculations and UI."""

from dataclasses import dataclass, field
from hashlib import sha256
from typing import Literal, Mapping, Protocol

from energia.model import Contract, Document, Invoice, Source, Supply


class ParseError(ValueError):
    """Stable code for callers; messages must not contain invoice contents."""

    def __init__(self, code: str, message: str, *, parser_id: str | None = None,
                 stage: str | None = None, candidates: tuple[str, ...] = ()):
        super().__init__(message)
        self.code = code
        self.parser_id = parser_id
        self.stage = stage
        self.candidates = candidates


@dataclass(frozen=True, kw_only=True)
class PdfInput:
    document: Document
    content: bytes = field(repr=False)
    pages: tuple[str, ...] = field(repr=False)
    layout_pages: tuple[str, ...] = field(repr=False)

    def __post_init__(self):
        if (type(self.content) is not bytes or not self.pages
                or len(self.pages) != len(self.layout_pages)
                or self.document.page_count != len(self.pages)
                or self.document.byte_size != len(self.content)
                or self.document.sha256 != sha256(self.content).hexdigest()
                or not all(isinstance(p, str) for p in (*self.pages, *self.layout_pages))):
            raise ValueError("PDF metadata and extracted pages must describe the same bytes")


@dataclass(frozen=True, kw_only=True)
class Detection:
    status: Literal["match", "missing_details", "no_match"]

    def __post_init__(self):
        if self.status not in ("match", "missing_details", "no_match"):
            raise ValueError("Invalid detection status")


@dataclass(frozen=True, kw_only=True)
class ExtractedFields:
    """Provider-specific intermediate data, never passed to calculations or UI."""

    data: Mapping[str, object] = field(repr=False)
    warnings: tuple[str, ...] = ()


@dataclass(frozen=True, kw_only=True)
class ParseContext:
    document: Document
    parser_id: str
    parser_version: str

    @property
    def signature(self) -> str:
        return f"{self.parser_id}@{self.parser_version}"

    def source(self, page: int, locator: str, *, method: str = "document") -> Source:
        if (type(page) is not int or not 1 <= page <= self.document.page_count
                or not isinstance(locator, str) or not locator.strip()
                or method not in ("document", "reconstructed")):
            raise ValueError("Parser provenance requires a valid page, locator and method")
        return Source(document_id=self.document.id, page=page, locator=locator,
                      method=method, parser_version=self.signature)


@dataclass(frozen=True, kw_only=True)
class NormalizedBatch:
    document: Document
    supplies: tuple[Supply, ...]
    contracts: tuple[Contract, ...]
    invoices: tuple[Invoice, ...]


@dataclass(frozen=True, kw_only=True)
class ParseResult:
    parser_id: str
    parser_version: str
    batch: NormalizedBatch
    warnings: tuple[str, ...] = ()


class InvoiceParser(Protocol):
    """One module per provider/layout version. Implementations must be stateless."""

    id: str
    version: str

    def detect(self, pdf: PdfInput) -> Detection: ...

    def extract(self, pdf: PdfInput) -> ExtractedFields: ...

    def normalize(self, fields: ExtractedFields, context: ParseContext) -> NormalizedBatch: ...
