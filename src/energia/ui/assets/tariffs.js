(function(){
'use strict';
const C=window.Energia,E=C.escape,Charts=window.EnergiaCharts;
const unit=u=>u==='gas'?'Smc':'kWh';
const scope=(a,u)=>u+':'+(a.state.supply[u]||'all');
const allRates=(a,u)=>a.data.tariffs.filter(r=>r.utility===u).sort(C.rateOrder);
const fields=(u,metric)=>metric==='index'?[[u==='gas'?'PSV':'PUN','index']]:metric==='fixed'?[['Quote fisse totali','fixed'],['Quote fisse di vendita','energy_fixed']]:[['Prezzo variabile complessivo','variable'],['Sola vendita · '+(u==='gas'?'PSV':'PUN')+' incluso','energy'],['Rete e oneri','network']];
const price=(v,metric)=>C.price(v,metric==='fixed'?2:5);
const signed=(v,metric)=>v==null?'—':(v>0?'+':'')+price(v,metric);
const direction=v=>v==null?'unavailable':v>0?'increase':v<0?'decrease':'unchanged';
function selection(a,u,rates){
  const key=scope(a,u);let value=a.state.comparison[key];
  if(!value||!rates.some(r=>r.invoice_id===value.from)||!rates.some(r=>r.invoice_id===value.to)){
    value={from:rates[0].invoice_id,to:rates.at(-1).invoice_id};a.state.comparison[key]=value;
  }
  return value;
}
function comparison(a,u,rates){
  const metric=a.state.metric[u],selected=selection(a,u,rates),from=rates.find(r=>r.invoice_id===selected.from),to=rates.find(r=>r.invoice_id===selected.to);
  const result=C.compare(C.metric(from,metric),C.metric(to,metric)),suffix=metric==='fixed'?'€/mese':'€/'+unit(u);
  const options=id=>rates.map(r=>`<option value="${E(r.invoice_id)}" ${r.invoice_id===id?'selected':''}>${E(C.cap(C.month(r.month)))} · ${E(r.number)}</option>`).join('');
  const labels={increase:'Aumento',decrease:'Diminuzione',unchanged:'Invariata',unavailable:'Confronto non disponibile'};
  return `<section class="card tariff-comparison" id="tariff-comparison"><div class="card-header"><div><h2>Confronto e variazione delle tariffe</h2><p class="card-subtitle">La scelta dei due periodi modifica solo questo confronto ${C.utilityNames[u]}.</p></div><label class="tariff-metric-label"><span>Mostra</span><select id="tariff-metric" aria-label="Serie tariffaria">${[['variable','Prezzo variabile ('+(u==='gas'?'PSV':'PUN')+' incluso)'],['index','Indice '+(u==='gas'?'PSV':'PUN')],['fixed','Quote fisse']].map(([key,label])=>`<option value="${key}" ${metric===key?'selected':''}>${label}</option>`).join('')}</select></label></div>
  <form id="tariff-comparison-form" class="tariff-comparison-controls"><label>Da<select id="compare-from" aria-label="Tariffa iniziale">${options(selected.from)}</select></label><label>A<select id="compare-to" aria-label="Tariffa finale">${options(selected.to)}</select></label><button class="button button-primary" type="submit">Confronta</button><p id="tariff-comparison-error" class="field-error" role="alert" hidden></p></form>
  <div class="tariff-comparison-results" aria-live="polite"><div class="tariff-change-summary" data-direction="${direction(result.change)}"><span>${E(fields(u,metric)[0][0])}</span><strong id="tariff-change-percent" data-percent="${result.change??''}">${C.percent(result.change)}</strong><span>${labels[direction(result.change)]}</span></div>
  ${[[from,'Prezzo iniziale'],[to,'Prezzo finale']].map(([r,label])=>`<div class="tariff-comparison-value"><span>${label} · ${E(C.month(r.month))}</span><strong>${price(C.metric(r,metric),metric)} <small>${suffix}</small></strong><button class="text-link" data-action="invoice" data-id="${E(r.invoice_id)}">Bolletta ${label==='Prezzo iniziale'?'iniziale':'finale'}</button></div>`).join('')}</div>
  ${result.reason?a.notice(E(result.reason)+(metric==='index'?' · Gli indici non validati restano consultabili nel PDF.':'')):''}
  <div class="table-wrap"><table><caption class="sr-only">Variazioni delle componenti tariffarie</caption><thead><tr><th>Componente</th><th>Inizio · ${suffix}</th><th>Fine · ${suffix}</th><th>Differenza · ${suffix}</th><th>Variazione</th></tr></thead><tbody>${fields(u,metric).map(([label,key])=>{const c=C.compare(C.metric(from,key),C.metric(to,key));return `<tr><td>${E(label)}</td><td class="numeric">${price(C.metric(from,key),metric)}</td><td class="numeric">${price(C.metric(to,key),metric)}</td><td class="numeric">${signed(c.absolute,metric)}</td><td class="numeric" data-direction="${direction(c.change)}"><strong>${C.percent(c.change)}</strong>${c.reason?`<small class="reason">${E(c.reason)}</small>`:''}</td></tr>`;}).join('')}</tbody></table></div>
  <p class="chart-footnote">Variazione = (prezzo finale − iniziale) ÷ iniziale × 100, sui valori originali prima delle imposte. ${u==='gas'&&metric==='variable'?'Rete e oneri possono variare anche per effetto degli scaglioni.':''} Il grafico segue il periodo generale.</p></section>`;
}
function trend(a,u,rates,months){
  const key=scope(a,u),metric=a.state.metric[u],selected=months.find(r=>r.month===a.state.tariffMonth[key])||months.at(-1);
  if(!selected)return '<div class="empty-state">Nessuna tariffa nel periodo generale selezionato.</div>';
  const month=selected.month,candidates=rates.filter(r=>r.month===month),id=a.state.tariffInvoice[key];
  const current=candidates.length===1?candidates[0]:candidates.find(r=>r.invoice_id===id);
  const suffix=metric==='fixed'?'€/mese':'€/'+unit(u);
  return `<div class="tariff-trend-header"><h3>Variazioni di ${E(C.month(month))}</h3><label>Mese<select id="tariff-month" aria-label="Mese delle variazioni">${months.map(r=>`<option value="${r.month}" ${r.month===month?'selected':''}>${E(C.cap(C.month(r.month)))}</option>`).join('')}</select></label>${current?`<button class="text-link" data-action="invoice" data-id="${E(current.invoice_id)}">Apri bolletta</button>`:''}</div>
  ${candidates.length>1?`<label class="tariff-source-selector">Più fatture nel mese: scegli il documento<select id="tariff-invoice" aria-label="Fattura delle variazioni"><option value="">Scegli una fattura</option>${candidates.map(r=>`<option value="${E(r.invoice_id)}" ${current?.invoice_id===r.invoice_id?'selected':''}>${E(r.number)} · ${E(C.date(r.start))} – ${E(C.date(r.end))}</option>`).join('')}</select></label>`:''}
  ${!current?a.notice(candidates.length?'Sono presenti più osservazioni: scegli la fattura per confrontare i suoi valori.':'Nessuna fattura tariffaria disponibile per questo mese.',true):`<div class="tariff-trend-grid">${fields(u,metric).map(([label,field])=>`<article class="tariff-trend-series" data-series="${field}"><div class="tariff-trend-label">${E(label)}</div><strong class="tariff-trend-price">${price(C.metric(current,field),metric)} <small>${suffix}</small></strong>${[[-1,'Rispetto al mese precedente','previousMonth'],[-12,'Rispetto allo stesso mese dell’anno prima','previousYear']].map(([offset,title,type])=>{const c=C.tariffChange(rates,current,field,offset);return `<div class="tariff-trend-change" data-comparison="${type}"><span>${title}<small>${E(C.cap(C.month(c.month)))}${c.reason?' · '+E(c.reason):''}</small></span><strong class="tariff-trend-percent" data-percent="${c.change??''}" data-direction="${direction(c.change)}">${C.percent(c.change)}</strong></div>`;}).join('')}</article>`).join('')}</div>`}`;
}
function components(a,u){
  const latest=a.data.latest[u],rows=latest.offer_components||[];
  return `<section class="card table-card"><div class="table-header"><div><h2>Le componenti dell’offerta</h2><p class="card-subtitle">${E(C.cap(C.month(latest.month)))} · Valori del documento</p></div><button class="button button-small" data-action="invoice" data-id="${E(latest.invoice_id)}">Consulta la fonte</button></div>${latest.formula?`<p class="tariff-formula">${E(latest.formula)}</p>`:''}<div class="table-wrap"><table><thead><tr><th>Componente</th><th>Valore stampato</th><th>Stato</th><th>Fonte</th></tr></thead><tbody>${rows.map(t=>`<tr><td>${E(t.label)}</td><td>${t.value==null?'—':E(String(t.value).replace('.',','))} ${E(t.unit.replace('EUR','€'))}</td><td>${t.is_validated?'Disponibile':'Non validato'}</td><td><a class="text-link" href="${E(latest.pdf_url)}#page=${t.source.page||1}" target="_blank" rel="noopener">PDF · p. ${t.source.page||'—'}</a></td></tr>`).join('')||'<tr><td colspan="4">Componenti non disponibili: consultare il PDF originale.</td></tr>'}</tbody></table></div><p class="table-footnote">I valori del box possono essere arrotondati. Prezzi esatti e quantità rimangono nel dettaglio della fattura; i valori non validati non diventano zero.</p></section>`;
}
function render(a,u){
  const rates=allRates(a,u),latest=a.data.latest[u],metric=a.state.metric[u];
  if(!rates.length)return '';
  const suffix='€/'+unit(u),months=C.tariffMonths(rates,a.data.filters.start,a.data.filters.end,metric);
  return `<section class="card tariff-hero"><div class="tariff-main"><div class="tariff-caption">Ultima tariffa disponibile</div><div class="tariff-price">${C.price(latest.variable)} <small>${suffix}</small></div><p>Prezzo variabile complessivo: vendita con ${u==='gas'?'PSV':'PUN'}, rete e oneri. Quote fisse e imposte escluse.</p><div class="tariff-asof">${E(C.month(latest.month))}</div></div><div class="tariff-parts">${[['Vendita · '+(u==='gas'?'PSV':'PUN')+' incluso',latest.energy,suffix],['Rete e oneri',latest.network,suffix],['Quote fisse'+(u==='electricity'?' e potenza':''),latest.fixed,'€/mese']].map(([label,value,unit])=>`<div class="tariff-part"><span>${E(label)}</span><strong>${C.price(value,unit==='€/mese'?2:5)} ${unit}</strong></div>`).join('')}<button class="text-link" data-action="invoice" data-id="${E(latest.invoice_id)}">Consulta la bolletta fonte</button></div></section><p class="latest-note">Tariffe osservate in fattura, senza verifica delle condizioni attualmente in vigore.</p>
  ${comparison(a,u,rates)}
  <section class="card card-pad"><div class="card-header"><div><h2>Andamento delle tariffe</h2><p class="card-subtitle">Periodo generale selezionato · ${metric==='fixed'?'quote mensili':'prezzi per '+unit(u)}, prima delle imposte</p></div></div><div id="tariff-chart" class="chart-stage"></div><div class="legend">${fields(u,metric).slice(0,metric==='variable'?2:undefined).map(([label])=>`<span>${E(label)}</span>`).join('')}</div><p class="chart-footnote">Passa su un mese o raggiungilo con la tastiera per vedere prezzi e variazioni percentuali; selezionalo per il dettaglio. I riferimenti del mese precedente e dell’anno precedente sono cercati in tutto lo storico della fornitura, anche fuori dal periodo visualizzato.</p><div id="tariff-month-detail" class="tariff-trend-detail" aria-live="polite">${trend(a,u,rates,months)}</div></section>
  ${a.explanation(u)}${components(a,u)}
  <section class="card table-card"><div class="table-header"><h2>Valori tariffari e variazioni</h2></div><div class="table-wrap"><table><thead><tr><th>Periodo / fattura</th><th>Valore · ${metric==='fixed'?'€/mese':suffix}</th><th>Vs mese precedente</th><th>Vs anno precedente</th></tr></thead><tbody>${months.flatMap(m=>{const rs=rates.filter(r=>r.month===m.month);return rs.length?rs.map(r=>`<tr><td><button class="row-button" data-action="tariff-month" data-month="${r.month}" data-invoice="${E(r.invoice_id)}">${E(C.cap(C.month(r.month)))} · ${E(r.number)}</button></td><td class="numeric">${price(C.metric(r,metric),metric)}</td>${[-1,-12].map(offset=>{const c=C.tariffChange(rates,r,metric,offset);return `<td class="numeric">${C.percent(c.change)}${c.reason?`<small class="reason">${E(c.reason)}</small>`:''}</td>`;}).join('')}</tr>`):[`<tr><td>${E(C.cap(C.month(m.month)))}</td><td colspan="3">Nessuna tariffa disponibile</td></tr>`];}).join('')||'<tr><td colspan="4">Nessuna tariffa nel periodo generale selezionato.</td></tr>'}</tbody></table></div></section>`;
}
function selectMonth(a,u,month,invoice=''){
  const key=scope(a,u);a.state.tariffMonth[key]=month;a.state.tariffInvoice[key]=invoice;
  const rates=allRates(a,u),panel=document.querySelector('#tariff-month-detail');
  if(panel)panel.innerHTML=trend(a,u,rates,C.tariffMonths(rates,a.data.filters.start,a.data.filters.end,a.state.metric[u]));
}
function mount(a,u){
  const metric=a.state.metric[u],rows=C.tariffMonths(allRates(a,u),a.data.filters.start,a.data.filters.end,metric),series=fields(u,metric);
  Charts.mount('tariff-chart',{title:'Tariffe '+C.utilityNames[u],type:'lines',rows,showChanges:true,
    changeReason:change=>change.reason||'Confronto non disponibile',monthActionLabel:'Mostra variazioni mensili e annue',
    series:[{key:'primary',label:series[0][0],color:u==='gas'?'var(--gas)':'var(--teal)'},...(metric==='index'?[]:[{key:'secondary',label:series[1][0],color:'var(--muted)',dashed:true}])],
    format:v=>price(v,metric)+' '+(metric==='fixed'?'€/mese':'€/'+unit(u)),onMonth:month=>selectMonth(a,u,month)});
}
document.addEventListener('submit',event=>{
  if(event.target.id!=='tariff-comparison-form')return;event.preventDefault();
  const a=window.EnergiaApp.tariffContext(),u=a.currentUtility(),rates=allRates(a,u);
  const from=rates.find(r=>r.invoice_id===event.target.querySelector('#compare-from').value),to=rates.find(r=>r.invoice_id===event.target.querySelector('#compare-to').value);
  if(!from||!to||from.start>to.start||from.month>to.month){const error=document.querySelector('#tariff-comparison-error');error.textContent='Il periodo iniziale deve precedere o coincidere con quello finale.';error.hidden=false;return;}
  a.state.comparison[scope(a,u)]={from:from.invoice_id,to:to.invoice_id};a.render();
});
document.addEventListener('change',event=>{
  if(!['tariff-month','tariff-invoice'].includes(event.target.id))return;
  const a=window.EnergiaApp.tariffContext(),u=a.currentUtility(),key=scope(a,u);
  selectMonth(a,u,event.target.id==='tariff-month'?event.target.value:a.state.tariffMonth[key]||document.querySelector('#tariff-month').value,event.target.id==='tariff-invoice'?event.target.value:'');
});
document.addEventListener('click',event=>{const target=event.target.closest('[data-action="tariff-month"]');if(!target)return;const a=window.EnergiaApp.tariffContext();selectMonth(a,a.currentUtility(),target.dataset.month,target.dataset.invoice);document.querySelector('#tariff-month-detail')?.scrollIntoView({block:'nearest'});});
window.EnergiaTariffs={render,mount};
})();
