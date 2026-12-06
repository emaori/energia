"""Local HTTP application: UI, read APIs and bounded import requests."""

from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import logging
import shutil
import secrets
from urllib.parse import parse_qs,unquote,urlsplit

from energia.backup import BackupError,MAX_ZIP
from energia import __version__
from energia.application import Application,ApiError
from energia.importer import ImportError,Upload
from pathlib import Path

UI_ROOT=Path(__file__).with_name('ui')
ASSETS={'/assets/tariffs.js':('assets/tariffs.js','text/javascript; charset=utf-8'),'/assets/backups.js':('assets/backups.js','text/javascript; charset=utf-8'),'/assets/history.js':('assets/history.js','text/javascript; charset=utf-8'),'/assets/imports.js':('assets/imports.js','text/javascript; charset=utf-8'),'/assets/core.js':('assets/core.js','text/javascript; charset=utf-8'),
        '/assets/charts.js':('assets/charts.js','text/javascript; charset=utf-8'),'/':('index.html','text/html; charset=utf-8'),
        '/assets/app.js':('assets/app.js','text/javascript; charset=utf-8'),
        '/assets/styles.css':('assets/styles.css','text/css; charset=utf-8')}


class ApplicationHandler(BaseHTTPRequestHandler):
    def do_GET(self):self._handle(True)
    def do_HEAD(self):self._handle(False)
    def do_POST(self):self._handle(True)

    def _handle(self,include_body):
        try:
            parsed=urlsplit(self.path)
            path=unquote(parsed.path)
            if urlsplit('http://'+self.headers.get('Host','')).hostname not in self.server.allowed_hosts:
                raise ApiError(403,'invalid_host','Host non autorizzato.')
            if self.command=='POST':
                self._authorize()
                if path=='/api/backups/download':
                    if not self.headers.get('Content-Type','').startswith('application/json') or json.loads(self._body())!={}:
                        raise ApiError(400,'invalid_backup','Invia un oggetto JSON vuoto.')
                    with self.server.app.lock,self.server.app.backups.download() as archive:
                        self._send_file(archive,'application/zip',{'Content-Disposition':'attachment; filename="energia-backup.zip"'})
                    return
                body=self._post(path)
                self._json(body,201,include_body);return
            query=parse_qs(parsed.query,keep_blank_values=True)
            app=self.server.app
            if path in ASSETS:
                filename,kind=ASSETS[path];self._send((UI_ROOT/filename).read_bytes(),kind,include_body=include_body);return
            if path=='/api/health':result={'status':'ok','service':'energia','version':__version__}
            elif path=='/api/session':result={'csrf_token':app.csrf_token,'max_upload_bytes':app.importer.limits.max_upload_bytes}
            elif path in ('/api/dashboard','/api/summary'):result=app.dashboard(query)
            elif path=='/api/invoices':result={'invoices':app.invoices(query)}
            elif path=='/api/tariffs':result={'tariffs':app.dashboard(query)['tariffs']}
            elif path=='/api/discrepancies':result={'discrepancies':app.dashboard(query)['discrepancies']}
            elif path=='/api/imports':result={'imports':app.history()}
            elif path=='/api/exports/invoices.csv':
                self._send(app.export_csv(query),'text/csv; charset=utf-8',include_body=include_body,
                           headers={'Content-Disposition':'attachment; filename="energia-bollette.csv"'});return
            elif path.startswith('/api/imports/') and '/files/' in path and path.endswith('/pdf'):
                parts=path.split('/')
                if len(parts)!=7:raise ApiError(404,'not_found','Documento non trovato.')
                self._send(app.preview_pdf(parts[3],parts[5]),'application/pdf',include_body=include_body,
                           headers={'Content-Disposition':'inline; filename="anteprima.pdf"'});return
            elif path.startswith('/api/invoices/'):
                identifier=path.removeprefix('/api/invoices/')
                if identifier.endswith('/pdf'):
                    self._send(app.pdf(identifier[:-4]),'application/pdf',include_body=include_body,
                               headers={'Content-Disposition':'inline; filename="bolletta.pdf"'});return
                result=app.invoice(identifier)
            else:raise ApiError(404,'not_found','Risorsa non trovata.')
            self._json(result,include_body=include_body)
        except BackupError as error:self._json({'error':{'code':error.code,'message':str(error)}},409 if error.code in ('stale_restore','archive_busy','recovery_required') else 400,include_body)
        except ApiError as error:self._json({'error':{'code':error.code,'message':str(error)}},error.status,include_body)
        except ImportError as error:self._json({'error':{'code':error.code,'message':str(error),'details':error.details}},409 if error.code in ('stale_preview','review_required','revision_choice_required','overlap_choice_required','stale_undo','dependent_import','modified_import','modified_replacement','modified_document','already_undone','undo_not_available') else 404 if error.code=='import_not_found' else 400,include_body)
        except (ValueError,TypeError,KeyError,UnicodeError):self._json({'error':{'code':'invalid_input','message':'Richiesta non valida.'}},400,include_body)
        except (BrokenPipeError,ConnectionResetError):pass
        except Exception:
            logging.getLogger('energia.http').exception('Application request failed')
            self._json({'error':{'code':'internal_error','message':'Operazione non riuscita.'}},500,include_body)

    def _authorize(self):
        token=self.headers.get('X-Energia-Token','')
        origin=self.headers.get('Origin')
        if not secrets.compare_digest(token,self.server.app.csrf_token) or (origin and urlsplit(origin).netloc!=self.headers.get('Host')):
            raise ApiError(403,'invalid_origin','Richiesta non autorizzata. Ricarica la pagina.')
        if self.headers.get('Sec-Fetch-Site')=='cross-site':
            raise ApiError(403,'invalid_origin','Richiesta da un altro sito non autorizzata.')

    def _body(self,limit=None):
        if self.headers.get('Transfer-Encoding'):
            raise ApiError(400,'invalid_length','Il caricamento richiede Content-Length.')
        try:length=int(self.headers.get('Content-Length','-1'))
        except ValueError:raise ApiError(400,'invalid_length','Dimensione non valida.') from None
        if length<0:raise ApiError(411,'invalid_length','Dimensione richiesta.')
        if length>(limit if limit is not None else self.server.app.importer.limits.max_upload_bytes+1024*1024):
            raise ApiError(413,'input_limit','Caricamento troppo grande.')
        content=self.rfile.read(length)
        if len(content)!=length:raise ApiError(400,'invalid_length','Caricamento incompleto.')
        return content

    def _post(self,path):
        content=self._body(MAX_ZIP if path=='/api/backups/restore-preview' else None)
        kind=self.headers.get('Content-Type','')
        if path=='/api/backups/restore-preview':
            if not kind.startswith(('application/zip','application/octet-stream')):
                raise ApiError(415,'invalid_media_type','Carica un backup ZIP Energia.')
            return self.server.app.preview_restore(content)
        if path=='/api/imports/preview':
            if not kind.startswith('multipart/form-data;'):
                raise ApiError(415,'invalid_media_type','Usa un caricamento multipart PDF/ZIP.')
            message=BytesParser(policy=default).parsebytes(b'Content-Type: '+kind.encode()+b'\r\nMIME-Version: 1.0\r\n\r\n'+content)
            if not message.is_multipart() or message.defects:raise ApiError(400,'invalid_upload','Caricamento non valido.')
            uploads=[];mapping=None
            for part in message.iter_parts():
                name=part.get_param('name',header='content-disposition')
                data=part.get_payload(decode=True)
                if name=='files' and part.get_filename():uploads.append(Upload(name=part.get_filename(),content=data))
                elif name=='supply_mapping':
                    mapping=json.loads(data)
                    if not isinstance(mapping,dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in mapping.items()):raise ValueError('Invalid mapping')
                else:raise ApiError(400,'invalid_upload','Campo di caricamento non valido.')
            return self.server.app.preview(uploads,mapping)
        if not kind.startswith('application/json'):raise ApiError(415,'invalid_media_type','Usa JSON per questa operazione.')
        options=json.loads(content)
        if not isinstance(options,dict):raise ValueError('JSON object required')
        if path=='/api/backups/restore':return self.server.app.restore(options)
        if path=='/api/backups/discard':return self.server.app.discard_restore(options)
        if path.startswith('/api/imports/'):
            for action,handler in (('confirm',self.server.app.confirm),('corrections',self.server.app.correct),('undo-preview',self.server.app.preview_undo),('undo',self.server.app.undo)):
                suffix='/'+action
                if path.endswith(suffix):return handler(path[len('/api/imports/'):-len(suffix)],options)
            if path.endswith('/discard'):
                if options:raise ValueError('No discard options')
                return self.server.app.discard(path[len('/api/imports/'):-len('/discard')])
        raise ApiError(404,'not_found','Operazione non trovata.')

    def _json(self,result,status=200,include_body=True):
        self._send(json.dumps(result,ensure_ascii=False,allow_nan=False).encode(),'application/json; charset=utf-8',status,include_body)

    def _send_file(self,path,kind,headers):
        with path.open('rb') as stream:
            self._headers(path.stat().st_size,kind,200,headers)
            shutil.copyfileobj(stream,self.wfile,length=1024*1024)

    def _send(self,body,kind,status=200,include_body=True,headers=None):
        self._headers(len(body),kind,status,headers)
        if include_body:self.wfile.write(body)

    def _headers(self,length,kind,status,headers=None):
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(length))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'self' blob:; frame-src 'self' blob:; base-uri 'none'; frame-ancestors 'self'; form-action 'self'")
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.end_headers()

    def log_message(self,format,*args):
        logging.getLogger('energia.http').info('%s',format%args)


def create_server(host='127.0.0.1',port=8097,*,data_dir='data',allowed_hosts=()):
    server=ThreadingHTTPServer((host,port),ApplicationHandler)
    server.app=Application(data_dir)
    server.allowed_hosts={'localhost','127.0.0.1','::1',host,*allowed_hosts}
    server.daemon_threads=True
    return server
