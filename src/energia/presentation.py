"""Provider-independent presentation of preserved discrepancy evidence."""

from decimal import Decimal
from energia.analytics import pdf_url
from energia.serialization import primitive


LABELS = {
    'summary_variable_cents':'Quota variabile nel riepilogo','summary_fixed_cents':'Quota fissa nel riepilogo',
    'detail_variable_cents':'Quota variabile nel dettaglio','detail_fixed_cents':'Quota fissa nel dettaglio',
    'printed_cents':'Importo stampato','detailed_cents':'Totale delle righe di dettaglio',
    'calculated_cents':'Importo calcolato dalle righe','payable_cents':'Totale da pagare',
    'service_cents':'Totale fornitura','tv_cents':'Canone TV','invoices_cents':'Somma delle fatture',
    'supplier_cents':'Riepilogo annuo del fornitore','box_value':'Prezzo secondo il box',
    'applied_value':'Prezzo applicato','printed_index':'Indice stampato','printed_fee':'Fee stampata',
    'applied_sale':'Prezzo di vendita fatturato','calculated_smc':'Smc da conversione','printed_smc':'Smc stampati',
}


def discrepancy_view(discrepancy, invoice, utility, invoices, documents):
    value=primitive(discrepancy)
    legacy=value['details'].get('legacy',{})
    if not isinstance(legacy,dict):legacy={}
    details=value['details']
    category=legacy.get('category') or details.get('category') or 'other'
    if discrepancy.code.endswith('cost_allocation'):category='cost_allocation'
    elif discrepancy.code.endswith('annual_summary_mismatch'):category='annual_summary'
    elif discrepancy.code.endswith('offer_formula_mismatch') or 'box_mismatch' in discrepancy.code:category='tariff_representation'
    comparisons=legacy.get('comparisons',[])
    if not isinstance(comparisons,list):comparisons=[]
    comparisons=[c for c in comparisons if isinstance(c,dict) and 'label' in c]
    difference=legacy.get('difference')
    if not isinstance(difference,dict):difference=None
    if not comparisons:
        comparisons=[{'label':label,'value':details[key],
                      'unit':'EUR_cent' if key.endswith('_cents') else 'Smc' if key.endswith('_smc') else 'EUR/kWh' if utility=='electricity' else 'EUR/Smc'}
                     for key,label in LABELS.items() if key in details]
        for left,right in (('detail_fixed_cents','summary_fixed_cents'),('detailed_cents','printed_cents'),
                           ('calculated_cents','printed_cents'),('invoices_cents','supplier_cents'),
                           ('box_value','applied_value'),('calculated_smc','printed_smc')):
            if left in details and right in details:
                delta=Decimal(str(details[left]))-Decimal(str(details[right]))
                difference={'value':int(delta) if left.endswith('_cents') else str(delta),
                            'unit':'EUR_cent' if left.endswith('_cents') else 'Smc' if left.endswith('_smc') else 'EUR/kWh' if utility=='electricity' else 'EUR/Smc'}
                break
    by_path={}
    by_document={}
    for row in invoices:
        doc=documents.get(row.document_id)
        if doc:
            by_path[doc.path]=row
            old_path=row.attributes.get('legacy_record',{}).get('source',{}).get('pdf_path')
            if old_path:by_path[old_path]=row
            by_document[row.document_id]=row
    sources=[]
    def add_source(row,pages):
        doc=documents.get(row.document_id)
        if not doc:return
        if not isinstance(pages,(list,tuple)):return
        for page in pages:
            if type(page) is int and page>=1 and (doc.page_count is None or page<=doc.page_count):
                item={'invoice_id':row.id,'page':page,'pdf_url':pdf_url(row.id)+'#page='+str(page)}
                if item not in sources:sources.append(item)
    legacy_sources=legacy.get('sources')
    if not isinstance(legacy_sources,list):legacy_sources=[]
    for source in legacy_sources:
        if not isinstance(source,dict):continue
        row=by_path.get(source.get('pdf_path'))
        if row:add_source(row,source.get('pages',[]))
    row=by_document.get(discrepancy.source.document_id)
    if row:add_source(row,[discrepancy.source.page])
    resolution=legacy.get('resolution')
    resolution_note=resolution.get('note') if isinstance(resolution,dict) else None
    return {**value,'invoice_id':invoice.id,'utility':utility,'month':max(p.ends_on.strftime('%Y-%m') for p in invoice.periods),
            'pdf_url':pdf_url(invoice.id),'category':category,'comparisons':comparisons,'difference':difference,
            'display_rule':legacy.get('display_rule') or ('La ripartizione delle quote differisce, ma il totale fatturato risulta invariato.' if discrepancy.financial_effect_cents==0 else 'La differenza rilevata non dimostra da sola un sovrapprezzo addebitato. Verificare i valori sul PDF originale.'),
            'resolution_note':resolution_note,'pdf_sources':sources}
