"""Reversible import contribution with guards against dependent or edited data."""

import json
import secrets
import time

from energia.importer import ImportError,_fingerprint
from energia.serialization import primitive
from energia.storage import Archive,json_text
from energia.validation import validate_archive


def core(invoice):
    value=primitive(invoice)
    # Derived validation findings may legitimately change when older months arrive.
    value['discrepancies']=[d for d in value['discrepancies'] if not d['code'].startswith('validation:')]
    return value


def store_undo_snapshot(archive,batch_id,inserted,restored_statuses):
    rows=[archive.get_invoice(i) for i in inserted]
    snapshot={'version':1,'invoices':{r.id:core(r) for r in rows},
              'replacements':{i:{'status':status,'expected':core(archive.get_invoice(i))} for i,status in restored_statuses.items()},
              'documents':{r.document_id:primitive(archive.get_document(r.document_id)) for r in rows}}
    archive.connection.execute('UPDATE import_batches SET undo_snapshot_json=? WHERE id=?',(json_text(snapshot),batch_id))


def inspect_undo(archive,batch_id):
    tables={r[0] for r in archive.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if 'import_batches' not in tables:raise ImportError('import_not_found','Importazione non trovata.')
    row=archive.connection.execute('SELECT * FROM import_batches WHERE id=?',(batch_id,)).fetchone()
    if row is None:raise ImportError('import_not_found','Importazione non trovata.')
    if 'import_events' in tables and archive.connection.execute("SELECT 1 FROM import_events WHERE batch_id=? AND event='undone'",(batch_id,)).fetchone():
        raise ImportError('already_undone','L’importazione è già stata annullata.')
    snapshot=json.loads(row['undo_snapshot_json']) if 'undo_snapshot_json' in row.keys() and row['undo_snapshot_json'] else None
    if not snapshot or snapshot.get('version')!=1:
        raise ImportError('undo_not_available','Questa importazione precede la cronologia necessaria per un annullamento verificabile.')
    rows=archive.list_invoices(include_inactive=True)
    by_id={r.id:r for r in rows}
    ids=set(snapshot['invoices'])
    dependents=[r.id for r in rows if r.supersedes_id in ids and r.id not in ids and r.status!='voided']
    if dependents:
        raise ImportError('dependent_import','Una revisione successiva dipende da queste fatture. Annullala prima.',details={'invoice_ids':dependents})
    for i,expected in snapshot['invoices'].items():
        if i not in by_id or core(by_id[i])!=expected:
            raise ImportError('modified_import','Una fattura importata è stata modificata dopo il salvataggio.')
    for i,record in snapshot['replacements'].items():
        if i not in by_id or core(by_id[i])!=record['expected']:
            raise ImportError('modified_replacement','La fattura sostituita è stata modificata successivamente.')
    for i,expected in snapshot['documents'].items():
        try:current=primitive(archive.get_document(i))
        except KeyError:current=None
        if current!=expected:raise ImportError('modified_document','I metadati di un documento sono cambiati.')
    return snapshot


def preview_undo(importer,batch_id):
    now=time.monotonic()
    importer._undo_plans={k:v for k,v in importer._undo_plans.items() if now-v['time']<importer.limits.preview_seconds}
    if len(importer._undo_plans)>=8:
        oldest=min(importer._undo_plans,key=lambda k:importer._undo_plans[k]['time'])
        del importer._undo_plans[oldest]
    with importer._read_archive() as archive:
        snapshot=inspect_undo(archive,batch_id)
        rows=[archive.get_invoice(i) for i in snapshot['invoices']]
        token=secrets.token_urlsafe(32)
        importer._undo_plans[token]={'time':now,'batch_id':batch_id,'fingerprint':_fingerprint(archive)}
        return {'token':token,'batch_id':batch_id,'invoices':[{'id':r.id,'number':r.number,'service_total_cents':r.service_total_cents} for r in rows],
                'restored_invoice_ids':list(snapshot['replacements']),'retains_pdfs':True}


def undo(importer,batch_id,token):
    plan=importer._undo_plans.get(token)
    if not plan or plan['batch_id']!=batch_id or time.monotonic()-plan['time']>importer.limits.preview_seconds:
        raise ImportError('preview_expired','Anteprima di annullamento scaduta: ricontrolla l’importazione.')
    with importer._read_archive() as archive:
        if _fingerprint(archive)!=plan['fingerprint']:
            raise ImportError('stale_undo','L’archivio è cambiato: ricontrolla l’annullamento.')
    with Archive(importer.root/'energia.sqlite') as archive:
        with archive.transaction():
            if _fingerprint(archive)!=plan['fingerprint']:
                raise ImportError('stale_undo','L’archivio è cambiato: ricontrolla l’annullamento.')
            snapshot=inspect_undo(archive,batch_id)
            for i in snapshot['invoices']:archive.set_invoice_status(i,'voided')
            for i,value in snapshot['replacements'].items():archive.set_invoice_status(i,value['status'])
            rows=archive.list_invoices(include_inactive=True)
            utilities={s.id:s.utility for s in archive.list_supplies()}
            for result in validate_archive(rows,utilities):
                if 'legacy_record' not in result.invoice.attributes:archive.update_validation(result.invoice)
            details={'voided_invoice_ids':list(snapshot['invoices']),'restored_invoice_ids':list(snapshot['replacements'])}
            archive.connection.execute("INSERT INTO import_events(id,batch_id,event,details_json) VALUES(?,?,'undone',?)",
                                       ('undo:'+secrets.token_hex(16),batch_id,json_text(details)))
    del importer._undo_plans[token]
    return {'batch_id':batch_id,'undone':True,**details,'retains_pdfs':True}
