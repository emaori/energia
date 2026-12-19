"""Acinque electricity: kWh bands, meter readings and power commitment."""

import re
from decimal import Decimal
from energia.parsers.acinque.common import AcinqueParser, decimal, required, slash_day
from energia.parsers.base import ParseError


class AcinqueElectricityParser(AcinqueParser):
    id = "acinque.electricity"
    utility = "electricity"
    unit = "kWh"
    meter_label = "POD"
    marker = "energia elettrica"

    def utility_fields(self, pages, layouts, start, end):
        readings_page = next((i for i, p in enumerate(pages) if "Dati relativi a letture e consumi" in p), None)
        if readings_page is None:
            raise ParseError("missing_details", "Meter readings are missing")
        serial = required(r"Contatore matricola\s+(\S+)", pages[readings_page])[1]
        committed = re.search(r"Potenza Impegnata:\s*([\d.,]+)\s*kW", "\n".join(pages))
        rows, periods = [], []
        pattern = re.compile(r"(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+Fascia oraria\s+(F[123])\s+"
                             r"([\d.,]+)\s+(Rilevata|Stimata)\s+([\d.,]+)\s+(Rilevata|Stimata)\s+"
                             r"([\d.,]+)\s+(Effettivo|Stimato)\s+([\d.,]+)\s+([\d.,]+)")
        for i in range(readings_page, len(pages)):
            for match in pattern.finditer(pages[i]):
                a, b, band, start_r, _, end_r, _, delta, kind, coeff, billed = match.groups()
                period = (slash_day(a), slash_day(b), i + 1)
                if period not in periods:
                    periods.append(period)
                rows.append(dict(quantity=decimal(billed), band=band, page=i + 1, period=periods.index(period)))
        if not rows:
            raise ParseError("missing_details", "Electricity band consumptions are missing")
        for index in dict.fromkeys(r["period"] for r in rows):
            total = sum((r["quantity"] for r in rows if r["period"] == index), Decimal("0"))
            rows.append(dict(quantity=total, band="total", page=rows[0]["page"], period=index))
        readings = []
        for i in range(readings_page, len(pages)):
            for match in pattern.finditer(pages[i]):
                a, b, band, start_r, start_kind, end_r, end_kind, delta, kind, coeff, billed = match.groups()
                readings.append(dict(date=b, kind="estimated" if kind == "Stimato" else "actual",
                                     band=band, start_reading=start_r, end_reading=end_r,
                                     delta=str(decimal(delta)), coefficient=str(decimal(coeff)),
                                     source_page=i + 1))
        customer = re.search(r"Tipologia di cliente:\s*(.+?)\s*Tensione di alimentazione:\s*([\d.,]+)\s*V",
                             re.sub(r"\s+", " ", "\n".join(pages[readings_page:])))
        total = re.search(r"Totale consumo fatturato di energia attiva\s+([\d.,]+)", "\n".join(pages[readings_page:]))
        return dict(periods=periods or [(start, end, 1)], consumptions=rows, readings=readings,
                    attributes={"meter_serial": serial,
                                "committed_power_kw": str(decimal(committed[1])) if committed else None,
                                "customer_type": customer[1].strip() if customer else None,
                                "supply_voltage_v": customer[2] if customer else None,
                                "billed_total_as_printed": str(decimal(total[1])) if total else None})
