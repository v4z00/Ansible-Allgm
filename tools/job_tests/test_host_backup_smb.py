"""Exercise the shared host publisher with a simulated Linux CIFS mount."""

import contextlib
import hashlib
import io
import json
import os
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from test_host_backup_archive import ROOT, archive, backend


LIBRARY = ROOT / 'artifacts/script-library/lib/python'
sys.path[:0] = [str(ROOT / 'scripts'), str(LIBRARY)]
import backup_smb  # noqa: E402
import backup_target  # noqa: E402


class HostBackupSmb(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.storage = self.base / 'share'
        self.storage.mkdir(mode=0o770)
        self.storage.chmod(0o770)
        self.stage = self.base / 'stage'
        self.stage.mkdir(mode=0o700)
        archive(self.stage / 'backup.tar.gz', 'etc/config/example')
        (self.stage / 'backup.tar.gz').chmod(0o600)
        (self.stage / 'packages.txt').write_text('example-package - 1\n')
        (self.stage / 'packages.txt').chmod(0o600)
        self.config = {
            'root': str(self.storage),
            'host': 'fixture',
            'kind': 'openwrt',
            'stage': str(self.stage),
            'retention': {'days': 1, 'weeks': 0, 'months': 0},
            'target_check': [sys.executable, '/dev/null', str(self.storage)],
            'publisher_root': str(ROOT),
            'source': '//storage.invalid/host-backups',
            'fstype': 'cifs',
            'pinned_checker': True,
            'smb_group': True,
            'rotate': True,
        }
        self.target = self.storage / 'Confbackups/openwrt/autobackup/fixture'

    @contextlib.contextmanager
    def simulated_mount(self, *, gid=0):
        real_fstat = os.fstat
        real_open = os.open
        real_mkdir = os.mkdir

        def on_share(fd):
            info = real_fstat(fd)
            return any(os.path.samestat(info, path.lstat()) for path in (self.storage, *self.storage.rglob('*')))

        def synthetic_stat(fd):
            info = real_fstat(fd)
            return SimpleNamespace(
                st_mode=info.st_mode,
                st_ino=info.st_ino,
                st_dev=info.st_dev,
                st_uid=0,
                st_gid=gid if on_share(fd) else 0,
                st_nlink=info.st_nlink,
            )

        def mkdir(path, mode=0o777, *, dir_fd=None):
            shared = on_share(dir_fd) if dir_fd is not None else Path(path).absolute().is_relative_to(self.storage)
            real_mkdir(path, mode, dir_fd=dir_fd)
            if shared:
                os.chmod(path, 0o770, dir_fd=dir_fd)

        def opened(path, flags, mode=0o777, *, dir_fd=None):
            fd = real_open(path, flags, mode, dir_fd=dir_fd)
            if flags & os.O_CREAT and dir_fd is not None and on_share(dir_fd):
                os.fchmod(fd, 0o770)
            return fd

        def mount(fd):
            return '42' if on_share(fd) else '7'

        def verify(fd, expected):
            if mount(fd) != '42' or expected != {
                'path': str(self.storage),
                'source': self.config['source'],
                'fstype': 'cifs',
            }:
                raise backup_target.TargetError('Unexpected mount.')
            return '42'

        @contextlib.contextmanager
        def checked(target, *, smb_group):
            assert smb_group
            fd = real_open(target['path'], backup_smb.DIRECTORY)
            try:
                backup_target.require_smb_root(fd, target)
                yield fd
            finally:
                os.close(fd)

        with (
            patch.object(os, 'fstat', synthetic_stat),
            patch.object(os, 'mkdir', mkdir),
            patch.object(os, 'open', opened),
            patch.object(os, 'geteuid', return_value=0),
            patch.object(backup_target, 'mount_id', mount),
            patch.object(backup_smb, 'mount_id', mount),
            patch.object(backup_target, 'filesystem_type', lambda fd: 'cifs' if on_share(fd) else 'local'),
            patch.object(backup_smb, 'filesystem_type', lambda fd: 'cifs' if on_share(fd) else 'local'),
            patch.object(backup_target, 'verify_mount', verify),
            patch.object(backup_smb, 'checked_target', checked),
            patch.object(backup_smb, 'open_directory', lambda path: real_open(path, backup_smb.DIRECTORY)),
        ):
            yield

    def commit(self, *, gid=0, **changes):
        code = {'__name__': 'test_commit'}
        exec(backend('commit.yml'), code)
        previous = Path.cwd()
        output = io.StringIO()
        try:
            with self.simulated_mount(gid=gid), contextlib.redirect_stdout(output):
                code['run'](self.config | changes)
        finally:
            os.chdir(previous)
        return json.loads(output.getvalue())

    def test_smb_keeps_old_and_forged_records_and_publishes_packages(self):
        old = self.target / 'controller-auto-20200101T000000Z-0123456789ab'
        old.mkdir(parents=True)
        archive(old / 'backup.tar.gz', 'etc/other')
        (old / 'packages.txt').write_text('foreign\n')
        old_record = {
            'owner': 'controller-autobackup-v1',
            'host': 'fixture',
            'kind': 'openwrt',
            'id': old.name,
            'created_at': '2020-01-01T00:00:00+00:00',
            'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in old.iterdir()},
        }
        (old / 'manifest.json').write_text(json.dumps(old_record))
        traversal = self.target / 'controller-auto-20200101T000000Z-ffffffffffff'
        traversal.mkdir()
        (traversal / 'manifest.json').write_text('{"files":{"../../unrelated":"forged"}}')
        (self.target / 'unrelated').mkdir()
        (self.target / 'foreign-link').symlink_to(self.stage, target_is_directory=True)
        for path in (self.storage / 'Confbackups', *old.parents[:3], old, self.target / 'unrelated'):
            path.chmod(0o770)
        report = self.commit()
        self.assertFalse(report['rotation'])
        self.assertEqual(report['removed'], [])
        self.assertEqual(json.loads((old / 'manifest.json').read_text()), old_record)
        self.assertEqual({path.name for path in old.iterdir()}, {'backup.tar.gz', 'packages.txt', 'manifest.json'})
        self.assertTrue((traversal / 'manifest.json').is_file())
        self.assertTrue((self.target / 'unrelated').is_dir())
        self.assertTrue((self.target / 'foreign-link').is_symlink())
        bundle = Path(report['backup'])
        manifest = json.loads((bundle / 'manifest.json').read_text())
        self.assertEqual(manifest['access'], 'smb-group')
        self.assertEqual(set(manifest['files']), {'backup.tar.gz', 'packages.txt'})
        self.assertEqual((bundle / 'packages.txt').read_bytes(), (self.stage / 'packages.txt').read_bytes())
        self.assertTrue(all(stat.S_IMODE(path.stat().st_mode) == 0o770 for path in (bundle, *bundle.iterdir())))

    def test_smb_flag_is_literal_and_local_staging_stays_private(self):
        for flag in (False, 'true'):
            with self.subTest(flag=flag), self.assertRaisesRegex(RuntimeError, 'Gruppe'):
                self.commit(smb_group=flag)
        (self.stage / 'packages.txt').chmod(0o660)
        with self.assertRaisesRegex(RuntimeError, 'Gruppe'):
            self.commit()

    def test_wrong_source_group_or_link_ancestor_refuses_publication(self):
        for changes in ({'source': '//wrong.invalid/share'}, {'gid': 42}, {'fstype': 'smb3'}):
            with self.subTest(changes=changes), self.assertRaises(backup_target.TargetError):
                self.commit(**changes)
        (self.storage / 'Confbackups').symlink_to(self.stage, target_is_directory=True)
        with self.assertRaisesRegex(RuntimeError, 'Symlink'):
            self.commit()
        self.assertEqual({path.name for path in self.stage.iterdir()}, {'backup.tar.gz', 'packages.txt'})
