"""Synthetic provider plugins exercise the public API without real invoice data."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import re
import unittest
from unittest.mock import patch

from pypdf import PdfWriter

from energia.demo import pdf_bytes
from energia.model import Charge, Consumption, Contract, Invoice, Period, Supply, Tariff, Tax
from energia.parsers import (
    Detection, ExtractedFields, NormalizedBatch, ParseError, ParserRegistry,
    PdfInput, PdfLimits, read_pdf,
)
from energia.storage import Archive


# Executable example: adding Beta requires no change to registry, storage or UI.
class AlphaParser:
    id = "synthetic.alpha"
    version = "1.0"
    supplier = "ALFA DEMO"
    utility = "electricity"

    def detect(self, pdf):
        if f"FORNITORE {self.supplier}" not in pdf.pages[0]:
            return Detection(status="no_match")
        return Detection(status="match" if any("DETTAGLIO SINTETICO" in p for p in pdf.pages) else "missing_details")

    def extract(self, pdf):
        text = "\n".join(pdf.pages)
        values = {}
        for field in ("NUMERO", "DAL", "AL", "EMESSA", "SCADENZA", "CONSUMO", "PREZZO", "IMPONIBILE", "IVA", "TOTALE"):
            match = re.search(rf"^{field} ([^\s]+)", text, re.MULTILINE)
            if match is None:
                raise ParseError("missing_details", "Required synthetic field is missing")
            values[field] = match[1]
        return ExtractedFields(data=values, warnings=("Documento sintetico di test",))

    def normalize(self, fields, context):
        f = fields.data
        doc = context.document
        header = context.source(1, "Riepilogo sintetico")
        detail = context.source(2, "Dettaglio sintetico")
        supply = Supply(id=self.id + ":supply", utility=self.utility, label=self.supplier, source=header)
        contract = Contract(id=self.id + ":contract", supply_id=supply.id, supplier=self.supplier,
                            name="Offerta sintetica", starts_on=date.fromisoformat(f["DAL"]), source=header)
        period = Period(id=doc.id + ":period", starts_on=date.fromisoformat(f["DAL"]),
                        ends_on=date.fromisoformat(f["AL"]), source=header)
        unit = "kWh" if self.utility == "electricity" else "Smc"
        quantity, rate = Decimal(f["CONSUMO"]), Decimal(f["PREZZO"])
        cents = lambda name: int(Decimal(f[name]) * 100)
        invoice = Invoice(
            id=doc.id + ":invoice", document_id=doc.id, supply_id=supply.id, contract_id=contract.id,
            supplier=self.supplier, number=f["NUMERO"], issued_on=date.fromisoformat(f["EMESSA"]),
            due_on=date.fromisoformat(f["SCADENZA"]), service_total_cents=cents("TOTALE"),
            payable_total_cents=cents("TOTALE"), periods=(period,),
            consumptions=(Consumption(quantity=quantity, unit=unit, source=detail, period_id=period.id),),
            tariffs=(Tariff(label="Vendita", kind="energy", value=rate, unit="EUR/" + unit, source=detail),),
            charges=(Charge(label="Vendita", category="energy", amount_cents=cents("IMPONIBILE"),
                            quantity=quantity, unit=unit, unit_price=rate, source=detail),),
            taxes=(Tax(label="IVA", kind="vat", amount_cents=cents("IVA"), taxable_cents=cents("IMPONIBILE"),
                       rate=Decimal("10.00"), rate_unit="%", source=detail),),
            attributes={"synthetic": True},
        )
        return NormalizedBatch(document=doc, supplies=(supply,), contracts=(contract,), invoices=(invoice,))


class BetaParser(AlphaParser):
    id = "synthetic.beta"
    version = "2.1"
    supplier = "BETA DEMO"
    utility = "gas"


def synthetic_pdf(supplier="ALFA DEMO", *, detail=True, total="11.00"):
    pages = [[f"FORNITORE {supplier}", "NUMERO TEST-1", "DAL 2030-01-01", "AL 2030-01-31",
              "EMESSA 2030-02-05", "SCADENZA 2030-02-25", f"TOTALE {total} EUR"]]
    if detail:
        pages.append(["DETTAGLIO SINTETICO", "CONSUMO 100.000", "PREZZO 0.10000000",
                      "IMPONIBILE 10.00 EUR", "IVA 1.00 EUR"])
    return pdf_bytes(pages)


class ParserContractTests(unittest.TestCase):
    def setUp(self):
        self.pdf = read_pdf(synthetic_pdf())
        self.parser = AlphaParser()
        self.registry = ParserRegistry([self.parser, BetaParser()])

    def assert_code(self, code, action, *, stage=None):
        with self.assertRaises(ParseError) as caught:
            action()
        self.assertEqual(caught.exception.code, code)
        if stage:
            self.assertEqual(caught.exception.stage, stage)
        return caught.exception

    def test_two_providers_use_the_same_model_and_sqlite_without_adapters(self):
        with Archive() as archive:
            for provider, utility in (("ALFA DEMO", "electricity"), ("BETA DEMO", "gas")):
                result = self.registry.parse(read_pdf(synthetic_pdf(provider)))
                batch = result.batch
                self.assertEqual(batch.supplies[0].utility, utility)
                self.assertEqual(result.warnings, ("Documento sintetico di test",))
                with archive.transaction():
                    archive.add_document(batch.document)
                    for row in batch.supplies:
                        archive.add_supply(row)
                    for row in batch.contracts:
                        archive.add_contract(row)
                    for row in batch.invoices:
                        archive.add_invoice(row)
                saved = archive.get_invoice(batch.invoices[0].id)
                self.assertEqual(saved, batch.invoices[0])
                self.assertEqual(saved.service_total_cents, 1100)
                self.assertEqual(str(saved.tariffs[0].value), "0.10000000")
                self.assertEqual(saved.attributes["parser"], {"id": result.parser_id, "version": result.parser_version})
                self.assertEqual(saved.charges[0].source.parser_version, f"{result.parser_id}@{result.parser_version}")
                self.assertEqual(saved.charges[0].source.page, 2)
            self.assertEqual(archive.counts()["invoices"], 2)

    def test_unknown_and_missing_detail_are_distinct(self):
        self.assert_code("unsupported_format", lambda: self.registry.parse(read_pdf(synthetic_pdf("SCONOSCIUTO"))))
        self.assert_code("unsupported_format", lambda: ParserRegistry().parse(self.pdf))
        error = self.assert_code("missing_details", lambda: self.registry.parse(read_pdf(synthetic_pdf(detail=False))))
        self.assertEqual(error.candidates, (self.parser.id,))
        partial = read_pdf(synthetic_pdf().replace(b"CONSUMO", b"IGNORAT"))
        error = self.assert_code("missing_details", lambda: self.registry.parse(partial), stage="extract")
        self.assertEqual(error.parser_id, self.parser.id)

    def test_ambiguity_never_chooses_by_registration_order(self):
        duplicate = AlphaParser()
        duplicate.id = "synthetic.other-layout"
        for parsers in ((self.parser, duplicate), (duplicate, self.parser)):
            error = self.assert_code("ambiguous_format", lambda: ParserRegistry(parsers).parse(self.pdf))
            self.assertEqual(set(error.candidates), {self.parser.id, duplicate.id})
        # An incomplete detector does not override a complete match.
        with patch.object(duplicate, "detect", return_value=Detection(status="missing_details")):
            self.assertEqual(ParserRegistry([duplicate, self.parser]).parse(self.pdf).parser_id, self.parser.id)

    def test_registration_rejects_duplicate_or_incomplete_contract(self):
        with self.assertRaises(ValueError):
            self.registry.register(AlphaParser())
        for changes in ({"id": "bad id"}, {"version": ""}, {"extract": None}):
            parser = AlphaParser()
            for key, value in changes.items():
                setattr(parser, key, value)
            with self.assertRaises(ValueError):
                ParserRegistry([parser])

    def test_plugin_failure_has_stage_and_does_not_expose_raw_exception(self):
        for stage in ("detect", "extract", "normalize"):
            with self.subTest(stage=stage), patch.object(self.parser, stage, side_effect=RuntimeError("PRIVATE CANARY")):
                error = self.assert_code("parser_failed", lambda: self.registry.parse(self.pdf), stage=stage)
                self.assertEqual(error.parser_id, self.parser.id)
                self.assertNotIn("PRIVATE CANARY", str(error))

    def test_invalid_stage_results_are_rejected(self):
        for stage, value in (("detect", "match"), ("extract", {}), ("normalize", None),
                             ("extract", ExtractedFields(data={}, warnings=["bad container"]))):
            with self.subTest(stage=stage), patch.object(self.parser, stage, return_value=value):
                self.assert_code("invalid_parser_output", lambda: self.registry.parse(self.pdf), stage=stage)

    def test_cross_document_period_contract_unit_and_provenance_errors_are_rejected(self):
        original = self.parser.normalize
        def invoice_change(batch, **changes):
            return replace(batch, invoices=(replace(batch.invoices[0], **changes),))
        cases = {
            "wrong document": lambda b: invoice_change(b, document_id="foreign-document"),
            "wrong contract": lambda b: replace(b, contracts=(replace(b.contracts[0], supplier="OTHER"),)),
            "wrong unit": lambda b: invoice_change(b, consumptions=(replace(b.invoices[0].consumptions[0], unit="Smc"),)),
            "foreign period": lambda b: invoice_change(b, tariffs=(replace(b.invoices[0].tariffs[0], period_id="foreign-period"),)),
            "duplicate invoice": lambda b: replace(b, invoices=b.invoices * 2),
            "default source": lambda b: replace(b, supplies=(Supply(id=b.supplies[0].id, utility="electricity", label="No provenance"),)),
            "wrong version": lambda b: replace(b, supplies=(replace(b.supplies[0], source=replace(b.supplies[0].source, parser_version="other@0")),)),
            "wrong page": lambda b: replace(b, supplies=(replace(b.supplies[0], source=replace(b.supplies[0].source, page=99)),)),
        }
        for name, change in cases.items():
            with self.subTest(case=name), patch.object(self.parser, "normalize", side_effect=lambda f, c: change(original(f, c))):
                self.assert_code("invalid_parser_output", lambda: self.registry.parse(self.pdf), stage="normalize")

    def test_multiple_invoices_in_one_pdf_keep_distinct_periods(self):
        original = self.parser.normalize
        def normalize(fields, context):
            batch = original(fields, context)
            first = batch.invoices[0]
            second_period = replace(first.periods[0], id=first.periods[0].id + ":second")
            second = replace(first, id=first.id + ":second", number="TEST-2", periods=(second_period,),
                             consumptions=(replace(first.consumptions[0], period_id=second_period.id),))
            return replace(batch, invoices=(first, second))
        with patch.object(self.parser, "normalize", side_effect=normalize):
            batch = self.registry.parse(self.pdf).batch
        self.assertEqual(len(batch.invoices), 2)
        self.assertNotEqual(batch.invoices[0].periods[0].id, batch.invoices[1].periods[0].id)
        with Archive() as archive:
            archive.add_document(batch.document)
            for row in batch.supplies:
                archive.add_supply(row)
            for row in batch.contracts:
                archive.add_contract(row)
            for row in batch.invoices:
                archive.add_invoice(row)
            self.assertEqual(archive.counts()["invoices"], 2)

    def test_financial_differences_are_preserved_for_separate_validation(self):
        # Contract validation must not silently correct a printed amount.
        result = self.registry.parse(read_pdf(synthetic_pdf(total="12.00")))
        invoice = result.batch.invoices[0]
        self.assertEqual(invoice.service_total_cents, 1200)
        self.assertEqual(sum(r.amount_cents for r in (*invoice.charges, *invoice.taxes)), 1100)


class PdfInputTests(unittest.TestCase):
    def assert_code(self, code, content, **kwargs):
        with self.assertRaises(ParseError) as caught:
            read_pdf(content, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_text_layout_hash_and_suggested_path_describe_original_bytes(self):
        content = synthetic_pdf()
        pdf = read_pdf(content, original_name="synthetic.pdf")
        digest = sha256(content).hexdigest()
        self.assertEqual(pdf.document.sha256, digest)
        self.assertEqual(pdf.document.path, f"originals/{digest}.pdf")
        self.assertEqual(pdf.document.original_name, "synthetic.pdf")
        self.assertEqual(pdf.document.byte_size, len(content))
        self.assertEqual(pdf.document.page_count, 2)
        self.assertIn("DETTAGLIO SINTETICO", pdf.pages[1])
        self.assertIn("DETTAGLIO SINTETICO", pdf.layout_pages[1])
        self.assertNotIn("FORNITORE", repr(pdf))
        with self.assertRaises(ValueError):
            PdfInput(document=pdf.document, content=content + b"changed", pages=pdf.pages, layout_pages=pdf.layout_pages)

    def test_invalid_encrypted_and_image_only_documents_have_explicit_errors(self):
        self.assert_code("invalid_pdf", b"not a PDF")
        self.assert_code("invalid_pdf", b"%PDF-1.4\nbroken")
        for encrypt, code in ((False, "text_unavailable"), (True, "encrypted_pdf")):
            writer = PdfWriter()
            writer.add_blank_page(width=595, height=842)
            if encrypt:
                writer.encrypt("SYNTHETIC-NOT-A-REAL-PASSWORD")
            output = BytesIO()
            writer.write(output)
            self.assert_code(code, output.getvalue())

    def test_byte_page_text_and_stream_limits(self):
        content = synthetic_pdf()
        for limits in (PdfLimits(max_bytes=len(content) - 1), PdfLimits(max_pages=1),
                       PdfLimits(max_text_chars=10), PdfLimits(max_page_stream_bytes=10)):
            with self.subTest(limits=limits):
                self.assert_code("input_limit", content, limits=limits)
        with self.assertRaises(ValueError):
            PdfLimits(max_pages=0)
