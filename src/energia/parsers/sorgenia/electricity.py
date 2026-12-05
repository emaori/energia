"""Sorgenia electricity, complete Scontrino/Box/Elementi di dettaglio format."""

import re
from energia.parsers.sorgenia.common import DATE, NUM, SorgeniaParser, day, decimal, period_consumptions


class SorgeniaElectricityParser(SorgeniaParser):
    id = "sorgenia.electricity"
    utility = "electricity"
    unit = "kWh"
    meter_label = "POD"

    def utility_fields(self, pages, layouts, detail, start, end):
        periods, consumptions = period_consumptions(pages, detail, start, end, self.unit)
        if not consumptions:
            for i, page in enumerate(pages[detail:], detail):
                match = re.search(rf"Consumi (?:Effettivi|Stimati) \(kWh\)\s+({NUM})\s+({NUM})\s+({NUM})\s+({NUM})", page)
                if match:
                    consumptions = [dict(quantity=decimal(q), band=band, page=i + 1, period=0)
                                    for band, q in zip(("F1", "F2", "F3", "total"), match.groups())]
                    break
        if not consumptions:
            from energia.parsers.base import ParseError
            raise ParseError("missing_details", "Electricity band consumptions are missing")
        readings = []
        for i, page in enumerate(pages[detail:], detail):
            for m in re.finditer(rf"Lettura (Rilevata|Stimata) al ({DATE})\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)\s+({NUM})", page):
                readings.append(dict(date=day(m[2]).isoformat(), kind=m[1], bands={b: q.replace('.', '') for b, q in zip(("F1", "F2", "F3"), m.groups()[2:5])}, coefficient=str(decimal(m[6])), source_page=i + 1))
        return dict(periods=periods, consumptions=consumptions, readings=readings)
