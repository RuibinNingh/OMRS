"""发布归档目录工具：用真实文件系统验证，不接触线上题库。"""
import json
import contextlib
import io
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'deploy' / 'artifact_storage.py'


class ArtifactStorageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='omrs-artifact-test-')
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.root = self.base / 'artifacts'
        self.root.mkdir()
        for kind in ('releases', 'backups', 'operations'):
            (self.root / kind).mkdir()
        info = json.loads(subprocess.check_output([
            'findmnt', '--json', '-T', str(self.root),
            '-o', 'TARGET,SOURCE,UUID,FSTYPE,OPTIONS',
        ], text=True))['filesystems'][0]
        self.mount_info = info
        self.cfg = dict(mount=info['target'], uuid=info['uuid'],
                        root=str(self.root), min_free_bytes=0)
        self.config = self.base / 'storage.json'
        self.save_config()

    def save_config(self):
        self.config.write_text(json.dumps(self.cfg), encoding='utf-8')

    def cli(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), '--config',
                               str(self.config), *args], capture_output=True, text=True)

    def test_new_release_directory_is_created_on_verified_filesystem(self):
        result = self.cli('new', 'releases', 'OMRS-fixture')
        self.assertEqual(result.returncode, 0, result.stderr)
        path = Path(result.stdout.strip())
        self.assertEqual(path.parent, self.root / 'releases')
        self.assertTrue(path.is_dir())
        self.assertEqual(path.stat().st_mode & 0o777, 0o700)
        self.assertEqual(path.stat().st_dev, self.root.stat().st_dev)

    def test_wrong_disk_uuid_is_refused_without_creating_directory(self):
        self.cfg['uuid'] = 'not-the-expected-disk'
        self.save_config()
        result = self.cli('new', 'backups', 'OMRS-fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('UUID', result.stderr)
        self.assertEqual(list((self.root / 'backups').iterdir()), [])

    def test_unmounted_expected_mount_is_refused_without_creating_directory(self):
        self.cfg['mount'] = str(self.base / 'missing-disk')
        self.save_config()
        result = self.cli('new', 'backups', 'OMRS-fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('mount', result.stderr)
        self.assertEqual(list((self.root / 'backups').iterdir()), [])

    def test_unsafe_prefix_is_refused(self):
        result = self.cli('new', 'backups', '../escaped')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('prefix', result.stderr)
        self.assertEqual(list((self.root / 'backups').iterdir()), [])
        self.assertFalse(any(self.root.glob('escaped-*')))

    def test_archive_category_symlink_cannot_redirect_writes(self):
        target = self.base / 'outside'
        target.mkdir()
        (self.root / 'backups').rmdir()
        (self.root / 'backups').symlink_to(target, target_is_directory=True)
        result = self.cli('new', 'backups', 'OMRS-fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(target.iterdir()), [])

    def test_free_space_reserve_is_enforced(self):
        self.cfg['min_free_bytes'] = 2**100
        self.save_config()
        result = self.cli('new', 'backups', 'OMRS-fixture')
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('free space', result.stderr)
        self.assertEqual(list((self.root / 'backups').iterdir()), [])

    def test_check_is_read_only(self):
        before = sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*'))
        result = self.cli('check')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)['root'], str(self.root))
        self.assertEqual(before, sorted(str(p.relative_to(self.root)) for p in self.root.rglob('*')))

    def test_mount_record_device_must_match_open_directory_device(self):
        # 模拟查挂载后路径设备已变化；不实际卸载任何磁盘。
        namespace = runpy.run_path(str(SCRIPT))
        changed = dict(self.mount_info, **{'maj:min': '0:0'})
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(namespace['subprocess'], 'check_output',
                          return_value=json.dumps({'filesystems': [changed]})):
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                result = namespace['main'](['--config', str(self.config),
                                            'new', 'backups', 'OMRS-fixture'])
        self.assertNotEqual(result, 0)
        self.assertIn('device', stderr.getvalue())
        self.assertEqual(list((self.root / 'backups').iterdir()), [])


if __name__ == '__main__':
    unittest.main()
