"""Read models for the UI. Exact amounts, explicit gaps and optional estimates."""

import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal
from urllib.parse import quote

from energia.coverage import coverage
from energia.serialization import primitive

D=Decimal
UTILITIES=('electricity','gas')


def month_bounds(value):
    start=date.fromisoformat(value+'-01')
    return start,date(start.year,start.month,calendar.monthrange(start.year,start.month)[1])


def month_keys(start,end):
    y,m=start.year,start.month
    while (y,m)<=(end.year,end.month):
        yield f'{y:04}-{m:02}'
        y,m=(y+1,1) if m==12 else (y,m+1)


def period_days(invoice):
    values=defaultdict(set)
    for period in invoice.periods:
        for month in month_keys(period.starts_on,period.ends_on):
            a,b=month_bounds(month)
            values[month].update(range(max(a,period.starts_on).toordinal(),min(b,period.ends_on).toordinal()+1))
    return {m:len(v) for m,v in values.items()}


def split_cents(amount,weights):
    """Largest remainder, preserving the signed original total to the cent."""
    total=sum(weights.values())
    parts={m:divmod(abs(amount)*w,total) for m,w in weights.items()}
    result={m:v[0] for m,v in parts.items()}
    remainder=abs(amount)-sum(result.values())
    for m in sorted(parts,key=lambda k:(-parts[k][1],k))[:remainder]:result[m]+=1
    return {m:v*(-1 if amount<0 else 1) for m,v in result.items()}


def allocations(invoice,estimate=False):
    weights=period_days(invoice)
    if len(weights)==1:
        m=next(iter(weights))
        return {m:invoice.service_total_cents},{m:invoice.tv_license_cents},False
    periods={p.id:p for p in invoice.periods}
    values=defaultdict(int)
    documented=True
    for row in (*invoice.charges,*invoice.taxes):
        period=periods.get(row.period_id)
        if period is None or period.starts_on.strftime('%Y-%m')!=period.ends_on.strftime('%Y-%m'):
            documented=False;break
        values[period.starts_on.strftime('%Y-%m')]+=row.amount_cents
    if documented and sum(values.values())==invoice.service_total_cents:
        tv={m:0 for m in weights} if invoice.tv_license_cents==0 else {}
        return dict(values),tv,False
    if estimate:
        return split_cents(invoice.service_total_cents,weights),split_cents(invoice.tv_license_cents,weights),True
    return {},{m:0 for m in weights} if invoice.tv_license_cents==0 else {},False


def rates(invoice):
    rows=invoice.charges
    quantity=sum((r.quantity for r in invoice.consumptions if r.band=='total'),D(0))
    def tariff(kind):
        candidates=[t for t in invoice.tariffs if t.kind==kind and t.value is not None]
        return candidates[0] if candidates else None
    components={name:sum(r.amount_cents for r in rows if r.category==name) for name in ('energy','network','system','energy_fixed','network_fixed','system_fixed','power_fixed','other')}
    components['network']+=components.pop('system')
    components['network_fixed']+=components.pop('system_fixed')
    components['excise']=sum(t.amount_cents for t in invoice.taxes if t.kind=='excise')
    components['vat']=sum(t.amount_cents for t in invoice.taxes if t.kind=='vat')
    def unit_price(kind,amount):
        t=tariff(kind)
        return (t.value,'document') if t else ((D(amount)/quantity/100,'reconstructed') if quantity else (None,'missing'))
    energy,energy_source=unit_price('energy',components['energy'])
    network,network_source=unit_price('network',components['network'])
    variable=tariff('variable_total')
    index=tariff('index')
    months=period_days(invoice)
    whole=all(day_count==calendar.monthrange(*map(int,m.split('-')))[1] for m,day_count in months.items())
    fixed=components['energy_fixed']+components['network_fixed']+components['power_fixed']
    return dict(invoice_id=invoice.id,month=max(months),start=min(p.starts_on for p in invoice.periods),
                end=max(p.ends_on for p in invoice.periods),issued_on=invoice.issued_on,number=invoice.number,
                supply_id=invoice.supply_id,energy=energy,network=network,
                variable=variable.value if variable else energy+network if energy is not None and network is not None else None,
                index=index.value if index and index.is_validated else None,
                index_as_printed=index.value if index else None,index_validated=bool(index and index.is_validated),
                fixed=D(fixed)/len(months)/100 if whole else None,
                energy_fixed=D(components['energy_fixed'])/len(months)/100 if whole else None,
                source_methods={'energy':energy_source,'network':network_source,'fixed':'reconstructed'},components=components,
                pdf_url=pdf_url(invoice.id),revision=invoice.revision)


