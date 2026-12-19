"""Use real archives and temporary paths; only the target-check CLI is simulated."""

import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
TASKS = ROOT / 'playbooks/backup/tasks'


def backend(filename):
    if filename == 'archive_legacy.yml':
        task = yaml.safe_load((TASKS.parent / filename).read_text())[0]['tasks']
    else:
        task = yaml.safe_load((TASKS / filename).read_text())
    if filename == 'linux.yml':
        task = task[2]['block']
    stdin = next(item['ansible.builtin.command']['stdin'] for item in task if 'ansible.builtin.command' in item)
    # The first stdin line is the templated configuration; the program follows.
    return stdin.split('| to_json }}\n', 1)[1]


def bootstrap(filename):
    command = next(
        item['ansible.builtin.command']
        for item in (
            yaml.safe_load((TASKS.parent / filename).read_text())[0]['tasks']
            if filename == 'archive_legacy.yml'
            else yaml.safe_load((TASKS / filename).read_text())
            if filename != 'linux.yml'
            else yaml.safe_load((TASKS / filename).read_text())[2]['block']
        )
        if 'ansible.builtin.command' in item
    )
    assert command['argv'][1] == '-c'
    return command['argv'][2]


def run_backend(filename, config, *args, env=None):
    return subprocess.run(
        [sys.executable, '-c', bootstrap(filename), *args],
        text=True,
        input=json.dumps(config) + '\n' + backend(filename),
        capture_output=True,
        env=env,
        timeout=30,
    )


def archive(path, name, content=b'synthetic configuration'):
    with tarfile.open(path, 'w:gz') as output:
        member = tarfile.TarInfo(name)
        member.size = len(content)
        output.addfile(member, io.BytesIO(content))


