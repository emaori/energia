"""Provider-independent checks. Findings preserve printed facts and unknown effects."""

from dataclasses import dataclass, replace
from decimal import Decimal, ROUND_HALF_UP
import re

from energia.model import Discrepancy, Invoice, Source

D = Decimal
VALIDATOR_VERSION = "1.0.0"


def rounded(value):
    return int(value.quantize(D('1'), rounding=ROUND_HALF_UP))


@dataclass(frozen=True, kw_only=True)
class Finding:
    code: str
    category: str
    message: str
    source: Source
    severity: str = 'warning'
    blocking: bool = False
    details: dict | None = None
    financial_effect_cents: int | None = None


@dataclass(frozen=True, kw_only=True)
class ValidationResult:
    invoice: Invoice
    findings: tuple[Finding, ...]

    @property
    def can_import(self):
        return not any(f.blocking for f in self.findings)

    @property
    def needs_review(self):
        return any(f.severity in ('warning', 'error') for f in self.findings)


def validate_invoice(invoice: Invoice, utility: str) -> ValidationResult:
    if utility not in ('electricity', 'gas'):
        raise ValueError('Unknown utility')
    findings = []
    fallback = invoice.periods[0].source

    def add(code, message, *, source=fallback, category='document_discrepancy', severity='warning', blocking=False, financial_effect_cents=None, **details):
        findings.append(Finding(code=code, category=category, message=message, source=source,
                                severity=severity, blocking=blocking, details=details or None, financial_effect_cents=financial_effect_cents))

    if not invoice.charges:
        add('detail_missing', 'Mancano le righe degli addebiti.', category='missing_data', severity='error', blocking=True)
    if not invoice.consumptions:
        add('consumption_missing', 'Mancano i consumi del periodo.', category='missing_data', severity='error', blocking=True)
    if not invoice.taxes:
        add('taxes_missing', 'Imposte non disponibili; riconciliazione incompleta.', category='missing_data')
    if invoice.charges and invoice.taxes:
        detailed = sum(r.amount_cents for r in (*invoice.charges, *invoice.taxes))
        if detailed != invoice.service_total_cents:
            add('total_mismatch', 'Il totale delle righe e delle imposte differisce dal totale della fornitura.',
                printed_cents=invoice.service_total_cents, detailed_cents=detailed)
    if invoice.payable_total_cents != invoice.service_total_cents + invoice.tv_license_cents:
        add('payable_mismatch', 'Il totale da pagare non coincide con fornitura e canone TV.',
            payable_cents=invoice.payable_total_cents, service_cents=invoice.service_total_cents, tv_cents=invoice.tv_license_cents)
    summary = invoice.attributes.get('summary_charges', {})
    if 'energy' in summary and 'energy_fixed' in summary:
        variable = sum(r.amount_cents for r in invoice.charges if r.category=='energy')
        fixed = sum(r.amount_cents for r in invoice.charges if r.category=='energy_fixed')
        sv,sf = summary['energy']['amount_cents'],summary['energy_fixed']['amount_cents']
        if (sv,sf)!=(variable,fixed):
            balanced = sv+sf==variable+fixed
            add('cost_allocation', 'Riepilogo e dettaglio ripartiscono diversamente le quote di vendita.',
                source=replace(fallback,page=summary['energy']['source_page'],locator='Scontrino / quote vendita'),
                severity='info' if balanced else 'warning', financial_effect_cents=0 if balanced else None,
                summary_variable_cents=sv, summary_fixed_cents=sf, detail_variable_cents=variable, detail_fixed_cents=fixed)
    for i, row in enumerate(invoice.charges):
        if row.quantity is None or row.unit_price is None:
            add('charge_terms_missing', 'Quantità o prezzo unitario non disponibili.', source=row.source,
                category='missing_data', severity='info', row=i)
        elif abs(rounded(row.quantity * row.unit_price * 100) - row.amount_cents) > 1:
            add('charge_amount_mismatch', 'Quantità e prezzo stampati non riconciliano l’importo della riga.',
                source=row.source, row=i, printed_cents=row.amount_cents,
                calculated_cents=rounded(row.quantity * row.unit_price * 100))
    for i, tax in enumerate(invoice.taxes):
        expected = None
        if tax.kind == 'vat' and tax.rate is not None and tax.taxable_cents is not None:
            expected = rounded(D(tax.taxable_cents) * tax.rate / 100)
        elif tax.kind == 'excise' and tax.rate is not None and tax.quantity is not None:
            expected = rounded(tax.quantity * tax.rate * 100)
        elif tax.kind in ('vat', 'excise'):
            add('tax_terms_missing', 'Base o aliquota non disponibili per verificare l’imposta.', source=tax.source,
                category='missing_data', severity='info', row=i)
        if expected is not None and abs(expected - tax.amount_cents) > 1:
            add('tax_amount_mismatch', 'L’aliquota e la base stampate non riconciliano l’imposta.', source=tax.source,
                row=i, printed_cents=tax.amount_cents, calculated_cents=expected)
    ordered = sorted(invoice.periods, key=lambda p:p.starts_on)
    if any(b.starts_on <= a.ends_on for a,b in zip(ordered, ordered[1:])):
        add('period_overlap', 'I periodi della fattura si sovrappongono.')
    for period in invoice.periods:
        rows = [r for r in invoice.consumptions if r.period_id in (period.id, None)]
        totals = [r.quantity for r in rows if r.band == 'total']
        bands = [r for r in rows if r.band in ('F1','F2','F3')]
        if utility == 'electricity' and bands and totals:
            if sum((r.quantity for r in bands), D(0)) != sum(totals, D(0)):
                add('bands_mismatch', 'La somma delle fasce non coincide con il consumo totale.', source=period.source)
    totals = [r.quantity for r in invoice.consumptions if r.band == 'total']
    if 'header_consumption' in invoice.attributes and totals:
        if sum(totals, D(0)) != D(invoice.attributes['header_consumption']):
            add('consumption_mismatch', 'I consumi di dettaglio differiscono dal riepilogo.')
    readings = invoice.attributes.get('meter_readings', [])
    if utility == 'gas':
        if any(D(b['mc_as_printed']) < D(a['mc_as_printed']) for a,b in zip(readings,readings[1:])):
            add('meter_numbering_change', 'Le letture diminuiscono: conservati i segmenti senza dedurre consumi negativi.', severity='info',
                source=replace(fallback, page=readings[0].get('source_page', fallback.page), locator='Letture del contatore'))
        conversion = invoice.attributes.get('gas_conversion')
        if conversion:
            value = D(conversion['metered_mc']) * D(conversion['coefficient_c'])
            printed = D(conversion['billed_smc'])
            tolerance = D(1).scaleb(printed.as_tuple().exponent) / 2
            if abs(value-printed) > tolerance:
                add('conversion_mismatch', 'La conversione mc × C differisce dagli Smc stampati.',
                    calculated_smc=str(value), printed_smc=str(printed))
        elif 'gas_conversion' in invoice.attributes:
            add('conversion_missing', 'Conversione mc/Smc non disponibile.', category='missing_data', severity='info')
    index_invalid = _check_formula(invoice, utility, add)
    return _result(invoice, findings, index_invalid)


