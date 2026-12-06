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


def quantity_points(rows,utilities,estimate=False):
    groups=defaultdict(list)
    missing=set()
    for row in rows:
        u=utilities[row.supply_id]
        for c in row.consumptions:
            if c.band!='total':continue
            p=next((p for p in row.periods if p.id==c.period_id),None)
            start=p.starts_on if p else min(p.starts_on for p in row.periods)
            end=p.ends_on if p else max(p.ends_on for p in row.periods)
            weights={m:(min(month_bounds(m)[1],end)-max(month_bounds(m)[0],start)).days+1 for m in month_keys(start,end)}
            if len(weights)>1 and not estimate:
                missing.update((u,m) for m in weights);continue
            method='reconstructed' if c.kind=='reconstructed' or c.source.method=='reconstructed' else 'estimated' if c.kind=='estimated' else 'document'
            rank={'document':3,'estimated':2,'reconstructed':1}[method]
            if len(weights)>1:
                step=D(1).scaleb(min(c.quantity.as_tuple().exponent,0))
                values={m:D(v)*step for m,v in split_cents(int(c.quantity/step),weights).items()}
                method='estimated';rank=1
            else:values={next(iter(weights)):c.quantity}
            for m,value in values.items():
                ma,mb=month_bounds(m)
                groups[(row.supply_id,u,m,max(ma,start),min(mb,end))].append((rank,value,method))
    result={}
    for (_,u,m,_,_),values in groups.items():
        highest=max(v[0] for v in values)
        best=[v for v in values if v[0]==highest]
        entry=result.setdefault((u,m),{'quantity':D(0),'methods':set()})
        entry['quantity']+=sum((v[1] for v in best),D(0));entry['methods'].update(v[2] for v in best)
    for key in missing:result.setdefault(key,{'quantity':D(0),'methods':set()})['missing']=True
    for entry in result.values():
        methods=entry.pop('methods')
        entry['method']=next(iter(methods)) if len(methods)==1 else 'mixed'
        if entry.get('missing'):entry['quantity']=None
    return result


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
        return (t.value,t.source.method) if t else ((D(amount)/quantity/100,'reconstructed') if quantity else (None,'missing'))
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
                quality_rank=3 if energy_source in ('document','manual','synthetic') and network_source in ('document','manual','synthetic') else 1,
                source_methods={'energy':energy_source,'network':network_source,'fixed':'reconstructed'},components=components,
                offer_components=[t for t in invoice.tariffs if t.kind not in ('energy','network','variable_total')],
                formula=invoice.attributes.get('formula_as_printed') or invoice.attributes.get('legacy_record',{}).get('tariff',{}).get('formula_as_printed'),
                pdf_url=pdf_url(invoice.id),revision=invoice.revision)


def pdf_url(invoice_id):
    return '/api/invoices/'+quote(invoice_id,safe='')+'/pdf'


def invoice_view(invoice,utility):
    result=primitive(invoice)
    result.update(utility=utility,pdf_url=pdf_url(invoice.id),metrics=primitive(rates(invoice)))
    return result


