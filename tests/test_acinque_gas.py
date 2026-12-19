"""Acinque gas extraction tested with synthetic Scontrino/conversion rows."""

from datetime import date
from decimal import Decimal
import unittest
from acinque_fixtures import gas_pages, gas_ricalcoli_pages, gas_tiers_pages, luce_pages
from energia.demo import pdf_bytes
from energia.parsers import ParseError, ParserRegistry, read_pdf
from energia.parsers.acinque import AcinqueGasParser, acinque_parsers


class AcinqueGasTests(unittest.TestCase):
    def parse(self, pages):
        return ParserRegistry(acinque_parsers()).parse(read_pdf(pdf_bytes(pages)))

    def test_receipt_taxes_and_totals_reconcile_exactly(self):
        invoice = self.parse(gas_pages()).batch.invoices[0]
        self.assertEqual(invoice.supplier, "Acinque")
        self.assertEqual(invoice.number, "V999990000000001")
        self.assertEqual(invoice.service_total_cents, 22200)
        self.assertEqual(invoice.payable_total_cents, 22200)
        self.assertEqual(invoice.tv_license_cents, 0)
        self.assertEqual(sum(c.amount_cents for c in invoice.charges)
                         + sum(t.amount_cents for t in invoice.taxes), 22200)
        self.assertEqual([c.category for c in invoice.charges],
                         ["energy", "network", "energy_fixed", "network_fixed",
                          "other", "other", "other"])
        self.assertEqual([(t.kind, t.amount_cents) for t in invoice.taxes],
                         [("vat", 3893), ("excise", 2120)])
        self.assertEqual(invoice.issued_on, date(2026, 10, 7))
        self.assertEqual(invoice.due_on, date(2026, 10, 27))

    def test_period_conversion_readings_and_offer(self):
        result = self.parse(gas_pages())
        invoice = result.batch.invoices[0]
        self.assertEqual([(p.starts_on.isoformat(), p.ends_on.isoformat()) for p in invoice.periods],
                         [("2026-08-31", "2026-09-30")])
        self.assertEqual([(c.band, c.quantity, c.kind) for c in invoice.consumptions],
                         [("total", Decimal("114"), "actual")])
        conversion = invoice.attributes["gas_conversion"]
        self.assertEqual(conversion, {"metered_mc": "114", "coefficient_c": "1.00000", "billed_smc": "114"})
        self.assertEqual(invoice.attributes["calorific_value"], {"value": "0.03850", "unit": "GJ/Smc"})
        self.assertEqual(invoice.attributes["remi_code"], "90000001")
        self.assertEqual(len(invoice.attributes["meter_readings"]), 1)
        contract = result.batch.contracts[0]
        self.assertEqual((contract.supplier, contract.name, contract.offer_code),
                         ("Acinque", "OFFERTA SINTETICA GAS", "DEMO-ACINQUE-GAS-001"))
        self.assertEqual((contract.starts_on.isoformat(), contract.ends_on.isoformat()),
                         ("2026-02-01", "2028-02-01"))
        tariffs = {t.kind: t for t in invoice.tariffs}
        self.assertEqual((tariffs["index"].label, str(tariffs["index"].value)), ("PSV", "0.86528"))
        self.assertEqual(str(tariffs["fee"].value), "0.13102")
        self.assertIn("PSV", invoice.attributes["formula_as_printed"])

    def test_estimated_consumption_missing_detail_and_broken_rows(self):
        pages = gas_pages()
        pages[0] = [line.replace("di cui consumi stimati 0 Smc", "di cui consumi stimati 20 Smc") for line in pages[0]]
        invoice = self.parse(pages).batch.invoices[0]
        self.assertEqual(invoice.consumptions[0].kind, "estimated")
        with self.assertRaises(ParseError) as caught:
            self.parse(gas_pages()[:2])
        self.assertEqual(caught.exception.code, "missing_details")
        broken = [[line.replace("0,99631", "UNREADABLE") for line in page] for page in gas_pages()]
        with self.assertRaises(ParseError) as caught:
            self.parse(broken)
        self.assertEqual(caught.exception.code, "extraction_error")

    def test_tiered_excise_surcharge_detraction_and_mixed_case_row(self):
        invoice = self.parse(gas_tiers_pages()).batch.invoices[0]
        self.assertEqual(invoice.service_total_cents, 22200)
        self.assertEqual(sum(c.amount_cents for c in invoice.charges)
                         + sum(t.amount_cents for t in invoice.taxes), 22200)
        excise = [t for t in invoice.taxes if t.kind == "excise"]
        self.assertEqual([(t.label, t.amount_cents) for t in excise],
                         [("Accise uso domestico", 1860), ("Accise uso domestico", 260),
                          ("Addizionale regionale", 0)])
        self.assertEqual([(t.label, t.amount_cents) for t in invoice.taxes if t.kind == "other"],
                         [("Detrazione acconti", 0)])
        self.assertIn("Spese postali", [c.label for c in invoice.charges])

    def test_recalculation_total_is_an_explicit_charge(self):
        invoice = self.parse(gas_ricalcoli_pages()).batch.invoices[0]
        self.assertEqual(invoice.service_total_cents, 23222)
        self.assertEqual(sum(c.amount_cents for c in invoice.charges)
                         + sum(t.amount_cents for t in invoice.taxes), 23222)
        self.assertIn(("Totale ricalcoli", 1022),
                      [(c.label, c.amount_cents) for c in invoice.charges])

    def test_luce_is_not_claimed(self):
        self.assertEqual(AcinqueGasParser().detect(
            read_pdf(pdf_bytes(luce_pages()))).status, "no_match")


if __name__ == "__main__":
    unittest.main()
