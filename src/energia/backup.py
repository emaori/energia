"""Verified local snapshots and guarded, recoverable restore operations."""

import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import secrets
import shutil
import sqlite3
import stat
import tempfile
import time
import zipfile

from energia import __version__
from energia.coordination import archive_access, safe_root
from energia.schema import MIGRATIONS, migrate, verify_readonly

MAX_ZIP = 256 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
MAX_DATABASE = 128 * 1024 * 1024
MAX_FILES = 4098
JOURNAL = '.energia-restore-journal'


class BackupError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def now():
    return datetime.now(timezone.utc).isoformat()


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def safe_file(root, relative):
    p = PurePosixPath(relative)
    if not relative or p.is_absolute() or '\\' in relative or any(x in ('.', '..', '') for x in relative.split('/')):
        raise BackupError('unsafe_backup', 'Percorso non valido nel backup.')
    target = root.joinpath(*p.parts)
    if any(t.is_symlink() for t in (target, *target.parents)):
        raise BackupError('unsafe_backup', 'Collegamento simbolico non ammesso nell’archivio.')
    if not target.absolute().is_relative_to(root.absolute()):
        raise BackupError('unsafe_backup', 'Percorso esterno all’archivio.')
    return target


def document_path(path):
    p = PurePosixPath(path)
    if not path.lower().endswith('.pdf') or p.parts[0] == 'backups' or any(x.startswith('.') for x in p.parts):
        raise BackupError('unsafe_backup', 'Il backup contiene un percorso PDF riservato o non valido.')
    return path


def digest_file(path):
    digest = sha256()
    size = 0
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
            size += len(chunk)
    return {'sha256': digest.hexdigest(), 'size': size}


def validate_database(path):
    """Reject unknown schemas as well as edited DDL, invalid rows and broken references."""
    from energia.storage import Archive
    with sqlite3.connect(path) as connection:
        connection.execute('PRAGMA trusted_schema=OFF')
        verify_readonly(connection)
        version = connection.execute('PRAGMA user_version').fetchone()[0]
        if connection.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
            raise BackupError('invalid_database', 'Controllo di integrità SQLite fallito.')
        if connection.execute('PRAGMA foreign_key_check').fetchall():
            raise BackupError('invalid_database', 'Riferimenti mancanti nel database.')
        with sqlite3.connect(':memory:', isolation_level=None) as expected:
            migrate(expected, MIGRATIONS[:version])
            query = "SELECT type,name,tbl_name,sql FROM sqlite_master WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
            if connection.execute(query).fetchall() != expected.execute(query).fetchall():
                raise BackupError('invalid_database', 'La struttura del database non corrisponde a una versione supportata.')
    with Archive(path, read_only=True) as archive:
        documents = archive.list_documents()
        paths = {}
        for doc in documents:
            document_path(doc.path)
            safe_file(path.parent, doc.path)
            if doc.path in paths and paths[doc.path] != doc.sha256:
                raise BackupError('invalid_database', 'Percorso PDF condiviso da documenti incompatibili.')
            paths[doc.path] = doc.sha256
        rows = archive.list_invoices(include_inactive=True)
        archive.list_supplies()
        archive.list_contracts()
        archive.import_history()
        return {'schema_version': version, 'invoice_count': len(rows), 'document_count': len(documents),
                'active_invoice_count': sum(r.status == 'active' for r in rows), 'documents': paths}


def _snapshot(root, destination, database=None):
    database = database or root / 'energia.sqlite'
    if database.exists():
        if database.is_symlink() or not database.is_file():
            raise BackupError('unsafe_backup', 'Percorso SQLite non valido.')
        source = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
    else:
        source = sqlite3.connect(':memory:', isolation_level=None)
        migrate(source)
    try:
        with sqlite3.connect(destination) as target:
            source.backup(target, pages=256)
            target.execute('PRAGMA journal_mode=DELETE')
    finally:
        source.close()
    destination.chmod(0o600)


