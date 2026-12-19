"""Acinque gas: Smc, mc readings, conversion factor and calorific value."""

import re
from energia.parsers.acinque.common import AcinqueParser, decimal, required, slash_day
from energia.parsers.base import ParseError


class AcinqueGasParser(AcinqueParser):
    id = "acinque.gas"
    utility = "gas"
    unit = "Smc"
    meter_label = "PDR"
    marker = "pdr (punto di riconsegna)"

    def utility_fields(self, pages, layouts, start, end):
        readings_page = next((i for i, p in enumerate(pages) if "Dati relativi a letture e consumi" in p), None)
        if readings_page is None:
            raise ParseError("missing_details", "Meter readings are missing")
        serial = required(r"Contatore matricola\s+(\S+)", pages[readings_page])[1]
        rows, periods = [], []
        pattern = re.compile(r"(\d{2}/\d{2}/\d{4})\s+(\d{2}/\d{2}/\d{4})\s+([\d.,]+)\s+(Rilevata|Stimata)\s+"
                             r"([\d.,]+)\s+(Rilevata|Stimata)\s+([\d.,]+)\s+(Effettivo|Stimato)\s+"
                             r"([\d.,]+)\s+([\d.,]+)")
        for i in range(readings_page, len(pages)):
            for match in pattern.finditer(pages[i]):
                a, b, start_r, _, end_r, _, delta_mc, kind, coeff, billed = match.groups()
                period = (slash_day(a), slash_day(b), i + 1)
                if period not in periods:
                    periods.append(period)
                rows.append(dict(quantity=decimal(billed), band="total", page=i + 1, period=periods.index(period)))
        if not rows:
            raise ParseError("missing_details", "Detailed gas consumption is missing")
        readings = []
        for i in range(readings_page, len(pages)):
            for match in pattern.finditer(pages[i]):
                a, b, start_r, start_kind, end_r, end_kind, delta_mc, kind, coeff, billed = match.groups()
                readings.append(dict(date=b, kind="estimated" if kind == "Stimato" else "actual",
                                     start_reading_mc=start_r, end_reading_mc=end_r,
                                     mc_as_printed=end_r, smc_as_printed=billed,
                                     delta_mc=str(decimal(delta_mc)), coefficient_c=str(decimal(coeff)),
                                     billed_smc=str(decimal(billed)), source_page=i + 1))
        tail = "\n".join(pages[readings_page:])
        pcs = re.search(r"Potere Calorifico Superiore \(P\):\s*([\d.,]+)\s*GJ/Smc", tail)
        coeff_c = re.search(r"Coefficiente di correzione \(C\):\s*([\d.,]+)", tail)
        remi = re.search(r"Codice REMI:\s*(\S+)", tail)
        use = re.search(r"Tipologia d'uso:\s*(.+?)\s*Classe Misuratore:\s*(\S+)", re.sub(r"\s+", " ", tail))
        total = re.search(r"Totale consumo fatturato di gas naturale\s+([\d.,]+)", tail)
        storno = re.search(r"Storno consumo precedente presunto\s+([\d.,]+)", tail)
        first = rows[0]
        attributes = {"meter_serial": serial,
                      "gas_conversion": {"metered_mc": readings[0]["delta_mc"],
                                         "coefficient_c": readings[0]["coefficient_c"],
                                         "billed_smc": str(first["quantity"])},
                      "calorific_value": {"value": str(decimal(pcs[1])), "unit": "GJ/Smc"} if pcs else None,
                      "correction_coefficient": str(decimal(coeff_c[1])) if coeff_c else None,
                      "remi_code": remi[1] if remi else None,
                      "usage_type": use[1].strip() if use else None,
                      "meter_class": use[2] if use else None,
                      "storno_mc": str(decimal(storno[1])) if storno else None,
                      "billed_total_as_printed": str(decimal(total[1])) if total else None}
        return dict(periods=periods or [(start, end, 1)], consumptions=rows, readings=readings,
                    attributes=attributes)
