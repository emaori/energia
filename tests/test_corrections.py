"""Manual corrections retain original values, sources and revalidated decisions."""

from pathlib import Path
import tempfile
import unittest
from energia.demo import demo_records,invoice_pages,pdf_bytes
from energia.importer import Importer,ImportError,Upload
from energia.storage import Archive


class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'archive';self.importer=Importer(self.root)
        self.content=pdf_bytes(invoice_pages(demo_records()[0]))
        self.preview=self.importer.preview([Upload(name='synthetic.pdf',content=self.content)])
        self.invoice=self.preview.items[0].result.batch.invoices[0]

    def change(self,field,value,reason='Verificato sul PDF sintetico',**extra):
        return {'invoice_id':self.invoice.id,'field':field,'value':value,'reason':reason,**extra}

    def test_corrected_values_are_audited_revalidated_and_saved_without_altering_pdf(self):
        updated=self.importer.correct(self.preview.token,[self.change('consumptions.0.quantity','101.000')])
        self.assertFalse(self.root.exists())
        row=updated.items[0].result.batch.invoices[0]
        self.assertEqual(str(row.consumptions[0].quantity),'101.000')
        self.assertEqual(row.consumptions[0].source.method,'manual')
        audit=row.attributes['manual_corrections'][0]
        self.assertEqual(audit['original_value'],'100.0000')
        self.assertEqual(audit['value'],'101.000')
        self.assertEqual(audit['source']['document_id'],row.document_id)
        self.assertTrue(any(f.code=='consumption_mismatch' for f in updated.items[0].findings))
        with self.assertRaises(ImportError):self.importer.confirm(self.preview.token)
        result=self.importer.confirm(updated.token,accept_warnings=True)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            saved=db.get_invoice(result['invoice_ids'][0])
            self.assertEqual(saved.attributes['manual_corrections'][0],audit)
            self.assertEqual((self.root/db.get_document(saved.document_id).path).read_bytes(),self.content)

    def test_invalid_reason_type_path_and_page_do_not_replace_the_original_plan(self):
        cases=[self.change('consumptions.0.quantity','NaN'),self.change('service_total_cents',12.3),
               self.change('number','NEW',reason=''),self.change('id','tamper'),
               self.change('charges.999.amount_cents',1),self.change('issued_on','bad-date'),
               self.change('taxes.0.rate','0.1',page=999)]
        for change in cases:
            with self.subTest(field=change['field']),self.assertRaises(ImportError):
                self.importer.correct(self.preview.token,[change])
            self.assertEqual(self.importer.get_preview(self.preview.token).items[0].result.batch.invoices[0],self.invoice)

    def test_changed_identity_is_reclassified_and_zero_is_not_missing(self):
        updated=self.importer.correct(self.preview.token,[self.change('tv_license_cents',0),self.change('payable_total_cents',3190)])
        row=updated.items[0].result.batch.invoices[0]
        self.assertEqual(row.tv_license_cents,0)
        self.assertEqual(len(row.attributes['manual_corrections']),2)
        self.importer.confirm(updated.token)
        next_=self.importer.preview([Upload(name='second.pdf',content=self.content+b'\n% second\n')])
        changed=self.importer.correct(next_.token,[{'invoice_id':next_.items[0].result.batch.invoices[0].id,'field':'number','value':'V000000009999','reason':'Numero verificato'}])
        self.assertEqual(changed.items[0].status,'overlap')

    def test_discard_releases_the_preview(self):
        self.assertTrue(self.importer.discard(self.preview.token)['discarded'])
        with self.assertRaises(ImportError):self.importer.get_preview(self.preview.token)
