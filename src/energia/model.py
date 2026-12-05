"""Provider-independent records. Monetary totals use cents; rates use Decimal."""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import PurePosixPath
import re
from typing import Any


def required(*values: str) -> None:
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError("An identifier or label is missing")


def choice(value: str, values: tuple[str, ...]) -> None:
    if value not in values:
        raise ValueError(f"Unsupported value: {value!r}")


def integer(value: int) -> None:
    if type(value) is not int or not -(2**63) <= value < 2**63:
        raise ValueError("Amounts must be integer cents within SQLite's range")


def exact(value: Decimal | None) -> None:
    if value is not None and (not isinstance(value, Decimal) or not value.is_finite()):
        raise ValueError("Use a finite Decimal, never a float")


def dates(start: date, end: date | None = None) -> None:
    if type(start) is not date or (end is not None and type(end) is not date):
        raise ValueError("Use date objects")
    if end is not None and start > end:
        raise ValueError("The period ends before it starts")


@dataclass(frozen=True, kw_only=True)
class Source:
    document_id: str | None = None
    page: int | None = None
    locator: str = ""
    method: str = "document"
    parser_version: str | None = None

    def __post_init__(self):
        choice(self.method, ("document", "manual", "reconstructed", "synthetic"))
        if self.document_id is not None:
            required(self.document_id)
        if self.method == "document" and not self.document_id:
            raise ValueError("Document provenance requires a document")
        if self.page is not None and (type(self.page) is not int or self.page < 1 or not self.document_id):
            raise ValueError("A source page requires a document and a positive page number")


@dataclass(frozen=True, kw_only=True)
class Supply:
    id: str
    utility: str
    label: str
    meter_code: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)
    source: Source = field(default_factory=lambda: Source(method="manual"))

    def __post_init__(self):
        required(self.id, self.label)
        choice(self.utility, ("electricity", "gas"))


@dataclass(frozen=True, kw_only=True)
class Contract:
    id: str
    supply_id: str
    supplier: str
    name: str
    starts_on: date
    ends_on: date | None = None
    offer_code: str | None = None
    price_type: str = "indexed"
    attributes: dict[str, Any] = field(default_factory=dict)
    source: Source = field(default_factory=lambda: Source(method="manual"))

    def __post_init__(self):
        required(self.id, self.supply_id, self.supplier, self.name)
        dates(self.starts_on, self.ends_on)
        choice(self.price_type, ("fixed", "indexed", "mixed", "unknown"))


@dataclass(frozen=True, kw_only=True)
class Document:
    id: str
    path: str
    sha256: str
    page_count: int | None = None
    byte_size: int | None = None
    original_name: str | None = None
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        required(self.id, self.path)
        path = PurePosixPath(self.path)
        if path.is_absolute() or ".." in path.parts or "\\" in self.path or ":" in self.path or "\0" in self.path or str(path) != self.path or self.path == ".":
            raise ValueError("Document paths must be relative archive paths")
        if re.fullmatch(r"[0-9a-f]{64}", self.sha256) is None:
            raise ValueError("Invalid SHA-256")
        for value in [self.page_count, self.byte_size]:
            if value is not None and (type(value) is not int or value < 1):
                raise ValueError("Document sizes must be positive when known")


@dataclass(frozen=True, kw_only=True)
class Period:
    id: str
    starts_on: date
    ends_on: date
    source: Source
    allocation: str = "document"

    def __post_init__(self):
        required(self.id)
        dates(self.starts_on, self.ends_on)
        if type(self.ends_on) is not date:
            raise ValueError("A period end date is required")
        choice(self.allocation, ("document", "estimated"))


@dataclass(frozen=True, kw_only=True)
class Consumption:
    quantity: Decimal
    unit: str
    source: Source
    period_id: str | None = None
    kind: str = "actual"
    band: str = "total"

    def __post_init__(self):
        exact(self.quantity)
        if self.quantity is None:
            raise ValueError("A consumption quantity is required")
        choice(self.unit, ("kWh", "Smc", "mc"))
        choice(self.kind, ("actual", "estimated", "adjustment", "reconstructed"))
        required(self.band)


