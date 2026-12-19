"""Shared Acinque bill format: Scontrino, Box offerta, Imposte and meter readings."""

import calendar
from datetime import date, datetime
from decimal import Decimal
from hashlib import sha256
import re
import unicodedata

from energia.model import Charge, Consumption, Contract, Invoice, Period, Supply, Tariff, Tax
from energia.parsers.base import Detection, ExtractedFields, NormalizedBatch, ParseError

NUM = r"-?[\d.]+,\d+"
QTY = r"-?[\d.]+(?:,\d+)?"
AMOUNT = r"-?[\d.,]+-?"
MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()


def clean(text):
    return unicodedata.normalize("NFKC", text).replace("’", "'").replace("–", "-")


def decimal(text):
    return Decimal(text.replace(".", "").replace(",", "."))


def signed(text):
    text = text.strip()
    negative = text.endswith("-")
    if negative:
        text = text[:-1]
    value = decimal(text)
    return -value if negative else value


def cents(text):
    value = signed(text) * 100
    if value != value.to_integral_value():
        raise ParseError("extraction_error", "Printed amount is not an exact number of cents")
    return int(value)


def month_number(name):
    if name.lower() not in MONTHS:
        raise ParseError("unsupported_format", "Unsupported Italian month name")
    return MONTHS.index(name.lower()) + 1


def italian_day(day_text, month_text, year_text):
    return date(int(year_text), month_number(month_text), int(day_text))


def slash_day(text):
    return datetime.strptime(text, "%d/%m/%Y").date()


def required(pattern, text, *, flags=0):
    match = re.search(pattern, text, flags)
    if match is None:
        raise ParseError("missing_details", "Required Acinque field is missing")
    return match


def key(*values):
    return sha256("\0".join(str(v) for v in values).encode()).hexdigest()


def first_amount_after(lines, start, label):
    """First 'number €' line at or after start, used for multiline blocks."""
    for line in lines[start:]:
        match = re.match(rf"^({AMOUNT})\s*€$", line.strip())
        if match:
            return cents(match[1])
    raise ParseError("missing_details", "Required Acinque amount is missing after " + label)


