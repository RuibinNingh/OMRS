"""离线快照必须保留仅在WAL中的提交，源端不创建或修改sidecar。"""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
import sys
from unittest.mock import patch

from tests.mastery_value_offline import inventory, stable_snapshot, file_digest, projection_facts


class OfflineSnapshotTests(unittest.TestCase):
    def test_missing_business_table_is_an_error_instead_of_a_false_equal_empty_snapshot(self):
        with closing(sqlite3.connect(':memory:')) as db:
            with self.assertRaisesRegex(RuntimeError, '缺少业务表.*question_projection'):
                projection_facts(db)

    def test_committed_wal_is_recovered_only_in_quarantine_and_source_identity_is_unchanged(self):
        with tempfile.TemporaryDirectory(prefix='omrs-offline-wal-') as work:
            source = Path(work, 'source')
            directory = source / '错题' / '.omrs'
            directory.mkdir(parents=True)
            database = directory / 'probe.db'
            connection = sqlite3.connect(database)
            self.addCleanup(connection.close)
            connection.execute('PRAGMA journal_mode=WAL')
            connection.execute('PRAGMA wal_autocheckpoint=0')
            connection.execute('CREATE TABLE values_only_in_wal(value)')
            connection.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            connection.execute('INSERT INTO values_only_in_wal VALUES(7)')
            connection.commit()
            self.assertGreater(Path(str(database) + '-wal').stat().st_size, 0)
            before = inventory(source)
            original_connect = sqlite3.connect

            def no_source_sqlite(path, *args, **kwargs):
                self.assertFalse(Path(str(path)).resolve().is_relative_to(source.resolve()), '源端不能打开SQLite连接')
                return original_connect(path, *args, **kwargs)

            target = Path(work, 'snapshot')
            with patch('tests.mastery_value_offline.sqlite3.connect', side_effect=no_source_sqlite):
                result = stable_snapshot(source, target)
            self.assertEqual(inventory(source), before)
            self.assertTrue(result['source_unchanged'])
            with closing(sqlite3.connect(target / '错题' / '.omrs' / 'probe.db')) as recovered:
                self.assertEqual(recovered.execute('SELECT value FROM values_only_in_wal').fetchall(), [(7,)])
                self.assertEqual(recovered.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
            self.assertFalse(list(target.rglob('*-wal')))
            self.assertFalse(list(target.rglob('*-shm')))

    def test_hot_journal_retries_three_times_without_publishing_or_touching_source(self):
        with tempfile.TemporaryDirectory(prefix='omrs-offline-hot-') as work:
            source = Path(work, 'source')
            data = source / '错题' / '.omrs'
            data.mkdir(parents=True)
            journal = data / 'probe.db-journal'
            journal.write_bytes(b'active rollback journal' + b'\0' * 512)
            checksum, modified = file_digest(journal), journal.stat().st_mtime_ns
            target = Path(work, 'snapshot')
            with self.assertRaisesRegex(RuntimeError, '三次重试'):
                stable_snapshot(source, target)
            self.assertFalse(target.exists())
            self.assertEqual((file_digest(journal), journal.stat().st_mtime_ns), (checksum, modified))

    def test_source_data_link_and_output_inside_source_are_rejected(self):
        with tempfile.TemporaryDirectory(prefix='omrs-offline-path-') as work:
            source = Path(work, 'source')
            (source / '错题').mkdir(parents=True)
            with self.assertRaisesRegex(ValueError, '只读源'):
                stable_snapshot(source, source / 'wrong-output')
            (source / '错题' / 'linked').symlink_to(Path(work))
            with self.assertRaisesRegex(ValueError, '链接'):
                stable_snapshot(source, Path(work, 'snapshot'))

    def test_cli_rejects_overlapping_output_before_creating_anything(self):
        from tests.mastery_value_offline import main
        with tempfile.TemporaryDirectory(prefix='omrs-offline-cli-') as work:
            source = Path(work, 'source')
            (source / '错题').mkdir(parents=True)
            out = source / 'must-not-create'
            with patch.object(sys, 'argv', ['offline', '--source-vault', str(source), '--out', str(out)]):
                with self.assertRaises(SystemExit) as error:
                    main()
            self.assertEqual(error.exception.code, 2)
            self.assertFalse(out.exists())

    def test_ordinary_wal_suffix_files_are_copied_when_they_are_not_sqlite_sidecars(self):
        with tempfile.TemporaryDirectory(prefix='omrs-offline-suffix-') as work:
            source = Path(work, 'source')
            data = source / '错题'
            data.mkdir(parents=True)
            for name in ('ordinary-wal', 'ordinary-shm'):
                (data / name).write_text('普通材料')
            target = Path(work, 'snapshot')
            stable_snapshot(source, target)
            for name in ('ordinary-wal', 'ordinary-shm'):
                self.assertEqual((target / '错题' / name).read_text(), '普通材料')


if __name__ == '__main__':
    unittest.main()
