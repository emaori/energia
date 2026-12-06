"""Documented allocations, complete coverage and source preference invariants."""

import calendar
from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest
from energia.analytics import allocations,build_dashboard,split_cents
from energia.demo import demo_records
from energia.model import Charge,Consumption,Document,Invoice,Period,Source,Supply,Tariff,Tax
from energia.storage import Archive


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.db=Archive();self.addCleanup(self.db.close)
        self.db.add_document(Document(id='synthetic-doc',path='originals/synthetic.pdf',sha256='0'*64,page_count=3))
        self.source=Source(document_id='synthetic-doc',page=1,method='synthetic',locator='Synthetic model test')
        for utility in ('electricity','gas'):
            self.db.add_supply(Supply(id=utility,utility=utility,label='Synthetic '+utility,source=self.source))

    def add(self,utility,year,month,*,suffix='',method='synthetic',start_day=1,quantity='100'):
        identifier=f'{utility}-{year}-{month}{suffix}'
        source=replace(self.source,method=method)
        period=Period(id=identifier+':period',starts_on=date(year,month,start_day),ends_on=date(year,month,calendar.monthrange(year,month)[1]),source=source)
        invoice=Invoice(id=identifier,supply_id=utility,supplier='Synthetic',number=identifier,document_id='synthetic-doc',
                        issued_on=date(year,month,20),due_on=date(year,month,25),service_total_cents=100,payable_total_cents=100,
                        periods=(period,),consumptions=(Consumption(quantity=Decimal(quantity),unit='kWh' if utility=='electricity' else 'Smc',
                        period_id=period.id,kind='reconstructed' if method=='reconstructed' else 'actual',source=source),),
                        tariffs=tuple(Tariff(label=kind,kind=kind,value=Decimal(value),unit='EUR/kWh',source=source) for kind,value in [('energy','.1'),('network','.0'),('variable_total','.1')]),
                        charges=(Charge(label='Energy',category='energy',amount_cents=100,period_id=period.id,source=source),),
                        taxes=(Tax(label='VAT',kind='vat',amount_cents=0,period_id=period.id,source=source),))
        self.db.add_invoice(invoice)
        return invoice

    def test_signed_cent_allocation_preserves_total(self):
        for amount in (100,-100,1,-1,0):
            parts=split_cents(amount,{'2030-03':31,'2030-04':30})
            self.assertEqual(sum(parts.values()),amount)
            self.assertTrue(all(v>=0 for v in parts.values()) if amount>=0 else all(v<=0 for v in parts.values()))

    def test_documented_monthly_rows_take_precedence_over_daily_estimates(self):
        base=demo_records()[5]
        charges=tuple(Charge(label='Energy',category='energy',amount_cents=amount,period_id=p.id,source=p.source) for p,amount in zip(base.periods,(5000,6000)))
        taxes=tuple(Tax(label='VAT',kind='vat',amount_cents=amount,period_id=p.id,source=p.source) for p,amount in zip(base.periods,(500,600)))
        row=replace(base,charges=charges,taxes=taxes,service_total_cents=12100,payable_total_cents=12100)
        service,tv,estimated=allocations(row,True)
        self.assertEqual(service,{'2030-03':5500,'2030-04':6600})
        self.assertFalse(estimated)

    def test_twelve_month_labels_do_not_make_partial_day_coverage_complete(self):
        for month in range(1,13):
            self.add('electricity',2030,month,start_day=2)
            self.add('gas',2030,month,start_day=2)
        data=build_dashboard(self.db)
        self.assertEqual(len(data['annual'][0]['months']['electricity']),12)
        self.assertFalse(data['annual'][0]['complete'])
        self.assertFalse(data['annual'][0]['complete_by_utility']['electricity'])
        self.assertTrue(all(not r['complete'] for r in data['monthly']))

    def test_documented_values_override_reconstructed_values_for_the_same_interval(self):
        documented=self.add('electricity',2029,1,quantity='100')
        reconstructed=self.add('electricity',2029,1,suffix='-estimate',quantity='999',method='reconstructed')
        data=build_dashboard(self.db)
        self.assertEqual(data['monthly'][0]['electricity']['quantity'],'100')
        self.assertEqual(data['latest']['electricity']['invoice_id'],documented.id)
        self.add('electricity',2030,1,quantity='150')
        data=build_dashboard(self.db,start='2030-01',end='2030-01')
        self.assertEqual(data['monthly'][0]['electricity']['previous_quantity'],'100')
        self.assertEqual(data['monthly'][0]['electricity']['previous_method'],'document')

    def test_consumption_change_uses_only_matching_complete_months_and_supply(self):
        self.add('electricity',2029,1,quantity='100')
        self.add('electricity',2030,1,quantity='150')
        self.add('electricity',2030,2,quantity='900')
        c=build_dashboard(self.db,start='2030-01',end='2030-02')['stats']['electricity']['consumption_comparison']
        self.assertEqual(c['percent_change'],'50.0')
        self.assertEqual(c['current_quantity'],'150')
        self.assertEqual(c['pair_count'],1)
        self.assertTrue(c['partial'])
        self.db.add_supply(Supply(id='new-home',utility='electricity',label='Synthetic second home',source=self.source))
        self.db.connection.execute("UPDATE invoices SET supply_id='new-home' WHERE id='electricity-2030-1'")
        c=build_dashboard(self.db,start='2030-01',end='2030-02')['stats']['electricity']['consumption_comparison']
        self.assertIsNone(c['percent_change'])
        self.assertEqual(c['pair_count'],0)

    def test_first_calendar_year_has_no_invalid_previous_year(self):
        self.add('electricity',1,1,quantity='100')
        c=build_dashboard(self.db,start='0001-01',end='0001-01')['stats']['electricity']['consumption_comparison']
        self.assertEqual(c['reason'],'no_comparable_months')

    def test_partial_previous_month_is_not_a_comparable_baseline(self):
        self.add('electricity',2029,1,start_day=2,quantity='100')
        self.add('electricity',2030,1,quantity='150')
        c=build_dashboard(self.db,start='2030-01',end='2030-01')['stats']['electricity']['consumption_comparison']
        self.assertEqual(c['reason'],'no_comparable_months')
        self.assertIsNone(c['percent_change'])

    def test_zero_and_reconstructed_consumption_baselines_stay_explicit(self):
        before=self.add('electricity',2029,1,quantity='0')
        now=self.add('electricity',2030,1,quantity='150')
        c=build_dashboard(self.db,start='2030-01',end='2030-01')['stats']['electricity']['consumption_comparison']
        self.assertEqual(c['reason'],'zero_baseline')
        self.assertIsNone(c['percent_change'])
        self.db.connection.execute("UPDATE consumptions SET quantity='100',kind='reconstructed' WHERE invoice_id=?",(before.id,))
        c=build_dashboard(self.db,start='2030-01',end='2030-01')['stats']['electricity']['consumption_comparison']
        self.assertEqual(c['percent_change'],'50.0')
        self.assertEqual(c['reconstructed_pairs'],1)

    def test_expense_parts_preserve_header_and_partial_allocation_exactly(self):
        from energia.analytics import expense_parts
        from energia.demo import demo_records
        invoice=demo_records()[5]
        parts,missing,tv_missing,estimated=expense_parts(invoice,'2030-03','2030-03')
        self.assertTrue(missing)
        self.assertEqual(sum(v for k,v in parts.items() if k!='tv_cents'),0)
        estimated_parts,missing,_,estimated=expense_parts(invoice,'2030-03','2030-03',True)
        self.assertFalse(missing)
        self.assertTrue(estimated)
        self.assertEqual(sum(v for k,v in estimated_parts.items() if k!='tv_cents'),allocations(invoice,True)[0]['2030-03'])
        changed=replace(invoice,service_total_cents=invoice.service_total_cents+1,payable_total_cents=invoice.payable_total_cents+1)
        parts,missing,_,_=expense_parts(changed,'2030-03','2030-04')
        self.assertFalse(missing)
        self.assertEqual(parts['reconciliation_cents'],1)
        self.assertEqual(sum(v for k,v in parts.items() if k!='tv_cents'),changed.service_total_cents)

    def test_complete_one_utility_year_is_distinct_from_partial_combined_year(self):
        for month in range(1,13):self.add('electricity',2030,month)
        year=build_dashboard(self.db)['annual'][0]
        self.assertTrue(year['complete_by_utility']['electricity'])
        self.assertFalse(year['complete'])
