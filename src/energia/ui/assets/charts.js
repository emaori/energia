(function () {
  'use strict';
  const C=window.Energia, E=C.escape;
  const formatMoney=v=>C.money(Math.round(v*100));
  const active = new Map();
  const focusListeners = new WeakMap();
  function niceMax(value) {
    if(!value||value<=0)return 1;
    const step=Math.pow(10,Math.floor(Math.log10(value)));
    const n=value/step;
    return (n<=1?1:n<=1.5?1.5:n<=2?2:n<=3?3:n<=4?4:n<=5?5:n<=6?6:n<=8?8:10)*step;
  }
  function renderChart(host, config) {
    const width=Math.max(230,Math.round(host.getBoundingClientRect().width));
    const height=config.height||266;
    const pad={top:18,right:12,bottom:35,left:config.yCurrency?51:45};
    const innerW=width-pad.left-pad.right,innerH=height-pad.top-pad.bottom;
    const data=config.rows,n=data.length;
    if(!n){host.innerHTML='<div class="empty-state"><p>Nessun dato nel periodo selezionato.</p></div>';return;}
    const top=config.type==='stacked'?Math.max(...data.map(r=>config.series.reduce((s,t)=>s+Math.max(0,r[t.key]||0),0))):Math.max(0,...data.flatMap(r=>config.series.map(s=>r[s.key]||0)));
    const bottom=config.type==='stacked'?Math.min(0,...data.map(r=>config.series.reduce((s,t)=>s+Math.min(0,r[t.key]||0),0))):Math.min(0,...data.flatMap(r=>config.series.map(s=>r[s.key]||0)));
    const max=niceMax(top*1.12),min=bottom<0?-niceMax(-bottom*1.12):0,xStep=innerW/n;
    const x=i=>pad.left+xStep*(i+.5), y=v=>pad.top+innerH*(max-v)/(max-min);
    let body='';
    const tickDecimals=max<2?2:max<10?1:0;
    for(let i=0;i<=4;i++){
      const val=min+(max-min)*i/4,yy=y(val);
      body+=`<line x1="${pad.left}" y1="${yy}" x2="${width-pad.right}" y2="${yy}" class="grid-line"/><text x="${pad.left-11}" y="${yy+4}" text-anchor="end">${E(C.number(val,tickDecimals))}${config.yCurrency?' €':''}</text>`;
    }
    const every=Math.max(1,Math.ceil(n/(width<450?6:12)));
    data.forEach((row,i)=>{
      if(i%every===0||i===n-1&&n<7)body+=`<text x="${x(i)}" y="${height-9}" text-anchor="middle">${E(C.month(row.month,'short'))}</text>`;
    });
    if(config.type==='stacked'){
      const barW=Math.min(36,xStep*.58);
      data.forEach((row,i)=>{
        let positive=0,negative=0;
        config.series.forEach((s,j)=>{
          const val=row[s.key];
          if(val==null)return;
          const base=val<0?negative:positive,h=Math.abs(y(base+val)-y(base));
          if(h>0)body+=`<rect x="${x(i)-barW/2}" y="${Math.min(y(base),y(base+val))}" width="${barW}" height="${h}" rx="${j===config.series.length-1?4:1}" fill="${s.color}"/>`;
          if(val<0)negative+=val;else positive+=val;
        });
      });
    }else if(config.type==='bars'){
      const barW=Math.min(33,xStep*.55),s=config.series[0];
      data.forEach((row,i)=>{const v=row[s.key];if(v!=null)body+=`<rect x="${x(i)-barW/2}" y="${Math.min(y(v),y(0))}" width="${barW}" height="${Math.abs(y(v)-y(0))}" rx="4" fill="${s.color}" opacity=".8"/>`;});
    }
    config.series.forEach((s,index)=>{
      if(config.type==='stacked'||config.type==='bars'&&index===0)return;
      const segments=[];let current=[];
      data.forEach((row,i)=>{const v=row[s.key];if(v==null){if(current.length)segments.push(current);current=[];}else current.push([x(i),y(v)]);});
      if(current.length)segments.push(current);
      segments.forEach(points=>{
        if(points.length>1)body+=`<polyline points="${points.map(p=>p.join(',')).join(' ')}" fill="none" stroke="${s.color}" stroke-width="${s.dashed?2:2.6}" stroke-linejoin="round" stroke-linecap="round"${s.dashed?' stroke-dasharray="5 5"':''}/>`;
      });
      data.forEach((row,i)=>{if(row[s.key]!=null)body+=`<circle class="point-dot" cx="${x(i)}" cy="${y(row[s.key])}" r="${width<450?3.5:4}" fill="${s.color}"/>`;});
    });
    const values=config.format||((v)=>C.number(v,1));
    const changesFor=(row,key)=>config.showChanges&&row.changes?.[key]?[['previousMonth','vs mese precedente'],['previousYear','vs stesso mese anno prima']].map(([name,label])=>({name,label,...row.changes[key][name]})):[];
    const changeText=change=>change.percentChange==null?(config.changeReason?.(change)||'Confronto non disponibile'):C.percent(change.percentChange);
    function tooltipSeries(row,series){
      const changes=changesFor(row,series.key);
      return `<div class="tooltip-series"><div class="tooltip-row"><span class="tooltip-key"><i class="swatch" style="--swatch:${series.color}"></i>${E(series.label)}</span><b>${E(row[series.key]==null?'—':values(row[series.key]))}</b></div>${changes.map(change=>`<div class="tooltip-comparison"><span>${E(change.label)}<small>${E(C.cap(C.month(change.month)))}${change.reason?' · '+E(changeText(change)):''}</small></span><b>${C.percent(change.percentChange)}</b></div>`).join('')}</div>`;
    }
    data.forEach((row,i)=>{
      const aria=C.cap(C.month(row.month))+': '+config.series.map(s=>s.label+' '+(row[s.key]==null?'dato non disponibile':values(row[s.key]))+changesFor(row,s.key).map(change=>', '+change.label+' ('+C.month(change.month)+'): '+changeText(change)).join('')).join('; ')+(config.onMonth?'. '+(config.monthActionLabel||'Apri dettaglio')+'.':'');
      body+=`<g class="chart-point" tabindex="0" role="${config.onMonth?'button':'img'}" data-index="${i}" aria-label="${E(aria)}"><rect class="hit-target" x="${pad.left+i*xStep}" y="${pad.top}" width="${xStep}" height="${innerH}"/><rect class="focus-marker" x="${pad.left+i*xStep+2}" y="${pad.top+2}" width="${Math.max(1,xStep-4)}" height="${innerH-4}" rx="4"/></g>`;
    });
    host.innerHTML=`<svg class="chart" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="group" aria-label="${E(config.title)}"><title>${E(config.title)}</title>${body}<line class="hover-line" hidden x1="0" y1="${pad.top}" x2="0" y2="${height-pad.bottom}"/></svg><div class="chart-tooltip${config.showChanges?' tariff-tooltip':''}" hidden></div>`;
    const tip=host.querySelector('.chart-tooltip'),hover=host.querySelector('.hover-line');
    function show(i){
      const row=data[i];if(!row)return;
      tip.innerHTML=`<strong>${E(C.cap(C.month(row.month)))}</strong>`+config.series.map(s=>tooltipSeries(row,s)).join('')+(row.note?`<div class="muted" style="margin-top:8px">${E(row.note)}</div>`:'');
      tip.hidden=false;tip.style.left=Math.max(0,Math.min(width-tip.offsetWidth,x(i)-tip.offsetWidth/2))+'px';tip.style.top='12px';
      hover.setAttribute('x1',x(i));hover.setAttribute('x2',x(i));hover.removeAttribute('hidden');
    }
    function hide(){tip.hidden=true;hover.setAttribute('hidden','');}
    host.onpointermove=event=>{const target=event.target.closest('.chart-point');if(target)show(+target.dataset.index);};
    host.onpointerleave=hide;
    focusListeners.get(host)?.abort();
    const focusEvents=new AbortController();focusListeners.set(host,focusEvents);
    host.addEventListener('focusin',event=>{const target=event.target.closest('.chart-point');if(target)show(+target.dataset.index);},{signal:focusEvents.signal});
    host.addEventListener('focusout',hide,{signal:focusEvents.signal});
    host.onclick=event=>{const target=event.target.closest('.chart-point');if(target&&config.onMonth){config.onMonth(data[+target.dataset.index].month);if(config.showChanges)hide();}};
    host.onkeydown=event=>{
      const target=event.target.closest('.chart-point');if(!target)return;
      const index=+target.dataset.index;
      if((event.key==='Enter'||event.key===' ')&&config.onMonth){event.preventDefault();config.onMonth(data[index].month);if(config.showChanges)hide();}
      if(event.key==='ArrowRight'||event.key==='ArrowLeft'){event.preventDefault();const next=Math.max(0,Math.min(n-1,index+(event.key==='ArrowRight'?1:-1)));host.querySelector(`[data-index="${next}"]`).focus();}
    };
  }
  function mount(id,config){const host=document.getElementById(id);if(!host)return;active.set(id,{host,config,width:Math.max(230,Math.round(host.getBoundingClientRect().width))});renderChart(host,config);}
  let frame=0;
  const observer=new ResizeObserver(()=>{cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{for(const [id,entry]of active){if(!entry.host.isConnected)active.delete(id);else{const width=Math.max(230,Math.round(entry.host.getBoundingClientRect().width));if(width!==entry.width){entry.width=width;renderChart(entry.host,entry.config);}}}});});
  function observe(){for(const entry of active.values())observer.observe(entry.host);}
  function clear(){observer.disconnect();for(const {host} of active.values())focusListeners.get(host)?.abort();active.clear();}
  window.EnergiaCharts={mount,observe,clear,formatMoney};
})();
