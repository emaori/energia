"""SQLite archive with exact values, foreign keys and composable transactions."""

import argparse
from contextlib import contextmanager
from dataclasses import fields
from datetime import date
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import sqlite3

from energia.model import (
    Charge, Consumption, Contract, Discrepancy, Document, Invoice, Period, Source,
    Supply, Tariff, Tax, choice, dates,
)
from energia.schema import migrate, verify_readonly

CHILDREN = {
    "periods": Period, "consumptions": Consumption, "tariffs": Tariff,
    "charges": Charge, "taxes": Tax, "discrepancies": Discrepancy,
}
TABLES = ("documents", "provenance", "supplies", "contracts", "invoices", *CHILDREN)
DECIMALS = {"quantity", "value", "unit_price", "rate"}
DAYS = {"starts_on", "ends_on", "issued_on", "due_on"}
JSON_FIELDS = {"attributes", "details"}


def json_text(value) -> str:
    def encode(item):
        if isinstance(item, Decimal) and item.is_finite():
            return format(item, "f")
        raise TypeError(f"Unsupported metadata value: {type(item).__name__}")
    return json.dumps(value, default=encode, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))


class Archive:
    def __init__(self, path: str | Path = ":memory:", *, read_only: bool = False):
        from energia.coordination import archive_access
        if read_only and str(path) == ":memory:":
            raise ValueError("Read-only archives require an existing file")
        self.connection = None
        self._access = None
        self._savepoint = 0
        try:
            if str(path) != ":memory:":
                path = Path(path).expanduser().absolute()
                if not read_only:
                    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
                access = archive_access(path.parent, exclusive=not read_only)
                access.__enter__()
                self._access = access
                if path.is_symlink():
                    raise ValueError("Database path must not be a symlink")
                if not read_only:
                    try:
                        with path.open("xb"):
                            path.chmod(0o600)
                    except FileExistsError:
                        pass
            target = Path(path).resolve().as_uri() + "?mode=ro" if read_only else str(path)
            self.connection = sqlite3.connect(target, uri=read_only, isolation_level=None, timeout=5)
            self.connection.row_factory = sqlite3.Row
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.execute("PRAGMA trusted_schema = OFF")
            if read_only:
                verify_readonly(self.connection)
            else:
                if str(path) != ":memory:":
                    from energia.backup import before_migration
                    before_migration(self.connection, path)
                migrate(self.connection)
        except BaseException:
            self.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
        if self._access is not None:
            access, self._access = self._access, None
            access.__exit__(None, None, None)

    @contextmanager
    def transaction(self, *, write: bool = True):
        nested = self.connection.in_transaction
        self._savepoint += 1
        name = f"archive_{self._savepoint}"
        self.connection.execute(f"SAVEPOINT {name}" if nested else ("BEGIN IMMEDIATE" if write else "BEGIN"))
        try:
            yield self
            if nested:
                self.connection.execute(f"RELEASE SAVEPOINT {name}")
            else:
                self.connection.commit()
        except BaseException:
            if nested:
                self.connection.execute(f"ROLLBACK TO SAVEPOINT {name}")
                self.connection.execute(f"RELEASE SAVEPOINT {name}")
            else:
                self.connection.rollback()
            raise

    def _insert(self, table, values):
        columns = ",".join(values)
        placeholders = ",".join("?" for _ in values)
        self.connection.execute(f"INSERT INTO {table}({columns}) VALUES({placeholders})", tuple(values.values()))

    def _source_id(self, source: Source) -> str:
        if source.document_id and source.page is not None:
            document = self.connection.execute("SELECT page_count FROM documents WHERE id=?", (source.document_id,)).fetchone()
            if document is not None and document[0] is not None and source.page > document[0]:
                raise ValueError("Source page exceeds the document page count")
        values = {f.name: getattr(source, f.name) for f in fields(source)}
        identifier = hashlib.sha256(json_text(values).encode()).hexdigest()
        self.connection.execute(
            "INSERT INTO provenance(id, document_id, page, locator, method, parser_version) VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
            (identifier, source.document_id, source.page, source.locator, source.method, source.parser_version),
        )
        return identifier

    def _values(self, record, *, exclude=()):
        values = {}
        for field in fields(record):
            name = field.name
            if name in exclude:
                continue
            value = getattr(record, name)
            if name == "source":
                name, value = "source_id", self._source_id(value)
            elif name in JSON_FIELDS:
                name, value = name + "_json", json_text(value)
            elif isinstance(value, Decimal):
                value = format(value, "f")
            elif isinstance(value, date):
                value = value.isoformat()
            elif type(value) is bool:
                value = int(value)
            values[name] = value
        return values

    def _read(self, cls, row, **extra):
        if row is None:
            raise KeyError(cls.__name__ + " not found")
        values = dict(extra)
        for field in fields(cls):
            name = field.name
            if name in values:
                continue
            if name == "source":
                source = self.connection.execute("SELECT * FROM provenance WHERE id=?", (row["source_id"],)).fetchone()
                values[name] = Source(**{f.name: source[f.name] for f in fields(Source)})
                continue
            column = name + "_json" if name in JSON_FIELDS else name
            value = row[column]
            if name in JSON_FIELDS:
                value = json.loads(value)
            elif value is not None and name in DECIMALS:
                value = Decimal(value)
            elif value is not None and name in DAYS:
                value = date.fromisoformat(value)
            elif name == "is_validated":
                value = bool(value)
            values[name] = value
        return cls(**values)

    def add_document(self, document: Document):
        with self.transaction():
            self._insert("documents", self._values(document))

    def add_supply(self, supply: Supply):
        with self.transaction():
            self._insert("supplies", self._values(supply))

    def add_contract(self, contract: Contract):
        with self.transaction():
            self._insert("contracts", self._values(contract))

    def add_invoice(self, invoice: Invoice):
        with self.transaction():
            self._insert("invoices", self._values(invoice, exclude=CHILDREN))
            for table in CHILDREN:
                for position, child in enumerate(getattr(invoice, table)):
                    self._insert(table, {"invoice_id": invoice.id, "position": position, **self._values(child)})

    def get_document(self, identifier: str) -> Document:
        return self._read(Document, self.connection.execute("SELECT * FROM documents WHERE id=?", (identifier,)).fetchone())

    def get_supply(self, identifier: str) -> Supply:
        return self._read(Supply, self.connection.execute("SELECT * FROM supplies WHERE id=?", (identifier,)).fetchone())

    def get_contract(self, identifier: str) -> Contract:
        return self._read(Contract, self.connection.execute("SELECT * FROM contracts WHERE id=?", (identifier,)).fetchone())

    def get_invoice(self, identifier: str) -> Invoice:
        with self.transaction(write=False):
            return self._get_invoice(identifier)

    def _get_invoice(self, identifier: str) -> Invoice:
        children = {table: tuple(self._read(cls, row) for row in self.connection.execute(f"SELECT * FROM {table} WHERE invoice_id=? ORDER BY position", (identifier,))) for table, cls in CHILDREN.items()}
        return self._read(Invoice, self.connection.execute("SELECT * FROM invoices WHERE id=?", (identifier,)).fetchone(), **children)

    def set_invoice_status(self, identifier: str, status: str):
        choice(status, ("active", "superseded", "voided"))
        with self.transaction():
            result = self.connection.execute("UPDATE invoices SET status=? WHERE id=?", (status, identifier))
            if not result.rowcount:
                raise KeyError("Invoice not found")

    def list_invoices(self, *, supply_id: str | None = None, start: date | None = None, end: date | None = None, include_inactive: bool = False) -> list[Invoice]:
        if start is not None:
            dates(start, end)
        elif end is not None:
            dates(end)
        where, values = [], []
        if not include_inactive:
            where.append("i.status = 'active'")
        if supply_id is not None:
            where.append("i.supply_id = ?")
            values.append(supply_id)
        if start is not None or end is not None:
            bounds = ["p.invoice_id = i.id"]
            if start is not None:
                bounds.append("p.ends_on >= ?")
                values.append(start.isoformat())
            if end is not None:
                bounds.append("p.starts_on <= ?")
                values.append(end.isoformat())
            where.append("EXISTS (SELECT 1 FROM periods p WHERE " + " AND ".join(bounds) + ")")
        sql = "SELECT i.id FROM invoices i" + (" WHERE " + " AND ".join(where) if where else "")
        sql += " ORDER BY i.issued_on, i.id"
        with self.transaction(write=False):
            return [self._get_invoice(row[0]) for row in self.connection.execute(sql, values).fetchall()]

    def list_supplies(self):
        return [self._read(Supply,row) for row in self.connection.execute("SELECT * FROM supplies ORDER BY id")]

    def list_documents(self):
        return [self._read(Document,row) for row in self.connection.execute("SELECT * FROM documents ORDER BY id")]

    def list_contracts(self):
        return [self._read(Contract,row) for row in self.connection.execute("SELECT * FROM contracts ORDER BY id")]

    def import_history(self):
        tables={r[0] for r in self.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'import_batches' not in tables:return []
        events={r['batch_id']:dict(r) for r in self.connection.execute("SELECT * FROM import_events")} if 'import_events' in tables else {}
        result=[]
        for row in self.connection.execute("SELECT * FROM import_batches ORDER BY committed_at,id"):
            item=dict(row)
            item['details']=json.loads(item.pop('details_json'))
            snapshot=item.pop('undo_snapshot_json',None)
            item['undone']=row['id'] in events
            item['undo_available']=bool(snapshot) and not item['undone']
            item['invoice_count']=self.connection.execute("SELECT count(*) FROM imported_invoices WHERE batch_id=?",(row['id'],)).fetchone()[0]
            item['undo_event']={k:v for k,v in events[row['id']].items() if k!='details_json'} if item['undone'] else None
            result.append(item)
        return result

    def update_validation(self, invoice: Invoice):
        """Replace generated findings/index validity; preserve financial facts and manual findings."""
        with self.transaction():
            self.connection.execute("DELETE FROM discrepancies WHERE invoice_id=?",(invoice.id,))
            for i,child in enumerate(invoice.discrepancies):
                self._insert("discrepancies",{"invoice_id":invoice.id,"position":i,**self._values(child)})
            for i,tariff in enumerate(invoice.tariffs):
                self.connection.execute("UPDATE tariffs SET is_validated=? WHERE invoice_id=? AND position=?",
                                        (int(tariff.is_validated),invoice.id,i))

    def counts(self) -> dict[str, int]:
        return {table: self.connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0] for table in dict.fromkeys(TABLES)}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Inizializza o aggiorna lo schema SQLite Energia")
    parser.add_argument("--database", default="data/energia.sqlite")
    args = parser.parse_args(argv)
    with Archive(args.database) as archive:
        version = archive.connection.execute("PRAGMA user_version").fetchone()[0]
        print(f"Archivio SQLite pronto: {args.database} (schema {version})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
