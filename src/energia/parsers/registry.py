"""Explicit plugin registration and validation of the provider-independent result."""

from collections.abc import Mapping
from dataclasses import replace
import re
from typing import Iterable

from energia.model import (
    Charge, Consumption, Contract, Discrepancy, Invoice, Period, Source, Supply,
    Tariff, Tax,
)
from energia.parsers.base import (
    Detection, ExtractedFields, InvoiceParser, NormalizedBatch, ParseContext,
    ParseError, ParseResult, PdfInput,
)


def _warnings(value) -> bool:
    return isinstance(value, tuple) and all(isinstance(s, str) and s.strip() for s in value)


def _records(records, kind):
    if not isinstance(records, tuple) or not all(isinstance(r, kind) for r in records):
        raise ValueError("Normalized collections must contain common model records")
    indexed = {r.id: r for r in records}
    if len(indexed) != len(records):
        raise ValueError("Duplicate identifiers in normalized output")
    return indexed


def validate_batch(batch: NormalizedBatch, context: ParseContext) -> None:
    """Check shape, relationships and provenance; financial reconciliation is separate."""
    if not isinstance(batch, NormalizedBatch) or batch.document != context.document:
        raise ValueError("Normalized output must retain the input document")
    supplies = _records(batch.supplies, Supply)
    contracts = _records(batch.contracts, Contract)
    invoices = _records(batch.invoices, Invoice)
    if not invoices:
        raise ValueError("Normalized output contains no invoices")

    def source(record):
        s = record.source
        if (not isinstance(s, Source) or s.document_id != context.document.id
                or type(s.page) is not int or not 1 <= s.page <= context.document.page_count
                or s.parser_version != context.signature
                or not isinstance(s.locator, str) or not s.locator.strip()
                or s.method not in ("document", "reconstructed")):
            raise ValueError("Normalized records require document, page, locator and parser version")

    for supply in supplies.values():
        source(supply)
    for contract in contracts.values():
        if contract.supply_id not in supplies:
            raise ValueError("Contract references an unknown supply")
        source(contract)
    period_ids = set()
    for invoice in invoices.values():
        if invoice.document_id != context.document.id or invoice.supply_id not in supplies:
            raise ValueError("Invoice references an unknown document or supply")
        if invoice.contract_id is not None:
            contract = contracts.get(invoice.contract_id)
            if (contract is None or contract.supply_id != invoice.supply_id
                    or contract.supplier != invoice.supplier):
                raise ValueError("Invoice references an incompatible contract")
        periods = _records(invoice.periods, Period)
        if not periods or period_ids.intersection(periods):
            raise ValueError("Periods must be present and have unique identifiers")
        period_ids.update(periods)
        for period in periods.values():
            source(period)
        for name, kind in (("consumptions", Consumption), ("tariffs", Tariff),
                           ("charges", Charge), ("taxes", Tax), ("discrepancies", Discrepancy)):
            rows = getattr(invoice, name)
            if not isinstance(rows, tuple) or not all(isinstance(row, kind) for row in rows):
                raise ValueError("Normalized children must use common model records")
            for row in rows:
                source(row)
                period_id = getattr(row, "period_id", None)
                if period_id is not None and period_id not in periods:
                    raise ValueError("Record references a period outside its invoice")
                if isinstance(row, Consumption):
                    units = ("kWh",) if supplies[invoice.supply_id].utility == "electricity" else ("Smc", "mc")
                    if row.unit not in units:
                        raise ValueError("Consumption unit does not match the supply")


class ParserRegistry:
    """No automatic imports or implicit fallback when recognition is ambiguous."""

    def __init__(self, parsers: Iterable[InvoiceParser] = ()):
        self._parsers = {}
        for parser in parsers:
            self.register(parser)

    def register(self, parser: InvoiceParser) -> None:
        if (not isinstance(getattr(parser, "id", None), str)
                or re.fullmatch(r"[a-z0-9]+(?:[._-][a-z0-9]+)*", parser.id) is None
                or not isinstance(getattr(parser, "version", None), str)
                or re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+_-]*", parser.version) is None
                or not all(callable(getattr(parser, name, None)) for name in ("detect", "extract", "normalize"))):
            raise ValueError("A parser requires an ID, version and all three contract methods")
        if parser.id in self._parsers:
            raise ValueError("Parser ID is already registered")
        self._parsers[parser.id] = (parser, parser.version)

    @staticmethod
    def _call(parser, stage, *args):
        try:
            return getattr(parser, stage)(*args)
        except ParseError as error:
            raise ParseError(error.code, str(error), parser_id=parser.id,
                             stage=stage, candidates=error.candidates) from None
        except Exception:
            raise ParseError("parser_failed", "Parser execution failed",
                             parser_id=parser.id, stage=stage) from None

    def parse(self, pdf: PdfInput) -> ParseResult:
        matches, incomplete = [], []
        for identifier, (parser, version) in self._parsers.items():
            detection = self._call(parser, "detect", pdf)
            if not isinstance(detection, Detection):
                raise ParseError("invalid_parser_output", "Parser returned an invalid detection",
                                 parser_id=identifier, stage="detect")
            if detection.status == "match":
                matches.append((parser, version))
            elif detection.status == "missing_details":
                incomplete.append(identifier)
        if len(matches) > 1:
            raise ParseError("ambiguous_format", "More than one parser recognizes this format",
                             stage="detect", candidates=tuple(p.id for p, _ in matches))
        if not matches:
            if incomplete:
                raise ParseError("missing_details", "Recognized bill is missing required detail pages",
                                 stage="detect", candidates=tuple(incomplete))
            raise ParseError("unsupported_format", "No parser recognizes this format", stage="detect")
        parser, version = matches[0]
        fields = self._call(parser, "extract", pdf)
        if (not isinstance(fields, ExtractedFields) or not isinstance(fields.data, Mapping)
                or not all(isinstance(k, str) for k in fields.data) or not _warnings(fields.warnings)):
            raise ParseError("invalid_parser_output", "Parser returned invalid extracted fields",
                             parser_id=parser.id, stage="extract")
        context = ParseContext(document=pdf.document, parser_id=parser.id, parser_version=version)
        batch = self._call(parser, "normalize", fields, context)
        try:
            validate_batch(batch, context)
        except (ValueError, TypeError, AttributeError):
            raise ParseError("invalid_parser_output", "Parser output violates the common model contract",
                             parser_id=parser.id, stage="normalize") from None
        # Identity belongs to the pipeline, not to provider-specific attributes.
        invoices = tuple(replace(invoice, attributes={**invoice.attributes,
                         "parser": {"id": parser.id, "version": version}}) for invoice in batch.invoices)
        return ParseResult(parser_id=parser.id, parser_version=version,
                           batch=replace(batch, invoices=invoices), warnings=fields.warnings)