def _result(invoice, findings, index_invalid=False):
    existing = tuple(d for d in invoice.discrepancies if not d.code.startswith('validation:'))
    discrepancies = tuple(Discrepancy(code='validation:' + f.code, title=f.message, description=f.message,
                                     source=f.source, severity=f.severity, financial_effect_cents=f.financial_effect_cents,
                                     status='verified_no_total_impact' if f.financial_effect_cents==0 else 'to_clarify',
                                     details={'category':f.category, 'validator_version':VALIDATOR_VERSION, **(f.details or {})}) for f in findings)
    tariffs = tuple(replace(t, is_validated=False) if index_invalid and t.kind == 'index' else t for t in invoice.tariffs)
    return ValidationResult(invoice=replace(invoice, discrepancies=existing + discrepancies, tariffs=tariffs), findings=tuple(findings))


def validate_archive(invoices, utilities):
    """Re-evaluate rolling supplier summaries only when their full window is covered."""
    from datetime import date
    from energia.coverage import coverage
    rows=tuple(invoices)
    results=[]
    for row in rows:
        result=validate_invoice(row,utilities[row.supply_id])
        annual=row.attributes.get('supplier_annual_summary')
        if annual and row.status=='active':
            start,end=date.fromisoformat(annual['start']),date.fromisoformat(annual['end'])
            matching=[r for r in rows if r.status=='active' and r.supply_id==row.supply_id
                      and all(p.starts_on>=start and p.ends_on<=end for p in r.periods)]
            if coverage(matching,start,end).complete:
                total=sum(r.service_total_cents for r in matching)
                if total!=annual['expense_cents']:
                    source=replace(row.periods[0].source,page=annual['source_page'],locator='Riepilogo annuo del fornitore')
                    finding=Finding(code='annual_summary_mismatch',category='document_discrepancy',
                                    message='La spesa annua del fornitore differisce dalle fatture sullo stesso periodo.',
                                    source=source,details={'invoices_cents':total,'supplier_cents':annual['expense_cents'],
                                                           'start':annual['start'],'end':annual['end']})
                    result=_result(result.invoice,(*result.findings,finding))
        results.append(result)
    return tuple(results)


