"""Undo keeps PDFs/history and refuses dependent or externally changed facts."""

from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from energia.demo import demo_records,invoice_pages,pdf_bytes
from energia.importer import Importer,ImportError,Upload
from energia.storage import Archive


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'archive';self.importer=Importer(self.root)

    def add(self,index):
        plan=self.importer.preview([Upload(name=f'synthetic-{index}.pdf',content=pdf_bytes(invoice_pages(demo_records()[index])))])
        return self.importer.confirm(plan.token,accept_warnings=True)

    def undo(self,batch):
        plan=self.importer.preview_undo(batch)
        return self.importer.undo(batch,plan['token'])

    def assert_code(self,code,action):
        with self.assertRaises(ImportError) as caught:action()
        self.assertEqual(caught.exception.code,code)

    def test_undo_removes_contribution_but_retains_pdf_and_history(self):
        batch=self.add(0)
        pdfs={p:p.read_bytes() for p in self.root.rglob('*.pdf')}
        plan=self.importer.preview_undo(batch['batch_id'])
        self.assertTrue(plan['retains_pdfs'])
        result=self.importer.undo(batch['batch_id'],plan['token'])
        self.assertTrue(result['undone'])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual(db.list_invoices(),[])
            self.assertEqual(db.get_invoice(batch['invoice_ids'][0]).status,'voided')
            history=db.import_history()[0]
            self.assertTrue(history['undone']);self.assertFalse(history['undo_available'])
            self.assertNotIn('undo_snapshot_json',history)
        self.assertEqual(pdfs,{p:p.read_bytes() for p in self.root.rglob('*.pdf')})
        self.assert_code('already_undone',lambda:self.importer.preview_undo(batch['batch_id']))

    def test_later_unrelated_import_does_not_prevent_targeted_undo(self):
        first=self.add(0);second=self.add(1)
        self.undo(first['batch_id'])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual([r.id for r in db.list_invoices()],second['invoice_ids'])

    def test_revision_dependency_must_be_undone_first_and_restores_prior_active_version(self):
        first=self.add(3)
        plan=self.importer.preview([Upload(name='revision.pdf',content=pdf_bytes(invoice_pages(demo_records()[4])))])
        second=self.importer.confirm(plan.token,replacements={plan.items[0].actions[0].invoice_id:first['invoice_ids'][0]})
        self.assert_code('dependent_import',lambda:self.importer.preview_undo(first['batch_id']))
        self.undo(second['batch_id'])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual([r.id for r in db.list_invoices()],first['invoice_ids'])
        self.undo(first['batch_id'])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(db.list_invoices(),[])

    def test_changed_facts_and_changed_archive_after_preview_are_refused(self):
        first=self.add(0)
        plan=self.importer.preview_undo(first['batch_id'])
        self.add(1)
        self.assert_code('stale_undo',lambda:self.importer.undo(first['batch_id'],plan['token']))
        with Archive(self.root/'energia.sqlite') as db:
            db.connection.execute('UPDATE invoices SET service_total_cents=9999 WHERE id=?',(first['invoice_ids'][0],))
        self.assert_code('modified_import',lambda:self.importer.preview_undo(first['batch_id']))

    def test_old_batch_without_snapshot_is_not_silently_reconstructed(self):
        first=self.add(0)
        with Archive(self.root/'energia.sqlite') as db:db.connection.execute('UPDATE import_batches SET undo_snapshot_json=NULL WHERE id=?',(first['batch_id'],))
        self.assert_code('undo_not_available',lambda:self.importer.preview_undo(first['batch_id']))

    def test_failure_rolls_back_status_and_event(self):
        first=self.add(0);plan=self.importer.preview_undo(first['batch_id'])
        with patch.object(Archive,'update_validation',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):self.importer.undo(first['batch_id'],plan['token'])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual(db.get_invoice(first['invoice_ids'][0]).status,'active')
            self.assertFalse(db.import_history()[0]['undone'])

    def test_undo_invalidates_pending_import_preview(self):
        first=self.add(0)
        plan=self.importer.preview([Upload(name='next.pdf',content=pdf_bytes(invoice_pages(demo_records()[3])))])
        self.undo(first['batch_id'])
        self.assert_code('stale_preview',lambda:self.importer.confirm(plan.token))
