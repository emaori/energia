"""One-off, lossless migration of verified JSON archives into a private directory."""

import argparse
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import tempfile

from energia.model import (
    Charge, Consumption, Contract, Discrepancy, Document, Invoice, Period, Source,
    Supply, Tariff, Tax,
)
from energia.serialization import primitive
from energia.storage import Archive, json_text

MIGRATOR = "energia.verified-json:1"
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


class MigrationError(ValueError):
    """The verified source or private destination cannot be migrated safely."""


def decimal(value):
    if value is None:
        return None
    if isinstance(value, float) or isinstance(value, bool):
        raise MigrationError("Inexact numeric value in verified data")
    result = Decimal(value)
    if not result.is_finite():
        raise MigrationError("Non-finite numeric value")
    return result


def unit(value):
    value = value.removeprefix("euro/").removeprefix("EUR/").removeprefix("€/")
    return {"kwh": "kWh", "smc": "Smc"}.get(value.lower(), value)


def relative_path(value):
    path = PurePosixPath(value)
    if path.is_absolute() or ".." in path.parts or "\\" in value or ":" in value or "\0" in value or str(path) != value or value == ".":
        raise MigrationError("Unsafe relative archive path")
    return path


def source_file(root, relative):
    path = root / relative_path(relative)
    if not path.resolve().is_relative_to(root.resolve()) or path.is_symlink() or not path.is_file():
        raise MigrationError("Missing or unsafe source file")
    return path


def canonical(value):
    return json.loads(json_text(primitive(value)))


def offer_date(value):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        parts = value.lower().split()
        if len(parts) == 2 and parts[0] in MONTHS:
            return date(int(parts[1]), MONTHS.index(parts[0]) + 1, 1)
    return None


@dataclass(frozen=True)
class LegacyRecord:
    supply: Supply
    contract: Contract | None
    document: Document
    invoice: Invoice


