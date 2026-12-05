"""Synthetic records exercise persistence, precision and database invariants."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import sqlite3
import tempfile
import unittest

from energia.model import (
    Charge, Consumption, Contract, Discrepancy, Document, Invoice, Period, Source,
    Supply, Tariff, Tax,
)
from energia.schema import APPLICATION_ID, MIGRATIONS, Migration, SchemaError, migrate
from energia.storage import Archive

D = Decimal
DAY = date(2030, 1, 1)


def seed(archive):
    archive.add_document(Document(id="doc-test", path="originals/synthetic.pdf", sha256=sha256(b"synthetic-only").hexdigest(), page_count=3))
    archive.add_supply(Supply(id="supply-test", utility="electricity", label="Synthetic supply"))
    archive.add_contract(Contract(id="contract-test", supply_id="supply-test", supplier="Synthetic supplier", name="Synthetic offer", starts_on=DAY))


def invoice(identifier="invoice-test", **changes):
    source = Source(document_id="doc-test", page=2, locator="synthetic field", parser_version="test:1")
    value = Invoice(
        id=identifier, supply_id="supply-test", supplier="Synthetic supplier", number=identifier,
        document_id="doc-test", contract_id="contract-test", issued_on=date(2030, 2, 5), due_on=date(2030, 2, 25),
        service_total_cents=1234, payable_total_cents=2134, tv_license_cents=900,
        periods=(Period(id=identifier + "-period", starts_on=DAY, ends_on=date(2030, 1, 31), source=source),),
        consumptions=(Consumption(quantity=D("123.4500"), unit="kWh", source=source, period_id=identifier + "-period"),),
        tariffs=(Tariff(label="Synthetic exact rate", kind="energy", value=D("0.123456789012345678901234567890123400"), unit="EUR/kWh", source=source),),
        charges=(Charge(label="Synthetic sale", category="energy", amount_cents=1122, quantity=D("123.4500"), unit_price=D("0.09000000"), unit="kWh", source=source),),
        taxes=(Tax(label="Synthetic VAT", kind="vat", rate=D("10.0000"), rate_unit="%", taxable_cents=1122, amount_cents=112, source=source),),
        discrepancies=(Discrepancy(code="synthetic_unresolved", title="Synthetic mismatch", description="Test case only", source=source, details={"printed": "0.13000000"}),),
        attributes={"synthetic": True},
    )
    return replace(value, **changes)


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "archive.sqlite"
        self.archive = Archive(self.path)
        seed(self.archive)

    def tearDown(self):
        self.archive.close()
        self.temp.cleanup()

    def test_round_trip_all_records_and_exact_precision_after_reopen(self):
        original = invoice()
        self.archive.add_invoice(original)
        with Archive(self.path) as reopened:
            saved = reopened.get_invoice(original.id)
            self.assertEqual(saved, original)
            self.assertEqual(saved.tariffs[0].value.as_tuple(), original.tariffs[0].value.as_tuple())
            self.assertEqual(saved.consumptions[0].quantity.as_tuple(), D("123.4500").as_tuple())
            self.assertEqual(saved.taxes[0].rate.as_tuple(), D("10.0000").as_tuple())
            self.assertIsNone(saved.discrepancies[0].financial_effect_cents)
            self.assertEqual(reopened.get_document("doc-test").path, "originals/synthetic.pdf")
            self.assertEqual(reopened.get_supply("supply-test").utility, "electricity")
            self.assertEqual(reopened.get_contract("contract-test").starts_on, DAY)
            row = reopened.connection.execute("SELECT typeof(value), value FROM tariffs").fetchone()
            self.assertEqual(tuple(row), ("text", "0.123456789012345678901234567890123400"))

    def test_multiple_documents_in_one_month_and_multimonth_filter(self):
        self.archive.add_invoice(invoice("first"))
        self.archive.add_invoice(invoice("second"))
        span = Period(id="span", starts_on=date(2030, 1, 15), ends_on=date(2030, 3, 10), source=Source(document_id="doc-test"))
        self.archive.add_invoice(invoice("bimonthly", periods=(span,), consumptions=()))
        self.assertEqual(len(self.archive.list_invoices()), 3)
        self.assertEqual([r.id for r in self.archive.list_invoices(start=date(2030, 2, 1), end=date(2030, 2, 28))], ["bimonthly"])
        self.assertEqual(self.archive.list_invoices(supply_id="unknown"), [])

    def test_bad_child_rolls_back_invoice_and_new_provenance(self):
        before = self.archive.counts()
        bad = Consumption(quantity=D("1"), unit="kWh", period_id="missing-period", source=Source(document_id="doc-test", locator="new source"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.add_invoice(invoice(consumptions=(bad,)))
        self.assertEqual(self.archive.counts(), before)

    def test_period_from_another_invoice_is_rejected(self):
        self.archive.add_invoice(invoice("first"))
        bad = Consumption(quantity=D("1"), unit="kWh", period_id="first-period", source=Source(document_id="doc-test"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.add_invoice(invoice("second", consumptions=(bad,)))
        self.assertEqual(len(self.archive.list_invoices()), 1)

    def test_contract_must_match_supply_and_supplier(self):
        self.archive.add_supply(Supply(id="other", utility="gas", label="Other test supply"))
        for change in [{"supply_id": "other"}, {"supplier": "Another supplier"}]:
            with self.subTest(change=change), self.assertRaises(sqlite3.IntegrityError):
                self.archive.add_invoice(invoice(**change))

    def test_duplicate_document_and_invoice_are_not_overwritten(self):
        document = self.archive.get_document("doc-test")
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.add_document(replace(document, id="copy", path="other.pdf"))
        self.archive.add_invoice(invoice())
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.add_invoice(replace(invoice(), service_total_cents=9999))
        self.assertEqual(self.archive.get_invoice("invoice-test").service_total_cents, 1234)

    def test_revision_requires_explicit_status_change_and_is_atomic(self):
        original = invoice()
        self.archive.add_invoice(original)
        revision = invoice("revision", number=original.number, revision=2, supersedes_id=original.id, kind="correction")
        with self.assertRaises(sqlite3.IntegrityError):
            self.archive.add_invoice(revision)
        with self.archive.transaction():
            self.archive.set_invoice_status(original.id, "superseded")
            self.archive.add_invoice(revision)
        self.assertEqual([r.id for r in self.archive.list_invoices()], ["revision"])
        self.assertEqual(len(self.archive.list_invoices(include_inactive=True)), 2)

    def test_outer_transaction_rolls_back_nested_successes(self):
        before = self.archive.counts()
        with self.assertRaises(RuntimeError):
            with self.archive.transaction():
                self.archive.add_invoice(invoice())
                raise RuntimeError("batch failure")
        self.assertEqual(self.archive.counts(), before)

    def test_failed_savepoint_does_not_discard_outer_work(self):
        with self.archive.transaction():
            self.archive.add_invoice(invoice("first"))
            with self.assertRaises(sqlite3.IntegrityError):
                self.archive.add_invoice(invoice("bad", document_id="missing-document"))
            self.archive.add_invoice(invoice("second"))
        self.assertEqual(len(self.archive.list_invoices()), 2)

    def test_invalid_tariff_and_unknown_effect_remain_distinct_from_zero(self):
        source = Source(document_id="doc-test")
        original = invoice(tariffs=(
            Tariff(label="Unverified printed index", kind="index", value=D("0.99"), unit="EUR/kWh", is_validated=False, source=source),
            Tariff(label="Missing value", kind="fee", value=None, unit="EUR/kWh", is_validated=False, source=source),
            Tariff(label="Zero fee", kind="fee", value=D("0.0000"), unit="EUR/kWh", source=source),
        ))
        self.archive.add_invoice(original)
        tariffs = self.archive.get_invoice(original.id).tariffs
        self.assertEqual([t.value for t in tariffs], [D("0.99"), None, D("0")])
        self.assertEqual([t.is_validated for t in tariffs], [False, False, True])

    def test_negative_amounts_for_credit_notes_are_supported(self):
        self.archive.add_invoice(invoice(kind="credit_note", service_total_cents=-1234, payable_total_cents=-1234, tv_license_cents=0))
        self.assertEqual(self.archive.get_invoice("invoice-test").service_total_cents, -1234)

    def test_sql_constraints_enforce_types_dates_and_references(self):
        self.archive.add_invoice(invoice())
        for statement in [
            "UPDATE invoices SET service_total_cents=1.5",
            "UPDATE invoices SET document_id='missing'",
            "UPDATE periods SET ends_on='2030-02-30'",
            "UPDATE tariffs SET value='1.2.3'",
            "DELETE FROM documents WHERE id='doc-test'",
        ]:
            with self.subTest(statement=statement), self.assertRaises(sqlite3.IntegrityError):
                self.archive.connection.execute(statement)

    def test_source_page_cannot_exceed_document_size(self):
        original = invoice(periods=(Period(id="bad", starts_on=DAY, ends_on=DAY, source=Source(document_id="doc-test", page=4)),), consumptions=())
        with self.assertRaises(ValueError):
            self.archive.add_invoice(original)
        self.assertEqual(self.archive.counts()["invoices"], 0)

    def test_model_rejects_inexact_and_invalid_values(self):
        for value in [0.1, float("nan"), D("Infinity"), D("NaN")]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                Tariff(label="rate", kind="fee", value=value, unit="EUR/kWh", source=Source(method="manual"))
        for value in [1.5, True, 2**64]:
            with self.subTest(cents=value), self.assertRaises(ValueError):
                invoice(service_total_cents=value)
        for path in ["/absolute.pdf", "../private.pdf", "a/../private.pdf", "a\\private.pdf", "http://remote/file.pdf"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                Document(id="bad", path=path, sha256="0" * 64)


class MigrationTests(unittest.TestCase):
    def test_idempotent_upgrade_and_future_version_rejection(self):
        with Archive() as archive:
            db = archive.connection
            first = tuple(db.execute("SELECT * FROM schema_migrations").fetchone())
            migrate(db)
            self.assertEqual(tuple(db.execute("SELECT * FROM schema_migrations").fetchone()), first)
            upgrade = Migration(len(MIGRATIONS)+1, "test_index", ("CREATE INDEX test_supplier ON invoices(supplier)",))
            migrate(db, MIGRATIONS + (upgrade,))
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS)+1)
            with self.assertRaises(SchemaError):
                migrate(db)
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS)+1)

    def test_failed_migration_rolls_back_ddl_and_version(self):
        with Archive() as archive:
            bad = Migration(len(MIGRATIONS)+1, "failure", ("CREATE TABLE test_partial(id INTEGER)", "INVALID SQL"))
            with self.assertRaises(sqlite3.OperationalError):
                migrate(archive.connection, MIGRATIONS + (bad,))
            self.assertIsNone(archive.connection.execute("SELECT name FROM sqlite_master WHERE name='test_partial'").fetchone())
            self.assertEqual(archive.connection.execute("PRAGMA user_version").fetchone()[0], len(MIGRATIONS))
            self.assertEqual(archive.connection.execute("SELECT count(*) FROM schema_migrations").fetchone()[0], len(MIGRATIONS))

    def test_changed_migration_and_foreign_databases_are_rejected(self):
        with Archive() as archive:
            modified = Migration(1, "initial_archive", MIGRATIONS[0].statements + ("SELECT 1",))
            with self.assertRaises(SchemaError):
                migrate(archive.connection, (modified,))
            archive.connection.execute("PRAGMA application_id=123")
            with self.assertRaises(SchemaError):
                migrate(archive.connection)
            self.assertNotEqual(APPLICATION_ID, 123)
        connection = sqlite3.connect(":memory:", isolation_level=None)
        try:
            connection.execute("CREATE TABLE unrelated(id INTEGER)")
            with self.assertRaises(SchemaError):
                migrate(connection)
            self.assertIsNone(connection.execute("SELECT name FROM sqlite_master WHERE name='schema_migrations'").fetchone())
        finally:
            connection.close()
