import importlib.util
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import sys
import threading
from unittest.mock import patch
from uuid import uuid4

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    'checkmk_registration_site', ROOT / 'scripts/checkmk_registration_site.py'
)
SITE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(SITE)
CA = '-----BEGIN CERTIFICATE-----\nY2E=\n-----END CERTIFICATE-----\n'
HOST = 'fixture.example.invalid'
SITE_NAME = 'example'


def register_links(root, agent_uuid, hostname=HOST, mode='pull'):
    receiver = root / 'var/agent-receiver'
    forward = receiver / 'uuid-lookup'
    reverse = receiver / 'received-outputs'
    forward.mkdir(parents=True, exist_ok=True)
    reverse.mkdir(exist_ok=True)
    (forward / hostname).symlink_to(agent_uuid)
    data = root / 'tmp/check_mk/data_source_cache/push-agent'
    (reverse / agent_uuid).symlink_to((data / 'inactive' if mode == 'pull' else data) / hostname)


def test_lookup_requires_consistent_exact_pull_assignment(tmp_path):
    agent_uuid = str(uuid4())
    assert SITE.lookup(tmp_path, HOST) is None
    register_links(tmp_path, agent_uuid)
    assert SITE.lookup(tmp_path, HOST) == agent_uuid
    with pytest.raises(SITE.EnrollmentError, match='conflicting'):
        SITE.lookup(tmp_path, HOST.upper())
    (tmp_path / 'var/agent-receiver/received-outputs' / agent_uuid).unlink()
    with pytest.raises(SITE.EnrollmentError, match='Inconsistent'):
        SITE.lookup(tmp_path, HOST)


def test_site_lock_serializes_the_next_check_for_same_host(tmp_path):
    (tmp_path / 'var/agent-receiver').mkdir(parents=True)
    agent_uuid = str(uuid4())
    waiting = threading.Event()
    reads = []

    def competing_enrollment():
        waiting.set()
        with SITE.locked(tmp_path, HOST.upper()):
            reads.append(SITE.lookup(tmp_path, HOST))

    with SITE.locked(tmp_path, HOST):
        thread = threading.Thread(target=competing_enrollment, daemon=True)
        thread.start()
        assert waiting.wait(3)
        assert not reads
        register_links(tmp_path, agent_uuid)
    thread.join(timeout=3)
    assert reads == [agent_uuid]


def test_fresh_receiver_parent_is_created_only_for_apply(tmp_path):
    var = tmp_path / 'var'
    var.mkdir(mode=0o700)
    receiver = var / 'agent-receiver'
    with pytest.raises(FileNotFoundError), SITE.locked(tmp_path, HOST):
        pytest.fail('verification entered the receiver')
    assert not receiver.exists()
    with SITE.locked(tmp_path, HOST, create_receiver=True):
        assert receiver.stat().st_uid == os.geteuid()
        assert receiver.stat().st_mode & 0o777 == 0o700
        assert SITE.lookup(tmp_path, HOST) is None


def test_receiver_apply_refuses_symlink_and_leaves_existing_modes(tmp_path):
    var = tmp_path / 'var'
    var.mkdir(mode=0o700)
    foreign = tmp_path / 'untouched'
    foreign.mkdir(mode=0o755)
    receiver = var / 'agent-receiver'
    receiver.symlink_to(foreign, target_is_directory=True)
    with pytest.raises(OSError), SITE.locked(tmp_path, HOST, create_receiver=True):
        pytest.fail('apply followed a receiver symlink')
    assert not list(foreign.iterdir())
    receiver.unlink()
    receiver.mkdir()
    receiver.chmod(0o775)
    with pytest.raises(SITE.EnrollmentError), SITE.locked(tmp_path, HOST, create_receiver=True):
        pytest.fail('apply accepted a writable receiver')
    assert receiver.stat().st_mode & 0o777 == 0o775