def normalize_record(row, supply_data, issues):
    utility = row["utility"]
    identifier = "legacy-invoice:" + utility + ":" + row["id"]
    document_id = "legacy-document:" + row["source"]["sha256"]
    supply_id = "legacy-supply:" + utility + ":" + row["supply_id"]
    summary_page = row["source"].get("summary_page")
    def origin(locator, page=None, method="document"):
        return Source(document_id=document_id, page=page, locator=locator, method=method, parser_version=MIGRATOR)
    document = Document(
        id=document_id, path=row["source"]["pdf_path"], sha256=row["source"]["sha256"],
        page_count=row["source"].get("pdf_pages"), byte_size=row["source"].get("bytes"),
        original_name=row["source"].get("original_zip_entry"), attributes={"legacy_source": canonical(row["source"])},
    )
    supply = Supply(id=supply_id, utility=utility, label="Luce" if utility == "electricity" else "Gas", meter_code=supply_data.get("meter_code"), attributes=canonical(supply_data), source=origin("supply"))
    offer = row["offer"]
    starts = offer_date(offer.get("economic_conditions_effective_from_as_printed"))
    contract = None
    if starts is not None:
        key = sha256(json_text({"supply": supply_id, "offer": offer}).encode()).hexdigest()
        contract = Contract(id="legacy-contract:" + key, supply_id=supply_id, supplier=row["supplier"], name=offer["name"], offer_code=offer.get("code"), starts_on=starts, ends_on=offer_date(offer.get("economic_conditions_end_as_printed")), price_type=offer.get("price_type", "unknown"), attributes=canonical(offer), source=origin("offer", summary_page))
    period_id = identifier + ":period"
    period = Period(id=period_id, starts_on=date.fromisoformat(row["period"]["start"]), ends_on=date.fromisoformat(row["period"]["end"]), source=origin("period"))
    consumption = row["consumption"]
    consumptions = [Consumption(quantity=decimal(consumption["total"]), unit=consumption["unit"], kind=consumption["kind"], source=origin("consumption.total"), period_id=period_id)]
    for band, value in consumption.get("bands", {}).items():
        consumptions.append(Consumption(quantity=decimal(value), unit=consumption["unit"], band=band, kind=consumption["kind"], period_id=period_id, source=origin("consumption.bands." + band)))
    tariffs = []
    index = row["tariff"]["index"]
    key = "eur_kwh" if utility == "electricity" else "eur_smc"
    tariffs.append(Tariff(label=index["name"], kind="index", value=decimal(index.get("value_" + key)), unit="EUR/" + consumption["unit"], is_validated=index.get("validated_for_chart", True) and index.get("value_" + key) is not None, source=origin("tariff.index", summary_page), period_id=period_id))
    seen = {index["name"].casefold()}
    for i, component in enumerate(row["tariff"].get("box_components", [])):
        if component["label"].casefold() in seen:
            continue
        seen.add(component["label"].casefold())
        tariffs.append(Tariff(label=component["label"], kind="fee" if component["label"] == "Fee" else "offer_component", value=decimal(component["value"]), unit=component["unit"], source=origin(f"tariff.box_components[{i}]", summary_page), period_id=period_id))
    for field, kind, label in [("energy_variable_", "energy", "Vendita media fatturata"), ("network_and_system_variable_", "network", "Rete e oneri medi fatturati"), ("total_variable_", "variable_total", "Prezzo variabile complessivo")]:
        value = row["tariff"]["summary"].get(field + key)
        tariffs.append(Tariff(label=label, kind=kind, value=decimal(value), unit="EUR/" + consumption["unit"], is_validated=value is not None, source=origin("tariff.summary." + field + key, summary_page), period_id=period_id))
    charges, taxes = [], []
    for i, item in enumerate(row["tariff"]["detail_items"]):
        literal = item.get("unit_price_literal")
        rate = decimal(literal.replace(".", "").replace(",", ".") if "," in literal else literal) if literal else decimal(item.get("unit_price"))
        provenance = origin(f"tariff.detail_items[{i}]", item.get("source_page"))
        if item["section"] == "excise":
            taxes.append(Tax(label=item["label"], kind="excise", amount_cents=item["amount_cents"], rate=rate, rate_unit=item["unit"], quantity=decimal(item["quantity"]), source=provenance, period_id=period_id))
        else:
            category = {"energy": "energy", "network": "network", "system_charges": "system"}.get(item["section"], "other")
            if "kW/mese" in item["unit"]:
                category = "power_fixed"
            elif "cliente/mese" in item["unit"]:
                category += "_fixed"
            charges.append(Charge(label=item["label"], category=category, amount_cents=item["amount_cents"], quantity=decimal(item["quantity"]), unit=unit(item["unit"]), unit_price=rate, source=provenance, period_id=period_id))
    if "vat_items" in row:
        for i, item in enumerate(row["vat_items"]):
            taxes.append(Tax(label="IVA", kind="vat", amount_cents=item["amount_cents"], rate=decimal(item["rate_percent"]), rate_unit="%", taxable_cents=item["taxable_base_cents"], source=origin(f"vat_items[{i}]", item.get("source_page")), period_id=period_id))
    else:
        taxes.append(Tax(label="IVA", kind="vat", amount_cents=row["charges"]["vat_cents"], rate=decimal(row.get("vat_rate_percent")), rate_unit="%", taxable_cents=None, source=origin("charges.vat_cents", summary_page), period_id=period_id))
    discrepancies = []
    for issue in issues:
        if issue["utility"] != utility or issue["invoice_id"] != row["id"]:
            continue
        discrepancies.append(Discrepancy(code=issue["id"], title=issue["title"], description=issue["description"], status=issue["status"], severity=issue["severity"], financial_effect_cents=issue["financial_effect"]["amount_cents"], details={"legacy": canonical(issue)}, source=origin("discrepancies." + issue["id"])))
    invoice = Invoice(
        id=identifier, supply_id=supply_id, supplier=row["supplier"], number=row["id"], document_id=document.id, contract_id=contract.id if contract else None,
        issued_on=date.fromisoformat(row["issued_on"]), due_on=date.fromisoformat(row["due_on"]), currency=row["currency"],
        service_total_cents=row["charges"][utility + "_total_cents"], payable_total_cents=row["charges"]["payable_total_cents"], tv_license_cents=row["charges"]["tv_license_cents"],
        periods=(period,), consumptions=tuple(consumptions), tariffs=tuple(tariffs), charges=tuple(charges), taxes=tuple(taxes), discrepancies=tuple(discrepancies), attributes={"legacy_record": canonical(row), "migration": MIGRATOR},
    )
    if sum(c.amount_cents for c in invoice.charges) + sum(t.amount_cents for t in invoice.taxes) != invoice.service_total_cents:
        raise MigrationError("Detail amounts do not reconcile with the verified total")
    if sum(t.amount_cents for t in invoice.taxes if t.kind == "vat") != row["charges"]["vat_cents"]:
        raise MigrationError("VAT does not reconcile with the verified total")
    if sum(t.amount_cents for t in invoice.taxes if t.kind == "excise") != row["charges"]["excise_cents"]:
        raise MigrationError("Excise does not reconcile with the verified total")
    return LegacyRecord(supply, contract, document, invoice)


