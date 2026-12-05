"""Checks keep discrepancies distinct from missing data and preserve all amounts."""

from dataclasses import replace
from datetime import date
from decimal import Decimal
import unittest
from energia.coverage import annual_change,annual_summary,coverage
from energia.demo import demo_records,invoice_pages,pdf_bytes
from energia.parsers import ParserRegistry,read_pdf
from energia.parsers.sorgenia import sorgenia_parsers
from energia.validation import validate_archive,validate_invoice


class ValidationTests(unittest.TestCase):
    def parse(self,index):
        expected=demo_records()[index]
        return ParserRegistry(sorgenia_parsers()).parse(read_pdf(pdf_bytes(invoice_pages(expected)))).batch.invoices[0]

    def test_formula_difference_keeps_original_index_and_unknown_financial_effect(self):
        invoice=self.parse(2)
        result=validate_invoice(invoice,'gas')
        self.assertTrue(result.can_import)
        self.assertTrue(result.needs_review)
        discrepancy=next(d for d in result.invoice.discrepancies if d.code=='validation:offer_formula_mismatch')
        self.assertIsNone(discrepancy.financial_effect_cents)
        self.assertEqual(discrepancy.details['category'],'document_discrepancy')
        index=next(t for t in result.invoice.tariffs if t.kind=='index')
        self.assertEqual(index.value,Decimal('0.80000000'))
        self.assertFalse(index.is_validated)
        self.assertEqual(result.invoice.service_total_cents,invoice.service_total_cents)
        self.assertEqual(validate_invoice(result.invoice,'gas').invoice,result.invoice)

    def test_good_electricity_formula_and_exact_tax_rows_do_not_raise_warnings(self):
        result=validate_invoice(self.parse(0),'electricity')
        self.assertFalse(result.needs_review)
        self.assertTrue(result.can_import)
        self.assertEqual(result.findings,())

    def test_missing_data_blocks_only_when_essential_and_is_not_zero(self):
        invoice=replace(self.parse(0),charges=(),taxes=())
        result=validate_invoice(invoice,'electricity')
        self.assertFalse(result.can_import)
        self.assertEqual(next(f for f in result.findings if f.code=='detail_missing').category,'missing_data')
        missing_tax=replace(self.parse(0),taxes=(replace(self.parse(0).taxes[1],taxable_cents=None),))
        finding=next(f for f in validate_invoice(missing_tax,'electricity').findings if f.code=='tax_terms_missing')
        self.assertEqual(finding.severity,'info')
        self.assertIsNone(missing_tax.taxes[0].taxable_cents)

    def test_totals_tax_bands_and_period_checks_report_without_correcting(self):
        original=self.parse(0)
        invoice=replace(original,service_total_cents=original.service_total_cents+100,
                        consumptions=(replace(original.consumptions[0],quantity=Decimal('99')), *original.consumptions[1:]),
                        taxes=(original.taxes[0],replace(original.taxes[1],amount_cents=900)),
                        charges=(replace(original.charges[0],amount_cents=9900),*original.charges[1:]))
        result=validate_invoice(invoice,'electricity')
        codes={f.code for f in result.findings}
        self.assertTrue({'total_mismatch','payable_mismatch','charge_amount_mismatch','tax_amount_mismatch','bands_mismatch','consumption_mismatch'}<=codes)
        self.assertEqual(result.invoice.charges,invoice.charges)
        self.assertEqual(result.invoice.taxes,invoice.taxes)
        self.assertTrue(all(d.financial_effect_cents is None for d in result.invoice.discrepancies))
        overlapping=replace(original,periods=(*original.periods,replace(original.periods[0],id='second-period')))
        self.assertIn('period_overlap',{f.code for f in validate_invoice(overlapping,'electricity').findings})

    def test_balanced_allocation_has_verified_zero_effect(self):
        invoice=self.parse(0)
        variable=sum(r.amount_cents for r in invoice.charges if r.category=='energy')
        fixed=sum(r.amount_cents for r in invoice.charges if r.category=='energy_fixed')
        invoice=replace(invoice,attributes={**invoice.attributes,'summary_charges':{
            'energy':{'amount_cents':variable-1,'source_page':2},
            'energy_fixed':{'amount_cents':fixed+1,'source_page':2}}})
        result=validate_invoice(invoice,'electricity')
        finding=next(d for d in result.invoice.discrepancies if d.code=='validation:cost_allocation')
        self.assertEqual(finding.financial_effect_cents,0)
        self.assertEqual(finding.status,'verified_no_total_impact')
        self.assertFalse(result.needs_review)

    def test_unrecognized_formula_is_not_evaluated(self):
        invoice=self.parse(0)
        invoice=replace(invoice,attributes={**invoice.attributes,'formula_as_printed':'__import__("os").system("anything")'})
        result=validate_invoice(invoice,'electricity')
        self.assertIn('formula_not_comparable',{f.code for f in result.findings})


