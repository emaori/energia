"""Generate synthetic Sorgenia-style fixtures without reading personal archives."""

import argparse
import calendar
from dataclasses import fields, is_dataclass
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json
from pathlib import Path
import tempfile
import textwrap

from energia.model import (
    Charge, Consumption, Contract, Discrepancy, Document, Invoice, Period, Source,
    Supply, Tariff, Tax,
)
from energia.storage import Archive

D = Decimal
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
GENERATOR_VERSION = "energia.synthetic:1"


def primitive(value):
    if is_dataclass(value):
        return {f.name: primitive(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {key: primitive(item) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [primitive(item) for item in value]
    return value


def cents(value):
    return int((value * 100).quantize(D("1"), rounding=ROUND_HALF_UP))


def italian(value, digits=2):
    return format(value, f".{digits}f").replace(".", ",")


def synthetic_invoice(identifier, utility, periods, *, revision=1, supersedes_id=None, status="active", box_discrepancy=False, vat_tiers=False):
    """Amounts are intentionally fictional; all quantities are exact decimals."""
    doc_id = "doc-" + identifier
    source = lambda page, locator: Source(document_id=doc_id, page=page, locator=locator, method="synthetic", parser_version=GENERATOR_VERSION)
    record_periods = tuple(Period(id=f"{identifier}-p{index}", starts_on=start, ends_on=end, source=source(1, "Periodo di fatturazione")) for index, (start, end, quantity) in enumerate(periods))
    unit = "kWh" if utility == "electricity" else "Smc"
    total = sum((quantity for start, end, quantity in periods), D("0"))
    sale_rate = D("0.13000000") if utility == "electricity" else D("0.50000000")
    network_rate = D("0.05000000") if utility == "electricity" else D("0.20000000")
    consumptions = []
    for period, (_, _, quantity) in zip(record_periods, periods):
        consumptions.append(Consumption(quantity=quantity, unit=unit, period_id=period.id, source=source(3, "Consumi effettivi")))
        if utility == "electricity":
            for band, share in [("F1", D("0.40")), ("F2", D("0.35")), ("F3", D("0.25"))]:
                consumptions.append(Consumption(quantity=quantity * share, unit=unit, band=band, period_id=period.id, source=source(3, "Consumi per fascia")))
    charges = [Charge(label="Prezzo Indicizzato Luce" if utility == "electricity" else "Prezzo Indicizzato Gas", category="energy", amount_cents=cents(total * sale_rate), quantity=total, unit=unit, unit_price=sale_rate, source=source(3, "Vendita"))]
    if vat_tiers:
        charges += [Charge(label=f"Distribuzione scaglione dimostrativo {low}-{high}", category="network", amount_cents=cents(D("40") * rate), quantity=D("40"), unit=unit, unit_price=rate, source=source(3, "Rete per scaglioni")) for low, high, rate in [(0, 40, D("0.15000000")), (40, 80, D("0.25000000"))]]
    else:
        charges.append(Charge(label="Rete e oneri variabili", category="network", amount_cents=cents(total * network_rate), quantity=total, unit=unit, unit_price=network_rate, source=source(3, "Rete")))
    months = D(len(periods))
    fixed = [("Servizio Commerciale", "energy_fixed", D("4.00")), ("Quota Fissa", "network_fixed", D("2.00")), ("Quota Potenza", "power_fixed", D("4.00"))] if utility == "electricity" else [("Servizio Commerciale", "energy_fixed", D("5.00")), ("Quota Fissa", "network_fixed", D("3.00"))]
    charges += [Charge(label=label, category=category, amount_cents=cents(rate * months), quantity=months, unit="mese", unit_price=rate, source=source(3, "Quote fisse")) for label, category, rate in fixed]
    excise_rate = D("0.01000000") if utility == "electricity" else D("0.10000000")
    taxes = [Tax(label="Imposta erariale", kind="excise", amount_cents=cents(total * excise_rate), rate=excise_rate, rate_unit="EUR/" + unit, quantity=total, source=source(3, "Accise"))]
    taxable = sum(charge.amount_cents for charge in charges) + sum(tax.amount_cents for tax in taxes)
    if vat_tiers:
        bases = [(4000, D("10.00")), (taxable - 4000, D("22.00"))]
    else:
        bases = [(taxable, D("10.00"))]
    taxes += [Tax(label="IVA " + italian(rate) + "%", kind="vat", amount_cents=int((D(base) * rate / 100).quantize(D("1"), rounding=ROUND_HALF_UP)), rate=rate, rate_unit="%", taxable_cents=base, source=source(3, "IVA")) for base, rate in bases]
    service = sum(charge.amount_cents for charge in charges) + sum(tax.amount_cents for tax in taxes)
    index = D("0.10000000") if utility == "electricity" else D("0.80000000") if box_discrepancy else D("0.40000000")
    tariffs = [
        Tariff(label="PUN Index GME" if utility == "electricity" else "PSV", kind="index", value=index, unit="EUR/" + unit, is_validated=not box_discrepancy, source=source(2, "BOX DELL'OFFERTA")),
        Tariff(label="Fee", kind="fee", value=D("0.02000000") if utility == "electricity" else D("0.10000000"), unit="EUR/" + unit, source=source(2, "BOX DELL'OFFERTA")),
        Tariff(label="Vendita applicata", kind="energy", value=sale_rate, unit="EUR/" + unit, source=source(3, "Prezzo indicizzato")),
        Tariff(label="Rete e oneri medi", kind="network", value=network_rate, unit="EUR/" + unit, source=source(2, "SCONTRINO DELL'ENERGIA")),
    ]
    if utility == "electricity":
        tariffs.append(Tariff(label="Perdite di Rete", kind="loss", value=D("10.00"), unit="%", source=source(2, "BOX DELL'OFFERTA")))
    discrepancies = ()
    if box_discrepancy:
        discrepancies = (Discrepancy(code="synthetic_box_mismatch", title="Indice e Fee non riconciliati", description="Caso sintetico: il box non coincide con il prezzo di vendita fatturato; il dettaglio degli importi torna.", source=source(2, "BOX DELL'OFFERTA"), details={"printed_index": "0.80000000", "printed_fee": "0.10000000", "applied_sale": "0.50000000"}),)
    last = record_periods[-1].ends_on
    issued = date(last.year + (last.month == 12), last.month % 12 + 1, 5)
    tv = 900 if utility == "electricity" else 0
    return Invoice(
        id=identifier, supply_id="demo-" + utility, supplier="Sorgenia", number="V000000000003" if supersedes_id else {"luce-jan": "V000000000001", "gas-jan": "V000000000002", "luce-mar": "V000000000003", "gas-feb": "V000000000004", "gas-mar-apr": "V000000000005"}[identifier],
        document_id=doc_id, contract_id="demo-contract-" + utility,
        issued_on=issued, due_on=issued.replace(day=25), service_total_cents=service,
        payable_total_cents=service + tv, tv_license_cents=tv,
        periods=record_periods, consumptions=tuple(consumptions), charges=tuple(charges),
        taxes=tuple(taxes), tariffs=tuple(tariffs), discrepancies=discrepancies,
        revision=revision, supersedes_id=supersedes_id, status=status,
        kind="correction" if supersedes_id else "bill", attributes={"synthetic": True},
    )


def demo_records():
    month = lambda m, q: (date(2030, m, 1), date(2030, m, calendar.monthrange(2030, m)[1]), D(q))
    return (
        synthetic_invoice("luce-jan", "electricity", [month(1, "100.0")]),
        synthetic_invoice("gas-jan", "gas", [month(1, "80.0")], vat_tiers=True),
        synthetic_invoice("gas-feb", "gas", [month(2, "40.0")], box_discrepancy=True),
        synthetic_invoice("luce-mar", "electricity", [month(3, "120.0")], status="superseded"),
        synthetic_invoice("luce-mar-r2", "electricity", [month(3, "110.0")], revision=2, supersedes_id="luce-mar"),
        synthetic_invoice("gas-mar-apr", "gas", [month(3, "50.0"), month(4, "60.0")]),
    )


def invoice_pages(invoice):
    unit = "kWh" if invoice.supply_id.endswith("electricity") else "Smc"
    quantity = sum((row.quantity for row in invoice.consumptions if row.band == "total"), D("0"))
    start, end = invoice.periods[0].starts_on, invoice.periods[-1].ends_on
    period_label = MONTHS[start.month - 1].capitalize() + ("-" + MONTHS[end.month - 1] if start.month != end.month else "") + " " + str(start.year)
    sale = next(row for row in invoice.tariffs if row.kind == "energy").value
    network = next(row for row in invoice.tariffs if row.kind == "network").value
    variable = sum(row.amount_cents for row in invoice.charges if row.category in ("energy", "network"))
    fixed = sum(row.amount_cents for row in invoice.charges if row.category.endswith("fixed"))
    first = [
        "Sorgenia - FORMATO DIMOSTRATIVO", "FATTURA SINTETICA DI TEST - NON VALIDA",
        "Intestatario: CLIENTE SINTETICO", "Fornitura: " + invoice.supply_id,
        "Periodo di fatturazione " + period_label,
        "Competenza dal " + start.strftime("%d/%m/%Y") + " al " + end.strftime("%d/%m/%Y"),
        invoice.number + "N. fattura", invoice.issued_on.strftime("%d/%m/%Y") + "Emessa il",
        "DA SALDARE ENTRO", invoice.due_on.strftime("%d/%m/%Y"),
        "Consumo totale del periodo fatturato " + italian(quantity, 1) + " " + unit,
        "Questa fattura e' basata su consumi effettivi", "TOTALE BOLLETTA " + italian(D(invoice.service_total_cents) / 100) + " EUR",
        "TOTALE DA PAGARE " + italian(D(invoice.payable_total_cents) / 100) + " EUR",
        "Revisione " + str(invoice.revision) + " - " + invoice.kind,
    ]
    second = [
        "SCONTRINO DELL'ENERGIA", "Quota per consumi",
        f"{italian(quantity, 1)} {unit} {italian(sale + network, 6)} EUR/{unit} {italian(D(variable) / 100)} EUR",
        f"di cui spesa per vendita {'energia elettrica' if unit == 'kWh' else 'gas naturale'} {italian(sale, 6)} EUR/{unit} {italian(D(cents(quantity * sale)) / 100)} EUR",
        f"di cui spesa per la rete e gli oneri generali di sistema {italian(network, 6)} EUR/{unit} {italian(D(cents(quantity * network)) / 100)} EUR",
        "Quote fisse e potenza " + italian(D(fixed) / 100) + " EUR",
        "Accise e IVA " + italian(D(sum(t.amount_cents for t in invoice.taxes)) / 100) + " EUR",
        "Canone TV " + italian(D(invoice.tv_license_cents) / 100) + " EUR",
        "BOX DELL'OFFERTA", "Offerta sintetica indicizzata", "CODICE OFFERTA DEMO-NON-REALE",
        "Formula: PUN * (1 + perdite) + Fee" if unit == "kWh" else "Formula: PSV + Fee",
    ]
    second += [f"{row.label}: {italian(row.value, 8)} {row.unit}" for row in invoice.tariffs if row.kind in ("index", "fee", "loss")]
    third = ["ELEMENTI DI DETTAGLIO DELLA BOLLETTA", "SPESA PER LA VENDITA E LA RETE"]
    for row in invoice.charges:
        third.append(f"{row.label} {italian(row.quantity, 4)} {row.unit} {italian(row.unit_price, 8)} EUR/{row.unit} {italian(D(row.amount_cents) / 100)} EUR")
    third.append("IMPOSTE")
    for row in invoice.taxes:
        base = "Base " + italian(D(row.taxable_cents) / 100) + " EUR" if row.taxable_cents is not None else italian(row.quantity, 4) + " " + unit
        third.append(f"{row.label}: {base}; aliquota {italian(row.rate, 8)} {row.rate_unit}; importo {italian(D(row.amount_cents) / 100)} EUR")
    third.append("CONSUMI EFFETTIVI")
    for row in invoice.consumptions:
        period = next(p for p in invoice.periods if p.id == row.period_id)
        third.append(f"{period.starts_on.isoformat()} / {period.ends_on.isoformat()} - {row.band}: {italian(row.quantity, 4)} {row.unit}")
    return [first, second, third]


def pdf_bytes(pages):
    """Small deterministic, uncompressed PDF with standard embedded-free fonts."""
    objects = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    page_ids = []
    for number, lines in enumerate(pages, 1):
        lines = ["ESEMPIO SINTETICO - NON VALIDO"] + [part for line in lines for part in textwrap.wrap(line, width=92)] + ["Dati fittizi creati da codice. Nessuna utenza reale.", f"Pagina {number}"]
        content = bytearray(b"BT /F1 10 Tf 14 TL 44 800 Td\n")
        for line in lines:
            escaped = line.encode("cp1252").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")
            content.extend(b"(" + escaped + b") Tj T*\n")
        content.extend(b"ET\n")
        objects.append(b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"endstream")
        stream_id = len(objects)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents {stream_id} 0 R >>".encode())
        page_ids.append(len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = ("<< /Type /Pages /Count " + str(len(page_ids)) + " /Kids [" + " ".join(f"{i} 0 R" for i in page_ids) + "] >>").encode()
    output = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for index, obj in enumerate(objects, 1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        output.extend(f"{offset:010} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def generate_demo(output: str | Path):
    target = Path(output).absolute()
    if target.is_symlink() or (target.exists() and (not target.is_dir() or any(target.iterdir()))):
        raise ValueError("La demo richiede una directory nuova o vuota; nessun archivio esistente viene modificato.")
    target.parent.mkdir(parents=True, exist_ok=True)
    records = demo_records()
    with tempfile.TemporaryDirectory(prefix=".energia-demo-", dir=target.parent) as temp:
        stage = Path(temp) / "archive"
        stage.mkdir()
        documents = []
        for invoice in records:
            content = pdf_bytes(invoice_pages(invoice))
            path = "originals/" + invoice.id + ".pdf"
            destination = stage / path
            destination.parent.mkdir(exist_ok=True)
            destination.write_bytes(content)
            documents.append(Document(id=invoice.document_id, path=path, sha256=sha256(content).hexdigest(), page_count=3, byte_size=len(content), attributes={"synthetic": True, "generator": GENERATOR_VERSION}))
        with Archive(stage / "energia.sqlite") as archive:
            with archive.transaction():
                for document in documents:
                    archive.add_document(document)
                for utility in ["electricity", "gas"]:
                    archive.add_supply(Supply(id="demo-" + utility, utility=utility, label="Fornitura sintetica " + utility, meter_code="DEMO-NON-REALE", attributes={"synthetic": True}, source=Source(method="synthetic", locator="Generated fixture", parser_version=GENERATOR_VERSION)))
                    archive.add_contract(Contract(id="demo-contract-" + utility, supply_id="demo-" + utility, supplier="Sorgenia", name="Offerta sintetica indicizzata", starts_on=date(2030, 1, 1), attributes={"synthetic": True}, source=Source(method="synthetic", locator="Generated fixture", parser_version=GENERATOR_VERSION)))
                for invoice in records:
                    archive.add_invoice(invoice)
        expected = {"synthetic": True, "generator": GENERATOR_VERSION, "documents": primitive(documents), "invoices": primitive(records)}
        (stage / "expected.json").write_text(json.dumps(expected, ensure_ascii=False, indent=2) + "\n")
        stage.rename(target)
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description="Genera una demo sintetica separata dall’archivio personale")
    parser.add_argument("--output", default="data/demo")
    args = parser.parse_args(argv)
    try:
        target = generate_demo(args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(f"Demo sintetica pronta: {target} (6 PDF, expected.json e SQLite)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
