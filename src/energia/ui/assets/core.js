(function(root,factory){const api=factory();if(typeof module==='object'&&module.exports)module.exports=api;else root.Energia=api;})(typeof window!=='undefined'?window:globalThis,function(){
  'use strict';
  const months=['gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre'];
  const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const number=(v,d=1)=>v==null?'—':new Intl.NumberFormat('it-IT',{maximumFractionDigits:d}).format(Number(v));
  const money=cents=>cents==null?'—':new Intl.NumberFormat('it-IT',{style:'currency',currency:'EUR'}).format(Number(cents)/100);
  const price=(v,d=5)=>v==null?'—':new Intl.NumberFormat('it-IT',{minimumFractionDigits:d,maximumFractionDigits:d}).format(Number(v));
  const percent=(v,d=1)=>v==null?'—':(Number(v)>0?'+':'')+number(v,d)+'%';
  const month=(v,style='long')=>!v?'—':(style==='short'?months[Number(v.slice(5,7))-1].slice(0,3)+' '+v.slice(2,4):months[Number(v.slice(5,7))-1]+' '+v.slice(0,4));
  const date=v=>v?Number(v.slice(8,10))+' '+month(v.slice(0,7)):'—';
  const cap=v=>v?v[0].toUpperCase()+v.slice(1):'';
  function compare(a,b){if(a==null||b==null||!Number.isFinite(Number(a))||!Number.isFinite(Number(b)))return {change:null,absolute:null,reason:'Dato non disponibile'};a=Number(a);b=Number(b);return {change:a===0?null:(b-a)/a*100,absolute:b-a,reason:a===0?'Base di confronto pari a zero':null};}
  function metric(rate,kind){return rate?.[({variable:'variable',energy:'energy',network:'network',index:'index',fixed:'fixed',energy_fixed:'energy_fixed'})[kind]||'variable']??null;}
  function offsetMonth(value,delta){const [y,m]=value.split('-').map(Number),n=y*12+m-1+delta;return Math.floor(n/12)+'-'+String((n%12+12)%12+1).padStart(2,'0');}
  function monthsBetween(from,to){const values=[];for(let m=from;m<=to;m=offsetMonth(m,1)){values.push(m);if(values.length>2400)break;}return values;}
  function pickRate(rows,key){rows=rows.filter(r=>metric(r,key)!=null);if(!rows.length)return null;const rank=Math.max(...rows.map(r=>r.quality_rank||1));const best=rows.filter(r=>(r.quality_rank||1)===rank);const values=new Set(best.map(r=>Number(metric(r,key))));return values.size===1?best.at(-1):null;}
  function rateOrder(a,b){return a.end.localeCompare(b.end)||(a.quality_rank||1)-(b.quality_rank||1)||a.issued_on.localeCompare(b.issued_on)||a.invoice_id.localeCompare(b.invoice_id);}
  function tariffChange(rates,current,key,offset){
    const reference=offsetMonth(current.month,offset),candidates=rates.filter(r=>r.month===reference),previous=pickRate(candidates,key);
    const value=metric(current,key);
    if(value==null)return {month:reference,change:null,absolute:null,reason:'Valore del mese non disponibile o non validato'};
    if(!previous)return {month:reference,change:null,absolute:null,reason:!candidates.length?'Nessuna tariffa nel mese di riferimento':candidates.some(r=>metric(r,key)!=null)?'Più valori nel mese di riferimento':'Valore di riferimento non disponibile o non validato'};
    return {month:reference,...compare(metric(previous,key),value)};
  }
  function tariffMonths(rates,from,to,key){
    if(!rates.length)return [];
    const months=rates.map(r=>r.month).sort(),start=from>months[0]?from:months[0],end=to<months.at(-1)?to:months.at(-1);
    if(start>end)return [];
    return monthsBetween(start,end).map(month=>{
      const candidates=rates.filter(r=>r.month===month),primary=pickRate(candidates,key),secondaryKey=key==='fixed'?'energy_fixed':'energy',secondary=pickRate(candidates,secondaryKey);
      const changesFor=(rate,field)=>Object.fromEntries([['previousMonth',-1],['previousYear',-12]].map(([name,offset])=>{
        const change=rate?tariffChange(rates,rate,field,offset):{month:offsetMonth(month,offset),change:null,
          reason:!candidates.length?'Nessuna tariffa nel mese':candidates.some(r=>metric(r,field)!=null)?'Più valori nel mese':'Valore del mese non disponibile o non validato'};
        return [name,{month:change.month,percentChange:change.change,reason:change.reason}];
      }));
      return {month,primary:metric(primary,key),secondary:key==='index'?null:metric(secondary,secondaryKey),
              changes:{primary:changesFor(primary,key),...(key==='index'?{}:{secondary:changesFor(secondary,secondaryKey)})},
              note:!candidates.length?'Nessuna tariffa nel mese':!primary?'Valore mancante, non validato o più tariffe incompatibili':null};
    });
  }
  function filterBills(rows,search='',sort='desc'){
    const needle=search.trim().toLocaleLowerCase('it-IT');
    const result=rows.filter(r=>{
      if(!needle)return true;
      const periods=r.periods||[],dates=[r.issued_on,r.due_on,...periods.flatMap(p=>[p.starts_on,p.ends_on])].filter(Boolean);
      const periodMonths=periods.flatMap(p=>monthsBetween(p.starts_on.slice(0,7),p.ends_on.slice(0,7)));
      return [r.number,...periodMonths,...periodMonths.map(m=>month(m)),...dates,...dates.map(d=>date(d)),...dates.map(d=>d.split('-').reverse().join('/'))].join(' ').toLocaleLowerCase('it-IT').includes(needle);
    });
    const last=r=>(r.periods||[]).map(p=>p.ends_on).sort().at(-1)||'';
    return result.sort((a,b)=>(last(a).localeCompare(last(b))||(a.issued_on||'').localeCompare(b.issued_on||'')||a.id.localeCompare(b.id))*(sort==='asc'?1:-1));
  }
  function csv(rows){return '\ufeff'+rows.map(row=>row.map(value=>{let text=value==null?'':String(value);if(typeof value==='string'&&/^[=+\-@\t\r\n]/.test(text))text="'"+text;return '"'+text.replace(/"/g,'""')+'"';}).join(';')).join('\r\n');}
  return {csv,filterBills,rateOrder,tariffChange,tariffMonths,monthsBetween,pickRate,escape,number,money,price,percent,month,date,cap,compare,metric,offsetMonth,utilityNames:{electricity:'Luce',gas:'Gas'}};
});
