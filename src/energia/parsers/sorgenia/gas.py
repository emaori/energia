"""Sorgenia gas: Smc, readings, conversion factors and separate VAT tiers."""

import re
from energia.parsers.base import ParseError
from energia.parsers.sorgenia.common import DATE, NUM, SorgeniaParser, day, decimal, period_consumptions


class SorgeniaGasParser(SorgeniaParser):
    id = "sorgenia.gas"
    utility = "gas"
    unit = "Smc"
    meter_label = "PDR"

    def utility_fields(self, pages, layouts, detail, start, end):
        periods, consumptions = period_consumptions(pages, detail, start, end, self.unit)
        if not consumptions:
            for i, page in enumerate(pages[detail:], detail):
                match = re.search(rf"Consumi (?:Effettivi|Stimati)\s+({NUM})", page)
                if match:
                    consumptions = [dict(quantity=decimal(match[1]), band="total", page=i + 1, period=0)]
                    break
        if not consumptions:
            raise ParseError("missing_details", "Detailed gas consumption is missing")
        readings = []
        for i, page in enumerate(layouts[detail:], detail):
            for match in re.finditer(rf"Lettura (Rilevata|Stimata) al ({DATE})\s+([\d.]+)\s+({NUM})\s+([\d.]+)", page):
                kind, dt, mc, coefficient, smc = match.groups()
                readings.append(dict(date=day(dt).isoformat(), kind=kind, mc_as_printed=mc.replace('.', ''),
                                     coefficient_c=str(decimal(coefficient)), smc_as_printed=smc.replace('.', ''),
                                     display_precision="integer_readings", source_page=i + 1))
        conversion = None
        pcs = None
        for i, page in enumerate(pages):
            match = re.search(rf"CONSUMI\s+({NUM})\s+({NUM})\s+({NUM})\s*Effettivi", page)
            if match:
                conversion = dict(metered_mc=str(decimal(match[1])), coefficient_c=str(decimal(match[2])),
                                  billed_smc=str(decimal(match[3])), source_page=i + 1)
            match = re.search(rf"({NUM})\s+GJ/smc", page, re.I)
            if match:
                pcs = dict(value=str(decimal(match[1])), unit="GJ/Smc", source_page=i + 1)
        return dict(periods=periods, consumptions=consumptions, readings=readings,
                    attributes={"gas_conversion": conversion, "calorific_value": pcs})
