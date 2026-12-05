"""Independent PDF reading and database checks against synthetic golden cases."""

from decimal import Decimal
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from pypdf import PdfReader

from energia.demo import generate_demo, primitive
from energia.storage import Archive

GOLDEN_TOTALS = {
    "luce-jan": 3190, "gas-jan": 8304, "gas-feb": 4400,
    "luce-mar": 3608, "luce-mar-r2": 3399, "gas-mar-apr": 11440,
}


class SyntheticFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.temp.name)
        cls.demo = generate_demo(cls.root / "demo")
        cls.expected = json.loads((cls.demo / "expected.json").read_text())

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def test_pdfs_are_readable_and_golden_amounts_match(self):
        for invoice in self.expected["invoices"]:
            with self.subTest(invoice=invoice["id"]):
                document = next(d for d in self.expected["documents"] if d["id"] == invoice["document_id"])
                reader = PdfReader(self.demo / document["path"], strict=True)
                self.assertEqual(len(reader.pages), 3)
                pages = [page.extract_text() for page in reader.pages]
                self.assertTrue(all("ESEMPIO SINTETICO - NON VALIDO" in text for text in pages))
                self.assertIn("SCONTRINO DELL'ENERGIA", pages[1])
                self.assertIn("BOX DELL'OFFERTA", pages[1])
                self.assertIn("ELEMENTI DI DETTAGLIO", pages[2])
                match = re.search(r"TOTALE BOLLETTA ([\d,]+) EUR", pages[0])
                self.assertIsNotNone(match)
                printed_cents = int(Decimal(match[1].replace(",", ".")) * 100)
                self.assertEqual(printed_cents, GOLDEN_TOTALS[invoice["id"]])
                self.assertEqual(invoice["service_total_cents"], printed_cents)
                self.assertIsNone(reader.metadata)

    def test_pdf_hashes_and_database_records_match_expected(self):
        self.assertTrue(self.expected["synthetic"])
        with Archive(self.demo / "energia.sqlite") as archive:
            self.assertEqual(archive.counts()["invoices"], 6)
            for document in self.expected["documents"]:
                self.assertTrue(document["attributes"]["synthetic"])
                content = (self.demo / document["path"]).read_bytes()
                self.assertEqual(sha256(content).hexdigest(), document["sha256"])
                self.assertEqual(primitive(archive.get_document(document["id"])), document)
            for invoice in self.expected["invoices"]:
                self.assertTrue(invoice["attributes"]["synthetic"])
                self.assertEqual(primitive(archive.get_invoice(invoice["id"])), invoice)

    def test_amounts_vat_tiers_and_active_totals_reconcile(self):
        with Archive(self.demo / "energia.sqlite") as archive:
            for invoice in archive.list_invoices(include_inactive=True):
                self.assertEqual(sum(r.amount_cents for r in invoice.charges) + sum(r.amount_cents for r in invoice.taxes), invoice.service_total_cents)
                self.assertEqual(invoice.service_total_cents + invoice.tv_license_cents, invoice.payable_total_cents)
            gas = archive.get_invoice("gas-jan")
            vats = [row for row in gas.taxes if row.kind == "vat"]
            self.assertEqual([(t.taxable_cents, t.rate, t.amount_cents) for t in vats], [(4000, Decimal("10"), 400), (3200, Decimal("22"), 704)])
            self.assertEqual(sum(r.service_total_cents for r in archive.list_invoices()), 30733)
            self.assertEqual(sum(r.payable_total_cents for r in archive.list_invoices()), 32533)

    def test_gap_revision_and_bimonthly_invoice_are_preserved(self):
        with Archive(self.demo / "energia.sqlite") as archive:
            self.assertEqual(archive.list_invoices(supply_id="demo-electricity", start=date(2030, 2, 1), end=date(2030, 2, 28)), [])
            march = archive.list_invoices(supply_id="demo-electricity", start=date(2030, 3, 1), end=date(2030, 3, 31))
            self.assertEqual([r.id for r in march], ["luce-mar-r2"])
            self.assertEqual(march[0].supersedes_id, "luce-mar")
            self.assertEqual(archive.get_invoice("luce-mar").status, "superseded")
            april = archive.list_invoices(supply_id="demo-gas", start=date(2030, 4, 1), end=date(2030, 4, 30))
            self.assertEqual(len(april), 1)
            self.assertEqual([c.quantity for c in april[0].consumptions], [Decimal("50"), Decimal("60")])
            self.assertEqual(len(april[0].periods), 2)

    def test_box_discrepancy_keeps_original_index_without_inventing_a_correction(self):
        with Archive(self.demo / "energia.sqlite") as archive:
            invoice = archive.get_invoice("gas-feb")
            index = next(t for t in invoice.tariffs if t.kind == "index")
            self.assertEqual(index.value, Decimal("0.80000000"))
            self.assertFalse(index.is_validated)
            self.assertEqual(next(t for t in invoice.tariffs if t.kind == "energy").value, Decimal("0.50000000"))
            self.assertIsNone(invoice.discrepancies[0].financial_effect_cents)

    def test_generated_pdfs_and_expected_data_are_deterministic(self):
        second = generate_demo(self.root / "second")
        self.assertEqual((self.demo / "expected.json").read_bytes(), (second / "expected.json").read_bytes())
        for document in self.expected["documents"]:
            self.assertEqual((self.demo / document["path"]).read_bytes(), (second / document["path"]).read_bytes())

    def test_existing_archive_is_never_overwritten(self):
        before = (self.demo / "energia.sqlite").read_bytes()
        with self.assertRaises(ValueError):
            generate_demo(self.demo)
        self.assertEqual((self.demo / "energia.sqlite").read_bytes(), before)
        target = self.root / "file.sqlite"
        target.write_bytes(b"existing archive sentinel")
        with self.assertRaises(ValueError):
            generate_demo(target)
        self.assertEqual(target.read_bytes(), b"existing archive sentinel")

    def test_failure_does_not_publish_a_partial_demo(self):
        target = self.root / "failed"
        with patch.object(Archive, "add_invoice", side_effect=RuntimeError("test failure")):
            with self.assertRaises(RuntimeError):
                generate_demo(target)
        self.assertFalse(target.exists())
        self.assertEqual(list(self.root.glob(".energia-demo-*")), [])

    def test_empty_directory_is_supported_and_symlink_is_rejected(self):
        target = self.root / "empty"
        target.mkdir()
        generate_demo(target)
        self.assertTrue((target / "energia.sqlite").is_file())
        link = self.root / "link"
        link.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError):
            generate_demo(link)
