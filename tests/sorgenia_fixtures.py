"""Native-shaped test documents built entirely from fictional demo records."""

from decimal import Decimal
from energia.demo import invoice_pages, italian


def native_pages(invoice):
    pages = invoice_pages(invoice)
    utility = "electricity" if invoice.supply_id.endswith("electricity") else "gas"
    meter = "POD IT000E00000000" if utility == "electricity" else "PDR 00000000000000"
    pages[1] += ["DATA DI DECORRENZA DELL'APPLICAZIONE DELLE CONDIZIONI ECONOMICHE gennaio 2030"]
    detail = ["ELEMENTI DI DETTAGLIO DELLA BOLLETTA", meter]
    for row in invoice.charges:
        section = "SPESA PER LA VENDITA" if row.category.startswith("energy") else "SPESA PER LA TARIFFA"
        detail.append(section)
        unit = "cliente/mese" if row.category.endswith("fixed") else row.unit
        if row.category == "power_fixed":
            unit = "kW/mese"
        detail.append(f"{row.label} euro/{unit} {italian(row.unit_price, 8)} {italian(row.quantity, 4)} {italian(Decimal(row.amount_cents)/100)}")
    detail.append("IMPOSTE")
    for row in invoice.taxes:
        if row.kind == "excise":
            detail.append(f"{row.label} euro/{row.rate_unit.removeprefix('EUR/')} {italian(row.rate, 8)} {italian(row.quantity, 4)} {italian(Decimal(row.amount_cents)/100)}")
        elif row.kind == "vat":
            detail.append(f"Iva {italian(row.rate, 0)}% {italian(Decimal(row.taxable_cents)/100)} {italian(Decimal(row.amount_cents)/100)}")
    if utility == "electricity" and len(invoice.periods) == 1:
        detail.append("Consumi Effettivi (kWh) " + " ".join(italian(next(r.quantity for r in invoice.consumptions if r.band == b), 4) for b in ("F1","F2","F3","total")))
        detail += ["Lettura Rilevata al 31/12/2029 1.000 2.000 3.000 1,000000", "Lettura Rilevata al 31/01/2030 1.040 2.035 3.025 1,000000"]
    else:
        for row in invoice.consumptions:
            period = next(p for p in invoice.periods if p.id == row.period_id)
            detail.append(f"{period.starts_on.isoformat()} / {period.ends_on.isoformat()} - {row.band}: {italian(row.quantity, 4)} {row.unit}")
    pages[2] = detail
    return pages