def prepare(source):
    source = source.resolve()
    snapshot = {}
    def read_json(relative):
        content = source_file(source, relative).read_bytes()
        snapshot[relative] = content
        return json.loads(content, parse_float=Decimal)
    issues = read_json("data/discrepancies.json")["items"]
    datasets = [read_json("data/" + utility + ".json") for utility in ["electricity", "gas"]]
    records, pdfs = [], {}
    for dataset in datasets:
        if dataset.get("schema_version") != 1 or dataset.get("status") != "available":
            raise MigrationError("Unsupported verified dataset version or status")
        for row in dataset["invoices"]:
            try:
                record = normalize_record(row, dataset["supply"], issues)
            except (ValueError, KeyError) as error:
                raise MigrationError("Invalid verified record: " + str(error)) from error
            content = source_file(source, record.document.path).read_bytes()
            if not content.startswith(b"%PDF-") or sha256(content).hexdigest() != record.document.sha256:
                raise MigrationError("A source PDF is missing, invalid or has a different SHA-256")
            if record.document.byte_size is not None and record.document.byte_size != len(content):
                raise MigrationError("A source PDF has a different size")
            pdfs[record.document.path] = content
            raw = row["source"].get("raw_text_path")
            if raw:
                snapshot[raw] = source_file(source, raw).read_bytes()
            records.append(record)
    if not records or len({r.invoice.id for r in records}) != len(records):
        raise MigrationError("Empty archive or duplicate invoice identifiers")
    matched = sum(len(r.invoice.discrepancies) for r in records)
    if matched != len(issues):
        raise MigrationError("Some discrepancies have no matching invoice")
    for path in (source / "data").glob("*.json"):
        relative = path.relative_to(source).as_posix()
        snapshot.setdefault(relative, source_file(source, relative).read_bytes())
    fingerprint = sha256()
    for name, content in sorted({**snapshot, **pdfs}.items()):
        fingerprint.update(name.encode() + b"\0" + sha256(content).digest())
    return records, snapshot, pdfs, fingerprint.hexdigest()