@dataclass(frozen=True, kw_only=True)
class Tariff:
    label: str
    kind: str
    value: Decimal | None
    unit: str
    source: Source
    period_id: str | None = None
    is_validated: bool = True

    def __post_init__(self):
        required(self.label, self.kind, self.unit)
        exact(self.value)
        if type(self.is_validated) is not bool or (self.value is None and self.is_validated):
            raise ValueError("A missing price cannot be validated")


@dataclass(frozen=True, kw_only=True)
class Charge:
    label: str
    category: str
    amount_cents: int
    source: Source
    period_id: str | None = None
    quantity: Decimal | None = None
    unit: str | None = None
    unit_price: Decimal | None = None

    def __post_init__(self):
        required(self.label, self.category)
        integer(self.amount_cents)
        exact(self.quantity)
        exact(self.unit_price)


@dataclass(frozen=True, kw_only=True)
class Tax:
    label: str
    kind: str
    amount_cents: int
    source: Source
    period_id: str | None = None
    rate: Decimal | None = None
    rate_unit: str | None = None
    taxable_cents: int | None = None
    quantity: Decimal | None = None

    def __post_init__(self):
        required(self.label)
        choice(self.kind, ("vat", "excise", "other"))
        integer(self.amount_cents)
        if self.taxable_cents is not None:
            integer(self.taxable_cents)
        exact(self.rate)
        exact(self.quantity)


@dataclass(frozen=True, kw_only=True)
class Discrepancy:
    code: str
    title: str
    description: str
    source: Source
    severity: str = "warning"
    status: str = "to_clarify"
    financial_effect_cents: int | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        required(self.code, self.title, self.description)
        choice(self.severity, ("info", "warning", "error"))
        choice(self.status, ("to_clarify", "verified_no_total_impact", "resolved"))
        if self.financial_effect_cents is not None:
            integer(self.financial_effect_cents)
        if self.status == "verified_no_total_impact" and self.financial_effect_cents != 0:
            raise ValueError("A verified unchanged total requires a zero financial effect")


@dataclass(frozen=True, kw_only=True)
class Invoice:
    id: str
    supply_id: str
    supplier: str
    number: str
    document_id: str
    issued_on: date
    due_on: date
    service_total_cents: int
    payable_total_cents: int
    periods: tuple[Period, ...]
    contract_id: str | None = None
    currency: str = "EUR"
    tv_license_cents: int = 0
    kind: str = "bill"
    revision: int = 1
    status: str = "active"
    supersedes_id: str | None = None
    consumptions: tuple[Consumption, ...] = ()
    tariffs: tuple[Tariff, ...] = ()
    charges: tuple[Charge, ...] = ()
    taxes: tuple[Tax, ...] = ()
    discrepancies: tuple[Discrepancy, ...] = ()
    attributes: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        required(self.id, self.supply_id, self.supplier, self.number, self.document_id)
        dates(self.issued_on)
        dates(self.due_on)
        for value in [self.service_total_cents, self.payable_total_cents, self.tv_license_cents]:
            integer(value)
        choice(self.kind, ("bill", "credit_note", "correction"))
        choice(self.status, ("active", "superseded", "voided"))
        if type(self.revision) is not int or self.revision < 1:
            raise ValueError("A revision must be a positive integer")
        if re.fullmatch(r"[A-Z]{3}", self.currency) is None:
            raise ValueError("Use a three-letter currency code")
        if not self.periods or len({period.id for period in self.periods}) != len(self.periods):
            raise ValueError("An invoice needs distinct consumption periods")
        if self.supersedes_id == self.id:
            raise ValueError("An invoice cannot replace itself")
