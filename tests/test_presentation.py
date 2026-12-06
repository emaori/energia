"""Discrepancy evidence remains structured and links only to registered documents."""

from dataclasses import replace
import unittest
from energia.demo import demo_records
from energia.model import Discrepancy,Document
from energia.presentation import discrepancy_view


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.invoice=demo_records()[2]
        self.doc=Document(id=self.invoice.document_id,path='originals/synthetic.pdf',sha256='0'*64,page_count=3)

    def view(self,details,**options):
        d=Discrepancy(code='synthetic-evidence',title='Synthetic comparison',description='Fictional data',
                      source=self.invoice.tariffs[0].source,details=details,**options)
        return discrepancy_view(d,self.invoice,'gas',[self.invoice],{self.doc.id:self.doc})

    def test_legacy_evidence_preserves_values_explanation_and_valid_source_pages(self):
        legacy={'category':'cost_allocation','comparisons':[{'label':'Synthetic summary','value':2010,'unit':'EUR_cent'},
                {'label':'Synthetic detail','value':2000,'unit':'EUR_cent'}],
                'difference':{'value':10,'unit':'EUR_cent'},'display_rule':'Synthetic explanation',
                'resolution':{'note':'Synthetic resolution'},'sources':[{'pdf_path':self.doc.path,'pages':[1,3,999]}]}
        result=self.view({'legacy':legacy},financial_effect_cents=0,status='verified_no_total_impact')
        self.assertEqual(result['comparisons'],legacy['comparisons'])
        self.assertEqual(result['difference']['value'],10)
        self.assertEqual(result['display_rule'],'Synthetic explanation')
        self.assertEqual(result['resolution_note'],'Synthetic resolution')
        self.assertEqual({s['page'] for s in result['pdf_sources']},{1,2,3})
        self.assertEqual(result['financial_effect_cents'],0)

    def test_native_cents_and_exact_decimal_values_remain_distinct(self):
        result=self.view({'printed_cents':100,'detailed_cents':102})
        self.assertEqual(result['difference'],{'value':2,'unit':'EUR_cent'})
        result=self.view({'box_value':'0.123456789','applied_value':'0.100000000'})
        self.assertEqual(result['difference'],{'value':'0.023456789','unit':'EUR/Smc'})
        self.assertIsNone(result['financial_effect_cents'])

    def test_unregistered_paths_never_become_source_urls(self):
        result=self.view({'legacy':{'sources':[{'pdf_path':'../../private.pdf','pages':[1]}]}})
        self.assertTrue(all(s['pdf_url'].startswith('/api/invoices/') for s in result['pdf_sources']))
        self.assertNotIn('private.pdf',str(result['pdf_sources']))

    def test_missing_evidence_does_not_invent_zero_or_a_difference(self):
        result=self.view({'category':'missing_data','row':2})
        self.assertEqual(result['comparisons'],[])
        self.assertIsNone(result['difference'])
        self.assertIsNone(result['financial_effect_cents'])
