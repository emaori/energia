"""Shared Sorgenia detail format, with exact printed values and page references."""

import calendar
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import re
import unicodedata

from energia.model import Charge, Consumption, Contract, Invoice, Period, Supply, Tariff, Tax
from energia.parsers.base import Detection, ExtractedFields, NormalizedBatch, ParseError

NUM = r"-?[\d.]+,\d+"
DATE = r"\d{2}/\d{2}/\d{4}"
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def clean(text):
    return unicodedata.normalize("NFKC", text).replace("’", "'").replace("–", "-")


def decimal(text):
    return Decimal(text.replace(".", "").replace(",", "."))


def cents(text):
    value = decimal(text) * 100
    if value != value.to_integral_value():
        raise ParseError("extraction_error", "Printed amount is not an exact number of cents")
    return int(value)


def day(text):
    return datetime.strptime(text, "%d/%m/%Y").date()


def required(pattern, text, *, flags=0):
    match = re.search(pattern, text, flags)
    if match is None:
        raise ParseError("missing_details", "Required Sorgenia field is missing")
    return match


def key(*values):
    return sha256("\0".join(str(v) for v in values).encode()).hexdigest()


def detail_rows(pages, layouts, first):
    items, vats = [], []
    section, pending = None, []
    native = re.compile(rf"^\s*(.*?)\s*(euro/\S+)\s+({NUM})\s+({NUM})\s+({NUM})\s*$", re.I)
    demo = re.compile(rf"^(.*?)\s+({NUM})\s+(\S+)\s+({NUM})\s+EUR/\S+\s+({NUM}) EUR$")
    for index in range(first, len(pages)):
        # Layout mode keeps cells in the same row, especially for gas VAT tiers.
        for raw in layouts[index].splitlines():
            line = re.sub(r"\s+", " ", raw).strip()
            if line.startswith("SPESA PER LA VENDITA"):
                section = "energy"
            elif line.startswith("SPESA PER LA TARIFFA"):
                section = "network"
            elif line.startswith("SPESA PER GLI ONERI"):
                section = "system"
            elif line == "IMPOSTE":
                section = "excise"
            match = native.match(line)
            if match:
                label, unit, price, quantity, amount = match.groups()
                if not label:
                    label = " ".join(pending)
                if not label or section is None:
                    raise ParseError("extraction_error", "Detail row has no label or section")
                items.append(dict(label=label, unit=unit, price=decimal(price), quantity=decimal(quantity),
                                  amount=cents(amount), section=section, page=index + 1))
                pending = []
            elif "euro/" in line.lower():
                raise ParseError("extraction_error", "A detail row could not be read completely")
            elif line.startswith(("Componente ASOS", "Componente ARIM")):
                pending = [line]
            elif pending and line and not line.startswith(("COPIA", "Pag.")):
                pending.append(line)
            synthetic = demo.match(line)
            if synthetic:
                label, quantity, unit, price, amount = synthetic.groups()
                inferred = "network" if re.search(r"Rete|Distribuzione|Quota Fissa|Quota Potenza", label) else "energy"
                if label == "Servizio Commerciale":
                    unit = "cliente/mese"
                elif label == "Quota Fissa":
                    unit = "cliente/mese"
                elif label == "Quota Potenza":
                    unit = "kW/mese"
                items.append(dict(label=label, unit="euro/" + unit, price=decimal(price), quantity=decimal(quantity),
                                  amount=cents(amount), section=inferred, page=index + 1))
            vat = re.match(rf"^Iva\s+([\d,]+)%\s+({NUM})\s+({NUM})\s*$", line, re.I)
            if vat:
                rate, taxable, amount = vat.groups()
                vats.append(dict(rate=decimal(rate), taxable=cents(taxable), amount=cents(amount), page=index + 1))
        # Demonstrative tax syntax has more descriptive text than native PDFs.
        for line in pages[index].splitlines():
            vat = re.match(rf"^IVA .*?: Base ({NUM}) EUR; aliquota ({NUM}) %; importo ({NUM}) EUR", line)
            excise = re.match(rf"^(.*?): ({NUM}) (kWh|Smc); aliquota ({NUM}) (EUR/\S+); importo ({NUM}) EUR", line)
            if vat:
                base, rate, amount = vat.groups()
                vats.append(dict(rate=decimal(rate), taxable=cents(base), amount=cents(amount), page=index + 1))
            elif excise:
                label, quantity, unit, price, rate_unit, amount = excise.groups()
                items.append(dict(label=label, quantity=decimal(quantity), unit="euro/" + unit,
                                  price=decimal(price), amount=cents(amount), section="excise", page=index + 1))
    if not items or not vats:
        raise ParseError("missing_details", "Detailed charges and VAT are required")
    return items, vats