def pdf_url(invoice_id):
    return '/api/invoices/'+quote(invoice_id,safe='')+'/pdf'


def invoice_view(invoice,utility):
    result=primitive(invoice)
    result.update(utility=utility,pdf_url=pdf_url(invoice.id),metrics=primitive(rates(invoice)))
    return result


def build_dashboard(archive,*,start=None,end=None,supply_id=None,basis='consumption',allocation='none'):
    supplies=archive.list_supplies()
    utility={s.id:s.utility for s in supplies}
    all_rows=archive.list_invoices()
    rows=[r for r in all_rows if supply_id is None or r.supply_id==supply_id]
    all_months=sorted({m for r in all_rows for m in period_days(r)})
    if not all_months:
        return dict(supplies=primitive(supplies),invoices=[],tariffs=[],monthly=[],annual=[],discrepancies=[],imports=archive.import_history(),
                    years=[],bounds=None,stats={},latest={},coverage={},unallocated_invoice_ids=[],filters=dict(start=start,end=end,basis=basis,allocation=allocation))
    start=start or all_months[0];end=end or all_months[-1]
    a,b=month_bounds(start)[0],month_bounds(end)[1]
    if (b.year-a.year)*12+b.month-a.month>2400:
        raise ValueError('Period exceeds 200 years')
    selected=[]
    monthly={m:{'month':m,**{u:{'service_cents':0,'tv_cents':0,'quantity':D(0),'invoice_ids':[],'missing':False,'quantity_missing':False,'estimated':False} for u in UTILITIES}} for m in month_keys(a,b)}
    totals={u:{'service_cents':0,'payable_cents':0,'tv_cents':0,'quantity':D(0),'invoice_count':0,'unallocated_invoice_ids':[]} for u in UTILITIES}
    annual={}
    unallocated=set()
    for row in rows:
        u=utility[row.supply_id]
        weights=period_days(row)
        service,tv,estimated=allocations(row,allocation=='days')
        if basis!='consumption':
            reference=(row.issued_on if basis=='issue' else row.due_on).strftime('%Y-%m')
            service={reference:row.service_total_cents};tv={reference:row.tv_license_cents};weights={reference:1};estimated=False
        relevant=[m for m in weights if start<=m<=end]
        if not relevant:continue
        selected.append(row)
        t=totals[u];t['invoice_count']+=1
        contained=all(start<=m<=end for m in weights)
        amount=row.service_total_cents if contained else sum(service.get(m,0) for m in relevant)
        television=row.tv_license_cents if contained else sum(tv.get(m,0) for m in relevant)
        t['service_cents']+=amount;t['tv_cents']+=television;t['payable_cents']+=amount+television
        if not contained and any(m not in service for m in relevant):t['unallocated_invoice_ids'].append(row.id)
        for m in relevant:
            entry=monthly[m][u];entry['invoice_ids'].append(row.id);entry['estimated']|=estimated
            if m in service:entry['service_cents']+=service[m]
            else:entry['missing']=True;unallocated.add(row.id)
            if m in tv:entry['tv_cents']+=tv[m]
            else:entry['missing']=True;unallocated.add(row.id)
            year=m[:4]
            ann=annual.setdefault(year,{'year':int(year),'electricity_cents':0,'gas_cents':0,'tv_cents':0,'unallocated_invoice_ids':set(),'months':{u:set() for u in UTILITIES}})
            ann['months'][u].add(m)
            ann[u+'_cents']+=service.get(m,0)
            ann['tv_cents']+=tv.get(m,0)
            if m not in service:ann['unallocated_invoice_ids'].add(row.id)
        # Consumption always follows its documented period, regardless of payment dates.
        for c in row.consumptions:
            if c.band!='total':continue
            p=next((p for p in row.periods if p.id==c.period_id),None)
            cm={m:w for m,w in period_days(row).items()} if p is None else {m:(min(month_bounds(m)[1],p.ends_on)-max(month_bounds(m)[0],p.starts_on)).days+1 for m in month_keys(p.starts_on,p.ends_on)}
            for m,w in cm.items():
                if m not in monthly:continue
                if len(cm)==1 or allocation=='days':
                    quantity=c.quantity if len(cm)==1 else c.quantity*D(w)/sum(cm.values())
                    monthly[m][u]['quantity']+=quantity
                    totals[u]['quantity']+=quantity
                    monthly[m][u]['estimated']|=len(cm)>1
                else:monthly[m][u]['quantity_missing']=True
    covers={}
    for u in UTILITIES:
        ur=[r for r in rows if utility[r.supply_id]==u]
        cov=coverage(ur,a,b)
        covers[u]={**primitive(cov),'complete':cov.complete,'invoice_count':len(ur)}
    # Rolling prior-year estimates are secondary to actual archived documents.
    raw_months={}
    legacy_previous={}
    for row in rows:
        u=utility[row.supply_id]
        for c in row.consumptions:
            if c.band=='total':
                p=next((p for p in row.periods if p.id==c.period_id),None)
                if p and p.starts_on.strftime('%Y-%m')==p.ends_on.strftime('%Y-%m'):
                    m=p.starts_on.strftime('%Y-%m')
                    raw_months[(u,m)]=raw_months.get((u,m),D(0))+c.quantity
        legacy=row.attributes.get('legacy_record',{})
        old=legacy.get('previous_year_same_month',{})
        value=old.get('consumption_kwh' if u=='electricity' else 'consumption_smc')
        if value is not None and len(period_days(row))==1:legacy_previous[(u,next(iter(period_days(row))))]=D(str(value))
    for m,record in monthly.items():
        prior=f'{int(m[:4])-1:04}'+m[4:]
        for u in UTILITIES:
            entry=record[u]
            if not entry['invoice_ids']:
                entry['service_cents']=entry['tv_cents']=entry['quantity']=None
            elif entry['quantity_missing']:entry['quantity']=None
            entry['known_service_cents']=entry['service_cents']
            if entry['missing']:entry['service_cents']=None
            previous=raw_months.get((u,prior),legacy_previous.get((u,m)))
            entry['previous_quantity']=previous
            entry['previous_method']='document' if (u,prior) in raw_months else 'reconstructed' if previous is not None else None
            ur=[r for r in rows if utility[r.supply_id]==u]
            ma,mb=month_bounds(m)
            entry['coverage_complete']=coverage(ur,ma,mb).complete
        complete=all(record[u]['coverage_complete'] and record[u]['invoice_ids'] and not record[u]['missing'] for u in UTILITIES)
        record['complete']=bool(complete)
        record['known_service_cents']=sum(record[u]['known_service_cents'] or 0 for u in UTILITIES)
        record['total_cents']=record['known_service_cents'] if complete else None
    # Header totals are authoritative for whole years even without monthly allocations.
    for year,record in annual.items():
        for u in UTILITIES:
            if basis=='consumption':
                included=[r for r in selected if utility[r.supply_id]==u and all(p.starts_on.year==int(year) and p.ends_on.year==int(year) and p.starts_on>=a and p.ends_on<=b for p in r.periods)]
                crossing=[r for r in selected if utility[r.supply_id]==u and any(p.starts_on.year!=p.ends_on.year or p.starts_on<a or p.ends_on>b for p in r.periods)]
                if allocation=='none':
                    record[u+'_cents']=sum(r.service_total_cents for r in included)
                    record['unallocated_invoice_ids'].difference_update(r.id for r in included)
                    record['unallocated_invoice_ids'].update(r.id for r in crossing)
        record['total_cents']=record['electricity_cents']+record['gas_cents']
        record['months']={u:sorted(v) for u,v in record['months'].items()}
        record['unallocated_invoice_ids']=sorted(record['unallocated_invoice_ids'])
        record['complete']=all(len(record['months'][u])==12 for u in UTILITIES) and not record['unallocated_invoice_ids']
    tariffs=[{**primitive(rates(r)),'utility':utility[r.supply_id]} for r in rows]
    tariffs.sort(key=lambda r:(r['end'],r['issued_on'],r['invoice_id']))
    latest={u:next((r for r in reversed(tariffs) if r['utility']==u),None) for u in UTILITIES}
    issues=[{'invoice_id':r.id,'utility':utility[r.supply_id],'month':max(period_days(r)),'pdf_url':pdf_url(r.id),**primitive(d)} for r in selected for d in r.discrepancies]
    return primitive(dict(supplies=supplies,invoices=[invoice_view(r,utility[r.supply_id]) for r in selected],tariffs=tariffs,
                          monthly=list(monthly.values()),annual=sorted(annual.values(),key=lambda r:r['year']),discrepancies=issues,
                          imports=archive.import_history(),years=sorted({int(m[:4]) for m in all_months}),bounds={'start':all_months[0],'end':all_months[-1]},
                          stats=totals,latest=latest,coverage=covers,unallocated_invoice_ids=sorted(unallocated),
                          filters=dict(start=start,end=end,basis=basis,allocation=allocation)))