def create_backup(root, output, *, database=None):
    root = safe_root(root)
    output = Path(output).expanduser().absolute()
    safe_root(output.parent)
    if output.exists() or output.is_symlink():
        raise BackupError('backup_exists', 'Il file di destinazione esiste già.')
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with archive_access(root):
        with tempfile.TemporaryDirectory(prefix='.energia-snapshot-', dir=output.parent) as temp:
            snapshot = Path(temp) / 'energia.sqlite'
            _snapshot(root, snapshot, database)
            report = validate_database(snapshot)
            files = {'database/energia.sqlite': snapshot}
            for relative, expected in report['documents'].items():
                path = safe_file(root, relative)
                if not path.is_file() or digest_file(path)['sha256'] != expected:
                    raise BackupError('document_changed', 'Un PDF è assente o non corrisponde all’impronta registrata.')
                files['documents/' + relative] = path
            if len(files) + 1 > MAX_FILES:
                raise BackupError('backup_limit', 'Il backup supera il numero di file supportato.')
            manifest = {'format': 'energia-backup', 'version': 1, 'created_at': now(), 'app_version': __version__,
                        'schema_version': report['schema_version'], 'files': {}}
            temporary = Path(temp) / 'backup.zip'
            total = 0
            with zipfile.ZipFile(temporary, 'w', compression=zipfile.ZIP_DEFLATED) as archive:
                for name, path in sorted(files.items()):
                    digest = sha256()
                    size = 0
                    with path.open('rb') as source, archive.open(name, 'w', force_zip64=True) as target:
                        for chunk in iter(lambda: source.read(1024 * 1024), b''):
                            target.write(chunk)
                            digest.update(chunk)
                            size += len(chunk)
                            total += len(chunk)
                            if total > MAX_EXPANDED or (name.startswith('database/') and size > MAX_DATABASE):
                                raise BackupError('backup_limit', 'Il backup supera i limiti di dimensione supportati.')
                    if name.startswith('documents/') and digest.hexdigest() != report['documents'][name.removeprefix('documents/')]:
                        raise BackupError('document_changed', 'Un PDF è cambiato durante il backup.')
                    manifest['files'][name] = {'sha256': digest.hexdigest(), 'size': size}
                archive.writestr('manifest.json', json.dumps(manifest, ensure_ascii=False, sort_keys=True))
            if temporary.stat().st_size > MAX_ZIP:
                raise BackupError('backup_limit', 'Il file ZIP supera 256 MiB.')
            temporary.chmod(0o600)
            with temporary.open('rb') as stream:
                os.fsync(stream.fileno())
            os.link(temporary, output)  # Atomic publication without overwriting an existing file.
            sync_directory(output.parent)
            return {k: v for k, v in report.items() if k != 'documents'}


def _extract(backup, stage):
    if backup.stat().st_size > MAX_ZIP:
        raise BackupError('backup_limit', 'Il file ZIP supera 256 MiB.')
    with zipfile.ZipFile(backup) as archive:
        members = archive.infolist()
        if len(members) > MAX_FILES or len({m.filename for m in members}) != len(members):
            raise BackupError('unsafe_backup', 'ZIP con troppi file o nomi duplicati.')
        total = 0
        for member in members:
            mode = member.external_attr >> 16
            if member.is_dir() or stat.S_ISLNK(mode) or (stat.S_IFMT(mode) not in (0, stat.S_IFREG)) or member.flag_bits & 1:
                raise BackupError('unsafe_backup', 'Lo ZIP deve contenere solo file regolari non cifrati.')
            target = safe_file(stage, member.filename)
            limit = 1024 * 1024 if member.filename == 'manifest.json' else MAX_DATABASE if member.filename == 'database/energia.sqlite' else MAX_EXPANDED
            total += member.file_size
            if member.file_size > limit or total > MAX_EXPANDED:
                raise BackupError('backup_limit', 'Contenuto ZIP troppo grande.')
            target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            size = 0
            with archive.open(member) as source, target.open('xb') as destination:
                target.chmod(0o600)
                for chunk in iter(lambda: source.read(1024 * 1024), b''):
                    size += len(chunk)
                    if size > limit or size > member.file_size:
                        raise BackupError('backup_limit', 'Dimensione ZIP dichiarata non valida.')
                    destination.write(chunk)
                destination.flush()
                os.fsync(destination.fileno())
        manifest_path = stage / 'manifest.json'
        if not manifest_path.is_file():
            raise BackupError('invalid_backup', 'Manifest del backup mancante.')
        manifest = json.loads(manifest_path.read_text())
        if manifest.get('format') != 'energia-backup' or manifest.get('version') != 1 or not isinstance(manifest.get('files'), dict):
            raise BackupError('invalid_backup', 'Formato di backup non supportato.')
        if set(manifest['files']) != {m.filename for m in members} - {'manifest.json'}:
            raise BackupError('invalid_backup', 'Il manifest non corrisponde ai file dello ZIP.')
        for name, expected in manifest['files'].items():
            if digest_file(safe_file(stage, name)) != expected:
                raise BackupError('invalid_backup', 'Un file del backup non supera la verifica dell’impronta.')
        database = stage / 'database/energia.sqlite'
        if not database.is_file():
            raise BackupError('invalid_backup', 'Database mancante nel backup.')
        report = validate_database(database)
        expected = {'database/energia.sqlite', *('documents/' + p for p in report['documents'])}
        if set(manifest['files']) != expected or manifest.get('schema_version') != report['schema_version']:
            raise BackupError('invalid_backup', 'Documenti o versione SQLite non corrispondenti al manifest.')
        for path, digest in report['documents'].items():
            if manifest['files']['documents/' + path]['sha256'] != digest:
                raise BackupError('invalid_backup', 'Un PDF non corrisponde ai metadati nel database.')
        return {**report, 'created_at': manifest['created_at']}