def test_register_uses_the_current_site_assignment_and_requires_remote_confirmation(tmp_path):
    request = {'user': 'automation', 'password': 'fixture-secret', 'version': '2.5.0p8'}
    calls = []

    def openssl(command, **_kwargs):
        assert request['password'] not in command
        Path(command[-1]).write_text('fixture key')
        return type('Result', (), {'stdout': 'fixture CSR'})()

    def receiver(site, port, ca, leaf, action, **kwargs):
        assert (site, port, ca, leaf) == (SITE_NAME, 8017, CA, CA)
        calls.append(action)
        if action == 'register_existing':
            assert kwargs['auth'] == 'automation:fixture-secret'
            body = kwargs['body']
            assert body['host_name'] == HOST
            assert body['csr'] == 'fixture CSR'
            register_links(tmp_path, body['uuid'])
            return {'connection_mode': 'pull-agent', 'root_cert': CA, 'agent_cert': CA}
        assert kwargs['identity'][0].read_text() == CA
        return {'status': 'Registered', 'hostname': HOST, 'connection_mode': 'pull-agent'}

    with (
        patch.object(SITE.subprocess, 'run', side_effect=openssl),
        patch.object(SITE, 'receiver_port', return_value=8017),
        patch.object(SITE, 'receiver_request', side_effect=receiver),
    ):
        connection = SITE.enroll(SITE_NAME, tmp_path, HOST, request, CA, CA)['connection']
        assert connection['uuid'] == SITE.lookup(tmp_path, HOST)
        assert connection['private_key'] == 'fixture key'
        assert calls == ['register_existing', 'registration_status_v2/' + connection['uuid']]
        with pytest.raises(SITE.EnrollmentError, match='already has an agent UUID'):
            SITE.enroll(SITE_NAME, tmp_path, HOST, request, CA, CA)
        assert len(calls) == 2


def test_fails_closed_when_site_reports_wrong_host(tmp_path):
    request = {'user': 'automation', 'password': 'fixture-secret', 'version': '2.5.0p8'}

    def receiver(*args, **kwargs):
        if args[-1] == 'register_existing':
            register_links(tmp_path, kwargs['body']['uuid'])
            return {'connection_mode': 'pull-agent', 'root_cert': CA, 'agent_cert': CA}
        return {'status': 'Registered', 'hostname': 'wrong.example.invalid', 'connection_mode': 'pull-agent'}

    with (
        patch.object(SITE.subprocess, 'run') as csr,
        patch.object(SITE, 'receiver_port', return_value=8000),
        patch.object(SITE, 'receiver_request', side_effect=receiver) as rpc,
    ):
        csr.return_value.stdout = 'fixture CSR'
        with pytest.raises(SITE.EnrollmentError, match='did not confirm'):
            SITE.enroll(SITE_NAME, tmp_path, HOST, request, CA, CA)
        assert rpc.call_count == 2
        assert SITE.lookup(tmp_path, HOST) is not None


