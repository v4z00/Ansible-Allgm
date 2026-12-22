"""Controller backup and restore: synthetic controller -> backup -> empty controller -> restore -> compare."""

import contextlib
import errno
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location('controller_backup', ROOT / 'scripts/controller_backup.py')
cb = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cb)

GUID = '11111111-1111-4111-8111-111111111111'
SECRET = 'synthetic-secret-value-7f3a'
VAULT = b'$ANSIBLE_VAULT;1.1;AES256\n61626364656667683132333435363738\n'


def write(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)


def receipts(home, action, rows=None):
    """The real controller receipt helper, run against the given home."""
    return subprocess.run(
        [sys.executable, str(ROOT / 'scripts/gpo_receipts.py'), 'windows_gpo', action],
        input=json.dumps(rows),
        capture_output=True,
        text=True,
        timeout=15,
        env=dict(os.environ, HOME=str(home)),
        check=False,
    )


def tree(base):
    """Comparable view: type, mode, content or link target for every path."""
    result = {}
    for directory, dirs, files in os.walk(base, followlinks=False):
        for name in dirs + files:
            path = Path(directory) / name
            info = path.lstat()
            rel = path.relative_to(base).as_posix()
            if stat.S_ISLNK(info.st_mode):
                result[rel] = ('link', os.readlink(path))
            elif stat.S_ISDIR(info.st_mode):
                result[rel] = ('dir', stat.S_IMODE(info.st_mode))
            else:
                result[rel] = ('file', stat.S_IMODE(info.st_mode), path.read_bytes())
    return result