class HostBackupArchive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.storage = self.root / 'mount'
        self.storage.mkdir()
        self.stage = self.root / 'stage'
        self.stage.mkdir()
        self.staged = self.stage / 'backup.tar.gz'
        self.kind = 'bond-monitor'
        self.target = self.storage / 'Confbackups/autobackup/fixture' / self.kind
        self.checker = self.root / 'fixture-check'
        self.checker.write_text('import sys\nsys.exit(0)\n')
        self.config = {
            'root': str(self.storage),
            'host': 'fixture',
            'kind': self.kind,
            'stage': str(self.stage),
            'retention': {'days': 14, 'weeks': 0, 'months': 0},
            'target_check': [sys.executable, str(self.checker), str(self.storage)],
        }

    def commit(self, **changes):
        return run_backend(
            'commit.yml', self.config | changes, env=dict(os.environ, TMPDIR=str(self.root), ANSIBLE_BACKUP_RECEIPT='')
        )

    def old_backup(self, age, *, corrupt=False, foreign=False):
        created = datetime.now(UTC) - timedelta(days=age)
        identifier = created.strftime('controller-auto-%Y%m%dT%H%M%SZ-') + '0123456789ab'
        folder = self.target / identifier
        folder.mkdir(parents=True)
        old = folder / 'backup.tar.gz'
        archive(old, 'etc/config')
        if corrupt:
            data = old.read_bytes()
            old.write_bytes(data[:-8])
        (folder / 'manifest.json').write_text(
            json.dumps(
                {
                    'owner': 'controller-autobackup-v1',
                    'host': 'foreign' if foreign else 'fixture',
                    'kind': self.kind,
                    'id': identifier,
                    'created_at': created.isoformat(),
                    'files': {'backup.tar.gz': hashlib.sha256(old.read_bytes()).hexdigest()},
                }
            )
        )
        return folder

    def test_retention_uses_same_plan_for_preview_and_publication(self):
        latest = self.old_backup(1)
        expired = self.old_backup(60)
        corrupt = self.old_backup(61, corrupt=True)
        foreign = self.old_backup(62, foreign=True)
        archive(self.staged, 'etc/config')

        preview = self.commit(preview=True)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        entries = json.loads(preview.stdout)['entries']
        self.assertEqual(entries[latest.name]['decision'], 'behalten')
        self.assertEqual(entries[expired.name]['decision'], 'loeschkandidat')
        self.assertEqual(entries[corrupt.name]['decision'], 'geschuetzt')
        self.assertEqual(entries[foreign.name]['decision'], 'geschuetzt')
        self.assertTrue(expired.exists())
        self.assertEqual(list(self.root.glob('controller-backup-locks-*')), [])

        published = self.commit()
        self.assertEqual(published.returncode, 0, published.stderr)
        report = json.loads(published.stdout)
        self.assertEqual(report['removed'], [expired.name])
        self.assertEqual(set(report['protected']), {corrupt.name, foreign.name})
        self.assertFalse(expired.exists())
        # Only the archive name is reported, never the mount path.
        self.assertEqual(Path(report['backup']).name, report['backup'])
        folder = self.target / report['backup']
        record = json.loads((folder / 'manifest.json').read_text())
        self.assertEqual(record['files']['backup.tar.gz'], hashlib.sha256(self.staged.read_bytes()).hexdigest())

    def test_invalid_tar_does_not_publish_or_prune(self):
        expired = self.old_backup(60)
        directions = Path('..') / 'outside'
        archive(self.staged, directions.as_posix())
        result = self.commit()
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(list(self.target.iterdir()), [expired])

    def test_archive_cannot_write_below_a_symlink_on_restore(self):
        with tarfile.open(self.staged, 'w:gz') as output:
            link = tarfile.TarInfo('redirect')
            link.type = tarfile.SYMTYPE
            link.linkname = '/etc'
            output.addfile(link)
            member = tarfile.TarInfo('redirect/fixture')
            member.size = 4
            output.addfile(member, io.BytesIO(b'test'))
        result = self.commit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('durch einen Symlink', result.stderr)
        self.assertEqual(list(self.storage.iterdir()), [])

    def test_real_target_checker_refuses_a_marker_on_the_system_filesystem(self):
        (self.storage / '.mount_ok').touch()
        archive(self.staged, 'etc/config')
        checker = ROOT / 'artifacts/script-library/bin/backup-target-check'
        for preview in (True, False):
            with self.subTest(preview=preview):
                result = self.commit(target_check=[sys.executable, str(checker), str(self.storage)], preview=preview)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn('Backup target unavailable', result.stderr)
                self.assertEqual([path.name for path in self.storage.iterdir()], ['.mount_ok'])

    def test_destination_replaced_after_check_never_receives_an_archive(self):
        archive(self.staged, 'etc/config')
        displaced = self.root / 'displaced'
        self.checker.write_text(
            'from pathlib import Path\nimport sys\n'
            f'root = Path(sys.argv[1])\nroot.rename({str(displaced)!r})\nroot.mkdir()\n'
        )
        result = self.commit()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Backup destination changed', result.stderr)
        self.assertEqual(list(self.storage.iterdir()), [])
        self.assertEqual(list(displaced.iterdir()), [])

    def test_openwrt_staged_archive_uses_existing_layout_and_package_checksum(self):
        archive(self.staged, 'etc/config/network')
        packages = self.stage / 'packages.txt'
        packages.write_text('fixture-package\n')
        result = self.commit(kind='openwrt')
        self.assertEqual(result.returncode, 0, result.stderr)
        folder = self.storage / 'Confbackups/openwrt/autobackup/fixture' / json.loads(result.stdout)['backup']
        self.assertTrue(folder.is_dir())
        record = json.loads((folder / 'manifest.json').read_text())
        self.assertEqual(record['files']['packages.txt'], hashlib.sha256(packages.read_bytes()).hexdigest())

    def test_copied_secret_sets_and_links_are_handled_during_collection(self):
        source = self.root / 'config'
        source.mkdir()
        (source / 'literal $NAME').write_text('fixture')
        (source / 'link').symlink_to('literal $NAME')
        excluded = source / 'protected'
        excluded.mkdir()
        (excluded / 'UNVOLLSTAENDIG').touch()
        (excluded / 'sample').write_text('synthetic exclusion')
        result = run_backend('linux.yml', {'sources': [str(source)]}, str(self.staged), self.kind)
        self.assertEqual(result.returncode, 0, result.stderr)
        relative = str(source).lstrip('/')
        with tarfile.open(self.staged) as saved:
            self.assertIn(f'{relative}/literal $NAME', saved.getnames())
            self.assertTrue(saved.getmember(f'{relative}/link').issym())
            self.assertNotIn(f'{relative}/protected/sample', saved.getnames())


