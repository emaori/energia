"""Exercise clean install, incremental imports, upgrade and restore with synthetic PDFs."""

import argparse
import base64
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from energia.demo import demo_records, invoice_pages, pdf_bytes

HTTP = '''import base64,json,sys,urllib.request
p=json.load(sys.stdin)
headers={}
if p['method']=='POST':
    with urllib.request.urlopen('http://127.0.0.1:8080/api/session') as r:headers['X-Energia-Token']=json.load(r)['csrf_token']
    headers['Content-Type']=p['content_type']
request=urllib.request.Request('http://127.0.0.1:8080'+p['path'],data=base64.b64decode(p['body']) if p['body'] is not None else None,headers=headers,method=p['method'])
with urllib.request.urlopen(request,timeout=30) as r:print(json.dumps({'status':r.status,'body':base64.b64encode(r.read()).decode()}))
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image')
    parser.add_argument('--no-build', action='store_true')
    parser.add_argument('--keep-image', action='store_true')
    parser.add_argument('--upgrade-from', help='Optional existing image used before replacing it with the candidate')
    args = parser.parse_args()
    name = 'energia-qa-' + uuid.uuid4().hex[:12]
    image = args.image or name + ':test'
    env = {**os.environ, 'ENERGIA_IMAGE': image, 'ENERGIA_PORT': '0'}
    files = ['--file', str(ROOT / 'compose.yaml'), '--file', str(ROOT / 'compose.build.yaml')]
    compose = ['docker', 'compose', '--project-name', name, *files]
    restore_compose = ['docker', 'compose', '--project-name', name + '-restore', *files]
    start = ['up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90']

    def run(command, **options):
        return subprocess.check_output(command, cwd=ROOT, env=env, **options)

    def dc(*command, project=compose):
        return run([*project, *command]).decode().strip()

    def request(path, method='GET', body=None, content_type='application/json'):
        data = json.dumps({'path': path, 'method': method, 'content_type': content_type,
                           'body': base64.b64encode(body).decode() if body is not None else None}).encode()
        result = json.loads(run(['docker', 'exec', '-i', cid, 'python', '-c', HTTP], input=data))
        assert result['status'] in (200, 201), result
        return base64.b64decode(result['body'])

    def get(path):
        return json.loads(request(path))

    def post(path, options):
        return json.loads(request(path, 'POST', json.dumps(options).encode()))

    def preview(content, filename='synthetic.pdf'):
        boundary = 'energia-synthetic-upload'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{filename}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()
                + content + f'\r\n--{boundary}--\r\n'.encode())
        return json.loads(request('/api/imports/preview', 'POST', body, 'multipart/form-data; boundary=' + boundary))

    def confirm(plan, **options):
        return post('/api/imports/' + plan['token'] + '/confirm', {'accept_warnings': True, **options})

    records = demo_records()
    content = {i: pdf_bytes(invoice_pages(records[i])) for i in (0, 1, 2, 3, 4)}
    try:
        if not args.no_build:
            print('Building container from the application context...', flush=True)
            dc('build', '--quiet')
        if args.upgrade_from:
            run(['docker', 'pull', args.upgrade_from])
            env['ENERGIA_IMAGE'] = args.upgrade_from
        dc(*start)
        cid = dc('ps', '-q', 'energia')
        info = json.loads(run(['docker', 'inspect', cid]))[0]
        assert info['Config']['User'] == '10001:10001'
        assert info['HostConfig']['ReadonlyRootfs']
        assert all(p['HostIp'] == '127.0.0.1' for p in info['NetworkSettings']['Ports']['8080/tcp'])
        assert info['State']['Health']['Status'] == 'healthy'
        assert get('/api/dashboard')['invoices'] == []
        for path in ('/', '/assets/app.js', '/assets/imports.js', '/assets/history.js', '/assets/backups.js'):
            assert request(path)
        # Start with March, then fill past months from a deliberately unordered ZIP.
        first = confirm(preview(content[3]))
        assert first['inserted'] == 1
        previous = first['invoice_ids'][0]
        batch = BytesIO()
        with zipfile.ZipFile(batch, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
            for i in (2, 0, 3, 1):
                archive.writestr(f'synthetic-{i}.pdf', content[i])
        plan = preview(batch.getvalue(), 'synthetic-batch.zip')
        assert sorted(i['status'] for i in plan['items']) == ['duplicate_pdf', 'new', 'new', 'new']
        saved = confirm(plan)
        assert saved['inserted'] == 3 and saved['skipped'] == 1
        assert len(get('/api/invoices?start=2030-01&end=2030-01')['invoices']) == 2
        # A corrected March bill must explicitly replace the earlier version.
        plan = preview(content[4])
        action = plan['items'][0]['actions'][0]
        assert action['status'] == 'revision' and action['candidates'] == [previous]
        revision = confirm(plan, replacements={action['invoice_id']: previous})
        assert revision['inserted'] == 1
        assert get('/api/invoices/' + previous)['status'] == 'superseded'
        assert confirm(preview(content[4]))['inserted'] == 0
        summary = get('/api/dashboard')
        assert summary['stats']['electricity']['service_cents'] == 6589
        assert summary['stats']['gas']['service_cents'] == 12704
        assert len(summary['invoices']) == 4
        all_rows = get('/api/invoices?include_inactive=1')['invoices']
        assert len(all_rows) == 5
        expected_pdfs = {hashlib.sha256(value).digest() for value in content.values()}

        def verify_archive():
            rows = get('/api/invoices?include_inactive=1')['invoices']
            assert [(r['id'], r['status']) for r in rows] == [(r['id'], r['status']) for r in all_rows]
            assert {hashlib.sha256(request(r['pdf_url'])).digest() for r in rows} == expected_pdfs
            result = get('/api/dashboard')
            # API additions across an upgrade may add explanatory fields; billed facts must stay exact.
            for utility in ('electricity','gas'):
                for key in ('service_cents','payable_cents','tv_cents','quantity','invoice_count','unallocated_invoice_ids'):
                    assert result['stats'][utility][key] == summary['stats'][utility][key]
            fields=('invoice_id','month','start','end','energy','network','variable','index','index_as_printed','fixed','energy_fixed','components','revision','utility')
            assert [{k:r[k] for k in fields} for r in result['tariffs']] == [{k:r[k] for k in fields} for r in summary['tariffs']]
            assert len(request('/api/exports/invoices.csv').decode('utf-8-sig').splitlines()) == 5

        verify_archive()
        for action in ('restart', 'recreate'):
            if action == 'restart':
                dc('restart')
                dc(*start)
            else:
                env['ENERGIA_IMAGE'] = image
                dc(*start, '--force-recreate')
            cid = dc('ps', '-q', 'energia')
            verify_archive()
        backup = request('/api/backups/download', 'POST', b'{}')
        with zipfile.ZipFile(BytesIO(backup)) as archive:
            manifest = json.loads(archive.read('manifest.json'))
            assert manifest['format'] == 'energia-backup'
            assert len(manifest['files']) == 6  # SQLite plus five original PDFs, including the old version.
        # Restore the downloaded ZIP on a genuinely clean second installation.
        dc(*start, project=restore_compose)
        cid = dc('ps', '-q', 'energia', project=restore_compose)
        assert get('/api/dashboard')['invoices'] == []
        plan = json.loads(request('/api/backups/restore-preview', 'POST', backup, 'application/zip'))
        assert plan['invoice_count'] == 5 and not plan['retains_previous_backup']
        result = post('/api/backups/restore', {'token': plan['token'], 'confirm': True})
        assert result['restored'] and result['document_count'] == 5
        verify_archive()
        print('Container: clean install, past months, duplicates, explicit revision, exact totals/PDFs, restart, replacement and clean restore passed.', flush=True)
    finally:
        for project in (restore_compose, compose):
            subprocess.run([*project, 'down', '--volumes', '--remove-orphans'], cwd=ROOT, env=env, check=False)
        if not args.no_build and not args.keep_image:
            subprocess.run(['docker', 'image', 'rm', image], stdout=subprocess.DEVNULL, check=False)


if __name__ == '__main__':
    main()
