"""Exercise the real Compose service on an isolated volume, using synthetic PDFs only."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid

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
    args = parser.parse_args()
    name = 'energia-qa-' + uuid.uuid4().hex[:12]
    image = args.image or name + ':test'
    env = {**os.environ, 'ENERGIA_IMAGE': image, 'ENERGIA_PORT': '0'}
    compose = ['docker', 'compose', '--project-name', name, '--file', str(ROOT / 'compose.yaml'), '--file', str(ROOT / 'compose.build.yaml')]

    def run(command, **options):
        return subprocess.check_output(command, cwd=ROOT, env=env, **options)

    def dc(*command):
        return run([*compose, *command]).decode().strip()

    def request(path, method='GET', body=None, content_type='application/json'):
        data = json.dumps({'path': path, 'method': method, 'content_type': content_type,
                           'body': base64.b64encode(body).decode() if body is not None else None}).encode()
        result = json.loads(run(['docker', 'exec', '-i', cid, 'python', '-c', HTTP], input=data))
        assert result['status'] in (200, 201), result
        return base64.b64decode(result['body'])

    try:
        if not args.no_build:
            print('Building container from the application context...', flush=True)
            dc('build', '--quiet')
        dc('up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90')
        cid = dc('ps', '-q', 'energia')
        info = json.loads(run(['docker', 'inspect', cid]))[0]
        assert info['Config']['User'] == '10001:10001'
        assert info['HostConfig']['ReadonlyRootfs']
        assert all(p['HostIp'] == '127.0.0.1' for p in info['NetworkSettings']['Ports']['8080/tcp'])
        assert info['State']['Health']['Status'] == 'healthy'
        assert json.loads(request('/api/dashboard'))['invoices'] == []
        for path in ('/', '/assets/app.js', '/assets/imports.js', '/assets/history.js'):
            assert request(path)
        content = pdf_bytes(invoice_pages(demo_records()[0]))
        boundary = 'energia-synthetic-upload'
        body = (f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="synthetic.pdf"\r\nContent-Type: application/pdf\r\n\r\n'.encode()
                + content + f'\r\n--{boundary}--\r\n'.encode())
        preview = json.loads(request('/api/imports/preview', 'POST', body, 'multipart/form-data; boundary=' + boundary))
        saved = json.loads(request('/api/imports/' + preview['token'] + '/confirm', 'POST', json.dumps({'accept_warnings': True}).encode()))
        assert saved['inserted'] == 1, saved
        identifier = saved['invoice_ids'][0]
        expected = hashlib.sha256(content).digest()
        for action in ('restart', 'recreate'):
            if action == 'restart':
                dc('restart')
                dc('up', '-d', '--no-build', '--pull', 'never', '--wait', '--wait-timeout', '90')
            else:
                dc('up', '-d', '--no-build', '--pull', 'never', '--force-recreate', '--wait', '--wait-timeout', '90')
            cid = dc('ps', '-q', 'energia')
            rows = json.loads(request('/api/invoices'))['invoices']
            assert len(rows) == 1 and rows[0]['id'] == identifier
            assert hashlib.sha256(request('/api/invoices/' + identifier + '/pdf')).digest() == expected
        print('Container: non-root, local access, health, UI, import, restart and replacement persistence passed.', flush=True)
    finally:
        subprocess.run([*compose, 'down', '--volumes', '--remove-orphans'], cwd=ROOT, env=env, check=False)
        if not args.no_build and not args.keep_image:
            subprocess.run(['docker', 'image', 'rm', image], stdout=subprocess.DEVNULL, check=False)


if __name__ == '__main__':
    main()