def build_dashboard(archive,*,start=None,end=None,supply_id=None,basis='consumption',allocation='none',utility_filter=None):
    supplies=archive.list_supplies()
    utility={s.id:s.utility for s in supplies}
    all_rows=archive.list_invoices()
    rows=[r for r in all_rows if (supply_id is None or r.supply_id==supply_id) and (utility_filter is None or utility[r.supply_id]==utility_filter)]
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
    covers={}
    for u in UTILITIES:
        ur=[r for r in rows if utility[r.supply_id]==u]
        cov=coverage(ur,a,b)
        covers[u]={**primitive(cov),'complete':cov.complete,'invoice_count':len(ur)}
    # Rolling prior-year estimates are secondary to actual archived documents.
    current_quantities=quantity_points(selected,utility,allocation=='days')
    previous_quantities=quantity_points(rows,utility)
    legacy_previous={}
    for row in rows:
        u=utility[row.supply_id]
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
            point=current_quantities.get((u,m))
            entry['quantity']=point['quantity'] if point else None
            entry['quantity_method']=point['method'] if point else None
            entry['known_service_cents']=entry['service_cents']
            if entry['missing']:entry['service_cents']=None
            previous_point=previous_quantities.get((u,prior))
            previous=previous_point['quantity'] if previous_point and previous_point['quantity'] is not None else legacy_previous.get((u,m))
            entry['previous_quantity']=previous
            entry['previous_method']=previous_point['method'] if previous_point and previous_point['quantity'] is not None else 'reconstructed' if previous is not None else None
            ur=[r for r in rows if utility[r.supply_id]==u]
            ma,mb=month_bounds(m)
            entry['coverage_complete']=coverage(ur,ma,mb).complete
        complete=all(record[u]['coverage_complete'] and record[u]['invoice_ids'] and not record[u]['missing'] for u in UTILITIES)
        record['complete']=bool(complete)
        record['estimated']=any(record[u]['estimated'] for u in UTILITIES)
        record['known_service_cents']=sum(record[u]['known_service_cents'] or 0 for u in UTILITIES)
        record['total_cents']=record['known_service_cents'] if complete else None
    for u in UTILITIES:
        quantities=[r[u]['quantity'] for r in monthly.values() if r[u]['quantity'] is not None]
        totals[u]['quantity']=sum(quantities,D(0)) if quantities else None
        totals[u]['quantity_partial']=any(r[u]['invoice_ids'] and r[u]['quantity'] is None for r in monthly.values())
    if basis!='consumption':
        annual={}
        for row in selected:
            reference=(row.issued_on if basis=='issue' else row.due_on).strftime('%Y-%m')
            record=annual.setdefault(reference[:4],{'year':int(reference[:4]),'electricity_cents':0,'gas_cents':0,'tv_cents':0,
                                                   'unallocated_invoice_ids':set(),'months':{u:set() for u in UTILITIES}})
            u=utility[row.supply_id]
            record[u+'_cents']+=row.service_total_cents;record['tv_cents']+=row.tv_license_cents
            record['months'][u].add(reference)
    # Header totals are authoritative for whole years even without monthly allocations.
    for year,record in annual.items():
        header_tv=0
        for u in UTILITIES:
            if basis=='consumption':
                included=[r for r in selected if utility[r.supply_id]==u and all(p.starts_on.year==int(year) and p.ends_on.year==int(year) and p.starts_on>=a and p.ends_on<=b for p in r.periods)]
                crossing=[r for r in selected if utility[r.supply_id]==u and any(p.starts_on.year!=p.ends_on.year or p.starts_on<a or p.ends_on>b for p in r.periods)]
                if allocation=='none':
                    record[u+'_cents']=sum(r.service_total_cents for r in included)
                    header_tv+=sum(r.tv_license_cents for r in included)
                    record['unallocated_invoice_ids'].difference_update(r.id for r in included)
                    record['unallocated_invoice_ids'].update(r.id for r in crossing)
        if basis=='consumption' and allocation=='none':record['tv_cents']=header_tv
        record['total_cents']=record['electricity_cents']+record['gas_cents']
        record['months']={u:sorted(v) for u,v in record['months'].items()}
        record['unallocated_invoice_ids']=sorted(record['unallocated_invoice_ids'])
        by_id={r.id:r for r in rows}
        record['unallocated_by_utility']={u:[i for i in record['unallocated_invoice_ids'] if utility[by_id[i].supply_id]==u] for u in UTILITIES}
        record['complete_by_utility']={u:len(record['months'][u])==12 and not record['unallocated_by_utility'][u] for u in UTILITIES}
        if basis=='consumption':
            for u in UTILITIES:
                record['complete_by_utility'][u] &= coverage([r for r in rows if utility[r.supply_id]==u],date(int(year),1,1),date(int(year),12,31)).complete
        record['complete']=all(record['complete_by_utility'].values())
    tariffs=[{**primitive(rates(r)),'utility':utility[r.supply_id]} for r in rows]
    tariffs.sort(key=lambda r:(r['end'],r['quality_rank'],r['issued_on'],r['invoice_id']))
    latest={u:next((r for r in reversed(tariffs) if r['utility']==u),None) for u in UTILITIES}
    issues=[{'invoice_id':r.id,'utility':utility[r.supply_id],'month':max(period_days(r)),'pdf_url':pdf_url(r.id),**primitive(d)} for r in selected for d in r.discrepancies]
    return primitive(dict(supplies=supplies,invoices=[invoice_view(r,utility[r.supply_id]) for r in selected],tariffs=tariffs,
                          monthly=list(monthly.values()),annual=sorted(annual.values(),key=lambda r:r['year']),discrepancies=issues,
                          imports=archive.import_history(),years=sorted({int(m[:4]) for m in all_months}),bounds={'start':all_months[0],'end':all_months[-1]},
                          stats=totals,latest=latest,coverage=covers,unallocated_invoice_ids=sorted(unallocated),
                          filters=dict(start=start,end=end,basis=basis,allocation=allocation)))
