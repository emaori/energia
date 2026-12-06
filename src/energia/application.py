"""Application service shared by HTTP handlers; no global SQLite connection."""

import csv
from decimal import Decimal
from dataclasses import replace
from io import StringIO
from pathlib import Path
import re
import secrets
from threading import RLock

from energia.backup import BackupManager
from energia.coordination import archive_access
from energia.analytics import build_dashboard,invoice_view,pdf_url,month_keys
from energia.importer import Importer,ImportError,Upload
from energia.serialization import primitive


class ApiError(ValueError):
    def __init__(self,status,code,message):
        super().__init__(message)
        self.status,self.code=status,code


class Application:
    def __init__(self,data_dir):
        self.importer=Importer(data_dir)
        self.lock=RLock()
        self.backups=BackupManager(self.importer.root)
        self.csrf_token=secrets.token_urlsafe(32)

    def options(self,query,*,listing=False):
        allowed={'start','end','supply_id','utility','basis','allocation','include_inactive'}
        if listing:allowed.update(('search','sort'))
        if set(query)-allowed or any(len(v)!=1 for v in query.values()):
            raise ApiError(400,'invalid_query','Parametri di ricerca non validi.')
        values={k:v[0] for k,v in query.items()}
        for key in ('start','end'):
            if key in values:
                if not re.fullmatch(r'\d{4}-(0[1-9]|1[0-2])',values[key]) or values[key].startswith('0000'):
                    raise ApiError(400,'invalid_period','Usa un mese nel formato AAAA-MM.')
        if values.get('start','0001-01')>values.get('end','9999-12'):
            raise ApiError(400,'invalid_period','La fine precede l’inizio del periodo.')
        if 'start' in values and 'end' in values:
            start,end=values['start'],values['end']
            if (int(end[:4])-int(start[:4]))*12+int(end[5:])-int(start[5:])>2400:
                raise ApiError(400,'invalid_period','Seleziona un intervallo entro 200 anni.')
        for key,choices in (('utility',('electricity','gas')),('basis',('consumption','issue','due')),
                            ('allocation',('none','days')),('include_inactive',('0','1'))):
            if key in values and values[key] not in choices:
                raise ApiError(400,'invalid_query','Valore del filtro non supportato.')
        if 'search' in values and len(values['search'])>200:
            raise ApiError(400,'invalid_query','La ricerca supera 200 caratteri.')
        if 'sort' in values and values['sort'] not in ('asc','desc'):
            raise ApiError(400,'invalid_query','Ordinamento non supportato.')
        return values

    def dashboard(self,query):
        options=self.options(query)
        with self.importer._read_archive() as archive:
            if options.get('supply_id') and options['supply_id'] not in {s.id for s in archive.list_supplies()}:
                raise ApiError(404,'supply_not_found','Fornitura non trovata.')
            result=build_dashboard(archive,utility_filter=options.get('utility'),**{k:v for k,v in options.items() if k in ('start','end','supply_id','basis','allocation')})
        if 'utility' in options:
            utility=options['utility']
            for field in ('invoices','tariffs','discrepancies'):
                result[field]=[r for r in result[field] if r['utility']==utility]
        return result

    def invoices(self,query):
        options=self.options(query,listing=True)
        with self.importer._read_archive() as archive:
            supplies={s.id:s.utility for s in archive.list_supplies()}
            rows=archive.list_invoices(include_inactive=options.get('include_inactive')=='1')
            if options.get('supply_id'):rows=[r for r in rows if r.supply_id==options['supply_id']]
            if options.get('utility'):rows=[r for r in rows if supplies[r.supply_id]==options['utility']]
            if options.get('start') or options.get('end'):
                rows=[r for r in rows if any((not options.get('start') or p.ends_on.strftime('%Y-%m')>=options['start'])
                      and (not options.get('end') or p.starts_on.strftime('%Y-%m')<=options['end']) for p in r.periods)]
            search=options.get('search','').strip().casefold()
            if search:
                names=('gennaio','febbraio','marzo','aprile','maggio','giugno','luglio','agosto','settembre','ottobre','novembre','dicembre')
                def searchable(row):
                    months={m for p in row.periods for m in month_keys(p.starts_on,p.ends_on)}
                    dates=[row.issued_on,row.due_on,*(p.starts_on for p in row.periods),*(p.ends_on for p in row.periods)]
                    values=[row.number,*months,*(names[int(m[5:])-1]+' '+m[:4] for m in months),
                            *(d.isoformat() for d in dates),*(d.strftime('%d/%m/%Y') for d in dates),
                            *(str(d.day)+' '+names[d.month-1]+' '+str(d.year) for d in dates)]
                    return search in ' '.join(values).casefold()
                rows=[r for r in rows if searchable(r)]
            if 'sort' in options:
                rows.sort(key=lambda r:(max(p.ends_on for p in r.periods),r.issued_on,r.id),reverse=options['sort']=='desc')
            return [invoice_view(r,supplies[r.supply_id]) for r in rows]

    def invoice(self,identifier):
        try:
            with self.importer._read_archive() as archive:
                row=archive.get_invoice(identifier)
                return invoice_view(row,archive.get_supply(row.supply_id).utility)
        except KeyError:
            raise ApiError(404,'invoice_not_found','Fattura non trovata.') from None

    def pdf(self,identifier):
        with archive_access(self.importer.root):
            try:
                with self.importer._read_archive() as archive:
                    row=archive.get_invoice(identifier)
                    doc=archive.get_document(row.document_id)
            except KeyError:
                raise ApiError(404,'invoice_not_found','Fattura non trovata.') from None
            path=self.importer.root/doc.path
            from hashlib import sha256
            if (any(p.is_symlink() for p in (path,*path.parents)) or not path.is_file()
                    or not path.resolve().is_relative_to(self.importer.root.resolve())):
                raise ApiError(404,'document_missing','PDF non disponibile nell’archivio.')
            content=path.read_bytes()
            if sha256(content).hexdigest()!=doc.sha256:
                raise ApiError(409,'document_changed','Il PDF non corrisponde all’impronta registrata.')
            return content


    def history(self):
        with self.importer._read_archive() as archive:return archive.import_history()

    def preview(self,uploads,mapping=None):
        if not uploads:raise ApiError(400,'no_files','Seleziona almeno un PDF o ZIP.')
        with self.lock:return self.importer.preview(uploads,supply_mapping=mapping).report()

    def confirm(self,token,options):
        allowed={'selected','replacements','keep_both','accept_warnings'}
        if set(options)-allowed:raise ApiError(400,'invalid_confirmation','Opzione di conferma non riconosciuta.')
        for field in ('selected','keep_both'):
            if field in options and (not isinstance(options[field],list) or len(options[field])>100 or not all(isinstance(s,str) for s in options[field])):
                raise ApiError(400,'invalid_confirmation','Selezione non valida.')
        if 'replacements' in options and (not isinstance(options['replacements'],dict) or not all(isinstance(k,str) and isinstance(v,str) for k,v in options['replacements'].items())):
            raise ApiError(400,'invalid_confirmation','Sostituzioni non valide.')
        with self.lock:return self.importer.confirm(token,**options)

    def correct(self,token,options):
        if set(options)!={'corrections'}:raise ApiError(400,'invalid_correction','Invia una lista di correzioni.')
        with self.lock:return self.importer.correct(token,options['corrections']).report()

    def preview_pdf(self,token,file_token):
        with self.lock:
            plan=self.importer.get_preview(token)
            item=next((i for i in plan.items if i.token==file_token),None)
            if item is None or not item.content.startswith(b'%PDF-'):
                raise ApiError(404,'document_missing','PDF non disponibile per questa voce.')
            return item.content

    def discard(self,token):
        with self.lock:return self.importer.discard(token)

    def preview_undo(self,batch_id,options):
        if options:raise ApiError(400,'invalid_undo','L’anteprima non richiede opzioni.')
        with self.lock:return self.importer.preview_undo(batch_id)

    def undo(self,batch_id,options):
        if set(options)!={'token'} or not isinstance(options['token'],str):
            raise ApiError(400,'invalid_undo','Conferma l’anteprima di annullamento.')
        with self.lock:return self.importer.undo(batch_id,options['token'])

    def preview_restore(self,content):
        with self.lock:return self.backups.preview(content)

    def restore(self,options):
        if set(options)!={'token','confirm'} or not isinstance(options['token'],str) or options['confirm'] is not True:
            raise ApiError(400,'invalid_restore','Conferma esplicitamente l’anteprima di ripristino.')
        with self.lock:
            result=self.backups.confirm(options['token'])
            self.importer._plans.clear()
            self.importer._undo_plans.clear()
            return result

    def discard_restore(self,options):
        if set(options)!={'token'} or not isinstance(options['token'],str):
            raise ApiError(400,'invalid_restore','Token di ripristino richiesto.')
        with self.lock:return self.backups.discard(options['token'])

    def export_csv(self,query):
        rows=self.invoices(query)
        out=StringIO(newline='')
        writer=csv.writer(out,delimiter=';')
        writer.writerow(['utenza','numero','dal','al','emissione','scadenza','fornitura_centesimi','canone_tv_centesimi','da_pagare_centesimi','unita_consumo','consumo_totale','prezzo_vendita','prezzo_variabile','indice_stampato','indice_validato','stato','revisione'])
        def safe(value):
            text=str(value)
            return "'"+text if text.startswith(('=','+','-','@','\t','\r','\n')) else text
        for row in rows:
            writer.writerow([safe(row['utility']),safe(row['number']),min(p['starts_on'] for p in row['periods']),max(p['ends_on'] for p in row['periods']),
                             row['issued_on'],row['due_on'],row['service_total_cents'],row['tv_license_cents'],row['payable_total_cents'],row['consumptions'][0]['unit'] if row['consumptions'] else '',
                             str(sum((Decimal(c['quantity']) for c in row['consumptions'] if c['band']=='total'),Decimal(0))),
                             row['metrics']['energy'],row['metrics']['variable'],row['metrics']['index_as_printed'],row['metrics']['index_validated'],row['status'],row['revision']])
        return ('\ufeff'+out.getvalue()).encode()
