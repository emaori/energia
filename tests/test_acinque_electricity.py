"""Acinque electricity extraction tested with synthetic Scontrino/Box/reading rows."""

from datetime import date
from decimal import Decimal
import unittest
from acinque_fixtures import gas_pages, luce_arera_pages, luce_pages
from energia.demo import demo_records, pdf_bytes
from energia.parsers import ParseError, ParserRegistry, read_pdf
from energia.parsers.acinque import AcinqueElectricityParser, AcinqueGasParser, acinque_parsers
from sorgenia_fixtures import native_pages


class AcinqueElectricityTests(unittest.TestCase):
    def parse(self, pages):
        return ParserRegistry(acinque_parsers()).parse(read_pdf(pdf_bytes(pages)))

    def test_receipt_taxes_and_totals_reconcile_exactly(self):
        invoice = self.parse(luce_pages()).batch.invoices[0]
        self.assertEqual(invoice.supplier, "Acinque")
        self.assertEqual(invoice.number, "X999990000000001")
        self.assertEqual(invoice.service_total_cents, 12577)
        self.assertEqual(invoice.payable_total_cents, 13477)
        self.assertEqual(invoice.tv_license_cents, 900)
        self.assertEqual(sum(c.amount_cents for c in invoice.charges)
                         + sum(t.amount_cents for t in invoice.taxes), 12577)
        kinds = [c.category for c in invoice.charges]
        self.assertEqual(kinds, ["energy", "network", "energy_fixed", "network_fixed",
                                 "power_fixed", "other", "other", "other"])
        self.assertEqual([(t.kind, t.amount_cents) for t in invoice.taxes],
                         [("vat", 1201), ("excise", 567)])
        self.assertEqual(invoice.issued_on, date(2026, 10, 8))
        self.assertEqual(invoice.due_on, date(2026, 10, 28))

    def test_periods_bands_readings_and_offer(self):
        result = self.parse(luce_pages())
        invoice = result.batch.invoices[0]
        self.assertEqual([(p.starts_on.isoformat(), p.ends_on.isoformat()) for p in invoice.periods],
                         [("2026-07-31", "2026-08-31"), ("2026-08-31", "2026-09-30")])
        self.assertEqual({(c.band, c.period_id) for c in invoice.consumptions},
                         {(b, p.id) for p in invoice.periods for b in ("F1", "F2", "F3", "total")})
        bands = [c for c in invoice.consumptions if c.band != "total"]
        totals = [c for c in invoice.consumptions if c.band == "total"]
        self.assertEqual(sum(c.quantity for c in bands), Decimal("250"))
        self.assertEqual([(c.period_id, c.quantity) for c in totals],
                         [(invoice.periods[0].id, Decimal("125")),
                          (invoice.periods[1].id, Decimal("125"))])
        self.assertTrue(all(c.kind == "actual" for c in invoice.consumptions))
        self.assertEqual(len(invoice.attributes["meter_readings"]), 6)
        self.assertEqual(invoice.attributes["meter_readings"][0]["source_page"], 3)
        self.assertEqual(invoice.attributes["meter_serial"], "SN00000000000001")
        self.assertEqual(invoice.attributes["committed_power_kw"], "3.000")
        contract = result.batch.contracts[0]
        self.assertEqual((contract.supplier, contract.name, contract.offer_code),
                         ("Acinque", "OFFERTA SINTETICA - MONO", "DEMO-ACINQUE-LUCE-001"))
        self.assertEqual((contract.starts_on.isoformat(), contract.ends_on.isoformat()),
                         ("2025-08-01", "2027-08-01"))
        tariffs = {t.kind: t for t in invoice.tariffs}
        self.assertEqual((tariffs["index"].label, str(tariffs["index"].value)), ("PUN", "0.20754"))
        self.assertEqual(str(tariffs["fee"].value), "0.02500")
        self.assertIn("PUN", invoice.attributes["formula_as_printed"])
        self.assertTrue(all(r.source.page == 2 for r in invoice.charges))
        self.assertTrue(all(r.source.page == 3 for r in invoice.taxes))

    def test_missing_receipt_and_broken_amounts_are_explicit(self):
        cases = [
            ([luce_pages()[0]], "missing_details"),
            ([[line.replace("0,25000", "UNREADABLE") for line in page] for page in luce_pages()], "extraction_error"),
        ]
        for pages, code in cases:
            with self.subTest(code=code):
                with self.assertRaises(ParseError) as caught:
                    self.parse(pages)
                self.assertEqual(caught.exception.code, code)

    def test_front_page_after_regulatory_notices(self):
        invoice = self.parse(luce_arera_pages()).batch.invoices[0]
        self.assertEqual(invoice.number, "X999990000000001")
        self.assertEqual(invoice.service_total_cents, 12577)
        self.assertEqual(sum(c.amount_cents for c in invoice.charges)
                         + sum(t.amount_cents for t in invoice.taxes), 12577)

    def test_other_suppliers_and_gas_are_not_claimed(self):
        parser = AcinqueElectricityParser()
        pages = [[line.replace("Acinque", "Other supplier").replace("ACINQUE", "OTHER").replace("acinque", "othersupplier") for line in page] for page in luce_pages()]
        self.assertEqual(parser.detect(read_pdf(pdf_bytes(pages))).status, "no_match")
        self.assertEqual(parser.detect(read_pdf(pdf_bytes(gas_pages()))).status, "no_match")
        self.assertEqual(AcinqueGasParser().detect(
            read_pdf(pdf_bytes(native_pages(demo_records()[1])))).status, "no_match")


if __name__ == "__main__":
    unittest.main()