def test_ssh_transport_does_not_forward_password_or_remote_errors(tmp_path, monkeypatch):
    ssh = tmp_path / 'ssh'
    ssh.write_text(
        f"""#!{sys.executable}
import json, sys
assert '-oStrictHostKeyChecking=yes' in sys.argv and 'fixture-secret' not in str(sys.argv)
request = json.load(sys.stdin)
assert request['operation'] == 'verify'
sys.exit('sensitive remote error: fixture-secret')
"""
    )
    ssh.chmod(0o700)
    monkeypatch.setenv('PATH', f'{tmp_path}{os.pathsep}{os.environ["PATH"]}')
    result = subprocess.run(
        [sys.executable, str(ROOT / 'scripts/checkmk_registration.py')],
        input=json.dumps(
            {
                'operation': 'verify',
                'settings': {
                    'checkmk_artifact_ssh': 'root@192.0.2.1',
                    'checkmk_site': SITE_NAME,
                    'checkmk_backup_mode': 'native',
                },
            }
        ),
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 42
    assert 'trusted Checkmk site did not complete' in result.stderr
    assert 'fixture-secret' not in result.stderr


@pytest.mark.parametrize(
    ('address', 'local'),
    [('127.0.0.1', '127.0.0.1'), ('0.0.0.0', '127.0.0.1'), ('192.0.2.15', None)],
)
def test_ssh_enrollment_uses_only_the_site_loopback_api(tmp_path, address, local):
    settings = tmp_path / 'etc/omd/site.conf'
    settings.parent.mkdir(parents=True)
    settings.write_text(f"CONFIG_APACHE_TCP_ADDR='{address}'\nCONFIG_APACHE_TCP_PORT='5017'\n")
    request = {'user': 'agent-user', 'password': 'fixture-password', 'local_api_auth': 'api-user fixture-secret'}
    with patch.object(SITE.http.client, 'HTTPConnection') as connection:
        if local is None:
            with pytest.raises(SITE.EnrollmentError, match='loopback-only'):
                SITE.enroll(SITE_NAME, tmp_path, HOST, request, CA, CA)
            connection.assert_not_called()
        else:
            conn = connection.return_value
            conn.getresponse.return_value.status = 404
            with pytest.raises(SITE.EnrollmentError, match='HTTP 404'):
                SITE.enroll(SITE_NAME, tmp_path, HOST, request, CA, CA)
            connection.assert_called_once_with(local, 5017, timeout=15)
            assert conn.request.call_args.args[1].endswith('?effective_attributes=true')


def test_receiver_override_mismatch_aborts_before_connecting(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'scripts'))
    import checkmk_registration

    with (
        patch.object(checkmk_registration, 'site_request', return_value={'leaf': CA}) as ssh,
        patch.object(checkmk_registration.socket, 'create_connection') as connect,
        pytest.raises(checkmk_registration.EnrollmentError, match='explicit certificate fingerprint'),
    ):
        checkmk_registration.run({'operation': 'enroll', 'settings': {}, 'receiver_sha256': '0' * 64})
    ssh.assert_called_once_with({}, {'operation': 'anchor'})
    connect.assert_not_called()


def certificate_authority(root, name, ca=None):
    from datetime import UTC, datetime, timedelta
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    issuer_cert, issuer_key = ca or (None, key)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_cert.subject if ca else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=not ca, path_length=None), critical=True)
        .sign(issuer_key, hashes.SHA256())
    )
    pem = root / (name + '.pem')
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    combined = root / (name + '.identity')
    combined.write_bytes(
        pem.read_bytes()
        + key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return pem, combined, (cert, key)


def test_real_tls_pull_requires_site_certificate_and_exact_agent_uuid(tmp_path):
    expected_uuid = str(uuid4())
    ca, _, site_signer = certificate_authority(tmp_path, 'site-ca')
    _, client, _ = certificate_authority(tmp_path, 'site', site_signer)
    agent_ca, _, agent_signer = certificate_authority(tmp_path, 'agent-ca')
    _, agent, _ = certificate_authority(tmp_path, expected_uuid, agent_signer)
    sites = tmp_path / 'sites'
    ssl_dir = sites / SITE_NAME / 'etc/ssl'
    (ssl_dir / 'agents').mkdir(parents=True)
    (ssl_dir / 'sites').mkdir()
    (ssl_dir / 'sites' / (SITE_NAME + '.pem')).write_bytes(client.read_bytes())
    (ssl_dir / 'agents/ca.pem').write_bytes(agent_ca.read_bytes())
    register_links(sites / SITE_NAME, expected_uuid)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(agent)
    context.load_verify_locations(cafile=ca)
    context.verify_mode = ssl.CERT_REQUIRED
    seen = []

    def agent_listener(listener):
        stream, _ = listener.accept()
        with stream:
            stream.sendall(b'16')
            with context.wrap_socket(stream, server_side=True) as tls:
                seen.append(tls.getpeercert()['subject'])
                tls.sendall(b'protected')

    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)
        thread = threading.Thread(target=agent_listener, args=(listener,), daemon=True)
        thread.start()
        assert SITE.verify_pull(
            sites / SITE_NAME,
            SITE_NAME,
            HOST,
            {
                'uuid': expected_uuid,
                'address': '127.0.0.1',
                'port': listener.getsockname()[1],
            },
        ) == {'uuid': expected_uuid}
        thread.join(timeout=4)
    assert seen == [((('commonName', 'site'),),)]