@contextmanager
def verified_backup(backup, *, directory=None):
    with tempfile.TemporaryDirectory(prefix='.energia-verified-', dir=directory) as temp:
        stage = Path(temp)
        try:
            report = _extract(Path(backup), stage)
        except BackupError:
            raise
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, zipfile.BadZipFile, RuntimeError) as error:
            raise BackupError('invalid_backup', 'Backup non valido o danneggiato.') from error
        yield stage, report


def backup_destination(root, prefix):
    directory = safe_file(root, 'backups')
    directory.mkdir(mode=0o700, exist_ok=True)
    return directory / (prefix + '-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4) + '.zip')


def before_migration(connection, database):
    version = connection.execute('PRAGMA user_version').fetchone()[0]
    if 0 < version < len(MIGRATIONS):
        verify_readonly(connection)
        root = database.parent
        create_backup(root, backup_destination(root, 'before-migration-v' + str(version)), database=database)


def _journal(root, value):
    temporary = root / (JOURNAL + '.tmp')
    if temporary.is_symlink():
        raise BackupError('unsafe_backup', 'Percorso del registro di ripristino non valido.')
    with temporary.open('w') as stream:
        temporary.chmod(0o600)
        json.dump(value, stream, sort_keys=True)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, root / JOURNAL)
    sync_directory(root)


def _install(source, destination):
    """Small seam for failure injection; source and destination are on the same volume."""
    os.replace(source, destination)
    sync_directory(destination.parent)


def recover_restore(root):
    journal = root / JOURNAL
    if not journal.exists():
        return
    if journal.is_symlink():
        raise BackupError('unsafe_backup', 'Registro di ripristino non valido.')
    try:
        value = json.loads(journal.read_text())
        folder = value['rollback']
        if not folder.startswith('.energia-rollback-') or '/' in folder or '\\' in folder:
            raise ValueError('Invalid rollback directory')
        rollback = safe_file(root, folder)
        entries = value['entries']
        if value['phase'] not in ('prepared', 'committed') or not isinstance(entries, list):
            raise ValueError('Invalid journal phase')
        for index, entry in enumerate(entries):
            relative = entry['path']
            if relative not in ('energia.sqlite', 'energia.sqlite-wal', 'energia.sqlite-shm', 'energia.sqlite-journal'):
                document_path(relative)
            safe_file(root, relative)
            if value['phase'] == 'prepared' and entry['previous']:
                old = safe_file(rollback, str(index))
                if digest_file(old) != entry['previous']:
                    raise ValueError('Damaged rollback copy')
        if value['phase'] == 'prepared':
            for index, entry in enumerate(entries):
                target = safe_file(root, entry['path'])
                if entry['previous']:
                    temporary = rollback / ('restore-' + str(index))
                    shutil.copyfile(rollback / str(index), temporary)
                    temporary.chmod(0o600)
                    with temporary.open('rb') as stream:
                        os.fsync(stream.fileno())
                    os.replace(temporary, target)
                else:
                    target.unlink(missing_ok=True)
                sync_directory(target.parent)
        journal.unlink()
        sync_directory(root)
        shutil.rmtree(rollback)
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise BackupError('recovery_required', 'Ripristino interrotto: conservare il volume e le copie di sicurezza per il recupero.') from error


def _state(root):
    from energia.importer import _fingerprint
    from energia.storage import Archive
    database = root / 'energia.sqlite'
    with Archive(database, read_only=True) if database.exists() else Archive() as archive:
        return _fingerprint(archive)


