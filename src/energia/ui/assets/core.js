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
  function compare(a,b){if(a==null||b==null)return {change:null,reason:'Dato non disponibile'};a=Number(a);b=Number(b);return {change:a===0?null:(b-a)/a*100,reason:a===0?'Base di confronto pari a zero':null};}
  function metric(rate,kind){return kind==='index'?rate.index:kind==='fixed'?rate.fixed:rate.variable;}
  function offsetMonth(value,delta){const [y,m]=value.split('-').map(Number),n=y*12+m-1+delta;return Math.floor(n/12)+'-'+String((n%12+12)%12+1).padStart(2,'0');}
  function monthsBetween(from,to){const values=[];for(let m=from;m<=to;m=offsetMonth(m,1)){values.push(m);if(values.length>2400)break;}return values;}
  function pickRate(rows,key){rows=rows.filter(r=>metric(r,key)!=null);if(!rows.length)return null;const rank=Math.max(...rows.map(r=>r.quality_rank||1));const best=rows.filter(r=>(r.quality_rank||1)===rank);const values=new Set(best.map(r=>Number(metric(r,key))));return values.size===1?best.at(-1):null;}
  return {monthsBetween,pickRate,escape,number,money,price,percent,month,date,cap,compare,metric,offsetMonth,utilityNames:{electricity:'Luce',gas:'Gas'}};
});