class ControllerFixture(unittest.TestCase):
    """Synthetic source controller, empty restore layout and an unmounted target folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name).resolve()
        self.source = {name: base / 'source' / name for name in ('project', 'home', 'system')}
        self.empty = {name: base / 'empty' / name for name in ('project', 'home', 'system')}
        for path in [*self.source.values(), *self.empty.values()]:
            path.mkdir(parents=True)
        self.target = base / 'mnt-backup'
        self.target.mkdir()
        self.build_controller()

    def tearDown(self):
        self.tmp.cleanup()

    def build_controller(self):
        project, home, system = self.source['project'], self.source['home'], self.source['system']
        write(project / 'VERSION.txt', '1.1.12\n', 0o644)
        write(project / 'group_vars/all/settings.yml', 'controller_lang: de\nfeatures: {docker: true}\n')
        write(project / 'group_vars/all/secrets.yml', VAULT)
        write(project / 'group_vars/all_windows_systems/access.yml', f'ansible_password: {SECRET}\n')
        write(project / 'host_vars/linux01.yml', 'ansible_host: 192.0.2.10\n', 0o640)
        write(project / 'inventory/hosts.yml', 'all: {hosts: {linux01: {}}}\n', 0o640)
        (project / 'inventory/group_vars').symlink_to('../group_vars')
        (project / 'inventory/host_vars').symlink_to('../host_vars')
        write(project / 'ansible.cfg', '[defaults]\ninventory = inventory\n', 0o644)
        write(project / 'playbooks/backup/vars/settings.yml', "backup_root: '{{ site_mount }}'\n")
        write(project / 'config/script_jobs_controller.json', '{"jobs": []}\n')
        write(project / 'config/control/shipped.json', '{"shipped": true}\n', 0o644)
        write(project / 'roles/example/tasks/main.yml', '- debug: {}\n', 0o644)
        write(
            project / 'versions.txt',
            'Allgm|1.1.12|https://example.invalid/a.git|\n'
            'Addon|0.1.0|https://example.invalid/b.git|/root/tokens/addon.token\n# addon=Addon\n',
        )
        write(system / 'root/tokens/addon.token', SECRET)
        write(project / '.controller-install.json', '{"files": {}}\n')
        write(project / '.local/docker-networks.json', '{"schema": 1, "hosts": {"linux01": {}}}\n')
        write(home / '.ssh/id_ed25519', f'-----BEGIN OPENSSH PRIVATE KEY-----\n{SECRET}\n', 0o644)
        write(home / '.ssh/known_hosts', 'linux01 ssh-ed25519 AAAA\n', 0o644)
        os.chmod(home / '.ssh', 0o700)
        write(home / '.docker/config.json', '{"auths": {}}\n')
        write(system / 'etc/ansible-controller/release-trust/policy.json', '{"keys": []}\n', 0o644)
        write(system / 'etc/docker/daemon.json', '{"log-driver": "local"}\n', 0o644)
        write(system / 'root/ansible-local/register.json', '{"schema": 2}\n')
        database = system / 'var/lib/script-jobs/controller.sqlite3'
        database.parent.mkdir(parents=True)
        with contextlib.closing(sqlite3.connect(database)) as connection:
            connection.execute('create table runs (job text)')
            connection.execute("insert into runs values ('backup')")
            connection.commit()
        saved = receipts(home, 'save', [{'domain': 'example.invalid', 'profile': 'security', 'guid': GUID}])
        self.assertEqual(saved.returncode, 0, saved.stderr)

    def cli(self, layout, *args, mounted=True):
        output, errors = io.StringIO(), io.StringIO()
        action, *rest = args
        argv = [action, '--project', str(layout['project']), '--system-root', str(layout['system']), *rest]

        @contextlib.contextmanager
        def fake_mount(target, _source, _fstype, *, read_only=False):
            fd = os.open(target, os.O_RDONLY | os.O_DIRECTORY)
            try:
                yield fd, lambda: None
            finally:
                os.close(fd)

        checker = patch.object(cb, 'open_target', fake_mount) if mounted else contextlib.nullcontext()
        with (
            patch.dict(os.environ, {'HOME': str(layout['home'])}),
            checker,
            contextlib.redirect_stdout(output),
            contextlib.redirect_stderr(errors),
        ):
            code = cb.main(argv)
        return code, output.getvalue(), errors.getvalue()

    def backup(self):
        code, out, err = self.cli(self.source, 'backup', '--target', str(self.target))
        self.assertEqual(code, 0, err)
        (folder,) = [path for path in self.target.iterdir() if path.name.startswith(cb.PREFIX)]
        return folder, out


class ControllerBackup(ControllerFixture):
    def test_controller_policy_prefers_site_rules_then_legacy_scripts(self):
        project = self.source['project']
        settings = project / 'group_vars/all/settings.yml'
        write(
            settings,
            'backup_retention: {scripts: {days: 17, weeks: 4, months: 5}, default: {days: 3, weeks: 0, months: 0}}\n',
        )
        self.assertEqual(cb.retention_config(project), ({'days': 17, 'weeks': 4, 'months': 5}, True))
        with settings.open('a') as stream:
            stream.write('controller_backup_retention: {days: 19, weeks: 10, months: 7}\n')
            stream.write('controller_backup_retention_enabled: false\n')
        self.assertEqual(cb.retention_config(project), ({'days': 19, 'weeks': 10, 'months': 7}, False))

    def test_controller_rotation_preview_keeps_manual_backups_and_applies_only_after_success(self):
        import backup_retention

        day = cb.datetime.datetime(2020, 1, 1, tzinfo=cb.datetime.UTC)
        settings = self.source['project'] / 'group_vars/all/settings.yml'
        write(settings, 'controller_backup_retention: {days: 1, weeks: 0, months: 0}\n')
        options = ('backup', '--target', str(self.target))
        with patch.object(backup_retention, 'independent'):
            with patch.object(cb, 'now', return_value=day):
                code, _, error = self.cli(self.source, *options, '--rotate')
                self.assertEqual(code, 0, error)
            (old,) = self.target.iterdir()
            with patch.object(cb, 'now', return_value=day + cb.datetime.timedelta(days=2)):
                code, _, error = self.cli(self.source, *options)
                self.assertEqual(code, 0, error)
            (manual,) = set(self.target.iterdir()) - {old}
            with patch.object(cb, 'now', return_value=day + cb.datetime.timedelta(days=4)):
                code, output, error = self.cli(self.source, *options, '--retention-preview')
                self.assertEqual(code, 0, error)
                planned = json.loads(output)
                self.assertEqual(planned['entries'], {old.name: 'behalten', manual.name: 'geschuetzt'})
                self.assertEqual(planned['removed'], [])
                with patch.object(cb, 'write_archive', side_effect=OSError('synthetic backup failure')):
                    code, _, _ = self.cli(self.source, *options, '--rotate')
                    self.assertEqual(code, 2)
                self.assertEqual(set(self.target.iterdir()), {old, manual})
                code, output, error = self.cli(self.source, *options, '--rotate')
                self.assertEqual(code, 0, error)
                self.assertEqual(json.loads(output.splitlines()[0])['removed'], [old.name])
            self.assertTrue(manual.is_dir())
            self.assertEqual(len(list(self.target.iterdir())), 2)

    def test_round_trip_into_an_empty_controller(self):
        folder, out = self.backup()
        self.assertNotIn(SECRET, out)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        for name in (cb.ARCHIVE, cb.MANIFEST):
            self.assertEqual(stat.S_IMODE((folder / name).stat().st_mode), 0o600)
        manifest = json.loads((folder / cb.MANIFEST).read_text())
        self.assertNotIn(SECRET, json.dumps(manifest))
        self.assertTrue(
            {'settings', 'inventory', 'vault', 'access', 'jobs', 'trust', 'gpo_receipts', 'addons', 'docker'}
            <= set(manifest['categories'])
        )
        paths = {entry['path'] for entry in manifest['entries']}
        self.assertIn('project/playbooks/backup/vars/settings.yml', paths)
        self.assertIn('project/.local/docker-networks.json', paths)
        self.assertNotIn('project/config/control/shipped.json', paths)
        self.assertNotIn('project/roles/example/tasks/main.yml', paths)
        self.assertNotIn('home/.local/state/ansible-allgm/gpo/windows_gpo.lock', paths)

        # Preview: integrity checked, nothing written.
        code, preview, err = self.cli(self.empty, 'restore', str(folder))
        self.assertEqual(code, 0, err)
        self.assertIn('Vorschau', preview)
        self.assertNotIn(SECRET, preview)
        for root in self.empty.values():
            self.assertEqual(list(root.iterdir()), [])

        code, applied, err = self.cli(self.empty, 'restore', str(folder), '--apply')
        self.assertEqual(code, 0, err)
        self.assertIn('Keine Dienste oder Systeme neu gestartet', applied)
        self.assertNotIn(SECRET, applied)

        # Compare the restored private state with the source controller.
        project = tree(self.empty['project'])
        source = tree(self.source['project'])
        for rel in (
            'group_vars/all/settings.yml',
            'group_vars/all/secrets.yml',
            'group_vars/all_windows_systems/access.yml',
            'host_vars/linux01.yml',
            'inventory/hosts.yml',
            'inventory/group_vars',
            'inventory/host_vars',
            'ansible.cfg',
            'playbooks/backup/vars/settings.yml',
            'config/script_jobs_controller.json',
            'versions.txt',
            '.controller-install.json',
            '.local/docker-networks.json',
        ):
            self.assertEqual(project[rel], self.private_file(source[rel]), rel)
        self.assertEqual((self.empty['project'] / 'group_vars/all/secrets.yml').read_bytes(), VAULT)
        self.assertNotIn('config/control/shipped.json', project)
        source_home = {
            rel: self.private_file(v) for rel, v in tree(self.source['home']).items() if not rel.endswith('.lock')
        }
        self.assertEqual(tree(self.empty['home']), source_home)
        system = tree(self.empty['system'])
        for rel, value in tree(self.source['system']).items():
            if not rel.endswith('.sqlite3'):
                self.assertEqual(system[rel], self.private_file(value), rel)
        with contextlib.closing(sqlite3.connect(self.empty['system'] / 'var/lib/script-jobs/controller.sqlite3')) as db:
            self.assertEqual(db.execute('select job from runs').fetchall(), [('backup',)])

        # The restored controller recognizes its GPO ownership receipt.
        read = receipts(self.empty['home'], 'read')
        self.assertEqual(read.returncode, 0, read.stderr)
        self.assertEqual(json.loads(read.stdout)['current'], {'example.invalid': {'security': GUID}})
        refused = receipts(
            self.empty['home'], 'save', [{'domain': 'example.invalid', 'profile': 'security', 'guid': '2' * 32}]
        )
        self.assertNotEqual(refused.returncode, 0)

        # A second run is a no-op.
        code, again, err = self.cli(self.empty, 'restore', str(folder))
        self.assertEqual(code, 0, err)
        self.assertNotIn('create', again)
        self.assertNotIn('replace', again)

    @staticmethod
    def private_file(value):
        return (value[0], value[1] & 0o700, value[2]) if value[0] == 'file' else value

    @unittest.skipUnless(os.environ.get('ALLGM_TEST_BACKUP_MOUNT'), 'disposable Linux tmpfs supplied by Ubuntu CI')
    def test_native_mount_cli_round_trip(self):
        mounted = Path(os.environ['ALLGM_TEST_BACKUP_MOUNT'])
        before = set(mounted.iterdir())
        self.assertEqual(
            self.cli(self.source, 'backup', '--target', str(mounted), '--source', 'wrong', mounted=False)[0],
            2,
        )
        self.assertEqual(set(mounted.iterdir()), before)
        code, stdout, stderr = self.cli(
            self.source,
            'backup',
            '--target',
            str(mounted),
            '--source',
            'allgm-fixture',
            '--fstype',
            'tmpfs',
            mounted=False,
        )
        self.assertEqual(code, 0, stderr)
        (folder,) = [path for path in set(mounted.iterdir()) - before if path.is_dir()]
        self.assertNotIn(SECRET, stdout)
        self.assertEqual(stat.S_IMODE(folder.stat().st_mode), 0o700)
        self.assertEqual(stat.S_IMODE((folder / cb.ARCHIVE).stat().st_mode), 0o600)
        self.assertEqual(self.cli(self.empty, 'restore', str(folder), '--apply')[0], 0)
        self.assertEqual(os.readlink(self.empty['project'] / 'inventory/group_vars'), '../group_vars')
        self.assertEqual(os.readlink(self.empty['project'] / 'inventory/host_vars'), '../host_vars')
        self.assertEqual(stat.S_IMODE((self.empty['home'] / '.ssh/id_ed25519').stat().st_mode), 0o600)

    def test_restore_keeps_replaced_files_and_can_select_categories(self):
        folder, _ = self.backup()
        receipt = self.source['home'] / '.local/state/ansible-allgm/gpo/windows_gpo.json'
        original = receipt.read_bytes()
        write(receipt, '{}\n')
        settings = self.source['project'] / 'group_vars/all/settings.yml'
        write(settings, 'changed: true\n')
        code, out, err = self.cli(self.source, 'restore', str(folder), '--apply', '--category', 'gpo_receipts')
        self.assertEqual(code, 0, err)
        self.assertEqual(receipt.read_bytes(), original)
        self.assertEqual(settings.read_text(), 'changed: true\n')
        copies = list((self.source['project'] / '.local/controller-restore').rglob('windows_gpo.json'))
        self.assertEqual([path.read_text() for path in copies], ['{}\n'])

    def test_unmounted_target_is_refused_by_the_shared_checker_without_writing(self):
        code, _, err = self.cli(self.source, 'backup', '--target', str(self.target), mounted=False)
        self.assertEqual(code, 2)
        self.assertIn('Sicherungsziel nicht bereit', err)
        self.assertEqual(list(self.target.iterdir()), [])
        self.assertFalse((self.target / '.mount_ok').exists())

    def test_controller_delegates_mount_identity_to_the_shared_gate(self):
        calls = []

        def reject(settings):
            calls.append(settings)
            raise cb.TargetError('not mounted')

        with (
            patch.object(cb, 'checked_target', reject),
            self.assertRaises(cb.BackupError),
            cb.open_target('/mnt/backup', 'nas:/backup', 'nfs4'),
        ):
            self.fail('unexpected ready target')
        self.assertEqual(calls, [{'path': '/mnt/backup', 'source': 'nas:/backup', 'fstype': 'nfs4'}])

    def test_target_on_root_filesystem_is_refused(self):
        with self.assertRaisesRegex(cb.BackupError, 'non-root'), cb.open_target('/', None, None):
            self.fail('root must not be accepted')
        self.assertEqual(list(self.target.iterdir()), [])

    def test_missing_or_unresolved_target_writes_nothing(self):
        for settings in ('', 'controller_backup_target: "{{ site_mount }}"\n', 'controller_backup_target: rel/path\n'):
            with self.subTest(settings=settings):
                write(self.source['project'] / 'group_vars/all/settings.yml', settings)
                code, _, err = self.cli(self.source, 'backup')
                self.assertEqual(code, 2)
                self.assertIn('Abbruch', err)
                self.assertEqual(list(self.target.iterdir()), [])
        write(self.source['project'] / 'group_vars/all/settings.yml', f'controller_backup_target: {self.target}\n')
        code, _, err = self.cli(self.source, 'backup')
        self.assertEqual(code, 0, err)

    def test_tampered_archive_or_unsafe_paths_are_refused_before_writing(self):
        folder, _ = self.backup()
        archive = folder / cb.ARCHIVE
        data = bytearray(archive.read_bytes())
        data[-20] ^= 0xFF
        archive.write_bytes(bytes(data))
        code, _, err = self.cli(self.empty, 'restore', str(folder), '--apply')
        self.assertEqual(code, 2)
        self.assertIn('Integritaet', err)
        for root in self.empty.values():
            self.assertEqual(list(root.iterdir()), [])

        for name, kind, extra in (
            ('project/../escape.txt', tarfile.REGTYPE, {}),
            ('system/etc/cron.d/job', tarfile.REGTYPE, {}),
            ('project/inventory/evil', tarfile.SYMTYPE, {'target': '/etc/shadow'}),
        ):
            with self.subTest(name=name):
                forged = self.forge(name, kind, extra)
                code, _, err = self.cli(self.empty, 'restore', str(forged), '--apply')
                self.assertEqual(code, 2, err)
                for root in self.empty.values():
                    self.assertEqual(list(root.iterdir()), [])

    def forge(self, name, kind, extra):
        """A self-consistent backup with one unsafe entry."""
        folder = self.target / f'{cb.PREFIX}forged-{abs(hash(name))}'
        folder.mkdir()
        data = b'x'
        entry = {'path': name, 'mode': 0o600, 'uid': os.getuid(), 'gid': os.getgid(), 'mtime': 0, 'category': 'x'}
        info = tarfile.TarInfo(name)
        if kind == tarfile.SYMTYPE:
            entry.update(type='symlink', **extra)
            info.type, info.linkname = tarfile.SYMTYPE, extra['target']
        else:
            entry.update(type='file', sha256=hashlib.sha256(data).hexdigest(), size=1)
            info.size = 1
        with tarfile.open(folder / cb.ARCHIVE, 'w:gz') as archive:
            archive.addfile(info, io.BytesIO(data) if kind != tarfile.SYMTYPE else None)
        fd = os.open(folder, os.O_RDONLY)
        try:
            digest, size = cb.digest_at(fd, cb.ARCHIVE)
        finally:
            os.close(fd)
        manifest = {
            'format': cb.FORMAT,
            'created': 'x',
            'roots': {'project': '/p', 'home': '/h', 'system': '/'},
            'archive': {'name': cb.ARCHIVE, 'sha256': digest, 'size': size},
            'entries': [entry],
        }
        (folder / cb.MANIFEST).write_text(json.dumps(manifest))
        return folder


SMB_ARGS = ('--source', '//nas.example.invalid/controller-backups', '--fstype', 'cifs')


def cifs_mode(mode):
    """Emulate CIFS nounix with fixed file_mode/dir_mode: chmod succeeds but has no effect."""

    def apply(fd, _requested, group=False):
        os.fchmod(fd, mode)

    return apply


class SmbGroupAccess(ControllerFixture):
    """Opt-in group access on a CIFS target, local receipt and hash-bound restore."""

    def setUp(self):
        super().setUp()
        os.chmod(self.target, 0o770)
        self.owner = (os.getuid(), self.target.stat().st_gid)

    def smb(self, mode=0o770, owner=None, device=False):
        stack = contextlib.ExitStack()
        stack.enter_context(patch.object(cb, 'SMB_OWNER', owner or self.owner))
        stack.enter_context(patch.object(cb, 'apply_mode', cifs_mode(mode)))
        # Test target and home share one filesystem; production refuses that (see dedicated test).
        stack.enter_context(patch.object(cb, 'on_target_device', lambda *_: device))
        return stack

    def smb_backup(self, *extra):
        code, out, err = self.cli(self.source, 'backup', '--target', str(self.target), *SMB_ARGS, *extra)
        self.assertEqual(code, 0, err)
        (folder,) = [path for path in self.target.iterdir() if path.name.startswith(cb.PREFIX)]
        return folder, out

    def smb_cli(self):
        return self.cli(self.source, 'backup', '--target', str(self.target), *SMB_ARGS, '--smb-group-access')

    def receipt_for(self, folder):
        return self.source['home'].joinpath(*cb.RECEIPT_DIR, f'{folder.name}.json')

    def assert_nothing_written(self):
        self.assertEqual(sorted(path.name for path in self.target.iterdir()), [])
        for root in self.empty.values():
            self.assertEqual(list(root.iterdir()), [])

    def test_smb_rotation_does_not_enrol_old_restore_receipts(self):
        import backup_retention

        day = cb.datetime.datetime(2020, 1, 1, tzinfo=cb.datetime.UTC)
        settings = self.source['project'] / 'group_vars/all/settings.yml'
        write(settings, 'controller_backup_retention: {days: 1, weeks: 0, months: 0}\n')
        args = ('backup', '--target', str(self.target), *SMB_ARGS, '--smb-group-access')
        with self.smb(), patch.object(backup_retention, 'independent'):
            with patch.object(cb, 'now', return_value=day):
                manual, _ = self.smb_backup('--smb-group-access')
            self.assertTrue(self.receipt_for(manual).is_file())
            with patch.object(cb, 'now', return_value=day + cb.datetime.timedelta(days=2)):
                code, _, error = self.cli(self.source, *args, '--rotate')
                self.assertEqual(code, 0, error)
            (previous,) = set(self.target.iterdir()) - {manual}
            with patch.object(cb, 'now', return_value=day + cb.datetime.timedelta(days=4)):
                code, preview, error = self.cli(self.source, *args, '--retention-preview')
                self.assertEqual(code, 0, error)
                self.assertEqual(json.loads(preview)['entries'][manual.name], 'geschuetzt')
                code, output, error = self.cli(self.source, *args, '--rotate')
                self.assertEqual(code, 0, error)
                self.assertEqual(json.loads(output.splitlines()[0])['removed'], [previous.name])
            self.assertFalse(previous.exists())
            self.assertTrue(manual.is_dir())

    def test_group_backup_writes_local_receipt_and_restores_only_with_independent_hash(self):
        with self.smb():
            folder, out = self.smb_backup('--smb-group-access')
            for path in (folder, folder / cb.ARCHIVE, folder / cb.MANIFEST):
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o770, path.name)
            digest = hashlib.sha256((folder / cb.MANIFEST).read_bytes()).hexdigest()
            self.assertIn(f'Manifest-SHA256: {digest}', out)
            self.assertIn('unverschluesselt', out)
            self.assertNotIn(SECRET, out)
            receipt = self.receipt_for(folder)
            self.assertEqual(stat.S_IMODE(receipt.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE(receipt.parent.stat().st_mode), 0o700)
            record = json.loads(receipt.read_text())
            self.assertEqual((record['backup'], record['manifest_sha256']), (folder.name, digest))
            self.assertNotIn(SECRET, receipt.read_text())

            # Without opt-in or without an independent hash nothing is processed.
            for args in ((), ('--smb-group-access',)):
                code, _, err = self.cli(self.empty, 'restore', str(folder), '--apply', *args)
                self.assertEqual(code, 2, args)
                self.assertIn('Abbruch', err)
                self.assert_nothing_written_to(self.empty)

            code, preview, err = self.cli(
                self.empty, 'restore', str(folder), '--smb-group-access', '--manifest-sha256', digest
            )
            self.assertEqual(code, 0, err)
            self.assertIn('Vorschau', preview)
            self.assert_nothing_written_to(self.empty)
            code, _, err = self.cli(
                self.empty, 'restore', str(folder), '--apply', '--smb-group-access', '--receipt', str(receipt)
            )
            self.assertEqual(code, 0, err)
        self.assertEqual((self.empty['project'] / 'group_vars/all/secrets.yml').read_bytes(), VAULT)
        self.assertEqual(stat.S_IMODE((self.empty['home'] / '.ssh/id_ed25519').stat().st_mode), 0o600)

    def assert_nothing_written_to(self, layout):
        for root in layout.values():
            self.assertEqual(list(root.iterdir()), [])

    def test_literal_setting_enables_the_opt_in_but_strings_do_not(self):
        settings = self.source['project'] / 'group_vars/all/settings.yml'
        base = (
            f'controller_backup_target: {self.target}\n'
            'controller_backup_target_source: //nas.example.invalid/controller-backups\n'
            'controller_backup_target_fstype: cifs\n'
        )
        with self.smb():
            write(settings, base + 'controller_backup_smb_group_access: "true"\n')
            code, _, err = self.cli(self.source, 'backup')
            self.assertEqual(code, 2)
            self.assertIn('ohne Gruppen- oder Fremdzugriff', err)
            self.assert_nothing_written()
            write(settings, base + 'controller_backup_smb_group_access: true\n')
            code, out, err = self.cli(self.source, 'backup')
            self.assertEqual(code, 0, err)
            self.assertIn('Lokaler Beleg', out)

    def test_ineffective_chmod_without_opt_in_is_refused_and_cleaned_up(self):
        with patch.object(cb, 'apply_mode', cifs_mode(0o770)):
            code, _, err = self.cli(self.source, 'backup', '--target', str(self.target), *SMB_ARGS)
        self.assertEqual(code, 2)
        self.assertIn('ohne Gruppen- oder Fremdzugriff', err)
        self.assert_nothing_written()

    def test_opt_in_needs_root_explicit_source_and_cifs(self):
        cases = (
            ((), 'root'),
            (('--fstype', 'cifs'), 'Mountquelle'),
            (('--source', '//nas.example.invalid/x', '--fstype', 'nfs4'), 'cifs'),
            (('--source', '//nas.example.invalid/x'), 'cifs'),
        )
        for extra, message in cases:
            with self.subTest(extra=extra):
                owner = None if message != 'root' else (os.geteuid() + 1, 0)
                with self.smb(owner=owner):
                    args = SMB_ARGS if message == 'root' else extra
                    code, _, err = self.cli(
                        self.source, 'backup', '--target', str(self.target), *args, '--smb-group-access'
                    )
                self.assertEqual(code, 2)
                self.assertIn(message, err)
                self.assert_nothing_written()

    def test_foreign_bits_wrong_group_or_open_share_root_are_refused(self):
        cases = (
            ({'mode': 0o775}, None, 'Fremd'),
            ({'mode': 0o2770}, None, 'Fremd'),
            ({'owner': None}, None, 'root:root'),
            ({}, 0o777, 'SMB-Ziel'),
        )
        for options, root_mode, message in cases:
            with self.subTest(options=options, root_mode=root_mode):
                if 'owner' in options:
                    options = {'owner': (self.owner[0], self.owner[1] + 1)}
                os.chmod(self.target, root_mode or 0o770)
                with self.smb(**options):
                    code, _, err = self.cli(
                        self.source, 'backup', '--target', str(self.target), *SMB_ARGS, '--smb-group-access'
                    )
                self.assertEqual(code, 2)
                self.assertIn(message, err)
                self.assert_nothing_written()
        os.chmod(self.target, 0o770)

    def test_own_partial_is_removed_but_foreign_entries_are_kept(self):
        def fail(_layout):
            raise OSError(errno.EIO, 'simulated')

        with self.smb(), patch.object(cb, 'metadata', fail):
            code, _, err = self.smb_cli()
        self.assertEqual(code, 2)
        self.assert_nothing_written()

        def intrude(_layout):
            (partial,) = self.target.iterdir()
            (partial / 'foreign').write_text('x')
            raise OSError(errno.EIO, 'simulated')

        with self.smb(), patch.object(cb, 'metadata', intrude):
            code, _, err = self.smb_cli()
        self.assertEqual(code, 2)
        self.assertIn('unvollstaendiger Rest', err)
        (partial,) = self.target.iterdir()
        self.assertEqual([path.name for path in partial.iterdir()], ['foreign'])

    def test_directory_fsync_is_tolerated_only_for_the_smb_opt_in(self):
        original = os.fsync

        def fsync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError(errno.EINVAL, 'unsupported')
            return original(fd)

        with patch('os.fsync', fsync):
            code, _, err = self.cli(self.source, 'backup', '--target', str(self.target), *SMB_ARGS)
            self.assertEqual(code, 2)
            self.assert_nothing_written()
            with self.smb():
                folder, out = self.smb_backup('--smb-group-access')
        self.assertIn('Verzeichnis-fsync', out)
        self.assertTrue((folder / cb.MANIFEST).is_file())

    def test_receipt_on_the_target_filesystem_is_refused_but_hash_is_reported(self):
        with self.smb(device=True):
            code, _, err = self.smb_cli()
        self.assertEqual(code, 2)
        (folder,) = list(self.target.iterdir())
        digest = hashlib.sha256((folder / cb.MANIFEST).read_bytes()).hexdigest()
        self.assertIn(digest, err)
        self.assertIn('lokaler Beleg fehlt', err)

    def test_restore_refuses_receipt_from_backup_device_and_keeps_copied_smb_label(self):
        with self.smb():
            folder, _ = self.smb_backup('--smb-group-access')
            receipt = self.receipt_for(folder)
            forged = folder / 'receipt.json'
            write(forged, receipt.read_text())
            with patch.object(cb, 'on_target_device', return_value=True):
                code, _, err = self.cli(
                    self.empty, 'restore', str(folder), '--apply', '--smb-group-access', '--receipt', str(forged)
                )
            self.assertEqual(code, 2, err)
            self.assertIn('darf nicht vom Sicherungsziel stammen', err)
            for path, mode in ((folder, 0o700), (folder / cb.MANIFEST, 0o600), (folder / cb.ARCHIVE, 0o600)):
                path.chmod(mode)
            code, _, err = self.cli(self.empty, 'restore', str(folder), '--apply')
            self.assertEqual(code, 2, err)
            self.assertIn('unabhaengigen Manifest-Hash', err)
            self.assert_nothing_written_to(self.empty)

    def test_manipulated_group_backup_is_refused_before_processing(self):
        with self.smb():
            folder, _ = self.smb_backup('--smb-group-access')
            receipt = str(self.receipt_for(folder))
            manifest_path, archive_path = folder / cb.MANIFEST, folder / cb.ARCHIVE
            original_manifest, original_archive = manifest_path.read_bytes(), archive_path.read_bytes()

            def restore(*args):
                code, _, err = self.cli(self.empty, 'restore', str(folder), '--apply', '--smb-group-access', *args)
                self.assertEqual(code, 2, err)
                self.assert_nothing_written_to(self.empty)
                return err

            self.assertIn('Manifest', restore('--manifest-sha256', '0' * 64))
            self.assertIn('64', restore('--manifest-sha256', 'XYZ'))
            other = Path(self.tmp.name) / 'other-receipt.json'
            write(other, json.dumps({'backup': 'controller-backup-other', 'manifest_sha256': '0' * 64}))
            self.assertIn('gehoert nicht', restore('--receipt', str(other)))

            # Self-consistent replacement of manifest and archive by a group member.
            data = b'controller_lang: evil\n'
            entry = {
                'path': 'project/group_vars/all/settings.yml',
                'type': 'file',
                'mode': 0o600,
                'uid': os.getuid(),
                'gid': os.getgid(),
                'mtime': 0,
                'category': 'settings',
                'sha256': hashlib.sha256(data).hexdigest(),
                'size': len(data),
            }
            buffer = io.BytesIO()
            with tarfile.open(fileobj=buffer, mode='w:gz') as archive:
                info = tarfile.TarInfo(entry['path'])
                info.size = len(data)
                archive.addfile(info, io.BytesIO(data))
            archive_path.write_bytes(buffer.getvalue())
            forged = json.loads(original_manifest)
            forged.update(
                entries=[entry],
                archive={
                    'name': cb.ARCHIVE,
                    'sha256': hashlib.sha256(buffer.getvalue()).hexdigest(),
                    'size': len(buffer.getvalue()),
                },
            )
            manifest_path.write_text(json.dumps(forged))
            self.assertIn('unabhaengigen Hash', restore('--receipt', receipt))

            # Original manifest with a modified archive.
            manifest_path.write_bytes(original_manifest)
            tampered = bytearray(original_archive)
            tampered[-20] ^= 0xFF
            archive_path.write_bytes(bytes(tampered))
            self.assertIn('Archiv weicht', restore('--receipt', receipt))

    def test_restore_processes_the_verified_local_copy_only(self):
        with self.smb():
            folder, _ = self.smb_backup('--smb-group-access')
            digest = json.loads(self.receipt_for(folder).read_text())['manifest_sha256']
            manifest, raw = cb.load_backup(folder, digest, group=True)
        with raw:
            # A later change on the share cannot reach the verified bytes.
            (folder / cb.ARCHIVE).write_bytes(b'replaced after verification')
            _, contents, _ = cb.read_members(manifest, raw)
        self.assertEqual(contents['project/group_vars/all/secrets.yml'], VAULT)


class Registry(unittest.TestCase):
    def test_commands_are_registered_with_existing_handlers(self):
        for name in ('controller-backup', 'controller-restore'):
            command = json.loads((ROOT / f'bin/control.d/{name}.json').read_text())['commands'][0]
            self.assertEqual(command['name'], name)
            for path in [command['handler'], *command['requires']]:
                self.assertTrue((ROOT / path).is_file(), path)
            handler = (ROOT / command['handler']).read_text()
            self.assertIn('scripts/controller_backup.py', handler)


if __name__ == '__main__':
    unittest.main()