class AcinqueParser:
    version = "1.0.0"
    utility: str
    unit: str
    meter_label: str
    marker: str

    def detect(self, pdf):
        text = clean("\n".join(pdf.pages)).lower()
        if "acinque" not in text or self.marker not in text:
            return Detection(status="no_match")
        complete = ("scontrino dell'energia" in text and "totale bolletta" in text
                    and self.meter_label.lower() in text)
        return Detection(status="match" if complete else "missing_details")

    def extract(self, pdf):
        pages, layouts = tuple(map(clean, pdf.pages)), tuple(map(clean, pdf.layout_pages))
        text = "\n".join(pages)
        # Newer bills prepend regulatory notices; the front page holds the bill number.
        front = next((i for i, p in enumerate(pages) if re.search(r"Bolletta n\.\s*[A-Z0-9]+", p)), None)
        if front is None:
            raise ParseError("missing_details", "Bill front page is missing")
        header = pages[front]
        scontrino = next((i for i, p in enumerate(pages) if "Scontrino dell'Energia" in p), None)
        if scontrino is None:
            raise ParseError("missing_details", "Energy receipt is missing")
        number = required(r"Bolletta n\.\s*([A-Z0-9]+)", header)[1]
        issued = italian_day(*required(r"del\s+(\d{1,2})\s+([a-zà-ù']+)\s+(\d{4})", header, flags=re.I).groups()[0:3])
        due = italian_day(*required(r"Entro il\s+(\d{1,2})\s+([a-zà-ù']+)\s+(\d{4})", header, flags=re.I).groups()[0:3])
        period = required(r"PERIODO\s+dal\s+(\d{1,2})\s+([a-zà-ù']+)\s+(\d{4})\s+al\s+(\d{1,2})\s+([a-zà-ù']+)\s+(\d{4})", text, flags=re.I)
        start = italian_day(*period.groups()[0:3])
        end = italian_day(*period.groups()[3:6])
        quantity = decimal(required(rf"Consumo totale fatturato del periodo\s+({QTY})\s+{self.unit}", text, flags=re.I)[1])
        estimated = decimal(required(rf"di cui consumi stimati\s+({QTY})\s+{self.unit}", text, flags=re.I)[1])
        service = cents(required(rf"Totale bolletta\s+({AMOUNT})\s*€", text)[1])
        payable = cents(required(rf"Totale da pagare\s+({AMOUNT})\s*€", text)[1])
        tv_match = re.search(r"Canone di abbonamento alla televisione per uso privato\s+(" + AMOUNT + r")\s*€", text)
        tv = cents(tv_match[1]) if tv_match else None
        charges = self.scontrino_charges(pages, scontrino)
        taxes, fuori_campo, oneri = self.imposte(pages)
        offer = self.offerta(text)
        annual = self.annuale(text)
        meter_page = next(i + 1 for i, p in enumerate(pages) if re.search(rf"\b{self.meter_label}\s*\(", p))
        meter = required(rf"{self.meter_label} \(punto di riconsegna\)\s+([A-Z0-9]+)", text)[1]
        values = dict(number=number, issued=issued, due=due, start=start, end=end, quantity=quantity,
                      kind="estimated" if estimated > 0 else "actual",
                      document_kind="credit_note" if "NOTA DI CREDITO" in text else "bill",
                      service=service, payable=payable, tv=tv, charges=charges, taxes=taxes,
                      fuori_campo=fuori_campo, oneri=oneri, meter=meter,
                      summary_page=next(i + 1 for i, p in enumerate(pages) if "Totale bolletta" in p),
                      scontrino_page=scontrino + 1, meter_page=meter_page, **offer, **annual)
        values.update(self.utility_fields(pages, layouts, start, end))
        return ExtractedFields(data=values)

    def scontrino_charges(self, pages, first):
        """Variable, fixed and power rows plus other items, as printed."""
        rows = []
        for page_number, page in enumerate(pages[first:], first + 1):
            for line in page.splitlines():
                line = re.sub(r"\s+", " ", line).strip()
                if line.startswith(("Accise (", "Add. Regionale")):
                    continue
                match = re.match(rf"^({QTY})\s+{self.unit}\s+({QTY})\s+€/{self.unit}\s+({AMOUNT})\s*€$", line)
                if match:
                    qty, avg, amount = match.groups()
                    rows.append(dict(label="Quota consumi", kind="qty", quantity=decimal(qty),
                                     price=decimal(avg), amount=cents(amount), page=page_number))
                    continue
                match = re.match(r"di cui spesa per la vendita (?:energia elettrica|di gas naturale)\s+"
                                 rf"({QTY})\s+€/{self.unit}\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Vendita (quota consumi)", kind="energy", quantity=None,
                                     price=decimal(match[1]), amount=cents(match[2]), page=page_number))
                    continue
                match = re.match(r"di cui spesa per la rete e gli oneri generali di sistema\s+"
                                 rf"({QTY})\s+€/{self.unit}\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Rete e oneri (quota consumi)", kind="network", quantity=None,
                                     price=decimal(match[1]), amount=cents(match[2]), page=page_number))
                    continue
                match = re.match(rf"^(\d+)\s+mes[ei]?\s+({QTY})\s+€/mese\s+({AMOUNT})\s*€$", line)
                if match:
                    months, price, amount = match.groups()
                    rows.append(dict(label="Quota fissa", kind="qty", quantity=Decimal(months),
                                     price=decimal(price), unit="mese", amount=cents(amount), page=page_number))
                    continue
                match = re.match(r"di cui spesa per la vendita (?:energia elettrica|di gas naturale)\s+"
                                 rf"({QTY})\s+€/mese\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Vendita (quota fissa)", kind="energy_fixed", quantity=None,
                                     price=decimal(match[1]), unit="mese", amount=cents(match[2]), page=page_number))
                    continue
                match = re.match(r"di cui spesa per la rete e gli oneri generali di sistema\s+"
                                 rf"({QTY})\s+€/mese\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Rete e oneri (quota fissa)", kind="network_fixed", quantity=None,
                                     price=decimal(match[1]), unit="mese", amount=cents(match[2]), page=page_number))
                    continue
                match = re.match(r"di cui spesa per la rete e gli oneri generali di sistema\s+"
                                 rf"({QTY})\s+€/kW\s+({QTY})\s+kW\s*-\s*(\d+)\s+mes[ei]?\s+({AMOUNT})\s*€$", line)
                if match:
                    price, power, months, amount = match.groups()
                    rows.append(dict(label="Rete e oneri (quota potenza)", kind="power_fixed",
                                     quantity=decimal(power), unit="kW", price=decimal(price),
                                     amount=cents(amount), page=page_number,
                                     note=months + " mesi"))
                    continue
                if re.search(r"€/(kWh|Smc|mese|kW)", line):
                    raise ParseError("extraction_error", "A receipt row could not be read completely")
                match = re.match(rf"^Altre partite\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Altre partite", kind="total", quantity=None,
                                     price=None, amount=cents(match[1]), page=page_number))
                    continue
                match = re.match(rf"^Totale ricalcoli\s+({AMOUNT})\s*€$", line)
                if match and rows and (rows[-1]["kind"] in ("total", "other")
                                       or rows[-1]["label"] == "Altre partite"):
                    rows.append(dict(label="Totale ricalcoli", kind="other", quantity=None,
                                     price=None, amount=cents(match[1]), page=page_number))
                    continue
                others_done = any(r["kind"] == "vat_check" for r in rows)
                match = re.match(rf"^Accise e IVA\s+({AMOUNT})\s*€$", line)
                if match:
                    rows.append(dict(label="Accise e IVA", kind="vat_check", quantity=None,
                                     price=None, amount=cents(match[1]), page=page_number))
                    continue
                match = re.match(rf"^([A-Za-zÀ-Ùà-ù][A-Za-zÀ-Ùà-ù .'/()0-9-]*?)\s+({AMOUNT})\s*€$", line)
                if match and rows and rows[-1]["label"] in ("Altre partite",) + tuple(
                        r["label"] for r in rows if r["kind"] == "other") and not others_done:
                    rows.append(dict(label=match[1].strip().capitalize(), kind="other", quantity=None,
                                     price=None, amount=cents(match[2]), page=page_number))
                    continue
        charges = [r for r in rows if r["kind"] not in ("qty", "total", "vat_check")]
        if not charges:
            raise ParseError("missing_details", "Receipt rows are missing")
        return charges

    def imposte(self, pages):
        """VAT tiers, tiered excise, regional surcharge and advance detractions."""
        taxes, fuori_campo, oneri = [], [], {}
        info = next((i for i, p in enumerate(pages) if "Elementi Informativi Essenziali" in p), None)
        if info is None:
            raise ParseError("missing_details", "Essential information section is missing")
        vat_done, section = False, None
        for page_number, page in enumerate(pages[info:], info + 1):
            lines = [re.sub(r"\s+", " ", ln).strip() for ln in page.splitlines()]
            for index, line in enumerate(lines):
                match = re.match(rf"^Aliquota al\s+([\d,]+)%\s+({AMOUNT})\s+€\s+({AMOUNT})\s+€$", line)
                if match:
                    rate, taxable, amount = match.groups()
                    taxes.append(dict(label="IVA " + rate + "%", kind="vat", rate=decimal(rate),
                                      taxable=cents(taxable), amount=cents(amount), page=page_number))
                    vat_done, section = True, None
                    continue
                match = re.match(rf"^(F\.C\..*?)\s+({AMOUNT})\s+€\s+({AMOUNT})\s+€$", line)
                if match and vat_done:
                    label, amount, iva = match.groups()
                    fuori_campo.append(dict(label=label.strip(), amount_cents=cents(amount),
                                            iva_cents=cents(iva), source_page=page_number))
                    continue
                if line.startswith("Accise ("):
                    section = "accise"
                    continue
                if line.startswith("Add. Regionale"):
                    section = "addizionale"
                    continue
                if line.startswith("Detrazione Acconti"):
                    section = "detrazione"
                    continue
                if line.startswith(("Oneri Generali", "Ricalcoli", "Caratteristiche",
                                    "Dati relativi", "Motivo Ricalcolo")) or re.match(
                                        rf"^Totale complessivo\s+({AMOUNT})\s*€$", line):
                    section = None
                if section in ("accise", "addizionale"):
                    match = re.match(rf"^({QTY})\s+({QTY})\s+({AMOUNT})\s*€$", line)
                    if match:
                        qty, rate, amount = match.groups()
                        label = "Accise uso domestico" if section == "accise" else "Addizionale regionale"
                        taxes.append(dict(label=label, kind="excise", rate=decimal(rate),
                                          quantity=decimal(qty), amount=cents(amount), page=page_number))
                        continue
                elif section == "detrazione":
                    match = re.match(rf"^Imposte di consumo\s+({AMOUNT})\s*€$", line)
                    if match:
                        taxes.append(dict(label="Detrazione acconti", kind="other",
                                          amount=cents(match[1]), page=page_number))
                        continue
                match = re.match(r"Componente ASOS", line)
                if match:
                    oneri["asos_cents"] = first_amount_after(lines, index, "ASOS")
                elif line.startswith("Componente ARIM"):
                    tail = re.search(rf"({AMOUNT})\s*€$", line)
                    oneri["arim_cents"] = cents(tail[1]) if tail else first_amount_after(lines, index, "ARIM")
                match = re.match(rf"^Totale complessivo\s+({AMOUNT})\s*€$", line)
                if match:
                    oneri["totale_cents"] = cents(match[1])
        if not taxes:
            raise ParseError("missing_details", "Tax rows are missing")
        return taxes, fuori_campo, oneri

    def offerta(self, text):
        """Offer box: contract dates, index values, formula and components."""
        box = text[text.find("Box dell'Offerta"):]
        if "TIPOLOGIA CLIENTE" in box:
            box = box[:box.find("TIPOLOGIA CLIENTE")]

        def field(label):
            match = re.search(rf"{label}:([\s\S]+)", box)
            if match is None:
                raise ParseError("missing_details", "Offer field is missing: " + label)
            following = [ln.strip() for ln in match[1].splitlines() if ln.strip()]
            if not following:
                raise ParseError("missing_details", "Offer field is missing: " + label)
            return following[0]

        name, code = field("Nome dell'offerta commerciale"), field("Codice offerta")
        price_type = {"PREZZO VARIABILE": "indexed", "PREZZO FISSO": "fixed"}.get(
            field("Tipologia di offerta").upper(), "unknown")
        starts = slash_day(field("Data di applicazione delle condizioni economiche"))
        ends_raw = field("Data di scadenza delle condizioni economiche")
        ends = None if ends_raw.lower().startswith("indeterminata") else slash_day(ends_raw)
        total = cents(required(rf"Totale spesa dovuta per l'offerta:\s*({AMOUNT})\s*€", box)[1])
        index_name = field("Indice di riferimento")
        index_values = [(slash_day(a), slash_day(b), decimal(v), u)
                        for a, b, v, u in re.findall(
                            r"(\d{2}/\d{2}/\d{4})\s*-\s*(\d{2}/\d{2}/\d{4})\s*-.*?([\d.,]+)\s+EURO/(KWH|MC|SMC|SMc)",
                            box, flags=re.I)]
        formula_lines = []
        formula_at = box.find("Formula calcolo prezzo")
        if formula_at >= 0:
            for line in box[formula_at:].splitlines()[1:]:
                line = line.strip()
                if not line or ":" in line or line.startswith("Valori assunti"):
                    break
                formula_lines.append(line)
        formula = " ".join(formula_lines) or None
        components = []
        comp_at = box.find("Valori assunti dalle componenti della formula")
        if comp_at >= 0:
            block = re.sub(r"\s+", " ", box[comp_at:])
            for label, value, unit in re.findall(r"([A-ZÀ-Ù][A-ZÀ-Ù /()α.\-]*?)\s+([\d.,]+)\s+EURO/(KWH|MC|SMC|SMc)", block):
                label = label.strip()
                if label.startswith("Valori assunti"):
                    continue
                components.append(dict(label=label, value=decimal(value),
                                       unit="EUR/" + ({"MC": "Smc", "SMC": "Smc", "KWH": "kWh"}.get(unit.upper(), unit))))
        return dict(offer_name=name, offer_code=code, price_type=price_type, starts=starts,
                    ends=ends, offer_total_cents=total, index_name=index_name,
                    index_values=[dict(start=a.isoformat(), end=b.isoformat(),
                                       value=str(v), unit=u) for a, b, v, u in index_values],
                    formula=formula, components=components)

    def annuale(self, text):
        """Annual expense and consumption printed in the historical section."""
        annual = {}
        expense = re.search(rf"Spesa annua sostenuta\s+({AMOUNT})\s*€\s*determinat[oa] dal\s+(.+?)\s+"
                            r"al\s+(\d{2}/\d{2}/\d{4}|\d{1,2}\s+[a-zà-ù']+\s+\d{4})", text, flags=re.I)
        if expense:
            annual["annual_expense"] = dict(amount_cents=cents(expense[1]),
                                            start=" ".join(expense[2].split()),
                                            end=" ".join(expense[3].split()))
        consumption = re.search(rf"Consumo annuo\s+({QTY})\s*(kWh|Smc)", text, flags=re.I)
        if consumption:
            annual["annual_consumption"] = dict(quantity=str(decimal(consumption[1])), unit=consumption[2])
        return annual

    def utility_fields(self, pages, layouts, start, end):
        raise NotImplementedError

    def normalize(self, fields, context):
        f, doc = fields.data, context.document
        supply_id = "acinque:" + self.utility + ":" + key(f["meter"])
        supply = Supply(id=supply_id, utility=self.utility, label="Luce" if self.utility == "electricity" else "Gas",
                        meter_code=f["meter"], source=context.source(f["meter_page"], self.meter_label))
        contract = None
        if f["starts"] is not None:
            cid = "acinque-contract:" + key(supply_id, f["offer_code"], f["starts"])
            contract = Contract(id=cid, supply_id=supply_id, supplier="Acinque", name=f["offer_name"],
                                offer_code=f["offer_code"], starts_on=f["starts"], ends_on=f["ends"],
                                price_type=f["price_type"],
                                source=context.source(f["summary_page"], "Condizioni economiche / offerta"))
        invoice_id = "acinque-invoice:" + key(supply_id, f["number"], doc.sha256)
        periods = []
        for i, (start, end, page) in enumerate(f["periods"]):
            periods.append(Period(id=invoice_id + f":period:{i}", starts_on=start, ends_on=end,
                                  source=context.source(page, "Periodo dei consumi")))
        period_id = periods[0].id if len(periods) == 1 else None
        consumptions = tuple(Consumption(quantity=r["quantity"], unit=self.unit, band=r["band"], kind=f["kind"],
                                         period_id=periods[r["period"]].id if r["period"] is not None else period_id,
                                         source=context.source(r["page"], "Consumi " + r["band"]))
                             for r in f["consumptions"])
        charges = tuple(Charge(label=r["label"], category=r["kind"] if r["kind"] in (
            "energy", "network", "energy_fixed", "network_fixed", "power_fixed") else "other",
            amount_cents=r["amount"], quantity=r.get("quantity"), unit=r.get("unit"),
            unit_price=r.get("price"), period_id=period_id,
            source=context.source(r["page"], r["label"])) for r in f["charges"])
        taxes = tuple(Tax(label=r["label"], kind=r["kind"], amount_cents=r["amount"],
                          rate=r.get("rate"), rate_unit="%" if r["kind"] == "vat" else "EUR/" + self.unit,
                          taxable_cents=r.get("taxable"), quantity=r.get("quantity"), period_id=period_id,
                          source=context.source(r["page"], r["label"])) for r in f["taxes"])
        tariffs = []
        if f["index_values"]:
            last = f["index_values"][-1]
            label = "PUN" if "PUN" in f["index_name"].upper() else ("PSV" if "PSV" in f["index_name"].upper() else f["index_name"])
            tariffs.append(Tariff(label=label, kind="index", value=Decimal(last["value"]),
                                  unit="EUR/" + self.unit, period_id=period_id,
                                  source=context.source(f["summary_page"], "Box offerta / " + label)))
        for component in f["components"]:
            kind = "fee" if "SPREAD" in component["label"] else "offer_component"
            tariffs.append(Tariff(label=component["label"].capitalize(), kind=kind, value=component["value"],
                                  unit=component["unit"], period_id=period_id,
                                  source=context.source(f["summary_page"], "Box offerta / componenti")))
        tv = f["tv"] if f["tv"] is not None else 0
        detail_total = sum((r["quantity"] for r in f["consumptions"] if r["band"] == "total"), Decimal("0"))
        attrs = dict(formula_as_printed=f["formula"], index_as_printed=f["index_name"],
                      **({"header_consumption": str(f["quantity"])} if f["quantity"] == detail_total else {}),
                      index_values=f["index_values"], offer_components=f["components"],
                      offer_as_printed={"name": f["offer_name"], "code": f["offer_code"],
                                        "total_cents": f["offer_total_cents"]},
                      fuori_campo_iva=f["fuori_campo"],
                      oneri_sistema=f["oneri"], meter_readings=f["readings"], tv_line_present=f["tv"] is not None,
                      annual_summary={k: v for k, v in f.items() if k.startswith("annual_")},
                      **f.get("attributes", {}))
        invoice = Invoice(id=invoice_id, supply_id=supply.id, supplier="Acinque", number=f["number"],
                          document_id=doc.id, contract_id=contract.id if contract else None,
                          issued_on=f["issued"], due_on=f["due"], kind=f["document_kind"],
                          service_total_cents=f["service"], payable_total_cents=f["payable"],
                          tv_license_cents=tv, periods=tuple(periods), consumptions=consumptions,
                          tariffs=tuple(tariffs), charges=charges, taxes=taxes, attributes=attrs)
        return NormalizedBatch(document=doc, supplies=(supply,), contracts=(contract,) if contract else (),
                               invoices=(invoice,))
