"""Versioned migrations. Applied statements must never be edited in place."""

from dataclasses import dataclass
import hashlib
import sqlite3

APPLICATION_ID = 0x454E5247


class SchemaError(RuntimeError):
    """The database schema is incompatible or its history changed."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    statements: tuple[str, ...]

    @property
    def checksum(self) -> str:
        return hashlib.sha256("\n".join(self.statements).encode()).hexdigest()


def decimal_column(name: str, *, nullable: bool = True) -> str:
    check = f"length({name}) > 0 AND {name} NOT GLOB '*[^0-9.-]*' AND {name} GLOB '*[0-9]*' AND instr(substr({name}, 2), '-') = 0 AND length({name}) - length(replace({name}, '.', '')) <= 1"
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK ({name} IS NULL OR ({check}))"


def day_column(name: str, *, nullable: bool = False) -> str:
    return f"{name} TEXT {'NULL' if nullable else 'NOT NULL'} CHECK ({name} IS NULL OR (length({name}) = 10 AND date({name}) IS NOT NULL AND date({name}) = {name}))"


def child_table(name: str, fields: str, *, period: bool = True) -> str:
    period_fields = "period_id TEXT, FOREIGN KEY (period_id, invoice_id) REFERENCES periods(id, invoice_id)," if period else ""
    return f"""CREATE TABLE {name} (
        invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(position >= 0),
        {fields},
        source_id TEXT NOT NULL REFERENCES provenance(id),
        {period_fields}
        PRIMARY KEY(invoice_id, position)
    ) STRICT"""


INITIAL_STATEMENTS = (
    """CREATE TABLE documents (
        id TEXT PRIMARY KEY, path TEXT NOT NULL UNIQUE,
        sha256 TEXT NOT NULL UNIQUE CHECK(length(sha256) = 64 AND sha256 NOT GLOB '*[^0-9a-f]*'),
        page_count INTEGER CHECK(page_count > 0), byte_size INTEGER CHECK(byte_size > 0),
        original_name TEXT, attributes_json TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE provenance (
        id TEXT PRIMARY KEY, document_id TEXT REFERENCES documents(id),
        page INTEGER CHECK(page > 0), locator TEXT NOT NULL,
        method TEXT NOT NULL CHECK(method IN ('document', 'manual', 'reconstructed', 'synthetic')),
        parser_version TEXT,
        CHECK(method != 'document' OR document_id IS NOT NULL),
        CHECK(page IS NULL OR document_id IS NOT NULL)
    ) STRICT""",
    """CREATE TABLE supplies (
        id TEXT PRIMARY KEY, utility TEXT NOT NULL CHECK(utility IN ('electricity', 'gas')),
        label TEXT NOT NULL, meter_code TEXT, attributes_json TEXT NOT NULL,
        source_id TEXT NOT NULL REFERENCES provenance(id)
    ) STRICT""",
    f"""CREATE TABLE contracts (
        id TEXT PRIMARY KEY, supply_id TEXT NOT NULL REFERENCES supplies(id),
        supplier TEXT NOT NULL, name TEXT NOT NULL, offer_code TEXT,
        {day_column('starts_on')}, {day_column('ends_on', nullable=True)},
        price_type TEXT NOT NULL CHECK(price_type IN ('fixed', 'indexed', 'mixed', 'unknown')),
        attributes_json TEXT NOT NULL, source_id TEXT NOT NULL REFERENCES provenance(id),
        UNIQUE(id, supply_id, supplier), CHECK(ends_on IS NULL OR starts_on <= ends_on)
    ) STRICT""",
    f"""CREATE TABLE invoices (
        id TEXT PRIMARY KEY, supply_id TEXT NOT NULL REFERENCES supplies(id),
        supplier TEXT NOT NULL, number TEXT NOT NULL, contract_id TEXT,
        document_id TEXT NOT NULL REFERENCES documents(id),
        {day_column('issued_on')}, {day_column('due_on')},
        currency TEXT NOT NULL CHECK(length(currency) = 3 AND currency NOT GLOB '*[^A-Z]*'),
        service_total_cents INTEGER NOT NULL, payable_total_cents INTEGER NOT NULL,
        tv_license_cents INTEGER NOT NULL,
        kind TEXT NOT NULL CHECK(kind IN ('bill', 'credit_note', 'correction')),
        revision INTEGER NOT NULL CHECK(revision > 0),
        status TEXT NOT NULL CHECK(status IN ('active', 'superseded', 'voided')),
        supersedes_id TEXT, attributes_json TEXT NOT NULL,
        UNIQUE(supply_id, supplier, number, revision), UNIQUE(id, supply_id),
        FOREIGN KEY(contract_id, supply_id, supplier) REFERENCES contracts(id, supply_id, supplier),
        FOREIGN KEY(supersedes_id, supply_id) REFERENCES invoices(id, supply_id),
        CHECK(supersedes_id IS NULL OR supersedes_id != id)
    ) STRICT""",
    "CREATE UNIQUE INDEX one_active_invoice_revision ON invoices(supply_id, supplier, number) WHERE status = 'active'",
    f"""CREATE TABLE periods (
        id TEXT PRIMARY KEY, invoice_id TEXT NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
        position INTEGER NOT NULL CHECK(position >= 0),
        {day_column('starts_on')}, {day_column('ends_on')},
        allocation TEXT NOT NULL CHECK(allocation IN ('document', 'estimated')),
        source_id TEXT NOT NULL REFERENCES provenance(id),
        UNIQUE(id, invoice_id), UNIQUE(invoice_id, position), CHECK(starts_on <= ends_on)
    ) STRICT""",
    child_table("consumptions", f"{decimal_column('quantity', nullable=False)}, unit TEXT NOT NULL CHECK(unit IN ('kWh', 'Smc', 'mc')), kind TEXT NOT NULL CHECK(kind IN ('actual', 'estimated', 'adjustment', 'reconstructed')), band TEXT NOT NULL"),
    child_table("tariffs", f"label TEXT NOT NULL, kind TEXT NOT NULL, {decimal_column('value')}, unit TEXT NOT NULL, is_validated INTEGER NOT NULL CHECK(is_validated IN (0,1) AND (value IS NOT NULL OR is_validated = 0))"),
    child_table("charges", f"label TEXT NOT NULL, category TEXT NOT NULL, amount_cents INTEGER NOT NULL, {decimal_column('quantity')}, unit TEXT, {decimal_column('unit_price')}"),
    child_table("taxes", f"label TEXT NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('vat', 'excise', 'other')), amount_cents INTEGER NOT NULL, {decimal_column('rate')}, rate_unit TEXT, taxable_cents INTEGER, {decimal_column('quantity')}"),
    child_table("discrepancies", "code TEXT NOT NULL, title TEXT NOT NULL, description TEXT NOT NULL, severity TEXT NOT NULL CHECK(severity IN ('info', 'warning', 'error')), status TEXT NOT NULL CHECK(status IN ('to_clarify', 'verified_no_total_impact', 'resolved')), financial_effect_cents INTEGER CHECK(status != 'verified_no_total_impact' OR (financial_effect_cents IS NOT NULL AND financial_effect_cents = 0)), details_json TEXT NOT NULL", period=False),
    "CREATE INDEX invoice_supply_dates ON invoices(supply_id, issued_on)",
    "CREATE INDEX consumption_period_dates ON periods(starts_on, ends_on)",
    "CREATE INDEX contract_supply_dates ON contracts(supply_id, starts_on)",
)
IMPORT_STATEMENTS = (
    """CREATE TABLE import_batches (
        id TEXT PRIMARY KEY,
        committed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        details_json TEXT NOT NULL
    ) STRICT""",
    """CREATE TABLE imported_invoices (
        batch_id TEXT NOT NULL REFERENCES import_batches(id),
        invoice_id TEXT NOT NULL UNIQUE REFERENCES invoices(id),
        replaced_invoice_id TEXT REFERENCES invoices(id),
        PRIMARY KEY(batch_id,invoice_id)
    ) STRICT""",
)
UNDO_STATEMENTS = (
    "ALTER TABLE import_batches ADD COLUMN undo_snapshot_json TEXT",
    """CREATE TABLE import_events (
        id TEXT PRIMARY KEY,
        batch_id TEXT NOT NULL REFERENCES import_batches(id),
        event TEXT NOT NULL CHECK(event='undone'),
        created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        details_json TEXT NOT NULL,
        UNIQUE(batch_id,event)
    ) STRICT""",
)
MIGRATIONS = (Migration(1, "initial_archive", INITIAL_STATEMENTS), Migration(2, "import_history", IMPORT_STATEMENTS),
              Migration(3, "import_undo", UNDO_STATEMENTS))


def verify_readonly(connection):
    """Validate a managed current/older schema without applying pending migrations."""
    if connection.execute("PRAGMA application_id").fetchone()[0] != APPLICATION_ID:
        raise SchemaError("This is not an Energia database")
    applied = list(connection.execute("SELECT version,name,checksum FROM schema_migrations ORDER BY version"))
    if (not applied or len(applied)>len(MIGRATIONS)
            or connection.execute("PRAGMA user_version").fetchone()[0]!=len(applied)):
        raise SchemaError("Unknown or incomplete migration history")
    for row,migration in zip(applied,MIGRATIONS):
        if tuple(row)!=(migration.version,migration.name,migration.checksum):
            raise SchemaError("An applied migration was changed")



def migrate(connection: sqlite3.Connection, migrations: tuple[Migration, ...] = MIGRATIONS) -> None:
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise SchemaError("SQLite 3.37 or newer is required")
    if connection.in_transaction:
        raise SchemaError("Migrations require a connection outside a transaction")
    if [m.version for m in migrations] != list(range(1, len(migrations) + 1)):
        raise SchemaError("Migration versions must be consecutive")
    connection.execute("BEGIN IMMEDIATE")
    try:
        app_id = connection.execute("PRAGMA application_id").fetchone()[0]
        if app_id not in (0, APPLICATION_ID):
            raise SchemaError("This is not an Energia database")
        tables = {r[0] for r in connection.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        if app_id == 0 and tables:
            raise SchemaError("Refusing to initialize an unmanaged database")
        connection.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, checksum TEXT NOT NULL, applied_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))) STRICT")
        applied = list(connection.execute("SELECT version, name, checksum FROM schema_migrations ORDER BY version"))
        if [row[0] for row in applied] != list(range(1, len(applied) + 1)) or len(applied) > len(migrations):
            raise SchemaError("Unknown or incomplete migration history")
        if connection.execute("PRAGMA user_version").fetchone()[0] != len(applied):
            raise SchemaError("Schema version and migration history disagree")
        for row, migration in zip(applied, migrations):
            if tuple(row) != (migration.version, migration.name, migration.checksum):
                raise SchemaError("An applied migration was changed")
        for migration in migrations[len(applied):]:
            for statement in migration.statements:
                connection.execute(statement)
            connection.execute("INSERT INTO schema_migrations(version,name,checksum) VALUES(?,?,?)", (migration.version, migration.name, migration.checksum))
        connection.execute(f"PRAGMA application_id = {APPLICATION_ID}")
        connection.execute(f"PRAGMA user_version = {len(migrations)}")
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
