"""Backup/restore integration, corruption and recovery; entirely synthetic archives."""

import json
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from energia.backup import (BackupError, BackupManager, create_backup,
                            restore_backup, verified_backup)
from energia.demo import generate_demo
from energia.importer import _fingerprint
from energia.schema import MIGRATIONS, migrate
from energia.storage import Archive


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = generate_demo(self.base / 'source')
        self.zip = self.base / 'snapshot.zip'

    def fingerprint(self, root):
        with Archive(root / 'energia.sqlite', read_only=True) as db:
            return _fingerprint(db)

    def original_files(self, root):
        return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*')
                if p.is_file() and (p.suffix == '.pdf' or p.name == 'energia.sqlite')}

    def assert_code(self, code, function):
        with self.assertRaises(BackupError) as caught:
            function()
        self.assertEqual(caught.exception.code, code)

    def test_round_trip_all_versions_sources_precise_values_and_pdf_bytes(self):
        before = self.original_files(self.root)
        report = create_backup(self.root, self.zip)
        self.assertEqual((report['invoice_count'], report['active_invoice_count'], report['document_count']), (6, 5, 6))
        self.assertEqual(before, self.original_files(self.root))
        with verified_backup(self.zip) as (_, checked):
            self.assertEqual(checked['invoice_count'], 6)
        target = self.base / 'clean'
        self.assertTrue(restore_backup(target, self.zip)['restored'])
        self.assertEqual(self.fingerprint(target), self.fingerprint(self.root))
        self.assertEqual({k:v for k,v in before.items() if k.endswith('.pdf')},
                         {k:v for k,v in self.original_files(target).items() if k.endswith('.pdf')})
        self.assertEqual(self.zip.stat().st_mode & 0o777, 0o600)
        for path in target.rglob('*.pdf'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assert_code('backup_exists', lambda: create_backup(self.root, self.zip))

    def test_wal_snapshot_reads_committed_frames_with_database_still_open(self):
        with sqlite3.connect(self.root / 'energia.sqlite') as writer:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute("UPDATE invoices SET status='voided' WHERE id='gas-jan'")
            writer.commit()
            self.assertTrue((self.root / 'energia.sqlite-wal').stat().st_size)
            create_backup(self.root, self.zip)
            # Later changes must not affect the completed snapshot.
            writer.execute("UPDATE invoices SET status='active' WHERE id='gas-jan'")
            writer.commit()
            restore_backup(self.base / 'clean', self.zip)
        with Archive(self.base / 'clean/energia.sqlite', read_only=True) as restored:
            self.assertEqual(restored.get_invoice('gas-jan').status, 'voided')

    def test_restore_saves_previous_archive_and_replaces_only_after_confirmation(self):
        create_backup(self.root, self.zip)
        with Archive(self.root / 'energia.sqlite') as db:
            db.set_invoice_status('gas-jan', 'voided')
        changed = self.fingerprint(self.root)
        manager = BackupManager(self.root)
        plan = manager.preview(self.zip.read_bytes())
        self.assertEqual(self.fingerprint(self.root), changed)
        result = manager.confirm(plan['token'])
        previous = self.root / 'backups' / result['previous_backup']
        self.assertTrue(previous.is_file())
        restore_backup(self.base / 'old', previous)
        self.assertEqual(self.fingerprint(self.base / 'old'), changed)
        self.assertNotEqual(self.fingerprint(self.root), changed)
        self.assert_code('preview_expired', lambda: manager.confirm(plan['token']))

    def test_stale_preview_and_discard_do_not_replace_current_data(self):
        create_backup(self.root, self.zip)
        manager = BackupManager(self.root)
        plan = manager.preview(self.zip.read_bytes())
        with Archive(self.root / 'energia.sqlite') as db:
            db.set_invoice_status('gas-jan', 'voided')
        before = self.original_files(self.root)
        self.assert_code('stale_restore', lambda: manager.confirm(plan['token']))
        self.assertEqual(before, self.original_files(self.root))
        manager.discard(plan['token'])
        self.assert_code('preview_expired', lambda: manager.confirm(plan['token']))
        self.assertFalse(list(self.root.glob('.energia-restore-preview-*')))

    def test_failed_install_rolls_back_database_and_colliding_pdf(self):
        create_backup(self.root, self.zip)
        with Archive(self.root / 'energia.sqlite') as db:
            db.set_invoice_status('gas-jan', 'voided')
        before = self.original_files(self.root)
        from energia.backup import _install
        count = 0
        def fail(source, target):
            nonlocal count
            count += 1
            if count == 3:
                raise OSError('synthetic disk failure')
            _install(source, target)
        with patch('energia.backup._install', side_effect=fail), self.assertRaises(OSError):
            restore_backup(self.root, self.zip)
        self.assertEqual(before, self.original_files(self.root))
        self.assertFalse((self.root / '.energia-restore-journal').exists())
        self.assertTrue(list((self.root / 'backups').glob('before-restore-*.zip')))

    def test_interrupted_restore_is_recovered_before_next_database_read(self):
        create_backup(self.root, self.zip)
        with Archive(self.root / 'energia.sqlite') as db:
            db.set_invoice_status('gas-jan', 'voided')
        before = self.original_files(self.root)
        with patch('energia.backup._install', side_effect=OSError('synthetic interruption')), \
             patch('energia.backup.recover_restore'), self.assertRaises(OSError):
            restore_backup(self.root, self.zip)
        self.assertTrue((self.root / '.energia-restore-journal').exists())
        with Archive(self.root / 'energia.sqlite', read_only=True) as db:
            self.assertEqual(db.get_invoice('gas-jan').status, 'voided')
        self.assertEqual(before, self.original_files(self.root))
        self.assertFalse((self.root / '.energia-restore-journal').exists())

    def test_migrations_take_verified_backup_of_old_schema_first(self):
        root = self.base / 'old'
        root.mkdir()
        with sqlite3.connect(root / 'energia.sqlite', isolation_level=None) as conn:
            migrate(conn, MIGRATIONS[:1])
        with Archive(root / 'energia.sqlite') as db:
            self.assertEqual(db.connection.execute('PRAGMA user_version').fetchone()[0], len(MIGRATIONS))
        backups = list((root / 'backups').glob('before-migration-v1-*.zip'))
        self.assertEqual(len(backups), 1)
        with verified_backup(backups[0]) as (_, report):
            self.assertEqual(report['schema_version'], 1)
        with Archive(root / 'energia.sqlite'):
            pass
        self.assertEqual(len(list((root / 'backups').glob('*.zip'))), 1)

    def test_failed_pre_migration_backup_keeps_old_schema(self):
        root=self.base/'old-failed';root.mkdir()
        database=root/'energia.sqlite'
        with sqlite3.connect(database,isolation_level=None) as conn:migrate(conn,MIGRATIONS[:1])
        before=database.read_bytes()
        with patch('energia.backup.create_backup',side_effect=OSError('synthetic full disk')),self.assertRaises(OSError):
            Archive(database)
        self.assertEqual(database.read_bytes(),before)
        with sqlite3.connect(database) as conn:self.assertEqual(conn.execute('PRAGMA user_version').fetchone()[0],1)

    def test_process_lock_blocks_readers_during_a_replacement(self):
        from threading import Event,Thread
        child=subprocess.Popen([sys.executable,'-c',
            "import sys;from energia.coordination import archive_access;from pathlib import Path;"
            "lock=archive_access(Path(sys.argv[1]),exclusive=True);lock.__enter__();"
            "print('locked',flush=True);sys.stdin.readline();lock.__exit__(None,None,None)",str(self.root)],
            stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
        self.addCleanup(lambda:child.poll() is None and child.kill())
        self.assertEqual(child.stdout.readline().strip(),'locked')
        complete=Event()
        def read():
            with Archive(self.root/'energia.sqlite',read_only=True):complete.set()
        thread=Thread(target=read,daemon=True);thread.start()
        try:
            self.assertFalse(complete.wait(.1))
        finally:
            child.communicate('release\n',timeout=5)
        self.assertTrue(complete.wait(5));thread.join(5)

    def test_missing_pdf_blocks_backup_without_publishing_partial_zip(self):
        (self.root / 'originals/gas-jan.pdf').unlink()
        self.assert_code('document_changed', lambda: create_backup(self.root, self.zip))
        self.assertFalse(self.zip.exists())

    def test_corruption_unsafe_paths_links_duplicates_and_unknown_files_are_rejected(self):
        create_backup(self.root, self.zip)
        with zipfile.ZipFile(self.zip) as source:
            original = {n: source.read(n) for n in source.namelist()}
        cases = []
        changed = dict(original)
        changed['documents/originals/gas-jan.pdf'] += b'bad'
        cases.append(changed.items())
        cases.append([('../escape', b'bad')])
        link = zipfile.ZipInfo('link');link.external_attr = (stat.S_IFLNK | 0o777) << 16
        cases.append([(link, b'outside')])
        cases.append([('duplicate', b'a'), ('duplicate', b'b')])
        cases.append([*original.items(), ('unlisted', b'bad')])
        for index, entries in enumerate(cases):
            target = self.base / f'bad-{index}.zip'
            with zipfile.ZipFile(target, 'w') as archive:
                for name, content in entries:
                    archive.writestr(name, content)
            before = self.original_files(self.root)
            with self.subTest(case=index), self.assertRaises(BackupError):
                restore_backup(self.root, target)
            self.assertEqual(before, self.original_files(self.root))
        self.assertFalse((self.base / 'escape').exists())

    def test_edited_database_schema_is_rejected_even_with_matching_file_checksum(self):
        from energia.backup import digest_file
        create_backup(self.root, self.zip)
        with zipfile.ZipFile(self.zip) as source:
            entries = {n: source.read(n) for n in source.namelist()}
        db = self.base / 'edited.sqlite'
        db.write_bytes(entries['database/energia.sqlite'])
        with sqlite3.connect(db) as connection:
            connection.execute('CREATE TABLE unexpected(secret TEXT)')
        manifest = json.loads(entries['manifest.json'])
        manifest['files']['database/energia.sqlite'] = digest_file(db)
        entries.update({'database/energia.sqlite': db.read_bytes(), 'manifest.json': json.dumps(manifest).encode()})
        damaged = self.base / 'edited.zip'
        with zipfile.ZipFile(damaged, 'w') as archive:
            for name, data in entries.items():
                archive.writestr(name, data)
        self.assert_code('invalid_database', lambda: restore_backup(self.base / 'target', damaged))
        self.assertFalse((self.base / 'target/energia.sqlite').exists())

    def test_empty_installation_backup_can_restore_to_clean_directory(self):
        create_backup(self.base / 'not-created', self.zip)
        self.assertFalse((self.base / 'not-created').exists())
        result = restore_backup(self.base / 'clean', self.zip)
        self.assertEqual(result['invoice_count'], 0)
        with Archive(self.base / 'clean/energia.sqlite', read_only=True) as db:
            self.assertEqual(db.list_documents(), [])

    def test_cli_create_verify_restore_and_explicit_confirmation(self):
        from energia.backup import main
        self.assertEqual(main(['--data-dir', str(self.root), 'create', '--output', str(self.zip)]), 0)
        self.assertEqual(main(['verify', str(self.zip)]), 0)
        target = self.base / 'cli-clean'
        self.assertEqual(main(['--data-dir', str(target), 'restore', str(self.zip), '--confirm']), 0)
        self.assertEqual(self.fingerprint(target), self.fingerprint(self.root))
        with self.assertRaises(SystemExit) as caught:
            main(['--data-dir', str(target), 'restore', str(self.zip)])
        self.assertEqual(caught.exception.code, 2)