def test_real_https_does_not_send_registration_credentials_to_a_different_leaf(tmp_path):
    ca, _, signer = certificate_authority(tmp_path, 'site-ca')
    expected, _, _ = certificate_authority(tmp_path, 'expected', signer)
    _, other, _ = certificate_authority(tmp_path, 'other', signer)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(other)
    # Do not let TLS 1.3 session tickets race the client's immediate pin rejection.
    context.num_tickets = 0
    received = []

    def listener_worker(listener):
        stream, _ = listener.accept()
        with stream, context.wrap_socket(stream, server_side=True) as tls:
            received.append(tls.recv(4096))

    with socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        listener.listen()
        listener.settimeout(4)
        thread = threading.Thread(target=listener_worker, args=(listener,), daemon=True)
        thread.start()
        with pytest.raises(SITE.EnrollmentError, match='does not match'):
            SITE.receiver_request(
                SITE_NAME,
                listener.getsockname()[1],
                ca.read_text(),
                expected.read_text(),
                'register_existing',
                body={},
                auth='user:fixture-secret',
            )
        thread.join(timeout=4)
        assert not thread.is_alive()
    assert received == [b'']


@pytest.mark.parametrize(
    ('platform', 'module'), [('linux', 'ansible.builtin.command'), ('windows', 'ansible.windows.win_command')]
)
def test_both_roles_gate_enrollment_and_deliver_keys_only_via_stdin(platform, module):
    tasks = ROOT / 'roles/checkmk_agent/tasks'
    entry = next(
        task
        for task in yaml.safe_load((tasks / f'{platform}.yml').read_text())
        if task.get('ansible.builtin.include_tasks') == 'enroll.yml'
    )
    assert entry['when'] == 'not ansible_check_mode'
    imports = yaml.safe_load((tasks / 'register_pull.yml').read_text())
    action = next(task for task in imports if task['name'].endswith(f'on {platform.capitalize()}'))
    assert action[module]['argv'][-1] == 'import'
    assert 'checkmk_agent_enrollment.stdout' in action[module]['stdin']
    assert action['no_log'] is True


def run_playbook(tmp_path, play, inventory):
    from ansible import constants

    executable = Path(sys.executable).with_name('ansible-playbook')
    if not executable.is_file():
        pytest.skip('ansible-playbook required')
    playbook = tmp_path / 'play.yml'
    playbook.write_text(yaml.safe_dump([play]))
    env = dict(
        os.environ,
        ANSIBLE_ROLES_PATH=str(ROOT / 'roles'),
        ANSIBLE_HOME=str(tmp_path / '.ansible'),
        ANSIBLE_COLLECTIONS_PATH=os.pathsep.join(constants.COLLECTIONS_PATHS),
        PATH=f'{tmp_path}{os.pathsep}{os.environ["PATH"]}',
    )
    return subprocess.run(
        [str(executable), '-i', inventory, str(playbook)],
        cwd=tmp_path,
        env=env,
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )


def test_existing_pull_role_proves_the_inventory_target_before_success(tmp_path):
    agent_uuid = str(uuid4())
    state = {
        'version': '2.5.0p8',
        'allow_legacy_pull': False,
        'connections': [
            {
                'uuid': agent_uuid,
                'remote': 'imported_connection',
                'local': {'connection_mode': 'pull-agent', 'cert_info': {'issuer': 'fixture'}},
            }
        ],
    }
    cli = tmp_path / 'cmk-agent-ctl'
    cli.write_text(f'#!/bin/sh\nprintf "%s\\n" \'{json.dumps(state)}\'\n')
    cli.chmod(0o700)
    proof = tmp_path / 'proof.py'
    proof.write_text(
        'import json, sys\n'
        'request = json.load(sys.stdin)\n'
        f'assert request["uuid"] == {agent_uuid!r}\n'
        'assert request["operation"] == "verify" and request["address"] == "192.0.2.2"\n'
        'assert request["port"] == 6556 and request["settings"]["checkmk_site"] == "example"\n'
    )
    result = run_playbook(
        tmp_path,
        {
            'name': 'Verify a preexisting imported agent with a synthetic site',
            'hosts': 'target',
            'connection': 'local',
            'gather_facts': False,
            'vars': {
                'ansible_host': '192.0.2.2',
                'ansible_facts': {'os_family': 'Debian'},
                'checkmk_registration_state': state,
                'checkmk_site': SITE_NAME,
                'cmk_hostname': HOST,
                'checkmk_agent_enrollment_command': [sys.executable, str(proof)],
            },
            'tasks': [{'ansible.builtin.include_role': {'name': 'checkmk_agent', 'tasks_from': 'enroll'}}],
        },
        'target,',
    )
    assert result.returncode == 0, result.stdout + result.stderr


