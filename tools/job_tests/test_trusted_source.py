import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
from unittest.mock import patch
from zipfile import ZipFile

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('trusted_source', ROOT / 'scripts/trusted_source.py')
SOURCE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SOURCE)


def test_local_source_optional_pin_cache_and_audit(tmp_path):
    artifact = tmp_path / 'fixture'
    artifact.write_bytes(b'local controller file')
    expected = hashlib.sha256(artifact.read_bytes()).hexdigest()
    assert SOURCE.stage_local(tmp_path, artifact, 'app/file', preview=True) == {'sha256': expected}
    assert not (tmp_path / 'artifacts').exists()
    first = SOURCE.stage_local(tmp_path, artifact, 'app/file')
    assert SOURCE.stage_local(tmp_path, artifact, 'app/file', expected) == first
    assert Path(first['path']).read_bytes() == artifact.read_bytes()
    records = (tmp_path / 'artifacts/.trusted-source/sources.jsonl').read_text().splitlines()
    assert [json.loads(row)['source'] for row in records] == ['controller-file', 'controller-file']
    assert all(json.loads(row)['sha256'] == expected and str(artifact) not in row for row in records)


def test_explicit_mismatch_and_symlink_fail_before_cache(tmp_path):
    artifact = tmp_path / 'fixture'
    artifact.write_bytes(b'data')
    with pytest.raises(SOURCE.SourceError, match='explicit pin'):
        SOURCE.stage_local(tmp_path, artifact, 'app/file', '0' * 64)
    link = tmp_path / 'link'
    link.symlink_to(artifact)
    with pytest.raises(OSError):
        SOURCE.stage_local(tmp_path, link, 'app/file')
    assert not (tmp_path / 'artifacts').exists()


@pytest.mark.parametrize(
    ('operation', 'response', 'expected'),
    [
        ('file', b'bytes', b'bytes'),
        ('certificate', b'public certificate', b'public certificate'),
        ('sha256', b'a' * 64 + b'  /fixture/file\n', 'a' * 64),
        ('fingerprint', b'sha256 Fingerprint=' + b':'.join([b'AA'] * 32), 'a' * 64),
    ],
)
def test_ssh_reads_are_noninteractive_and_use_known_hostkeys(operation, response, expected):
    with patch.object(SOURCE.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, response, b'')) as run:
        assert SOURCE.ssh_read('root@192.0.2.1', '/fixture/file', operation) == expected
    command = run.call_args.args[0]
    assert '-oStrictHostKeyChecking=yes' in command
    assert '-oBatchMode=yes' in command
    assert '-oVerifyHostKeyDNS=no' in command
    assert '-oKnownHostsCommand=none' in command
    assert command[-2] == 'root@192.0.2.1'


@pytest.mark.parametrize(
    ('stderr', 'error'),
    [(b'Host key verification failed. Custom secrets.', 'host key'), (b'Connection refused', 'unreachable')],
)
def test_ssh_hostkey_errors_and_unreachable_source_fail_closed(stderr, error):
    result = subprocess.CompletedProcess([], 255, b'partial response', stderr)
    with (
        patch.object(SOURCE.subprocess, 'run', return_value=result) as run,
        pytest.raises(SOURCE.SourceError, match=error) as failure,
    ):
        SOURCE.ssh_read('192.0.2.1', '/fixture/file', 'file')
    assert 'Custom secrets' not in str(failure.value)
    run.assert_called_once()


def test_ssh_receiver_port_and_shell_arguments_are_not_accepted():
    with pytest.raises(SOURCE.SourceError):
        SOURCE.ssh_command('192.0.2.1:8000', ['cat'])
    with pytest.raises(SOURCE.SourceError):
        SOURCE.ssh_read('192.0.2.1', '/fixture/../secret', 'file')


def test_ssh_zip_is_cached_only_if_the_fresh_digest_and_bytes_match(tmp_path):
    payload = b'fixture archive'
    digest = hashlib.sha256(payload).hexdigest()
    with (
        patch.object(SOURCE, 'ssh_read', side_effect=[digest, b'different data']),
        pytest.raises(SOURCE.SourceError, match='changed during verification'),
    ):
        SOURCE.stage_ssh(tmp_path, '192.0.2.1', '/fixture/admx.zip', 'windows/admx.zip')
    with patch.object(SOURCE, 'ssh_read', side_effect=[digest, payload, digest]) as read:
        first = SOURCE.stage_ssh(tmp_path, '192.0.2.1', '/fixture/admx.zip', 'windows/admx.zip')
        assert SOURCE.stage_ssh(tmp_path, '192.0.2.1', '/fixture/admx.zip', 'windows/admx.zip') == first
        assert Path(first['path']).read_bytes() == payload
        assert [call.args[-1] for call in read.call_args_list] == ['sha256', 'file', 'sha256']


def test_ssh_zip_audit_keeps_the_derived_version_and_verified_archive_hash(tmp_path):
    archive_path = tmp_path / 'fixture.zip'
    with ZipFile(archive_path, 'w') as archive:
        archive.writestr('version.json', '{"version":"24H2"}')
    payload = archive_path.read_bytes()
    digest = hashlib.sha256(payload).hexdigest()
    with patch.object(SOURCE, 'ssh_read', side_effect=[digest, payload]):
        staged = SOURCE.stage_ssh(tmp_path, '192.0.2.1', '/fixture/admx.zip', 'windows/admx.zip', archive_version=True)
    audit = json.loads((tmp_path / 'artifacts/.trusted-source/sources.jsonl').read_text())
    assert staged['version'] == audit['version'] == '24H2'
    assert staged['sha256'] == audit['sha256'] == digest


def test_windows_telegraf_copies_the_cache_output_not_the_original_source():
    playbook = ROOT / 'playbooks/monitoring/deploy_telegraf_windows.yml'
    play = yaml.safe_load(playbook.read_text())[0]
    managed = next(task for task in play['tasks'] if 'block' in task)
    tasks = {task['name']: task for task in managed['block']}
    stage = tasks['Resolve the Telegraf controller executable through A0']
    assert 'trusted_source.py' in stage['ansible.builtin.command']['argv']
    assert "'pin': telegraf_explicit_pin" in stage['ansible.builtin.command']['stdin']
    assert stage['delegate_to'] == 'localhost'
    copy = tasks['Install the verified executable']['ansible.windows.win_copy']
    assert copy['src'] == '{{ (telegraf_source.stdout | from_json).path }}'
    assert copy['force'] is False
