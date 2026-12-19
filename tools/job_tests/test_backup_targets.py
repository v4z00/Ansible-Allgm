"""Exercise the installed commands against real Linux paths and a disposable CI mount."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest


BIN = Path(__file__).resolve().parents[2] / 'artifacts/script-library/bin'


def cli(helper, *args):
    return subprocess.run([sys.executable, BIN / helper, *args], capture_output=True, text=True, timeout=15)


@pytest.mark.skipif(sys.platform != 'linux', reason='Linux mount namespace required')
def test_unmounted_path_even_with_stale_marker_and_symlink(tmp_path):
    target = tmp_path / 'not-mounted'
    target.mkdir()
    marker = target / '.mount_ok'
    for existing in (False, True):
        if existing:
            marker.touch()
        result = cli('backup-target-check', target)
        assert result.returncode == 1
        assert 'not an exact mounted backup target' in result.stderr
        assert marker.exists() == existing
    link = tmp_path / 'link'
    link.symlink_to(target, target_is_directory=True)
    assert cli('backup-target-check', link).returncode == 1
    assert cli('backup-target-check', '/').returncode == 1


def test_runner_blocks_only_the_unready_job_and_reports_reason(tmp_path):
    target = tmp_path / 'not-mounted'
    target.mkdir()
    program = tmp_path / 'script.sh'
    program.write_text('touch "$1"\n')
    definitions = tmp_path / 'targets.json'
    definitions.write_text(json.dumps({'blocked': [{'path': str(target)}]}))
    definitions.chmod(0o600)
    db = tmp_path / 'jobs.db'
    args = ('--db', db, 'run', '--program', program)
    blocked = tmp_path / 'blocked'
    result = cli('script-jobs', *args, '--job', 'blocked', '--backup-targets-file', definitions, '--', blocked)
    assert result.returncode == 1
    assert 'Backup job not started: Target 1:' in result.stderr
    assert not blocked.exists()
    assert not (target / '.mount_ok').exists()
    independent = tmp_path / 'independent'
    assert cli('script-jobs', *args, '--job', 'independent', '--', independent).returncode == 0
    assert independent.is_file()
    report = cli('script-jobs', '--db', db, 'report', '--preview')
    assert report.returncode == 0, report.stderr
    assert 'Backup job not started: Target 1:' in json.loads(report.stdout)['body']


def test_native_mounted_backup_targets(tmp_path):
    fixture = os.environ.get('ALLGM_TEST_BACKUP_MOUNT')
    if not fixture:
        pytest.skip('disposable tmpfs supplied by Ubuntu CI')
    target = Path(fixture)
    marker = target / '.mount_ok'
    assert not marker.exists()
    for option, mismatch in (('--source', 'source'), ('--fstype', 'filesystem type')):
        result = cli('backup-target-check', target, option, 'incorrect')
        assert result.returncode == 1
        assert f'Mounted {mismatch} differs' in result.stderr
        assert not marker.exists()
    definitions = tmp_path / 'targets.json'
    definitions.write_text(json.dumps({'backup': [str(target)]}))
    definitions.chmod(0o600)
    program = tmp_path / 'program.sh'
    program.write_text('test -f "$1/.mount_ok"\n')
    result = cli(
        'script-jobs',
        '--db',
        tmp_path / 'jobs.db',
        'run',
        '--job',
        'backup',
        '--program',
        program,
        '--backup-targets-file',
        definitions,
        '--',
        target,
    )
    assert result.returncode == 0, result.stderr
    assert marker.is_file()
    before = marker.stat()
    result = cli('backup-target-check', target, '--source', 'allgm-fixture', '--fstype', 'tmpfs')
    assert result.returncode == 0, result.stderr
    assert marker.stat() == before
    marker.unlink()
    marker.symlink_to(tmp_path / 'must-not-be-created')
    assert cli('backup-target-check', target).returncode == 1
    assert not marker.exists()
    assert marker.is_symlink()
    marker.unlink()
    subdirectory = target / 'subdir'
    subdirectory.mkdir()
    assert cli('backup-target-check', subdirectory).returncode == 1
    assert not (subdirectory / '.mount_ok').exists()
    assert cli('backup-target-check', target).returncode == 0
    assert marker.is_file()
    marker.unlink()


def test_lazy_unmount_cannot_redirect_marker_to_underlying_directory(monkeypatch):
    fixture = os.environ.get('ALLGM_TEST_BACKUP_RACE_MOUNT')
    if not fixture:
        pytest.skip('disposable second tmpfs supplied by Ubuntu CI')
    monkeypatch.syspath_prepend(str(BIN.parent / 'lib/python'))
    import backup_target

    original = backup_target.ensure_marker

    def interrupt(fd, mount):
        subprocess.run(['sudo', '-n', 'umount', '-l', fixture], check=True, timeout=15)
        original(fd, mount)

    monkeypatch.setattr(backup_target, 'ensure_marker', interrupt)
    with pytest.raises(backup_target.TargetError, match='not an exact mounted backup target'):
        backup_target.check_target({'path': fixture})
    assert not (Path(fixture) / '.mount_ok').exists()
