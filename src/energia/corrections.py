"""Explicit, audited corrections to extracted values; the PDF remains immutable."""

from dataclasses import replace
from datetime import date,datetime,timezone
from decimal import Decimal
import re

from energia.importer import ImportError
from energia.model import Source
from energia.serialization import primitive

FIELDS={'issued_on','due_on','number','service_total_cents','payable_total_cents','tv_license_cents'}
COLLECTIONS={'periods':{'starts_on','ends_on'},'consumptions':{'quantity','kind'},
             'tariffs':{'value','is_validated'},'charges':{'amount_cents','quantity','unit_price'},
             'taxes':{'amount_cents','rate','taxable_cents','quantity'}}


def correct_invoice(invoice,change,document):
    if set(change)-{'invoice_id','field','value','reason','page'}:
        raise ImportError('invalid_correction','Campo di correzione non supportato.')
    field=change.get('field');reason=change.get('reason')
    if not isinstance(reason,str) or not reason.strip() or len(reason)>1000:
        raise ImportError('invalid_correction','Indica una motivazione entro 1000 caratteri.')
    if not isinstance(field,str):raise ImportError('invalid_correction','Campo non valido.')
    match=re.fullmatch(r'(periods|consumptions|tariffs|charges|taxes)\.(\d+)\.([a-z_]+)',field)
    row=None
    if match:
        collection,index,name=match.groups();index=int(index)
        rows=getattr(invoice,collection)
        if name not in COLLECTIONS[collection] or index>=len(rows):
            raise ImportError('invalid_correction','Campo o riga non disponibile.')
        row=rows[index];old=getattr(row,name);origin=row.source
    elif field in FIELDS:
        name=field;old=getattr(invoice,name);origin=invoice.periods[0].source
    else:raise ImportError('invalid_correction','Questo campo non è modificabile.')
    value=change.get('value')
    try:
        if name.endswith('_cents'):
            if type(value) is not int:raise ValueError('Integer cents required')
        elif name.endswith('_on'):
            if not isinstance(value,str):raise ValueError('Date required')
            value=date.fromisoformat(value)
        elif name=='is_validated':
            if type(value) is not bool:raise ValueError('Boolean required')
        elif name in ('quantity','unit_price','value','rate'):
            if not isinstance(value,str):raise ValueError('Exact decimal string required')
            value=Decimal(value)
            if not value.is_finite():raise ValueError('Finite value required')
        elif not isinstance(value,str) or not value.strip():raise ValueError('Text required')
        page=change.get('page',origin.page or 1)
        if type(page) is not int or not 1<=page<=document.page_count:raise ValueError('Invalid page')
        source=Source(document_id=document.id,page=page,locator='Correzione manuale / '+field+': '+reason.strip(),
                      method='manual',parser_version=origin.parser_version)
        if row:
            changed=list(rows);changed[index]=replace(row,**{name:value},source=source)
            result=replace(invoice,**{collection:tuple(changed)})
        else:result=replace(invoice,**{name:value})
    except (ValueError,TypeError,ArithmeticError):
        raise ImportError('invalid_correction','Valore non valido per il campo selezionato.') from None
    audit={'field':field,'original_value':primitive(old),'value':primitive(value),'reason':reason.strip(),
           'at':datetime.now(timezone.utc).isoformat(),'source':primitive(source),'original_source':primitive(origin)}
    return replace(result,attributes={**result.attributes,'manual_corrections':[*result.attributes.get('manual_corrections',[]),audit]})