def _check_formula(invoice, utility, add):
    formula = invoice.attributes.get('formula_as_printed')
    index = next((t for t in invoice.tariffs if t.kind=='index' and t.value is not None), None)
    fee = next((t for t in invoice.tariffs if t.kind=='fee' and t.value is not None), None)
    if not formula or index is None or fee is None:
        add('formula_missing', 'Formula o componenti non disponibili per la verifica.', category='missing_data', severity='info')
        return False
    # Evaluate only the known vocabulary, never arbitrary expressions from PDFs.
    remaining = formula
    for token in ('PUN Index GME','PUN','Prezzo PSV','PSV','Perdite di Rete','perdite','Dispacciamento','Indice GO','Corrispettivo capacità','Fee'):
        remaining = remaining.replace(token,'')
    if re.sub(r'[\s()+*1]','',remaining) or len(invoice.periods) != 1:
        add('formula_not_comparable', 'Formula non valutabile automaticamente per questo periodo.', category='missing_data', severity='info')
        return False
    unit = 'kWh' if utility=='electricity' else 'Smc'
    rows = [r for r in invoice.charges if r.category=='energy' and r.unit==unit and r.unit_price is not None]
    if not rows or len({r.quantity for r in rows}) != 1:
        add('formula_not_comparable', 'Righe di vendita non confrontabili con una singola formula.', category='missing_data', severity='info')
        return False
    if utility=='gas' and len(rows)!=1:
        return False
    components = [t for t in invoice.tariffs if t.kind in ('fee','offer_component','loss') and t.value is not None]
    expected = index.value
    for component in components:
        if component.kind=='loss' and component.unit=='%':
            expected += index.value * component.value / 100
        else:
            expected += component.value
    applied = sum((r.unit_price for r in rows), D(0))
    # Each rounded printed component contributes its own half-step uncertainty.
    tolerance = sum((D(1).scaleb(t.value.as_tuple().exponent)/2 * (abs(index.value)/100 if t.unit=='%' else 1)
                     for t in (index,*components)), D('0.00000005'))
    if abs(expected-applied) > tolerance:
        add('offer_formula_mismatch', 'Indice e componenti del box non coincidono con il prezzo fatturato.',
            source=index.source, box_value=str(expected), applied_value=str(applied), tolerance=str(tolerance))
        return True
    return False