class CoverageTests(unittest.TestCase):
    def month(self,year,month,amount=1000):
        import calendar
        record=demo_records()[0]
        period=replace(record.periods[0],starts_on=date(year,month,1),ends_on=date(year,month,calendar.monthrange(year,month)[1]))
        return replace(record,id=f'{year}-{month}',periods=(period,),service_total_cents=amount,payable_total_cents=amount)

    def test_missing_and_estimated_days_are_not_filled(self):
        rows=[self.month(2030,1),self.month(2030,3)]
        result=coverage(rows,date(2030,1,1),date(2030,3,31))
        self.assertFalse(result.complete)
        self.assertEqual(result.covered_days,62)
        self.assertEqual(result.missing_ranges,((date(2030,2,1),date(2030,2,28)),))
        feb=self.month(2030,2)
        rows.append(replace(feb,periods=(replace(feb.periods[0],allocation='estimated'),)))
        self.assertEqual(coverage(rows,date(2030,1,1),date(2030,3,31)).estimated_days,28)

    def test_annual_changes_require_matching_coverage_and_ignore_superseded(self):
        rows=[self.month(2029,1),self.month(2030,1,1200),self.month(2030,2,1200)]
        before=annual_summary(rows,2029)
        self.assertIsNone(annual_change(before,annual_summary(rows,2030)))
        rows[-1]=replace(rows[-1],status='superseded')
        after=annual_summary(rows,2030)
        self.assertEqual(annual_change(before,after),Decimal('20.0'))
        self.assertEqual(after.service_total_cents,1200)

    def test_supplier_rolling_summary_waits_for_documented_full_window(self):
        rows=[self.month(2030,m) for m in range(1,13)]
        annual={'start':'2030-01-01','end':'2030-12-31','expense_cents':11900,'source_page':1}
        rows[-1]=replace(rows[-1],attributes={'supplier_annual_summary':annual})
        utility={rows[0].supply_id:'electricity'}
        incomplete=validate_archive(rows[1:],utility)
        self.assertFalse(any(f.code=='annual_summary_mismatch' for r in incomplete for f in r.findings))
        complete=validate_archive(rows,utility)
        findings=[f for r in complete for f in r.findings if f.code=='annual_summary_mismatch']
        self.assertEqual(len(findings),1)
        self.assertEqual(findings[0].details['invoices_cents'],12000)
        self.assertIsNone(findings[0].financial_effect_cents)

    def test_cross_year_amounts_and_combined_supply_coverage_are_not_invented(self):
        row=self.month(2030,1)
        cross=replace(row,periods=(replace(row.periods[0],starts_on=date(2029,12,1)),))
        result=annual_summary([cross],2030)
        self.assertEqual(result.service_total_cents,0)
        self.assertEqual(result.excluded_invoice_ids,(row.id,))
        with self.assertRaises(ValueError):annual_summary([row,replace(row,id='gas',supply_id='other')],2030)
