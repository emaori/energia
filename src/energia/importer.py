"""Incremental PDF/ZIP import. Read-only preview, explicit atomic confirmation."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, fields, is_dataclass, replace
from datetime import date
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import stat
import time
import zipfile
import zlib

from energia.coverage import annual_summary
from energia.model import Invoice
from energia.parsers import ParseError, ParseResult, ParserRegistry, PdfLimits, read_pdf
from energia.parsers.acinque import acinque_parsers
from energia.parsers.sorgenia import sorgenia_parsers
from energia.serialization import primitive
from energia.storage import Archive, json_text
from energia.validation import validate_archive


class ImportError(ValueError):
    def __init__(self, code, message, *, details=None):
        super().__init__(message)
        self.code=code
        self.details=details


@dataclass(frozen=True, kw_only=True)
class ImportLimits:
    max_upload_bytes: int = 32*1024*1024
    max_expanded_bytes: int = 100*1024*1024
    max_files: int = 100
    max_compression_ratio: int = 200
    preview_seconds: int = 900
    max_previews: int = 4
    pdf: PdfLimits = PdfLimits()

    def __post_init__(self):
        if any(type(n) is not int or n<1 for n in (self.max_upload_bytes,self.max_expanded_bytes,self.max_files,
                self.max_compression_ratio,self.preview_seconds,self.max_previews)):
            raise ValueError('Import limits must be positive integers')


@dataclass(frozen=True, kw_only=True)
class Upload:
    name: str
    content: bytes = field(repr=False)


@dataclass(frozen=True, kw_only=True)
class InvoiceAction:
    invoice_id: str
    status: str
    candidates: tuple[str,...] = ()


@dataclass(frozen=True, kw_only=True)
class PreviewItem:
    token: str
    name: str
    status: str
    sha256: str | None = None
    result: ParseResult | None = None
    actions: tuple[InvoiceAction,...] = ()
    error_code: str | None = None
    error_details: dict | None = None
    findings: tuple = ()
    conflicts: tuple[str,...] = ()
    dependencies: tuple[str,...] = ()
    content: bytes = field(default=b'',repr=False)


@dataclass(frozen=True, kw_only=True)
class Preview:
    token: str
    fingerprint: str
    items: tuple[PreviewItem,...]
    supply_mapping: dict[str,str]
    archive_findings: tuple = ()

    def report(self):
        # Original PDF bytes are never included in the serializable preview.
        return {'token':self.token,'archive_findings':primitive(self.archive_findings),'items':[{f.name:primitive(getattr(item,f.name))
                for f in fields(item) if f.name!='content'} for item in self.items]}


def _safe_name(name):
    if not isinstance(name,str) or not name:
        return False
    p=PurePosixPath(name)
    return not (p.is_absolute() or '..' in p.parts or '\\' in name or ':' in name or '\0' in name
                or str(p)!=name or name=='.')


def _semantic(invoice):
    """Billing identity ignores PDF bytes, provenance and formatting-only decimal scale."""
    period_positions={p.id:i for i,p in enumerate(invoice.periods)}
    def value(obj):
        if isinstance(obj,Decimal):
            if obj==0:return '0'
            text=format(obj,'f')
            return text.rstrip('0').rstrip('.') if '.' in text else text
        if isinstance(obj,date):return obj.isoformat()
        if is_dataclass(obj):
            return {f.name:(period_positions.get(getattr(obj,f.name)) if f.name=='period_id' else value(getattr(obj,f.name)))
                    for f in fields(obj) if f.name not in ('id','source','document_id','supply_id','contract_id','revision',
                        'status','supersedes_id','attributes','discrepancies')}
        if isinstance(obj,(tuple,list)):return [value(x) for x in obj]
        return obj
    return sha256(json_text(value(invoice)).encode()).hexdigest()


def _fingerprint(archive):
    digest=sha256()
    tables=('documents','provenance','supplies','contracts','invoices','periods','consumptions','tariffs','charges','taxes','discrepancies','import_batches','imported_invoices','import_events')
    available={r[0] for r in archive.connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table in tables:
        if table not in available:continue
        for row in archive.connection.execute(f'SELECT * FROM {table} ORDER BY rowid'):
            digest.update(table.encode()+json_text(tuple(row[k] for k in row.keys() if k!='undo_snapshot_json')).encode())
    return digest.hexdigest()


class Importer:
    def __init__(self, data_dir, *, registry=None, limits=ImportLimits()):
        self.root=Path(data_dir).expanduser().absolute()
        self.registry=registry if registry is not None else ParserRegistry((*sorgenia_parsers(), *acinque_parsers()))
        self.limits=limits
        self._plans={}
        self._undo_plans={}
        self._check_root()

    def _check_root(self):
        if any(p.is_symlink() for p in (self.root,*self.root.parents)):
            raise ImportError('unsafe_destination','Archive directory must not use symlinks')
        if self.root.exists() and not self.root.is_dir():
            raise ImportError('unsafe_destination','Archive destination is not a directory')
        database=self.root/'energia.sqlite'
        if database.is_symlink() or (database.exists() and not database.is_file()):
            raise ImportError('unsafe_destination','Database path is unsafe')

    @contextmanager
    def _read_archive(self):
        self._check_root()
        database=self.root/'energia.sqlite'
        with Archive(database,read_only=True) if database.exists() else Archive() as archive:
            with archive.transaction(write=False):
                yield archive

    def _expand(self, uploads):
        if len(uploads)>self.limits.max_files or sum(len(u.content) for u in uploads)>self.limits.max_upload_bytes:
            raise ImportError('input_limit','Upload exceeds the total byte limit')
        expanded=[]
        total=0
        for upload in uploads:
            if not _safe_name(upload.name) or type(upload.content) is not bytes:
                raise ImportError('unsafe_path','Upload name or contents are invalid')
            is_zip=upload.name.lower().endswith('.zip') or upload.content.startswith(b'PK')
            if not is_zip:
                expanded.append((upload,None));total+=len(upload.content)
            else:
                members=[]
                try:
                    with zipfile.ZipFile(BytesIO(upload.content)) as archive:
                        if len(archive.infolist())>self.limits.max_files:
                            raise ImportError('input_limit','ZIP contains too many entries')
                        seen=set()
                        for info in archive.infolist():
                            name=info.orig_filename.rstrip('/')
                            mode=stat.S_IFMT(info.external_attr>>16)
                            if (not _safe_name(name) or info.orig_filename.count('\0') or name in seen
                                    or mode not in (0,stat.S_IFREG,stat.S_IFDIR)):
                                raise ImportError('unsafe_zip','ZIP has unsafe paths, duplicate names or special files')
                            seen.add(name)
                            if info.is_dir():continue
                            if info.flag_bits&1:
                                raise ImportError('encrypted_zip','Encrypted ZIP entries are not supported')
                            if info.compress_type not in (zipfile.ZIP_STORED,zipfile.ZIP_DEFLATED):
                                raise ImportError('unsupported_zip','Unsupported ZIP compression method')
                            total+=info.file_size
                            if (info.file_size>self.limits.pdf.max_bytes or total>self.limits.max_expanded_bytes
                                    or info.file_size>max(1,info.compress_size)*self.limits.max_compression_ratio):
                                raise ImportError('input_limit','Expanded ZIP exceeds configured limits')
                            with archive.open(info) as member:
                                content=member.read(self.limits.pdf.max_bytes+1)
                            if len(content)!=info.file_size:
                                raise ImportError('invalid_zip','ZIP entry size is inconsistent')
                            members.append((Upload(name=name,content=content),None))
                    expanded.extend(members)
                except ImportError as error:
                    expanded.append((upload,error.code))
                except (zipfile.BadZipFile,RuntimeError,ValueError,NotImplementedError,EOFError,OSError,zlib.error):
                    expanded.append((upload,'invalid_zip'))
            if len(expanded)>self.limits.max_files or total>self.limits.max_expanded_bytes:
                raise ImportError('input_limit','Import exceeds expanded file or byte limits')
        return expanded

    def preview(self, uploads, *, supply_mapping=None):
        return self._preview(uploads,supply_mapping=supply_mapping)

    def _preview(self, uploads, *, supply_mapping=None, normalized=None):
        now=time.monotonic()
        self._plans={k:v for k,v in self._plans.items() if now-v[0]<self.limits.preview_seconds}
        if len(self._plans)>=self.limits.max_previews:
            raise ImportError('preview_limit','Too many pending previews')
        expanded=self._expand(tuple(uploads))
        items=[]
        with self._read_archive() as archive:
            fingerprint=_fingerprint(archive)
            old_invoices=archive.list_invoices(include_inactive=True)
            supplies={s.id:s for s in archive.list_supplies()}
            documents={d.sha256:d for d in archive.list_documents()}
            mapping={k:v for batch in archive.import_history() if not batch['undone'] for k,v in batch['details'].get('supply_mapping',{}).items()}
            mapping.update(supply_mapping or {})
            seen={}
            for upload,error in expanded:
                token=secrets.token_urlsafe(16)
                digest=sha256(upload.content).hexdigest()
                if error:
                    items.append(PreviewItem(token=token,name=upload.name,status='error',error_code=error));continue
                if digest in documents:
                    items.append(PreviewItem(token=token,name=upload.name,status='duplicate_pdf',sha256=digest));continue
                if digest in seen:
                    items.append(PreviewItem(token=token,name=upload.name,status='duplicate_in_batch',sha256=digest,conflicts=(seen[digest],)));continue
                seen[digest]=token
                try:
                    pdf=read_pdf(upload.content,original_name=upload.name,limits=self.limits.pdf)
                    result=normalized[digest] if normalized and digest in normalized else self.registry.parse(pdf)
                    result=self._map_supplies(result,supplies,mapping)
                    utility={s.id:s.utility for s in result.batch.supplies}
                    checked=validate_archive(result.batch.invoices,utility)
                    by_id={r.invoice.id:r for r in checked}
                    result=replace(result,batch=replace(result.batch,invoices=tuple(by_id[r.id].invoice for r in result.batch.invoices)))
                    findings=tuple(f for r in result.batch.invoices for f in by_id[r.id].findings)
                    actions=tuple(self._action(r,old_invoices) for r in result.batch.invoices)
                    status='blocked' if any(f.blocking for f in findings) else ('revision' if any(a.status=='revision' for a in actions)
                           else 'overlap' if any(a.status=='overlap' for a in actions) else 'new' if any(a.status=='new' for a in actions) else 'duplicate_identity')
                    items.append(PreviewItem(token=token,name=upload.name,status=status,sha256=digest,result=result,
                                             actions=actions,findings=findings,content=upload.content))
                except ParseError as error:
                    items.append(PreviewItem(token=token,name=upload.name,status='unsupported' if error.code=='unsupported_format' else 'error',sha256=digest,error_code=error.code))
                except ImportError as error:
                    items.append(PreviewItem(token=token,name=upload.name,status='error',sha256=digest,error_code=error.code,error_details=error.details))
                except (ValueError,TypeError,ArithmeticError,KeyError):
                    items.append(PreviewItem(token=token,name=upload.name,status='error',sha256=digest,error_code='invalid_extracted_data'))
            # Recognize equal reprints inside the batch before detecting competing versions.
            canonical={}
            unique=[]
            for item in items:
                if not item.result:
                    unique.append(item);continue
                actions=[]
                dependencies=set()
                for action in item.actions:
                    row=next(r for r in item.result.batch.invoices if r.id==action.invoice_id)
                    signature=(row.supply_id,row.supplier,row.number,_semantic(row))
                    if signature in canonical and action.status!='duplicate_identity':
                        actions.append(replace(action,status='duplicate_identity'))
                        dependencies.add(canonical[signature])
                    else:
                        actions.append(action)
                        if action.status!='duplicate_identity':canonical[signature]=item.token
                if dependencies and all(a.status=='duplicate_identity' for a in actions):
                    unique.append(replace(item,status='duplicate_in_batch',result=None,actions=(),findings=(),content=b'',dependencies=tuple(sorted(dependencies))))
                else:
                    unique.append(replace(item,actions=tuple(actions),dependencies=tuple(sorted(dependencies))))
            items=unique
            # Competing versions within a batch require separate explicit confirmations.
            identities={}
            for item in items:
                if item.result:
                    for row in item.result.batch.invoices:
                        if next(a for a in item.actions if a.invoice_id==row.id).status=='duplicate_identity':continue
                        identities.setdefault((row.supply_id,row.supplier,row.number),[]).append(item.token)
            items=[replace(item,conflicts=tuple(sorted({t for row in item.result.batch.invoices
                        for t in identities.get((row.supply_id,row.supplier,row.number),()) if t!=item.token}))) if item.result else item for item in items]
            prospective=list(old_invoices)
            utilities={s.id:s.utility for s in supplies.values()}
            for item in items:
                if item.result:
                    utilities.update({s.id:s.utility for s in item.result.batch.supplies})
                    for action in item.actions:
                        if action.status=='duplicate_identity' or item.conflicts:continue
                        if action.status=='revision':
                            prospective=[replace(r,status='superseded') if r.id in action.candidates else r for r in prospective]
                        prospective.append(next(r for r in item.result.batch.invoices if r.id==action.invoice_id))
            checked={r.invoice.id:r for r in validate_archive(prospective,utilities)}
            all_incoming=[r for item in items if item.result for r in item.result.batch.invoices
                          if next(a for a in item.actions if a.invoice_id==r.id).status!='duplicate_identity']
            updated=[]
            for item in items:
                if not item.result:
                    updated.append(item);continue
                invoices=tuple(checked[r.id].invoice if r.id in checked else r for r in item.result.batch.invoices)
                findings=tuple(f for r in invoices for f in checked[r.id].findings) if all(r.id in checked for r in invoices) else item.findings
                actions=[]
                for action in item.actions:
                    row=next(r for r in invoices if r.id==action.invoice_id)
                    others=[r for r in all_incoming if r.id!=row.id and (r.supply_id,r.supplier)==(row.supply_id,row.supplier)
                            and r.number!=row.number and any(a.starts_on<=b.ends_on and b.starts_on<=a.ends_on for a in r.periods for b in row.periods)]
                    actions.append(replace(action,status='overlap',candidates=tuple(dict.fromkeys((*action.candidates,*(r.id for r in others)))))
                                   if action.status in ('new','overlap') and others else action)
                status='overlap' if item.status=='new' and any(a.status=='overlap' for a in actions) else item.status
                updated.append(replace(item,status=status,actions=tuple(actions),findings=findings,
                               result=replace(item.result,batch=replace(item.result.batch,invoices=invoices))))
            items=updated
            known={(r.id,d.code) for r in old_invoices for d in r.discrepancies}
            old_ids={r.id for r in old_invoices if 'legacy_record' not in r.attributes}
            archive_findings=tuple({'invoice_id':r.invoice.id,'finding':primitive(f)} for r in checked.values()
                            if r.invoice.id in old_ids for f in r.findings if f.severity in ('warning','error')
                            and (r.invoice.id,'validation:'+f.code) not in known)
        plan=Preview(token=secrets.token_urlsafe(32),fingerprint=fingerprint,items=tuple(items),supply_mapping=mapping,archive_findings=archive_findings)
        self._plans[plan.token]=(now,deepcopy(plan))
        return plan

    def get_preview(self,token):
        stored=self._plans.get(token)
        if stored is None or time.monotonic()-stored[0]>self.limits.preview_seconds:
            self._plans.pop(token,None)
            raise ImportError('preview_expired','Anteprima scaduta: carica nuovamente i file.')
        return deepcopy(stored[1])

    def discard(self,token):
        self._plans.pop(token,None)
        return {'discarded':True}

    def correct(self,token,changes):
        from energia.corrections import correct_invoice
        if not isinstance(changes,list) or not 1<=len(changes)<=50 or not all(isinstance(c,dict) for c in changes):
            raise ImportError('invalid_correction','Invia da 1 a 50 correzioni esplicite.')
        plan=self.get_preview(token)
        with self._read_archive() as archive:
            if _fingerprint(archive)!=plan.fingerprint:
                raise ImportError('stale_preview','Archivio modificato: crea una nuova anteprima.')
        results={i.sha256:i.result for i in plan.items if i.result and i.content}
        known={r.id for result in results.values() for r in result.batch.invoices}
        if any(c.get('invoice_id') not in known for c in changes):
            raise ImportError('invalid_correction','Fattura non presente nell’anteprima.')
        for digest,result in list(results.items()):
            invoices=[]
            for row in result.batch.invoices:
                for change in changes:
                    if change['invoice_id']==row.id:row=correct_invoice(row,change,result.batch.document)
                invoices.append(row)
            results[digest]=replace(result,batch=replace(result.batch,invoices=tuple(invoices)))
        uploads=[Upload(name=i.name,content=i.content) for i in plan.items if i.result and i.content]
        previous=self._plans.pop(token)
        try:
            fresh=self._preview(uploads,supply_mapping=plan.supply_mapping,normalized=results)
            skipped=[i for i in plan.items if not i.result or not i.content]
            combined=replace(fresh,items=(*fresh.items,*skipped))
            self._plans[fresh.token]=(self._plans[fresh.token][0],deepcopy(combined))
            return combined
        except BaseException:
            self._plans[token]=previous
            raise

    def _map_supplies(self,result,existing,mapping):
        ids={}
        for supply in result.batch.supplies:
            if supply.id in mapping:
                target=mapping[supply.id]
                if target!=supply.id and target not in existing:
                    raise ImportError('invalid_supply_mapping','Supply mapping references an unknown supply')
            elif supply.id in existing:
                target=supply.id
            else:
                matches=[s.id for s in existing.values() if s.utility==supply.utility and s.meter_code==supply.meter_code]
                unknown=[s.id for s in existing.values() if s.utility==supply.utility and s.meter_code is None]
                if len(matches)==1:
                    target=matches[0]
                elif matches or unknown:
                    raise ImportError('supply_mapping_required','Choose an existing supply or explicitly create a new one',
                                      details={'new_supply_id':supply.id,'supply_candidates':matches+unknown,'utility':supply.utility})
                else:
                    target=supply.id
            if target in existing and (existing[target].utility!=supply.utility or
                    existing[target].meter_code not in (None,supply.meter_code)):
                raise ImportError('invalid_supply_mapping','Mapped supply has a different utility or meter')
            ids[supply.id]=target
        contracts={c.id:(c.id if ids[c.supply_id]==c.supply_id else 'linked-contract:'+sha256((ids[c.supply_id]+c.id).encode()).hexdigest()) for c in result.batch.contracts}
        batch=replace(result.batch,
            supplies=tuple(replace(s,id=ids[s.id]) for s in result.batch.supplies),
            contracts=tuple(replace(c,id=contracts[c.id],supply_id=ids[c.supply_id]) for c in result.batch.contracts),
            invoices=tuple(replace(r,supply_id=ids[r.supply_id],contract_id=contracts.get(r.contract_id)) for r in result.batch.invoices))
        return replace(result,batch=batch)

    @staticmethod
    def _action(invoice,existing):
        same=[r for r in existing if (r.supply_id,r.supplier,r.number)==(invoice.supply_id,invoice.supplier,invoice.number)]
        if any(_semantic(r)==_semantic(invoice) for r in same):
            return InvoiceAction(invoice_id=invoice.id,status='duplicate_identity')
        if same:
            return InvoiceAction(invoice_id=invoice.id,status='revision',candidates=tuple(r.id for r in same if r.status=='active'))
        overlap=[r.id for r in existing if r.status=='active' and r.supply_id==invoice.supply_id and r.supplier==invoice.supplier
                 and any(a.starts_on<=b.ends_on and b.starts_on<=a.ends_on for a in r.periods for b in invoice.periods)]
        return InvoiceAction(invoice_id=invoice.id,status='overlap' if overlap else 'new',candidates=tuple(overlap))

    def confirm(self, token, *, selected=None, replacements=None, keep_both=(), accept_warnings=False):
        stored=self._plans.get(token)
        if stored is None or time.monotonic()-stored[0]>self.limits.preview_seconds:
            self._plans.pop(token,None)
            raise ImportError('preview_expired','Preview is unknown or expired')
        plan=stored[1]
        replacements=dict(replacements or {})
        keep_both=set(keep_both)
        if type(accept_warnings) is not bool:
            raise ImportError('invalid_confirmation','Warning acknowledgement must be explicit')
        if selected is None:
            if any(i.status in ('error','unsupported','blocked') for i in plan.items):
                raise ImportError('selection_required','Select valid files explicitly when the preview contains errors')
            selected={i.token for i in plan.items if i.status in ('new','revision','overlap')}
        else:
            selected=set(selected)
        by_token={i.token:i for i in plan.items}
        if not selected<=by_token.keys():
            raise ImportError('invalid_selection','Selection contains unknown file tokens')
        items=[by_token[t] for t in by_token if t in selected]
        if any(i.status not in ('new','revision','overlap') for i in items):
            raise ImportError('invalid_selection','Only valid new or revised documents can be selected')
        if any(not set(i.dependencies)<=selected for i in items):
            raise ImportError('missing_dependency','Select the canonical document containing shared invoices as well')
        if any(set(i.conflicts)&selected for i in items):
            raise ImportError('conflicting_versions','Confirm competing versions separately, choosing their order explicitly')
        active_ids={a.invoice_id for i in items for a in i.actions if a.status!='duplicate_identity'}
        if not replacements.keys()<=active_ids or not keep_both<=active_ids:
            raise ImportError('invalid_confirmation','Resolution refers to an unselected invoice')
        if set(replacements)&keep_both or len(set(replacements.values()))!=len(replacements):
            raise ImportError('invalid_confirmation','Replacement targets must be unique and unambiguous')
        for item in items:
            if any(f.blocking for f in item.findings):
                raise ImportError('validation_failed','Essential data is missing')
            if any(f.severity in ('warning','error') for f in item.findings) and not accept_warnings:
                raise ImportError('review_required','Acknowledge warnings before importing')
            for action in item.actions:
                if action.status=='revision' and replacements.get(action.invoice_id) not in action.candidates:
                    raise ImportError('revision_choice_required','Choose the active invoice to replace')
                if action.status=='overlap' and action.invoice_id not in keep_both and replacements.get(action.invoice_id) not in action.candidates:
                    raise ImportError('overlap_choice_required','Choose whether to keep both invoices or replace one')
                if action.status=='new' and action.invoice_id in replacements:
                    raise ImportError('invalid_replacement','Replacement is outside the preview candidates')
        with self._read_archive() as archive:
            if _fingerprint(archive)!=plan.fingerprint:
                raise ImportError('stale_preview','Archive changed; create a new preview')
        if not items:
            del self._plans[token]
            return {'batch_id':None,'inserted':0,'skipped':len(plan.items),'annual_summaries':[]}
        self._check_root()
        self.root.mkdir(parents=True,mode=0o700,exist_ok=True)
        from energia.coordination import archive_access
        with archive_access(self.root,exclusive=True):
            created=[]
            batch_id='import:'+secrets.token_hex(16)
            try:
                with Archive(self.root/'energia.sqlite') as archive:
                    with archive.transaction():
                        # Repeat after obtaining SQLite's writer lock, before writing PDFs.
                        if _fingerprint(archive)!=plan.fingerprint:
                            raise ImportError('stale_preview','Archive changed; create a new preview')
                        details={'files':[{'name':i.name,'sha256':i.sha256} for i in items],
                                 'supply_mapping':plan.supply_mapping,'accepted_warnings':accept_warnings,
                                 'replacements':replacements,'keep_both':sorted(keep_both)}
                        archive.connection.execute('INSERT INTO import_batches(id,details_json) VALUES(?,?)',(batch_id,json_text(details)))
                        supplies={s.id:s for s in archive.list_supplies()}
                        contracts={c.id:c for c in archive.list_contracts()}
                        existing=archive.list_invoices(include_inactive=True)
                        inserted=[]
                        restored_statuses={}
                        for item in items:
                            batch=item.result.batch
                            self._write_pdf(batch.document.path,item.content,batch.document.sha256,created)
                            archive.add_document(batch.document)
                            for supply in batch.supplies:
                                if supply.id not in supplies:
                                    archive.add_supply(supply);supplies[supply.id]=supply
                            contract_ids={}
                            for contract in batch.contracts:
                                matches=[c for c in contracts.values() if (c.supply_id,c.supplier,c.offer_code,c.starts_on)==
                                         (contract.supply_id,contract.supplier,contract.offer_code,contract.starts_on)]
                                if matches:
                                    contract_ids[contract.id]=matches[0].id
                                else:
                                    archive.add_contract(contract);contracts[contract.id]=contract;contract_ids[contract.id]=contract.id
                            for action in item.actions:
                                if action.status=='duplicate_identity':continue
                                row=next(r for r in batch.invoices if r.id==action.invoice_id)
                                previous=replacements.get(row.id)
                                if previous:
                                    old=next((r for r in existing if r.id==previous),None)
                                    if old is None or old.status!='active' or (old.supply_id,old.supplier)!=(row.supply_id,row.supplier):
                                        raise ImportError('invalid_replacement','Replacement target is no longer compatible')
                                    restored_statuses[old.id]=old.status
                                    archive.set_invoice_status(old.id,'superseded')
                                    existing=[replace(r,status='superseded') if r.id==old.id else r for r in existing]
                                versions=[r.revision for r in existing if (r.supply_id,r.supplier,r.number)==(row.supply_id,row.supplier,row.number)]
                                row=replace(row,revision=max(versions,default=0)+1,status='active',supersedes_id=previous,
                                            kind='correction' if previous else row.kind,contract_id=contract_ids.get(row.contract_id))
                                archive.add_invoice(row)
                                archive.connection.execute('INSERT INTO imported_invoices VALUES(?,?,?)',(batch_id,row.id,previous))
                                inserted.append(row.id);existing.append(row)
                        results=validate_archive(existing,{s.id:s.utility for s in supplies.values()})
                        # A newly supplied old month can unlock an annual-summary discrepancy.
                        for result in results:
                            if 'legacy_record' not in result.invoice.attributes:
                                archive.update_validation(result.invoice)
                        new_warnings=[f for r in results for f in r.findings if f.severity in ('warning','error')]
                        known={(r.id,d.code) for r in existing for d in r.discrepancies if d.severity in ('warning','error')}
                        if not accept_warnings and any((r.invoice.id,'validation:'+f.code) not in known for r in results for f in r.findings if f.severity in ('warning','error')):
                            raise ImportError('review_required','Combined archive introduces warnings; preview and acknowledge them')
                        from energia.history import store_undo_snapshot
                        store_undo_snapshot(archive,batch_id,inserted,restored_statuses)
                        summaries=self._summaries(archive.list_invoices(),supplies)
                del self._plans[token]
                return {'batch_id':batch_id,'inserted':len(inserted),'skipped':len(plan.items)-len(items),
                        'invoice_ids':inserted,'annual_summaries':summaries,'warnings':len(new_warnings)}
            except BaseException:
                for path in reversed(created):
                    path.unlink(missing_ok=True)
                raise

    def preview_undo(self,batch_id):
        from energia.history import preview_undo
        return preview_undo(self,batch_id)

    def undo(self,batch_id,token):
        from energia.history import undo
        return undo(self,batch_id,token)

    def _write_pdf(self,relative,content,digest,created):
        if not _safe_name(relative) or sha256(content).hexdigest()!=digest:
            raise ImportError('invalid_document','Document path or fingerprint is invalid')
        path=self.root/relative
        if any(p.is_symlink() for p in (path,*path.parents)):
            raise ImportError('unsafe_destination','Document path contains a symlink')
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:
            if not path.is_file() or sha256(path.read_bytes()).hexdigest()!=digest:
                raise ImportError('document_conflict','Existing document differs from the uploaded bytes')
            return
        created.append(path)
        with os.fdopen(fd,'wb') as stream:
            stream.write(content);stream.flush();os.fsync(stream.fileno())
        # Persist directory entries before SQLite is allowed to reference the PDF.
        for directory in (path.parent,self.root,self.root.parent):
            directory_fd=os.open(directory,os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

    @staticmethod
    def _summaries(invoices,supplies):
        summaries=[]
        for supply_id in supplies:
            rows=[r for r in invoices if r.supply_id==supply_id]
            years=sorted({y for r in rows for p in r.periods for y in range(p.starts_on.year,p.ends_on.year+1)})
            for year in years:
                summary=annual_summary(rows,year)
                summaries.append({'supply_id':supply_id,'year':year,'service_total_cents':summary.service_total_cents,
                                  'payable_total_cents':summary.payable_total_cents,'coverage':primitive(summary.coverage),
                                  'excluded_invoice_ids':list(summary.excluded_invoice_ids)})
        return summaries


def main(argv=None):
    parser=argparse.ArgumentParser(description='Importa PDF/ZIP Sorgenia con anteprima e conferma esplicita')
    parser.add_argument('files',nargs='+')
    parser.add_argument('--data-dir',required=True)
    parser.add_argument('--confirm',action='store_true')
    parser.add_argument('--accept-warnings',action='store_true')
    parser.add_argument('--replace',action='append',default=[],metavar='NEW_ID=OLD_ID')
    parser.add_argument('--select-file',action='append',default=[],metavar='PREVIEW_FILE_NAME')
    parser.add_argument('--keep-both',action='append',default=[],metavar='INVOICE_ID')
    parser.add_argument('--map-supply',action='append',default=[],metavar='NEW_ID=EXISTING_ID')
    args=parser.parse_args(argv)
    try:
        importer=Importer(args.data_dir)
        uploads=[]
        for name in args.files:
            path=Path(name)
            if path.stat().st_size>importer.limits.max_upload_bytes:
                raise ImportError('input_limit','File exceeds the upload limit')
            uploads.append(Upload(name=path.name,content=path.read_bytes()))
        preview=importer.preview(uploads,supply_mapping=dict(v.split('=',1) for v in args.map_supply))
        report=preview.report()
        if args.confirm:
            selection=None
            if args.select_file:
                selection=[]
                for name in args.select_file:
                    matches=[i.token for i in preview.items if i.name==name]
                    if len(matches)!=1:
                        raise ImportError('invalid_selection','File name is absent or ambiguous in this preview')
                    selection.extend(matches)
            report['confirmation']=importer.confirm(preview.token,selected=selection,accept_warnings=args.accept_warnings,
                replacements=dict(v.split('=',1) for v in args.replace),keep_both=args.keep_both)
        print(json.dumps(report,ensure_ascii=False,indent=2))
        return 0
    except (ImportError,OSError,ValueError) as error:
        print(json.dumps({'error':getattr(error,'code','invalid_input'),'message':str(error)},ensure_ascii=False))
        return 2


if __name__=='__main__':
    raise SystemExit(main())
