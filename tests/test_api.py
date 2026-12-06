"""HTTP integration with an isolated synthetic archive and real PDF bytes."""

from http.client import HTTPConnection
from io import BytesIO
import json
from pathlib import Path
import tempfile
from threading import Thread
from urllib.parse import quote
import unittest

from energia.demo import generate_demo, demo_records,invoice_pages,pdf_bytes
from energia.server import create_server
from energia.storage import Archive


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=generate_demo(Path(self.temp.name)/'demo')
        self.server=create_server(port=0,data_dir=self.root)
        self.thread=Thread(target=self.server.serve_forever,daemon=True);self.thread.start()
        self.addCleanup(self.close_server)
        self.token=self.server.app.csrf_token

    def close_server(self):
        self.server.shutdown();self.server.server_close();self.thread.join(5)

    def request(self,path,method='GET',body=None,headers=None):
        connection=HTTPConnection('127.0.0.1',self.server.server_address[1],timeout=10)
        try:
            connection.request(method,path,body=body,headers=headers or {})
            response=connection.getresponse();data=response.read()
            return response.status,dict(response.getheaders()),data
        finally:connection.close()

    def get(self,path):
        status,_,body=self.request(path)
        self.assertEqual(status,200,body)
        return json.loads(body)

    def test_backup_download_and_validated_confirmed_restore(self):
        from energia.backup import verified_backup
        status,_,_=self.request('/api/backups/download','POST',b'{}',{'Content-Type':'application/json'})
        self.assertEqual(status,403)
        headers={'X-Energia-Token':self.token,'Content-Type':'application/json'}
        status,meta,content=self.request('/api/backups/download','POST',b'{}',headers)
        self.assertEqual((status,meta['Content-Type']),(200,'application/zip'))
        output=Path(self.temp.name)/'download.zip';output.write_bytes(content)
        with verified_backup(output) as (_,report):self.assertEqual(report['invoice_count'],6)
        with Archive(self.root/'energia.sqlite') as archive:archive.set_invoice_status('gas-jan','voided')
        status,_,body=self.request('/api/backups/restore-preview','POST',content,{'X-Energia-Token':self.token,'Content-Type':'application/zip'})
        self.assertEqual(status,201,body)
        plan=json.loads(body)
        self.assertEqual(self.get('/api/invoices/gas-jan')['status'],'voided')
        status,_,_=self.request('/api/backups/restore','POST',json.dumps({'token':plan['token']}).encode(),headers)
        self.assertEqual(status,400)
        status,_,body=self.request('/api/backups/restore','POST',json.dumps({'token':plan['token'],'confirm':True}).encode(),headers)
        self.assertEqual(status,201,body)
        self.assertTrue((self.root/'backups'/json.loads(body)['previous_backup']).is_file())
        self.assertEqual(self.get('/api/invoices/gas-jan')['status'],'active')
        self.assertEqual(self.request('/api/invoices/gas-jan/pdf')[0],200)
        status,_,_=self.request('/api/backups/restore-preview','POST',b'broken',{'X-Energia-Token':self.token,'Content-Type':'application/zip'})
        self.assertEqual(status,400)

    def test_dashboard_uses_active_invoices_exact_decimal_prices_and_documented_gaps(self):
        result=self.get('/api/dashboard')
        self.assertEqual(len(result['invoices']),5)
        self.assertEqual(sum(r['service_cents'] for r in result['stats'].values()),30733)
        self.assertEqual(result['years'],[2030])
        self.assertEqual(result['latest']['gas']['month'],'2030-04')
        self.assertEqual(result['latest']['gas']['variable'],'0.70000000')
        feb=next(r for r in result['monthly'] if r['month']=='2030-02')
        self.assertIsNone(feb['electricity']['service_cents'])
        self.assertFalse(feb['complete'])
        march=next(r for r in result['monthly'] if r['month']=='2030-03')
        self.assertIsNone(march['gas']['service_cents'])
        self.assertTrue(march['gas']['missing'])
        self.assertEqual(result['unallocated_invoice_ids'],['gas-mar-apr'])

    def test_issue_and_due_annual_totals_group_all_selected_consumption_invoices(self):
        for basis in ('issue','due'):
            result=self.get('/api/dashboard?basis='+basis)
            self.assertEqual(sum(r['total_cents'] for r in result['annual']),30733)
            self.assertEqual(len(result['invoices']),5)
        result=self.get('/api/dashboard?utility=electricity')
        self.assertEqual(result['stats']['gas']['invoice_count'],0)
        self.assertTrue(all(r['utility']=='electricity' for r in result['tariffs']))

    def test_tariff_offer_components_keep_source_and_latest_reference_outside_filter(self):
        data=self.get('/api/dashboard?utility=electricity&start=2030-01&end=2030-01')
        latest=data['latest']['electricity']
        self.assertEqual(latest['month'],'2030-03')
        self.assertTrue(latest['offer_components'])
        self.assertTrue(all(c['source']['document_id'] and c['source']['page'] for c in latest['offer_components']))
        rows=self.get('/api/tariffs?utility=gas')['tariffs']
        feb=next(r for r in rows if r['month']=='2030-02')
        self.assertIsNone(feb['index'])
        self.assertTrue(any(c['kind']=='index' and not c['is_validated'] for c in feb['offer_components']))

    def test_spending_breakdown_and_monthly_indicators_reconcile_without_inventing_allocations(self):
        data=self.get('/api/dashboard')
        for utility,total in data['stats'].items():
            parts=total['breakdown']
            self.assertEqual(sum(parts[k] for k in ('variable_cents','fixed_cents','taxes_cents','other_cents','reconciliation_cents')),total['service_cents'])
            self.assertEqual(parts['tv_cents'],total['tv_cents'])
        electricity=data['stats']['electricity']['spending']
        self.assertTrue(electricity['without_tv']['complete'])
        self.assertEqual(electricity['month_count'],2)
        self.assertEqual(electricity['without_tv']['mean_cents'],'3294.5')
        self.assertEqual(electricity['with_tv']['mean_cents'],'4194.5')
        self.assertFalse(data['stats']['gas']['spending']['without_tv']['complete'])
        self.assertIsNone(data['stats']['gas']['spending']['without_tv']['highest'])
        partial=self.get('/api/dashboard?utility=gas&start=2030-03&end=2030-03')['stats']['gas']
        self.assertTrue(partial['breakdown']['unallocated_invoice_ids'])
        self.assertIsNone(partial['spending']['without_tv']['mean_cents'])

    def test_bill_search_order_and_csv_use_the_same_visible_records(self):
        import csv
        from io import StringIO
        rows=self.get('/api/invoices?utility=electricity&search=MARZO&sort=asc')['invoices']
        self.assertEqual([r['id'] for r in rows],['luce-mar-r2'])
        self.assertEqual([r['id'] for r in self.get('/api/invoices?utility=gas&search=aprile')['invoices']],['gas-mar-apr'])
        ordered=self.get('/api/invoices?utility=electricity&sort=asc')['invoices']
        self.assertEqual([r['id'] for r in ordered],['luce-jan','luce-mar-r2'])
        status,_,content=self.request('/api/exports/invoices.csv?utility=electricity&search=marzo&sort=asc')
        self.assertEqual(status,200)
        records=list(csv.reader(StringIO(content.decode('utf-8-sig')),delimiter=';'))
        self.assertEqual(len(records),2)
        self.assertEqual(records[1][1],rows[0]['number'])
        self.assertEqual(self.request('/api/invoices?sort=wrong')[0],400)
        self.assertEqual(self.request('/api/invoices?search='+'x'*201)[0],400)
        self.assertEqual(self.request('/api/dashboard?search=marzo')[0],400)

    def test_discrepancies_expose_evidence_and_registered_pdf_page_links(self):
        item=self.get('/api/discrepancies')['discrepancies'][0]
        self.assertEqual(item['category'],'tariff_representation')
        self.assertEqual(len(item['comparisons']),3)
        self.assertTrue(item['display_rule'])
        self.assertTrue(item['pdf_sources'])
        self.assertTrue(all(source['pdf_url'].startswith('/api/invoices/') and '#page=' in source['pdf_url'] for source in item['pdf_sources']))

    def test_partial_month_filter_never_assigns_the_entire_bimonthly_bill(self):
        result=self.get('/api/dashboard?start=2030-03&end=2030-03')
        self.assertEqual(result['stats']['gas']['service_cents'],0)
        self.assertEqual(result['stats']['gas']['unallocated_invoice_ids'],['gas-mar-apr'])
        self.assertEqual(result['annual'][0]['gas_cents'],0)
        self.assertEqual(result['annual'][0]['unallocated_invoice_ids'],['gas-mar-apr'])

    def test_explicit_daily_allocation_preserves_integer_totals_and_marks_estimates(self):
        result=self.get('/api/dashboard?allocation=days')
        months=[m['gas'] for m in result['monthly'] if m['month'] in ('2030-03','2030-04')]
        self.assertEqual(sum(m['service_cents'] for m in months),11440)
        self.assertTrue(all(m['estimated'] for m in months))

    def test_revision_history_filter_and_invoice_detail(self):
        self.assertEqual(len(self.get('/api/invoices?include_inactive=1')['invoices']),6)
        result=self.get('/api/invoices?utility=electricity&start=2030-03&end=2030-03')['invoices']
        self.assertEqual([r['id'] for r in result],['luce-mar-r2'])
        self.assertEqual(self.get('/api/invoices/luce-mar-r2')['revision'],2)

    def test_pdf_by_database_id_head_and_protected_paths(self):
        status,headers,content=self.request('/api/invoices/gas-jan/pdf')
        self.assertEqual(status,200)
        self.assertEqual(headers['Content-Type'],'application/pdf')
        self.assertEqual(content,(self.root/'originals/gas-jan.pdf').read_bytes())
        status,head,body=self.request('/api/invoices/gas-jan/pdf','HEAD')
        self.assertEqual(body,b'');self.assertEqual(int(head['Content-Length']),len(content))
        for path in ('/api/invoices/missing/pdf','/originals/gas-jan.pdf','/api/invoices/../../LICENSE/pdf'):
            self.assertEqual(self.request(path)[0],404)
        with Archive(self.root/'energia.sqlite') as archive:
            archive.connection.execute("UPDATE documents SET path='originals/link.pdf' WHERE id='doc-gas-jan'")
        (self.root/'originals/link.pdf').symlink_to(self.root/'originals/gas-jan.pdf')
        self.assertEqual(self.request('/api/invoices/gas-jan/pdf')[0],404)

    def test_filters_invalid_host_and_query_have_consistent_errors(self):
        for query in ('start=2030-99','start=2031-01&end=2030-01','basis=bad','unknown=value','start=0001-01&end=9999-12','start=2030-01&start=2030-02'):
            status,_,body=self.request('/api/dashboard?'+query)
            self.assertEqual(status,400,body);self.assertIn('code',json.loads(body)['error'])
        self.assertEqual(self.request('/api/dashboard',headers={'Host':'evil.example'})[0],403)
        self.assertEqual(self.request('/api/dashboard?supply_id=missing')[0],404)

    def test_post_requires_session_token_origin_and_bounded_body(self):
        self.assertEqual(self.request('/api/imports/anything/confirm','POST',b'{}',{'Content-Type':'application/json'})[0],403)
        headers={'Content-Type':'application/json','X-Energia-Token':self.token,'Origin':'http://evil.example'}
        self.assertEqual(self.request('/api/imports/anything/confirm','POST',b'{}',headers)[0],403)
        headers={'Content-Type':'application/json','X-Energia-Token':self.token,'Content-Length':'999999999'}
        self.assertEqual(self.request('/api/imports/anything/confirm','POST',b'',headers)[0],413)

    def test_multipart_preview_and_confirm_duplicate_do_not_write(self):
        before=(self.root/'energia.sqlite').read_bytes()
        boundary='energia-synthetic-boundary'
        content=(self.root/'originals/luce-jan.pdf').read_bytes()
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="test.pdf"\r\nContent-Type: application/pdf\r\n\r\n').encode()+content+f'\r\n--{boundary}--\r\n'.encode()
        status,_,data=self.request('/api/imports/preview','POST',body,{'Content-Type':'multipart/form-data; boundary='+boundary,'X-Energia-Token':self.token})
        self.assertEqual(status,201,data)
        preview=json.loads(data);self.assertEqual(preview['items'][0]['status'],'duplicate_pdf')
        status,_,data=self.request('/api/imports/'+preview['token']+'/confirm','POST',b'{}',{'Content-Type':'application/json','X-Energia-Token':self.token})
        self.assertEqual(status,201,data);self.assertEqual(json.loads(data)['inserted'],0)
        self.assertEqual(before,(self.root/'energia.sqlite').read_bytes())

    def test_http_preview_pdf_manual_correction_and_confirm(self):
        from dataclasses import replace
        from datetime import date
        row=demo_records()[0]
        row=replace(row,number='V000000009999',periods=(replace(row.periods[0],starts_on=date(2030,5,1),ends_on=date(2030,5,31)),))
        content=pdf_bytes(invoice_pages(row));boundary='synthetic-correction-boundary'
        body=(f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="test.pdf"\r\n\r\n').encode()+content+f'\r\n--{boundary}--\r\n'.encode()
        _,_,raw=self.request('/api/imports/preview','POST',body,{'Content-Type':'multipart/form-data; boundary='+boundary,'X-Energia-Token':self.token})
        plan=json.loads(raw);item=plan['items'][0]
        status,_,pdf=self.request('/api/imports/'+plan['token']+'/files/'+item['token']+'/pdf')
        self.assertEqual(status,200);self.assertEqual(pdf,content)
        changes={'corrections':[{'invoice_id':item['result']['batch']['invoices'][0]['id'],'field':'consumptions.0.quantity','value':'101.0000','reason':'Verifica sintetica','page':3}]}
        headers={'Content-Type':'application/json','X-Energia-Token':self.token}
        status,_,raw=self.request('/api/imports/'+plan['token']+'/corrections','POST',json.dumps(changes).encode(),headers)
        self.assertEqual(status,201,raw)
        updated=json.loads(raw)
        status,_,raw=self.request('/api/imports/'+updated['token']+'/confirm','POST',b'{}',headers)
        self.assertEqual(status,409)
        status,_,raw=self.request('/api/imports/'+updated['token']+'/confirm','POST',b'{"accept_warnings":true}',headers)
        self.assertEqual(status,201,raw)
        saved=self.get('/api/invoices/'+json.loads(raw)['invoice_ids'][0])
        self.assertEqual(saved['attributes']['manual_corrections'][0]['original_value'],'100.0000')
        self.assertEqual(saved['consumptions'][0]['source']['method'],'manual')

    def test_csv_is_downloadable_and_preserves_cents(self):
        with Archive(self.root/'energia.sqlite') as archive:
            archive.connection.execute("UPDATE invoices SET number=? WHERE id='gas-jan'",('=UNTRUSTED',))
        status,headers,body=self.request('/api/exports/invoices.csv?utility=gas')
        self.assertEqual(status,200)
        self.assertIn('attachment',headers['Content-Disposition'])
        text=body.decode('utf-8-sig')
        self.assertIn("'=UNTRUSTED",text)
        self.assertIn('8304',text)

    def test_empty_archive_starts_without_creating_data(self):
        from energia.application import Application
        path=Path(self.temp.name)/'empty'
        app=Application(path)
        result=app.dashboard({})
        self.assertEqual(result['invoices'],[]);self.assertIsNone(result['bounds'])
        self.assertFalse(path.exists())