def _restore_stage(root, stage, report, *, expected_state=None):
    root = safe_root(root)
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    with archive_access(root, exclusive=True):
        if expected_state is not None and _state(root) != expected_state:
            raise BackupError('stale_restore', 'L’archivio è cambiato: ricontrollare il ripristino.')
        previous_backup = None
        database = root / 'energia.sqlite'
        if database.exists():
            previous_backup = backup_destination(root, 'before-restore')
            create_backup(root, previous_backup)
            with sqlite3.connect(database) as connection:
                result = connection.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
                if result[0]:
                    raise BackupError('archive_busy', 'SQLite è occupato: riprovare il ripristino.')
        sources = {p: stage / 'documents' / p for p in report['documents']}
        sources.update({'energia.sqlite-wal': None, 'energia.sqlite-shm': None, 'energia.sqlite-journal': None,
                        'energia.sqlite': stage / 'database/energia.sqlite'})
        rollback = Path(tempfile.mkdtemp(prefix='.energia-rollback-', dir=root))
        entries = []
        prepared = False
        try:
            for relative in sources:
                target = safe_file(root, relative)
                if target.exists() and not target.is_file():
                    raise BackupError('unsafe_backup', 'La destinazione del ripristino non è un file regolare.')
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                previous = digest_file(target) if target.exists() else None
                if previous:
                    copy = rollback / str(len(entries))
                    shutil.copyfile(target, copy)
                    copy.chmod(0o600)
                    with copy.open('rb') as stream:
                        os.fsync(stream.fileno())
                entries.append({'path': relative, 'previous': previous})
            sync_directory(rollback)
            journal = {'phase': 'prepared', 'rollback': rollback.name, 'entries': entries}
            _journal(root, journal)
            prepared = True
            for relative, source in sources.items():
                target = safe_file(root, relative)
                if source is None:
                    target.unlink(missing_ok=True)
                    sync_directory(target.parent)
                else:
                    _install(source, target)
            _journal(root, {**journal, 'phase': 'committed'})
        except BaseException:
            if prepared:
                recover_restore(root)
            else:
                shutil.rmtree(rollback)
            raise
        recover_restore(root)
        return {'restored': True, 'invoice_count': report['invoice_count'],
                'document_count': report['document_count'], 'previous_backup': previous_backup.name if previous_backup else None}


def restore_backup(root, backup):
    root = safe_root(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with verified_backup(backup, directory=root) as (stage, report):
        return _restore_stage(root, stage, report)


class BackupManager:
    def __init__(self, root):
        self.root = root
        self.plans = {}

    def _expire(self):
        for token, plan in list(self.plans.items()):
            if time.monotonic() - plan['time'] > 900:
                plan['temporary'].cleanup()
                del self.plans[token]

    def preview(self, content):
        self._expire()
        if len(self.plans) >= 2:
            raise BackupError('preview_limit', 'Chiudere le anteprime di ripristino precedenti.')
        if len(content) > MAX_ZIP:
            raise BackupError('backup_limit', 'Il file ZIP supera 256 MiB.')
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(prefix='.energia-restore-preview-', dir=self.root)
        folder = Path(temporary.name)
        try:
            source = folder / 'upload.zip'
            source.write_bytes(content)
            source.chmod(0o600)
            stage = folder / 'stage'
            stage.mkdir(mode=0o700)
            try:
                report = _extract(source, stage)
            except BackupError:
                raise
            except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, zipfile.BadZipFile, RuntimeError) as error:
                raise BackupError('invalid_backup', 'Backup non valido o danneggiato.') from error
            with archive_access(self.root):
                fingerprint = _state(self.root)
            token = secrets.token_urlsafe(32)
            self.plans[token] = {'temporary': temporary, 'source': source, 'time': time.monotonic(), 'state': fingerprint}
            return {'token': token, **{k: v for k, v in report.items() if k != 'documents'},
                    'replaces_archive': True, 'retains_previous_backup': (self.root / 'energia.sqlite').exists()}
        except BaseException:
            temporary.cleanup()
            raise

    def discard(self, token):
        plan = self.plans.pop(token, None)
        if plan:
            plan['temporary'].cleanup()
        return {'discarded': True}

    def confirm(self, token):
        self._expire()
        plan = self.plans.get(token)
        if not plan:
            raise BackupError('preview_expired', 'Anteprima di ripristino scaduta: caricare di nuovo lo ZIP.')
        with verified_backup(plan['source'], directory=self.root) as (stage, report):
            result = _restore_stage(self.root, stage, report, expected_state=plan['state'])
        for other in list(self.plans):
            self.discard(other)
        return result

    @contextmanager
    def download(self):
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='.energia-download-', dir=self.root) as folder:
            path = Path(folder) / 'energia-backup.zip'
            create_backup(self.root, path)
            yield path


def main(argv=None):
    parser = argparse.ArgumentParser(description='Backup verificati dell’archivio Energia')
    parser.add_argument('--data-dir', default=os.environ.get('ENERGIA_DATA_DIR', 'data'))
    commands = parser.add_subparsers(dest='command', required=True)
    create = commands.add_parser('create')
    create.add_argument('--output', required=True)
    verify = commands.add_parser('verify')
    verify.add_argument('backup')
    restore = commands.add_parser('restore')
    restore.add_argument('backup')
    restore.add_argument('--confirm', action='store_true', required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'create':
            result = create_backup(args.data_dir, args.output)
        elif args.command == 'verify':
            with verified_backup(args.backup) as (_, report):
                result = {k: v for k, v in report.items() if k != 'documents'}
        else:
            result = restore_backup(args.data_dir, args.backup)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except (BackupError, OSError, sqlite3.Error) as error:
        parser.exit(1, str(error) + '\n')


if __name__ == '__main__':
    raise SystemExit(main())