class LegacyBackupArchive(unittest.TestCase):
    @unittest.skipUnless(
        os.environ.get('ALLGM_TEST_LEGACY_BACKUP_MOUNT'), 'disposable Linux tmpfs supplied by Ubuntu CI'
    )
    def test_native_archive_preview_and_apply(self):
        ansible = Path(sys.executable).with_name('ansible-playbook')
        mount = Path(os.environ['ALLGM_TEST_LEGACY_BACKUP_MOUNT'])
        cron = mount / 'Confbackups/cron'
        cron.mkdir(parents=True)
        (cron / 'fixture.txt').write_text('legacy cron\n')
        config = self.root / 'ansible.cfg'
        config.write_text('[defaults]\n')
        env = dict(os.environ, ANSIBLE_CONFIG=str(config), CONTROL_PROJECT_ROOT=str(ROOT))
        for apply in (False, True):
            extra = {
                'features': {'backup': True},
                'backup_root': str(mount),
                'backup_target_source': 'allgm-fixture',
                'backup_target_fstype': 'tmpfs',
                'archive_apply': apply,
            }
            result = subprocess.run(
                [ansible, '-i', 'localhost,', TASKS.parent / 'archive_legacy.yml', '-e', json.dumps(extra)],
                env=env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(cron.exists(), not apply)
            self.assertEqual((mount / '.mount_ok').exists(), apply)
            self.assertEqual((mount / '_old').exists(), apply)
        (moved,) = (mount / '_old').glob('*/Confbackups/cron/fixture.txt')
        self.assertEqual(moved.read_text(), 'legacy cron\n')

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.storage = self.root / 'mount'
        self.source = self.storage / 'Confbackups'
        self.source.mkdir(parents=True)
        for name in ('cron', 'fstab', 'Scripte', 'autobackup', 'foreign'):
            directory = self.source / name
            directory.mkdir()
            (directory / 'fixture.txt').write_text(name)
        self.checker = self.root / 'fixture-check'
        self.checker.write_text('import sys\nsys.exit(0)\n')
        self.config = {
            'root': str(self.storage),
            'target_check': [sys.executable, str(self.checker), str(self.storage)],
        }

    def run_archive(self, apply, **changes):
        return run_backend('archive_legacy.yml', self.config | {'apply': apply} | changes)

    def test_preview_leaves_everything_and_apply_moves_only_legacy_directories(self):
        preview = self.run_archive(False)
        self.assertEqual(preview.returncode, 0, preview.stderr)
        plan = json.loads(preview.stdout)
        self.assertFalse(plan['applied'])
        self.assertEqual({Path(move['from']).name for move in plan['moves']}, {'cron', 'fstab', 'Scripte'})
        self.assertFalse((self.storage / '_old').exists())
        self.assertEqual(len(list(self.source.iterdir())), 5)

        applied = self.run_archive(True)
        self.assertEqual(applied.returncode, 0, applied.stderr)
        report = json.loads(applied.stdout)
        self.assertTrue(report['applied'])
        self.assertEqual(len(report['moves']), 3)
        for move in report['moves']:
            # Reported paths are relative to the verified mount; the mount path is never shown.
            self.assertFalse(Path(move['from']).is_absolute() or Path(move['to']).is_absolute())
            source, destination = self.storage / move['from'], self.storage / move['to']
            self.assertFalse(source.exists())
            self.assertTrue(destination.is_relative_to(self.storage / '_old'))
            self.assertEqual((destination / 'fixture.txt').read_text(), source.name)
        self.assertEqual({path.name for path in self.source.iterdir()}, {'autobackup', 'foreign'})

        repeat = self.run_archive(True)
        self.assertEqual(repeat.returncode, 0, repeat.stderr)
        self.assertEqual(json.loads(repeat.stdout), {'applied': False, 'moves': []})
        self.assertEqual(len(list((self.storage / '_old').iterdir())), 1)

    def test_existing_destination_is_not_overwritten(self):
        self.checker.write_text(
            'from pathlib import Path\nimport sys\n'
            'for batch in (Path(sys.argv[1]) / "_old").glob("*/Confbackups"):\n'
            '    existing = batch / "cron"\n'
            '    existing.mkdir(exist_ok=True)\n'
            '    (existing / "fixture.txt").write_text("already archived")\n'
        )
        result = self.run_archive(True)
        self.assertNotEqual(result.returncode, 0)
        report = json.loads(result.stdout)
        self.assertIn('destination already exists', report['error'])
        self.assertFalse(report['applied'])
        self.assertEqual((self.source / 'cron/fixture.txt').read_text(), 'cron')
        (existing,) = (self.storage / '_old').glob('*/Confbackups/cron/fixture.txt')
        self.assertEqual(existing.read_text(), 'already archived')

    def test_symlink_or_unavailable_mount_prevents_moves(self):
        (self.storage / '_old').symlink_to(self.root, target_is_directory=True)
        linked = self.run_archive(True)
        self.assertNotEqual(linked.returncode, 0)
        self.assertIn('not a regular directory', json.loads(linked.stdout)['error'])

        (self.storage / '.mount_ok').touch()
        checker = ROOT / 'artifacts/script-library/bin/backup-target-check'
        unavailable = self.run_archive(True, target_check=[sys.executable, str(checker), str(self.storage)])
        self.assertNotEqual(unavailable.returncode, 0)
        self.assertIn('mount is unavailable', json.loads(unavailable.stdout)['error'])
        self.assertEqual(len(list(self.source.iterdir())), 5)

    def test_preview_handler_forces_preview_even_with_an_apply_argument(self):
        helpers = self.root / 'lib/control/helpers.sh'
        helpers.parent.mkdir(parents=True)
        helpers.write_text('run_playbook_logged() { printf "%s\\n" "$@"; }\n')
        for action in ('preview', 'apply'):
            name = f'backup-archive-{action}'
            with self.subTest(name=name):
                result = subprocess.run(
                    ['bash', str(ROOT / f'bin/control.d/{name}.sh'), '-e', 'archive_apply=true'],
                    env=dict(os.environ, CONTROL_PROJECT_ROOT=str(self.root)),
                    text=True,
                    capture_output=True,
                    timeout=30,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines()[1], 'playbooks/backup/archive_legacy.yml')
                self.assertEqual(result.stdout.splitlines()[-1], f'archive_apply={str(action == "apply").lower()}')

    def test_handlers_drive_the_real_playbook_with_shared_preflight(self):
        ansible = Path(sys.executable).with_name('ansible-playbook')
        if not ansible.is_file():
            self.skipTest('ansible-playbook from the test interpreter is required')
        helpers = self.root / 'lib/control/helpers.sh'
        helpers.parent.mkdir(parents=True)
        helpers.write_text('run_playbook_logged() { shift 2; "$ANSIBLE_FIXTURE" "$PLAYBOOK_FIXTURE" "$@"; }\n')
        checker = self.root / 'library/bin/backup-target-check'
        checker.parent.mkdir(parents=True)
        checker.write_text(
            'import json, sys\nargs = sys.argv[1:]\n'
            'if args[:1] == ["--mount-fd"]:\n    args = args[2:]\n'
            'target = json.loads(sys.stdin.read())\n'
            'allowed = (["--target-stdin"], ["--target-stdin", "--read-only"])\n'
            f'sys.exit(args not in allowed or target["path"] != {str(self.storage)!r})\n'
        )
        config = self.root / 'ansible.cfg'
        config.write_text(f'[defaults]\nlocal_tmp={self.root / "local-tmp"}\nremote_tmp={self.root / "remote-tmp"}\n')
        env = dict(
            os.environ,
            CONTROL_PROJECT_ROOT=str(self.root),
            ANSIBLE_FIXTURE=str(ansible),
            ANSIBLE_CONFIG=str(config),
            PLAYBOOK_FIXTURE=str(TASKS.parent / 'archive_legacy.yml'),
        )
        for action in ('preview', 'apply'):
            with self.subTest(action=action):
                result = subprocess.run(
                    [
                        'bash',
                        str(ROOT / f'bin/control.d/backup-archive-{action}.sh'),
                        '-i',
                        'localhost,',
                        '-e',
                        json.dumps(
                            {
                                'backup_root': str(self.storage),
                                'features': {'backup': True},
                                'backup_controller_library_root': str(checker.parents[1]),
                                'archive_apply': action == 'preview',
                            }
                        ),
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertEqual((self.storage / '_old').exists(), action == 'apply')
                self.assertEqual((self.source / 'cron').exists(), action == 'preview')