class SorgeniaParser:
    version = "1.2.0"
    utility: str
    unit: str
    meter_label: str

    def detect(self, pdf):
        text = clean("\n".join(pdf.pages))
        header = clean(pdf.pages[0])
        if "sorgenia" not in text.lower() or not re.search(rf"periodo fatturato\s+{NUM}\s+{self.unit}\b", header, re.I):
            return Detection(status="no_match")
        complete = "ELEMENTI DI DETTAGLIO DELLA BOLLETTA" in text and re.search(r"euro/|EUR/(?:kWh|Smc|mese)", text)
        return Detection(status="match" if complete else "missing_details")

    def extract(self, pdf):
        pages, layouts = tuple(map(clean, pdf.pages)), tuple(map(clean, pdf.layout_pages))
        text, header = "\n".join(pages), pages[0]
        detail = next(i for i, p in enumerate(pages) if "ELEMENTI DI DETTAGLIO DELLA BOLLETTA" in p)
        number = required(r"([A-Z][A-Z0-9-]+)\s*N\. fattura", header)[1]
        issued = day(required(rf"({DATE})\s*Emessa il", header)[1])
        due = day(required(rf"DA SALDARE ENTRO\s+({DATE})", header)[1])
        quantity = decimal(required(rf"Consumo totale del periodo fatturato\s+({NUM})\s+{self.unit}", header, flags=re.I)[1])
        # Full dates take precedence; monthly labels have no fixed year range.
        explicit = re.search(rf"Competenza dal\s+({DATE})\s+al\s+({DATE})", text)
        if explicit:
            start, end = map(day, explicit.groups())
        else:
            label = required(r"Periodo di fatturazione\s+(\w+)\s+(\d{4})", header)
            month, year = label[1].lower(), int(label[2])
            if month not in MONTHS:
                raise ParseError("unsupported_format", "Unsupported billing period representation")
            m = MONTHS.index(month) + 1
            start, end = date(year, m, 1), date(year, m, calendar.monthrange(year, m)[1])
        totals = required(rf"TOTALE BOLLETTA\s+({NUM})", text)
        payable = required(rf"TOTALE DA PAGARE\s+({NUM})", text)
        summary_page = next(i + 1 for i, p in enumerate(pages) if "TOTALE BOLLETTA" in p)
        tv = re.search(rf"(?:Canone TV|CANONE DI ABBONAMENTO.*?)(?:\s+)({NUM})\s*(?:€|EUR)", text)
        # Some native electricity PDFs show the canone as a separate 'Periodo ...' row.
        if tv is None:
            tv = re.search(rf"Periodo\s+\w+\s+\d{{4}}\s+({NUM})\s*€", pages[summary_page - 1])
        items, vats = detail_rows(pages, layouts, detail)
        meter = re.search(rf"\b{self.meter_label}\s+([A-Z0-9-]+)", "\n".join(pages[detail:]))
        # Synthetic demo PDFs label their supply explicitly; no invented customer ID.
        synthetic = "FATTURA SINTETICA DI TEST - NON VALIDA" in header
        if meter is None and synthetic:
            meter = re.search(r"Fornitura:\s+(\S+)", header)
        if meter is None:
            raise ParseError("missing_details", "Supply identifier is missing")
        box_start = text.find("BOX DELL'OFFERTA")
        if box_start < 0:
            raise ParseError("missing_details", "Offer box is missing")
        box_end = text.find("TIPOLOGIA CLIENTE", box_start)
        box = text[box_start:box_end if box_end >= 0 else text.find("ELEMENTI DI DETTAGLIO", box_start)]
        meter_page = next((i + 1 for i, p in enumerate(pages) if re.search(rf"\b{self.meter_label}\s+" + re.escape(meter[1]), p)), 1)
        offer_code = re.search(r"CODICE OFFERTA\s+(\S+)", box)
        name = re.search(r"Nome Offerta\s+(.+?)\s+Codice Offerta", "\n".join(layouts[detail:]), re.I)
        if name is None:
            name = re.search(r"(?:Next Energy[^\n]+|Offerta sintetica indicizzata)", box)
        name_text = name[1].strip() if name and name.lastindex else (name[0].strip() if name else "Offerta Sorgenia")
        effective = re.search(r"CONDIZIONI ECONOMICHE\s+(\w+ \d{4})", box)
        starts = None
        if effective and effective[1].split()[0].lower() in MONTHS:
            month, year = effective[1].split()
            starts = date(int(year), MONTHS.index(month.lower()) + 1, 1)
        tariffs = self.offer_tariffs(pages, box_start, box_end)
        formula = re.search(r"^\([^\n]*PUN[^\n]*|^Fee \+ Prezzo PSV|^Formula: (.+)$", box, re.M)
        formula_text = formula[0].removeprefix("Formula: ") if formula else None
        if formula_text and formula_text.endswith("+"):
            following = box[formula.end():].splitlines()
            if following:
                formula_text += " " + following[0]
        summary = []
        for i, page in enumerate(pages[:detail]):
            for kind, pattern in (
                ("energy", rf"di cui spesa per vendita (?:energia elettrica|gas naturale)\s+({NUM})\s+€/\s*{self.unit}"),
                ("network", rf"di cui spesa per la rete e gli oneri generali di sistema\s+({NUM})\s+€/\s*{self.unit}"),
                ("variable_total", rf"{NUM}\s+(?:{self.unit}|smc)\s+({NUM})\s+€/\s*{self.unit}"),
            ):
                match = re.search(pattern, page, re.I)
                if match:
                    summary.append(dict(label="Prezzo medio " + kind, kind=kind, value=decimal(match[1]), unit="EUR/" + self.unit, page=i + 1))
        summary_charges = {}
        annual = None
        for i, page in enumerate(pages[:detail]):
            for category, suffix in (("energy", self.unit), ("energy_fixed", "mese")):
                match = re.search(rf"di cui spesa per vendita (?:energia elettrica|gas naturale)\s+{NUM}\s+€/{suffix}\s+({NUM})\s*€", page, re.I)
                if match:
                    summary_charges[category] = {"amount_cents": cents(match[1]), "source_page": i+1}
            match = re.search(r"PERIODO DA: (\w+) (\d{4}) a (\w+) (\d{4})", page, re.I)
            amount = re.search(rf"SPESA ANNUA:\s+({NUM})", page)
            if match and amount and match[1].lower() in MONTHS and match[3].lower() in MONTHS:
                sm,sy,em,ey = MONTHS.index(match[1].lower())+1,int(match[2]),MONTHS.index(match[3].lower())+1,int(match[4])
                annual = {"start": date(sy,sm,1).isoformat(), "end": date(ey,em,calendar.monthrange(ey,em)[1]).isoformat(),
                          "expense_cents": cents(amount[1]), "source_page": i+1}
        values = dict(number=number, issued=issued, due=due, start=start, end=end, quantity=quantity,
                      service=cents(totals[1]), payable=cents(payable[1]), tv=cents(tv[1]) if tv else None,
                      document_kind="credit_note" if "- credit_note" in header else "correction" if "- correction" in header else "bill",
                      summary_page=summary_page, summary_charges=summary_charges, annual=annual, items=items, vats=vats, meter=meter[1], synthetic=synthetic,
                      offer_code=offer_code[1] if offer_code else None, offer_name=name_text, starts=starts,
                      tariffs=tariffs + summary, formula=formula_text, detail_page=detail + 1, meter_page=meter_page,
                      kind="estimated" if "consumi stimati" in header.lower() else "actual")
        values.update(self.utility_fields(pages, layouts, detail, start, end))
        return ExtractedFields(data=values)

    def offer_tariffs(self, pages, box_start, box_end):
        tariffs = []
        index_label = "PUN Index GME" if self.utility == "electricity" else "PSV"
        current_index = None
        # Native offer components may continue on the following page.
        active, finished, seen = False, False, set()
        for i, page in enumerate(pages):
            for line in page.splitlines():
                if "BOX DELL'OFFERTA" in line:
                    active = True
                if "TIPOLOGIA CLIENTE" in line or "ELEMENTI DI DETTAGLIO DELLA BOLLETTA" in line:
                    finished = True
                if not active or finished:
                    continue
                if line.strip() in ("PUN Index GME", "Indice GO") or "Indice di riferimento PSV" in line:
                    current_index = "PSV" if "PSV" in line else line.strip()
                native = re.search(rf"Valore assunto dall'indice nel periodo di riferimento\s+\S+\s+(?:F0\s+)?({NUM})\s+€/(kWh|Smc)", line)
                if native and current_index:
                    label, value, unit = current_index, native[1], "EUR/" + native[2]
                else:
                    component = re.search(rf"(Corrispettivo capacità|Dispacciamento|Indice GO|Fee|Perdite di Rete|PUN Index GME|PSV):?\s+(?:\S+\s+)?({NUM}|\d+)\s+(€/kWh|€/Smc|EUR/kWh|EUR/Smc|%)", line)
                    if not component:
                        continue
                    label, value, unit = component.groups()
                    unit = unit.replace("€", "EUR")
                if label in seen:
                    continue
                seen.add(label)
                kind = "index" if label == index_label else {"Fee": "fee", "Perdite di Rete": "loss"}.get(label, "offer_component")
                tariffs.append(dict(label=label, value=decimal(value), unit=unit, kind=kind, page=i + 1))
        return tariffs

    def utility_fields(self, pages, layouts, detail, start, end):
        raise NotImplementedError

    def normalize(self, fields, context):
        f, doc = fields.data, context.document
        supply_id = "sorgenia:" + self.utility + ":" + key(f["meter"])
        supply = Supply(id=supply_id, utility=self.utility, label="Luce" if self.utility == "electricity" else "Gas",
                        meter_code=f["meter"], source=context.source(f["meter_page"], self.meter_label))
        contract = None
        if f["starts"] is not None:
            cid = "sorgenia-contract:" + key(supply_id, f["offer_code"], f["starts"])
            contract = Contract(id=cid, supply_id=supply_id, supplier="Sorgenia", name=f["offer_name"],
                                offer_code=f["offer_code"], starts_on=f["starts"],
                                source=context.source(f["summary_page"], "Condizioni economiche / offerta"))
        invoice_id = "sorgenia-invoice:" + key(supply_id, f["number"], doc.sha256)
        periods = []
        for i, (start, end, page) in enumerate(f["periods"]):
            periods.append(Period(id=invoice_id + f":period:{i}", starts_on=start, ends_on=end,
                                  source=context.source(page, "Periodo dei consumi")))
        period_id = periods[0].id if len(periods) == 1 else None
        consumptions = tuple(Consumption(quantity=r["quantity"], unit=self.unit, band=r["band"], kind=f["kind"],
                                        period_id=periods[r["period"]].id if r["period"] is not None else period_id,
                                        source=context.source(r["page"], "Consumi " + r["band"])) for r in f["consumptions"])
        charges, taxes = [], []
        for row in f["items"]:
            source = context.source(row["page"], row["label"])
            unit = row["unit"].removeprefix("euro/")
            unit = {"KWh": "kWh", "smc": "Smc"}.get(unit, unit)
            if row["section"] == "excise":
                taxes.append(Tax(label=row["label"], kind="excise", amount_cents=row["amount"],
                                 rate=row["price"], rate_unit="EUR/" + unit, quantity=row["quantity"],
                                 period_id=period_id, source=source))
            else:
                category = row["section"]
                if "kW/mese" in unit:
                    category = "power_fixed"
                elif "cliente/mese" in unit:
                    category += "_fixed"
                charges.append(Charge(label=row["label"], category=category, amount_cents=row["amount"],
                                      quantity=row["quantity"], unit=unit, unit_price=row["price"],
                                      period_id=period_id, source=source))
        taxes.extend(Tax(label="IVA", kind="vat", rate=row["rate"], rate_unit="%", taxable_cents=row["taxable"],
                         amount_cents=row["amount"], period_id=period_id,
                         source=context.source(row["page"], "IVA / base imponibile")) for row in f["vats"])
        tariffs = tuple(Tariff(label=r["label"], kind=r["kind"], value=r["value"], unit=r["unit"],
                               period_id=period_id, source=context.source(r["page"], "Box offerta / " + r["label"])) for r in f["tariffs"])
        # Absence of a TV row is documented, never inferred from the difference of totals.
        tv = f["tv"] if f["tv"] is not None else 0
        attrs = dict(formula_as_printed=f["formula"], offer_as_printed={"name": f["offer_name"], "code": f["offer_code"]},
                     header_consumption=str(f["quantity"]), summary_charges=f["summary_charges"], supplier_annual_summary=f["annual"], tv_line_present=f["tv"] is not None,
                     meter_readings=f["readings"], **f.get("attributes", {}))
        if f["synthetic"]:
            attrs["synthetic"] = True
        invoice = Invoice(id=invoice_id, supply_id=supply.id, supplier="Sorgenia", number=f["number"],
                          document_id=doc.id, contract_id=contract.id if contract else None,
                          issued_on=f["issued"], due_on=f["due"], kind=f["document_kind"], service_total_cents=f["service"],
                          payable_total_cents=f["payable"], tv_license_cents=tv, periods=tuple(periods),
                          consumptions=consumptions, tariffs=tariffs, charges=tuple(charges), taxes=tuple(taxes), attributes=attrs)
        return NormalizedBatch(document=doc, supplies=(supply,), contracts=(contract,) if contract else (), invoices=(invoice,))


def period_consumptions(pages, detail, start, end, unit):
    rows, periods = [], []
    pattern = re.compile(rf"(\d{{4}}-\d{{2}}-\d{{2}}) / (\d{{4}}-\d{{2}}-\d{{2}}) - (total|F[123]): ({NUM}) {unit}")
    for i, page in enumerate(pages[detail:], detail):
        for match in pattern.finditer(page):
            a, b, band, quantity = match.groups()
            period = (date.fromisoformat(a), date.fromisoformat(b), i + 1)
            if period not in periods:
                periods.append(period)
            rows.append(dict(quantity=decimal(quantity), band=band, page=i + 1, period=periods.index(period)))
    return periods or [(start, end, 1)], rows
