"""Import transactions, explicit decisions and malicious archives; synthetic data only."""

from dataclasses import replace
from io import BytesIO
from pathlib import Path
import sqlite3
import stat
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from energia.demo import demo_records,invoice_pages,pdf_bytes
from energia.importer import Importer,ImportError,ImportLimits,Upload
from energia.model import Supply
from energia.schema import MIGRATIONS,migrate
from energia.storage import Archive


def upload(index=0,name='synthetic.pdf',trailer=b''):
    return Upload(name=name,content=pdf_bytes(invoice_pages(demo_records()[index]))+trailer)


def zip_upload(members):
    out=BytesIO()
    with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED) as archive:
        for name,content in members:archive.writestr(name,content)
    return Upload(name='synthetic.zip',content=out.getvalue())


class ImportTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'archive'
        self.importer=Importer(self.root)

    def assert_code(self,code,action):
        with self.assertRaises(ImportError) as caught:action()
        self.assertEqual(caught.exception.code,code)

    def confirm(self,index=0,**options):
        preview=self.importer.preview([upload(index)])
        return self.importer.confirm(preview.token,**options)

    def test_preview_has_no_files_and_confirm_is_repeatable_without_duplicates(self):
        preview=self.importer.preview([upload()])
        self.assertFalse(self.root.exists())
        self.assertEqual(preview.items[0].status,'new')
        self.assertNotIn('content',preview.report()['items'][0])
        result=self.importer.confirm(preview.token)
        self.assertEqual(result['inserted'],1)
        self.assertEqual(result['annual_summaries'][0]['service_total_cents'],3190)
        before={p.relative_to(self.root):p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        again=self.importer.preview([upload(name='another-name.pdf')])
        self.assertEqual(again.items[0].status,'duplicate_pdf')
        self.assertEqual(self.importer.confirm(again.token)['inserted'],0)
        self.assertEqual(before,{p.relative_to(self.root):p.read_bytes() for p in self.root.rglob('*') if p.is_file()})
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual(len(db.import_history()),1)
            document=db.list_documents()[0]
            self.assertEqual((self.root/document.path).read_bytes(),upload().content)
            self.assertEqual((self.root/document.path).stat().st_mode&0o777,0o600)

    def test_reprint_is_duplicate_by_invoice_identity_even_with_different_pdf_bytes(self):
        self.confirm()
        preview=self.importer.preview([upload(trailer=b'\n% synthetic reprint\n')])
        self.assertEqual(preview.items[0].status,'duplicate_identity')
        self.assertEqual(self.importer.confirm(preview.token)['inserted'],0)

    def test_zip_out_of_order_files_and_duplicate_inside_batch(self):
        z=zip_upload([('march.pdf',upload(3).content),('january.pdf',upload().content),('copy.pdf',upload().content)])
        preview=self.importer.preview([z])
        self.assertEqual([i.status for i in preview.items],['new','new','duplicate_in_batch'])
        result=self.importer.confirm(preview.token)
        self.assertEqual(result['inserted'],2)
        self.assertEqual(result['annual_summaries'][0]['service_total_cents'],3190+3608)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual([r.periods[0].starts_on.month for r in db.list_invoices()],[1,3])
            self.assertEqual(db.counts()['supplies'],1)

    def test_equal_reprints_inside_zip_are_duplicates_by_invoice_identity(self):
        preview=self.importer.preview([zip_upload([('original.pdf',upload().content),
                            ('reprint.pdf',upload(trailer=b'\n% synthetic reprint\n').content)])])
        self.assertEqual([i.status for i in preview.items],['new','duplicate_in_batch'])
        self.assertEqual(self.importer.confirm(preview.token)['inserted'],1)

    def test_revision_requires_a_choice_and_keeps_original_and_pdf(self):
        first=self.confirm(3)
        preview=self.importer.preview([upload(4)])
        item=preview.items[0]
        self.assertEqual(item.status,'revision')
        self.assert_code('revision_choice_required',lambda:self.importer.confirm(preview.token))
        result=self.importer.confirm(preview.token,replacements={item.actions[0].invoice_id:first['invoice_ids'][0]})
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            active=db.list_invoices()
            self.assertEqual(len(active),1)
            self.assertEqual((active[0].revision,active[0].service_total_cents),(2,3399))
            self.assertEqual(active[0].supersedes_id,first['invoice_ids'][0])
            self.assertEqual(db.get_invoice(first['invoice_ids'][0]).status,'superseded')
            self.assertEqual(db.counts()['documents'],2)
            self.assertEqual(len(db.import_history()),2)

    def test_overlapping_different_numbers_require_keep_both_or_replacement(self):
        self.confirm()
        pages=invoice_pages(demo_records()[0])
        pages[0]=[l.replace('V000000000001','V000000009999') for l in pages[0]]
        preview=self.importer.preview([Upload(name='supplement.pdf',content=pdf_bytes(pages))])
        self.assertEqual(preview.items[0].status,'overlap')
        self.assert_code('overlap_choice_required',lambda:self.importer.confirm(preview.token))
        self.importer.confirm(preview.token,keep_both=[preview.items[0].actions[0].invoice_id])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(len(db.list_invoices()),2)

    def test_two_competing_versions_in_zip_are_never_chosen_by_order(self):
        preview=self.importer.preview([zip_upload([('original.pdf',upload(3).content),('revision.pdf',upload(4).content)])])
        self.assert_code('conflicting_versions',lambda:self.importer.confirm(preview.token))
        self.assertFalse(self.root.exists())
        self.importer.confirm(preview.token,selected=[preview.items[1].token])
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(db.list_invoices()[0].service_total_cents,3399)

    def test_changed_archive_invalidates_preview(self):
        one=self.importer.preview([upload()])
        two=self.importer.preview([upload(3)])
        self.importer.confirm(two.token)
        self.assert_code('stale_preview',lambda:self.importer.confirm(one.token))
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(db.counts()['invoices'],1)

    def test_caller_cannot_mutate_the_server_side_plan(self):
        preview=self.importer.preview([upload()])
        preview.items[0].result.batch.invoices[0].attributes['private_test']='tampered'
        result=self.importer.confirm(preview.token)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertNotIn('private_test',db.get_invoice(result['invoice_ids'][0]).attributes)

    def test_warning_requires_explicit_acknowledgement(self):
        preview=self.importer.preview([upload(2)])
        self.assertTrue(any(f.code=='offer_formula_mismatch' for f in preview.items[0].findings))
        self.assert_code('review_required',lambda:self.importer.confirm(preview.token))
        self.importer.confirm(preview.token,accept_warnings=True)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertTrue(any(d.code=='validation:offer_formula_mismatch' for d in db.list_invoices()[0].discrepancies))

    def test_unsupported_file_requires_selection_of_valid_items(self):
        preview=self.importer.preview([zip_upload([('invoice.pdf',upload().content),('readme.txt',b'synthetic text')])])
        self.assertEqual(preview.items[1].error_code,'invalid_pdf')
        self.assert_code('selection_required',lambda:self.importer.confirm(preview.token))
        self.importer.confirm(preview.token,selected=[preview.items[0].token])

    def test_database_failure_rolls_back_rows_and_removes_only_new_pdfs(self):
        self.confirm()
        original_pdfs={p:p.read_bytes() for p in self.root.rglob('*.pdf')}
        preview=self.importer.preview([upload(3)])
        with patch.object(Archive,'add_invoice',side_effect=RuntimeError('synthetic failure')):
            with self.assertRaises(RuntimeError):self.importer.confirm(preview.token)
        self.assertEqual(original_pdfs,{p:p.read_bytes() for p in self.root.rglob('*.pdf')})
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual(db.counts()['invoices'],1)
            self.assertEqual(len(db.import_history()),1)

    def test_late_old_months_recompute_existing_annual_discrepancies(self):
        import calendar
        from datetime import date
        base=demo_records()[0]
        uploads=[]
        for month in range(1,13):
            record=replace(base,number=f'V00000000{month:04}',periods=(replace(base.periods[0],
                           starts_on=date(2030,month,1),ends_on=date(2030,month,calendar.monthrange(2030,month)[1])),))
            pages=invoice_pages(record)
            if month==12:
                pages[1]+=['PERIODO DA: Gennaio 2030 a Dicembre 2030','SPESA ANNUA: 1,00 €']
            uploads.append(Upload(name=f'month-{month}.pdf',content=pdf_bytes(pages)))
        last=self.importer.preview([uploads[-1]])
        original=self.importer.confirm(last.token)['invoice_ids'][0]
        past=self.importer.preview(list(reversed(uploads[:-1])))
        self.assertTrue(any(f['invoice_id']==original and f['finding']['code']=='annual_summary_mismatch' for f in past.archive_findings))
        self.assert_code('review_required',lambda:self.importer.confirm(past.token))
        self.importer.confirm(past.token,accept_warnings=True)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:
            self.assertEqual(len(db.list_invoices()),12)
            self.assertTrue(any(d.code=='validation:annual_summary_mismatch' for d in db.get_invoice(original).discrepancies))

    def test_existing_file_conflict_is_never_overwritten(self):
        preview=self.importer.preview([upload()])
        document=preview.items[0].result.batch.document
        path=self.root/document.path
        path.parent.mkdir(parents=True)
        path.write_bytes(b'preexisting sentinel')
        self.assert_code('document_conflict',lambda:self.importer.confirm(preview.token))
        self.assertEqual(path.read_bytes(),b'preexisting sentinel')
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(db.counts()['invoices'],0)

    def test_old_schema_preview_is_read_only_and_confirmation_migrates(self):
        self.root.mkdir()
        with sqlite3.connect(self.root/'energia.sqlite',isolation_level=None) as conn:migrate(conn,MIGRATIONS[:1])
        before=(self.root/'energia.sqlite').read_bytes()
        preview=self.importer.preview([upload()])
        self.assertEqual((self.root/'energia.sqlite').read_bytes(),before)
        self.importer.confirm(preview.token)
        with Archive(self.root/'energia.sqlite',read_only=True) as db:self.assertEqual(db.connection.execute('PRAGMA user_version').fetchone()[0],len(MIGRATIONS))

    def test_legacy_supply_without_meter_requires_explicit_link(self):
        self.root.mkdir()
        with Archive(self.root/'energia.sqlite') as db:db.add_supply(Supply(id='legacy',utility='electricity',label='Test legacy'))
        preview=self.importer.preview([upload()])
        self.assertEqual(preview.items[0].error_code,'supply_mapping_required')
        from energia.parsers import read_pdf
        source_id=self.importer.registry.parse(read_pdf(upload().content)).batch.supplies[0].id
        linked=self.importer.preview([upload()],supply_mapping={source_id:'legacy'})
        self.importer.confirm(linked.token)
        next_preview=self.importer.preview([upload(3)])
        self.assertEqual(next_preview.items[0].result.batch.supplies[0].id,'legacy')

    def test_symlinks_are_rejected_for_root_and_pdf_parent(self):
        real=Path(self.temp.name)/'real';real.mkdir()
        link=Path(self.temp.name)/'link';link.symlink_to(real,target_is_directory=True)
        self.assert_code('unsafe_destination',lambda:Importer(link))
        preview=self.importer.preview([upload()])
        self.root.mkdir()
        (self.root/'originals').symlink_to(real,target_is_directory=True)
        self.assert_code('unsafe_destination',lambda:self.importer.confirm(preview.token))
        self.assertEqual(list(real.iterdir()),[])

    def test_expired_preview_and_limits_are_explicit(self):
        importer=Importer(self.root,limits=ImportLimits(max_previews=1,preview_seconds=1))
        preview=importer.preview([upload()])
        self.assert_code('preview_limit',lambda:importer.preview([upload(3)]))
        with patch('energia.importer.time.monotonic',return_value=10**12):
            self.assert_code('preview_expired',lambda:importer.confirm(preview.token))
        self.assert_code('input_limit',lambda:Importer(self.root,limits=ImportLimits(max_upload_bytes=10)).preview([upload()]))

    def test_unsafe_duplicate_corrupt_and_oversized_zip_entries(self):
        symlink=zipfile.ZipInfo('link.pdf');symlink.create_system=3;symlink.external_attr=(stat.S_IFLNK|0o777)<<16
        cases=[zip_upload([('../escape.pdf',b'x')]),zip_upload([('/absolute.pdf',b'x')]),
               zip_upload([('same.pdf',b'a'),('same.pdf',b'b')]),zip_upload([(symlink,b'target')]),
               Upload(name='broken.zip',content=b'PKbroken')]
        for z in cases:
            with self.subTest(case=z.content[:8]):
                preview=self.importer.preview([z])
                self.assertEqual(preview.items[0].status,'error')
                self.importer.confirm(preview.token,selected=[])
        self.assertFalse(self.root.exists())
        bomb=zip_upload([('bomb.pdf',b'A'*100000)])
        p=self.importer.preview([bomb])
        self.assertEqual(p.items[0].error_code,'input_limit')