def verify_destination(target, records, snapshot, pdfs):
    for name, content in pdfs.items():
        if source_file(target, name).read_bytes() != content:
            raise MigrationError("A migrated PDF differs from the verified original")
    for name, content in snapshot.items():
        if source_file(target, "snapshot/" + name).read_bytes() != content:
            raise MigrationError("A migrated source snapshot differs from the verified original")
    database = source_file(target, "energia.sqlite")
    expected_supplies, expected_contracts = {}, {}
    for record in records:
        expected_supplies.setdefault(record.supply.id, record.supply)
        if record.contract:
            expected_contracts.setdefault(record.contract.id, record.contract)
    with Archive(database) as archive:
        if archive.counts()["invoices"] != len(records):
            raise MigrationError("The migrated invoice count differs")
        for record in records:
            if canonical(archive.get_invoice(record.invoice.id)) != canonical(record.invoice) or canonical(archive.get_document(record.document.id)) != canonical(record.document):
                raise MigrationError("Migrated invoice data differs from the verified source")
        for supply in expected_supplies.values():
            if canonical(archive.get_supply(supply.id)) != canonical(supply):
                raise MigrationError("Migrated supply data differs from the verified source")
        for contract in expected_contracts.values():
            if canonical(archive.get_contract(contract.id)) != canonical(contract):
                raise MigrationError("Migrated contract data differs from the verified source")


def migrate_verified(source: str | Path, destination: str | Path):
    source, target = Path(source).resolve(), Path(destination).absolute()
    resolved = target.resolve()
    if target.is_symlink() or any((parent / ".git").exists() for parent in (target, *target.parents, resolved, *resolved.parents)):
        raise MigrationError("The private destination must be outside Git repositories")
    if resolved.is_relative_to(source) or source.is_relative_to(resolved):
        raise MigrationError("Source and destination must be separate directories")
    records, snapshot, pdfs, fingerprint = prepare(source)
    report = {"migration": MIGRATOR, "source_fingerprint": fingerprint, "invoice_count": len(records), "discrepancy_count": sum(len(r.invoice.discrepancies) for r in records), "totals_cents": {utility: sum(r.invoice.service_total_cents for r in records if r.supply.utility == utility) for utility in ["electricity", "gas"]}, "tv_license_cents": sum(r.invoice.tv_license_cents for r in records)}
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        marker = target / "migration.json"
        if not marker.is_file() or json.loads(marker.read_text()) != report:
            raise MigrationError("Destination already contains data or the verified source changed")
        verify_destination(target, records, snapshot, pdfs)
        return {**report, "inserted": 0, "skipped": len(records)}
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".energia-migration-", dir=target.parent) as temp:
        stage = Path(temp) / "archive"
        stage.mkdir(mode=0o700)
        for name, content in {**pdfs, **{"snapshot/" + name: content for name, content in snapshot.items()}}.items():
            path = stage / relative_path(name)
            path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            path.write_bytes(content)
            path.chmod(0o600)
        with Archive(stage / "energia.sqlite") as archive:
            with archive.transaction():
                documents, supplies, contracts = set(), set(), set()
                for record in records:
                    if record.document.id not in documents:
                        archive.add_document(record.document)
                        documents.add(record.document.id)
                    if record.supply.id not in supplies:
                        archive.add_supply(record.supply)
                        supplies.add(record.supply.id)
                    if record.contract and record.contract.id not in contracts:
                        archive.add_contract(record.contract)
                        contracts.add(record.contract.id)
                    archive.add_invoice(record.invoice)
        verify_destination(stage, records, snapshot, pdfs)
        (stage / "migration.json").write_text(json.dumps(report, indent=2) + "\n")
        (stage / "migration.json").chmod(0o600)
        stage.rename(target)
    return {**report, "inserted": len(records), "skipped": 0}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Migra un archivio JSON verificato in una directory privata esterna a Git")
    parser.add_argument("--source", required=True)
    parser.add_argument("--destination", required=True)
    args = parser.parse_args(argv)
    try:
        report = migrate_verified(args.source, args.destination)
    except (ValueError, KeyError, OSError) as error:
        parser.error(str(error))
    print(f"Migrazione verificata: {report['inserted']} fatture inserite, {report['skipped']} già presenti, {report['discrepancy_count']} discrepanze.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
