const test=require('node:test');const assert=require('node:assert/strict');
const C=require('../src/energia/ui/assets/core.js');
test('tariff percentages keep missing values and zero baselines distinct',()=>{
  assert.equal(C.compare(null,'1').change,null);assert.equal(C.compare('0','1').change,null);
  assert.equal(C.compare('0','1').reason,'Base di confronto pari a zero');
  assert.ok(Math.abs(C.compare('0.10000000','0.12500000').change-25)<1e-10);
});
test('calendar offsets use the exact previous month and year',()=>{
  assert.equal(C.offsetMonth('2030-01',-1),'2029-12');assert.equal(C.offsetMonth('2030-04',-12),'2029-04');
});
test('invalid indices remain missing in charts rather than becoming zero',()=>{
  assert.equal(C.metric({index:null,index_as_printed:'0.8'},'index'),null);
  assert.equal(C.money(null),'—');assert.notEqual(C.money(0),'—');
});
test('tariff charts include missing months and prefer documented observations',()=>{
  assert.deepEqual(C.monthsBetween('2029-12','2030-02'),['2029-12','2030-01','2030-02']);
  const actual={quality_rank:3,variable:'0.1000'},estimated={quality_rank:1,variable:'0.9'};
  assert.equal(C.pickRate([estimated,actual],'variable'),actual);
  assert.equal(C.pickRate([{quality_rank:3,variable:'.1'},{quality_rank:3,variable:'.2'}],'variable'),null);
  assert.equal(C.pickRate([{quality_rank:3,index:null}], 'index'),null);
});
test('tariff trends respect the visible period while references use the full archive',()=>{
  const rates=[{month:'2029-03',variable:'.08',energy:'.06',fixed:'10',energy_fixed:'5'},
    {month:'2030-02',variable:'.10',energy:'.07',fixed:'12',energy_fixed:'6'},
    {month:'2030-03',variable:'.12',energy:'.08',fixed:'15',energy_fixed:'7'}];
  const visible=C.tariffMonths(rates,'2030-03','2030-03','variable');
  assert.equal(visible.length,1);assert.equal(visible[0].primary,'.12');
  assert.ok(Math.abs(C.tariffChange(rates,rates[2],'variable',-1).change-20)<1e-10);
  assert.ok(Math.abs(C.tariffChange(rates,rates[2],'variable',-12).change-50)<1e-10);
  assert.equal(C.tariffMonths(rates,'2030-03','2030-03','fixed')[0].secondary,'7');
  assert.ok(Math.abs(C.tariffChange(rates,rates[2],'fixed',-1).change-25)<1e-10);
});
test('monthly references distinguish gaps, incompatible observations, invalid values and zero',()=>{
  const current={month:'2030-03',variable:'.12',index:null};
  assert.match(C.tariffChange([],current,'variable',-1).reason,/Nessuna tariffa/);
  assert.match(C.tariffChange([{month:'2030-02',variable:'.1'},{month:'2030-02',variable:'.2'}],current,'variable',-1).reason,/Più valori/);
  assert.equal(C.tariffChange([{month:'2030-02',variable:'0'}],current,'variable',-1).change,null);
  assert.match(C.tariffChange([],current,'index',-1).reason,/non validato/);
  assert.equal(C.compare('.12','.12').change,0);
  assert.ok(Math.abs(C.compare('.10','.125').absolute-.025)<1e-10);
});
test('tariff history preserves missing months inside a selected interval',()=>{
  const rows=C.tariffMonths([{month:'2030-01',variable:'.1'},{month:'2030-03',variable:'.2'}],'2030-01','2030-03','variable');
  assert.deepEqual(rows.map(r=>r.month),['2030-01','2030-02','2030-03']);
  assert.equal(rows[1].primary,null);assert.match(rows[1].note,/Nessuna tariffa/);
  assert.deepEqual(C.tariffMonths([{month:'2030-03',variable:'.2'}],'2030-01','2030-01','variable'),[]);
});
test('bill searches include Italian month names, all periods and due dates',()=>{
  const rows=[{id:'jan',number:'SYNTH-JAN',issued_on:'2030-02-05',due_on:'2030-02-25',periods:[{starts_on:'2030-01-01',ends_on:'2030-01-31'}]},
    {id:'spring',number:'SYNTH-SPRING',issued_on:'2030-05-05',due_on:'2030-05-25',periods:[{starts_on:'2030-03-01',ends_on:'2030-04-30'}]}];
  assert.deepEqual(C.filterBills(rows,'APRILE').map(r=>r.id),['spring']);
  assert.deepEqual(C.filterBills(rows,'25/02/2030').map(r=>r.id),['jan']);
  assert.deepEqual(C.filterBills(rows,'','desc').map(r=>r.id),['spring','jan']);
  assert.deepEqual(C.filterBills(rows,'','asc').map(r=>r.id),['jan','spring']);
  assert.deepEqual(rows.map(r=>r.id),['jan','spring']);
});
test('context CSV keeps missing values distinct and protects spreadsheet formulas',()=>{
  const value=C.csv([['Value','Missing','Zero'],['=synthetic-formula',null,0],['semi;colon','quote"',-10]]);
  assert.ok(value.startsWith('\ufeff'));
  assert.ok(value.includes('"\'=synthetic-formula";"";"0"'));
  assert.ok(value.includes('"semi;colon";"quote""";"-10"'));
});

test('tariff tooltip changes match each plotted series and find references outside the visible range',()=>{
  const rates=[{month:'2029-03',variable:'.08',energy:'.04',fixed:'10',energy_fixed:'5'},
    {month:'2030-02',variable:'.10',energy:'.05',fixed:'12',energy_fixed:'6'},
    {month:'2030-03',variable:'.12',energy:'.06',fixed:'15',energy_fixed:'9'}];
  const row=C.tariffMonths(rates,'2030-03','2030-03','variable')[0];
  assert.ok(Math.abs(row.changes.primary.previousMonth.percentChange-20)<1e-10);
  assert.ok(Math.abs(row.changes.primary.previousYear.percentChange-50)<1e-10);
  assert.ok(Math.abs(row.changes.secondary.previousMonth.percentChange-20)<1e-10);
  const fixed=C.tariffMonths(rates,'2030-03','2030-03','fixed')[0];
  assert.ok(Math.abs(fixed.changes.primary.previousMonth.percentChange-25)<1e-10);
  assert.ok(Math.abs(fixed.changes.secondary.previousMonth.percentChange-50)<1e-10);
  const index=C.tariffMonths(rates,'2030-03','2030-03','index')[0];
  assert.equal(index.changes.primary.previousMonth.percentChange,null);
  assert.match(index.changes.primary.previousMonth.reason,/non validato/);
  assert.equal(index.changes.secondary,undefined);
});
test('tariff tooltip never turns missing, ambiguous or zero baselines into percentages',()=>{
  const rates=[{month:'2029-03',variable:'0'},{month:'2030-02',variable:'.1'},{month:'2030-02',variable:'.2'},
    {month:'2030-03',variable:'.12'},{month:'2030-05',variable:'.15'}];
  const rows=C.tariffMonths(rates,'2030-03','2030-05','variable');
  assert.equal(rows[0].changes.primary.previousMonth.percentChange,null);
  assert.match(rows[0].changes.primary.previousMonth.reason,/Più valori/);
  assert.match(rows[0].changes.primary.previousYear.reason,/zero/);
  assert.match(rows[1].changes.primary.previousMonth.reason,/Nessuna tariffa nel mese/);
  assert.match(rows[2].changes.primary.previousMonth.reason,/riferimento/);
});
