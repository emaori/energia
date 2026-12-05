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