def test_a1_keeps_independent_work_running_and_fails_only_the_affected_host(tmp_path):
    plays = yaml.safe_load((ROOT / 'playbooks/checkmk.yml').read_text())
    report = next(play['post_tasks'] for play in plays if play.get('hosts') == 'checkmk_managed_hosts')
    result = run_playbook(
        tmp_path,
        {
            'name': 'Checkmk A1 keeps other work running',
            'hosts': 'all',
            'connection': 'local',
            'gather_facts': False,
            'vars': {'checkmk_server_url': ''},
            'tasks': [
                {'ansible.builtin.include_role': {'name': 'checkmk_agent'}, 'when': "inventory_hostname == 'affected'"},
                {'name': 'Independent task', 'ansible.builtin.debug': {'msg': 'Independent work ran'}},
            ],
            'post_tasks': report,
        },
        'affected,independent,',
    )
    output = result.stdout + result.stderr
    assert result.returncode == 2, output
    assert 'A1 · Checkmk unerwartet übersprungen: Validate Checkmk settings and credentials' in output
    assert output.count('Independent work ran') == 2, output
    assert 'failed=1' in next(line for line in output.splitlines() if line.startswith('affected '))
    assert 'failed=0' in next(line for line in output.splitlines() if line.startswith('independent '))


def test_disabled_api_tls_routes_enrollment_preflight_behind_verified_ssh(tmp_path):
    registration = ROOT / 'roles/checkmk_agent/tasks/register_pull.yml'
    tasks = yaml.safe_load(registration.read_text())[:4]
    request_path = tmp_path / 'fixture-request.json'
    fixture = tmp_path / 'fixture-enrollment.py'
    fixture.write_text(
        'import json, sys\nfrom pathlib import Path\nPath(sys.argv[1]).write_text(json.dumps(json.load(sys.stdin)))\n'
    )
    result = run_playbook(
        tmp_path,
        {
            'hosts': 'target',
            'connection': 'local',
            'gather_facts': False,
            'vars': {
                'cmk_hostname': HOST,
                'checkmk_registration_state': {'version': '2.5.0p8'},
                'checkmk_agent_verify_host_api': False,
                'checkmk_server_url': 'http://checkmk.example.invalid',
                'checkmk_site': SITE_NAME,
                'checkmk_server': '192.0.2.2:8000',
                'checkmk_api_user': 'fixture-api',
                'checkmk_api_password': 'fixture-api-secret',
                'checkmk_registration_user': 'fixture-agent',
                'checkmk_registration_password': 'fixture-registration-secret',
                'checkmk_agent_enrollment_command': [sys.executable, str(fixture), str(request_path)],
            },
            'tasks': [
                {
                    'ansible.builtin.set_fact': {
                        'checkmk_agent_pull_target': {'site': {'checkmk_artifact_ssh': '192.0.2.2'}}
                    }
                },
                *tasks,
            ],
        },
        'target,',
    )
    output = result.stdout + result.stderr
    assert result.returncode == 0, output
    assert 'fixture-api-secret' not in output
    assert 'fixture-registration-secret' not in output
    request = json.loads(request_path.read_text())
    assert request['hostname'] == HOST
    assert request['operation'] == 'enroll'
    assert request['settings']['checkmk_artifact_ssh'] == '192.0.2.2'
    assert request['local_api_auth'] == 'fixture-api fixture-api-secret'
