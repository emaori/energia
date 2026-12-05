"""Verified-archive migrations use synthetic inputs only."""

from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from energia.demo import demo_records, invoice_pages, pdf_bytes
from energia.legacy import MigrationError, migrate_verified
from energia.storage import Archive


def legacy_fixture(root):
    (root / "data").mkdir(parents=True)
    for model in demo_records()[:2]:
        utility = "electricity" if model.supply_id.endswith("electricity") else "gas"
        content = pdf_bytes(invoice_pages(model))
        relative = "originals/" + utility + ".pdf"
        destination = root / relative
        destination.parent.mkdir(exist_ok=True)
        destination.write_bytes(content)
        detail = []
        for line in model.charges:
            section = "energy" if line.category.startswith("energy") else "network"
            price_unit = "euro/cliente/mese" if line.category.endswith("fixed") else "euro/" + line.unit
            detail.append({"section": section, "label": line.label, "unit": price_unit, "unit_price": str(line.unit_price), "unit_price_literal": str(line.unit_price).replace(".", ","), "quantity": str(line.quantity), "amount_cents": line.amount_cents, "source_page": 3})
        for tax in model.taxes:
            if tax.kind == "excise":
                detail.append({"section": "excise", "label": tax.label, "unit": "euro/" + model.consumptions[0].unit, "unit_price": str(tax.rate), "quantity": str(tax.quantity), "amount_cents": tax.amount_cents, "source_page": 3})
        rates = {"energy_variable_": "0.130000000000000000000000001" if utility == "electricity" else "0.50000000", "network_and_system_variable_": "0.05000000" if utility == "electricity" else "0.20000000", "total_variable_": "0.18000000" if utility == "electricity" else "0.70000000"}
        suffix = "eur_kwh" if utility == "electricity" else "eur_smc"
        row = {
            "id": model.number, "utility": utility, "supply_id": "test-" + utility, "supplier": "Sorgenia", "currency": "EUR",
            "period": {"start": "2030-01-01", "end": "2030-01-31", "month": "2030-01"}, "issued_on": model.issued_on.isoformat(), "due_on": model.due_on.isoformat(),
            "offer": {"name": "Synthetic legacy offer", "code": "DEMO", "price_type": "indexed", "economic_conditions_effective_from_as_printed": "gennaio 2030"},
            "consumption": {"total": str(model.consumptions[0].quantity), "unit": model.consumptions[0].unit, "kind": "actual", "bands": {c.band: str(c.quantity) for c in model.consumptions if c.band != "total"}},
            "tariff": {"index": {"name": "PUN" if utility == "electricity" else "PSV", "value_" + suffix: "0.10000000" if utility == "electricity" else "0.80000000", "validated_for_chart": utility == "electricity"}, "summary": {key + suffix: value for key, value in rates.items()}, "box_components": [], "detail_items": detail},
            "charges": {utility + "_total_cents": model.service_total_cents, "payable_total_cents": model.payable_total_cents, "tv_license_cents": model.tv_license_cents, "vat_cents": sum(t.amount_cents for t in model.taxes if t.kind == "vat"), "excise_cents": sum(t.amount_cents for t in model.taxes if t.kind == "excise")},
            "source": {"pdf_path": relative, "sha256": sha256(content).hexdigest(), "bytes": len(content), "pdf_pages": 3, "summary_page": 2},
            "meter_readings": [{"value": "123.45000000", "synthetic": True}], "synthetic": True,
        }
        if utility == "gas":
            row["vat_items"] = [{"rate_percent": str(t.rate), "taxable_base_cents": t.taxable_cents, "amount_cents": t.amount_cents, "source_page": 3} for t in model.taxes if t.kind == "vat"]
        else:
            row["vat_rate_percent"] = "10.00"
        (root / "data" / (utility + ".json")).write_text(json.dumps({"schema_version": 1, "status": "available", "supply": {"id": row["supply_id"], "synthetic": True}, "invoices": [row]}))
    issue = {"id": "synthetic-discrepancy", "invoice_id": "V000000000002", "utility": "gas", "title": "Synthetic issue", "description": "Synthetic values only", "status": "to_clarify", "severity": "warning", "financial_effect": {"amount_cents": None}}
    (root / "data/discrepancies.json").write_text(json.dumps({"items": [issue]}))


class LegacyMigrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.source = self.root / "source"
        self.target = self.root / "private"
        legacy_fixture(self.source)

    def tearDown(self):
        self.temp.cleanup()

    def test_lossless_migration_and_repeat_without_duplicates(self):
        before = {p.relative_to(self.source): p.read_bytes() for p in self.source.rglob("*") if p.is_file()}
        report = migrate_verified(self.source, self.target)
        self.assertEqual((report["inserted"], report["skipped"], report["discrepancy_count"]), (2, 0, 1))
        again = migrate_verified(self.source, self.target)
        self.assertEqual((again["inserted"], again["skipped"]), (0, 2))
        with Archive(self.target / "energia.sqlite") as archive:
            invoices = archive.list_invoices()
            self.assertEqual(len(invoices), 2)
            electric = next(i for i in invoices if i.supply_id.endswith("electricity"))
            price = next(t for t in electric.tariffs if t.kind == "energy")
            self.assertEqual(str(price.value), "0.130000000000000000000000001")
            self.assertEqual(electric.attributes["legacy_record"]["meter_readings"][0]["value"], "123.45000000")
            gas = next(i for i in invoices if i.supply_id.endswith("gas"))
            self.assertIsNone(gas.discrepancies[0].financial_effect_cents)
            self.assertFalse(next(t for t in gas.tariffs if t.kind == "index").is_validated)
            self.assertEqual(len([t for t in gas.taxes if t.kind == "vat"]), 2)
        self.assertEqual(before, {p.relative_to(self.source): p.read_bytes() for p in self.source.rglob("*") if p.is_file()})
        self.assertEqual((self.target.stat().st_mode & 0o777), 0o700)

    def test_pdf_corruption_and_escape_paths_are_rejected(self):
        (self.source / "originals/electricity.pdf").write_bytes(b"corrupt")
        with self.assertRaises(MigrationError):
            migrate_verified(self.source, self.target)
        self.assertFalse(self.target.exists())
        legacy_fixture(self.root / "second-source")
        path = self.root / "second-source/data/electricity.json"
        data = json.loads(path.read_text())
        data["invoices"][0]["source"]["pdf_path"] = "../outside.pdf"
        path.write_text(json.dumps(data))
        with self.assertRaises(MigrationError):
            migrate_verified(self.root / "second-source", self.target)

    def test_git_destination_and_symlinked_git_parent_are_rejected(self):
        repo = self.root / "repo"
        (repo / ".git").mkdir(parents=True)
        for target in [repo / "private", self.source / "child"]:
            with self.assertRaises(MigrationError):
                migrate_verified(self.source, target)
        alias = self.root / "alias"
        alias.symlink_to(repo, target_is_directory=True)
        with self.assertRaises(MigrationError):
            migrate_verified(self.source, alias / "private")

    def test_existing_data_source_changes_and_tampering_are_rejected(self):
        self.target.mkdir()
        sentinel = self.target / "personal.txt"
        sentinel.write_text("existing private data")
        with self.assertRaises(MigrationError):
            migrate_verified(self.source, self.target)
        self.assertEqual(sentinel.read_text(), "existing private data")
        other = self.root / "other-private"
        migrate_verified(self.source, other)
        snapshot = self.source / "data/discrepancies.json"
        original = snapshot.read_bytes()
        snapshot.write_bytes(original + b" ")
        with self.assertRaises(MigrationError):
            migrate_verified(self.source, other)
        snapshot.write_bytes(original)
        with Archive(other / "energia.sqlite") as archive:
            archive.connection.execute("UPDATE tariffs SET value='0.5' WHERE kind='energy' AND unit='EUR/Smc'")
        with self.assertRaises(MigrationError):
            migrate_verified(self.source, other)

    def test_failure_does_not_publish_partial_archive(self):
        with patch.object(Archive, "add_invoice", side_effect=RuntimeError("failure")):
            with self.assertRaises(RuntimeError):
                migrate_verified(self.source, self.target)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.root.glob(".energia-migration-*")), [])

    def test_unknown_contract_start_is_preserved_without_inventing_a_date(self):
        path = self.source / "data/electricity.json"
        data = json.loads(path.read_text())
        data["invoices"][0]["offer"]["economic_conditions_effective_from_as_printed"] = "unknown"
        path.write_text(json.dumps(data))
        migrate_verified(self.source, self.target)
        with Archive(self.target / "energia.sqlite") as archive:
            invoice = next(i for i in archive.list_invoices() if i.supply_id.endswith("electricity"))
            self.assertIsNone(invoice.contract_id)
            self.assertEqual(invoice.attributes["legacy_record"]["offer"]["economic_conditions_effective_from_as_printed"], "unknown")
