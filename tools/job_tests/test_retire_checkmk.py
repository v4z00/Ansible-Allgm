import copy
import importlib.util
import io
import json
import ssl
import urllib.error
from pathlib import Path
from unittest.mock import Mock

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('retire_checkmk', ROOT / 'scripts/retire_checkmk.py')
CHECKMK = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(CHECKMK)

HOST = 'edge01'
NAME = 'ALL_LX_edge01'
SITE = 'test'
USER = 'test-automation-retire'
PASSWORD = 'test-secret-do-not-display'
CHANGE = '16adef9b-8bc0-4859-be6a-f87ddd04aa03'
RUN = '77c3843b-94fd-414c-96dc-a79a62416bc6'
OTHER = {
    'id': 'dab54d9c-db06-4bc4-aeca-452996e0cacc',
    'action_name': 'delete-host',
    'text': f'Deleted host {NAME}-other',
    'user_id': USER,
}
HOSTVARS = {
    'features': {'checkmk': True},
    'group_names': ['checkmk_managed_hosts'],
    'checkmk_server_url': 'https://monitor.example.invalid',
    'checkmk_site': SITE,
    'checkmk_api_user': USER,
    'checkmk_api_password': PASSWORD,
    'checkmk_hostname': NAME,
    'checkmk_target_folder': '/managed/linux',
    'ansible_host': '192.0.2.1',
}
CONFIG = f'/objects/host_config/{NAME}'
RUNTIME = f'/objects/host/{NAME}'


class FakeAPI:
    def __init__(self):
        self.host = {
            'domainType': 'host_config',
            'id': NAME,
            'extensions': {
                'is_cluster': False,
                'cluster_nodes': None,
                'folder': '/managed/linux',
                'effective_attributes': {'site': SITE},
                'attributes': {
                    'ipaddress': '192.0.2.1',
                    'alias': HOST,
                    'meta_data': {'created_by': USER, 'created_at': 1720000000.1},
                },
            },
        }
        self.host_etag = '"host-a"'
        self.changes = []
        self.runtime = True
        self.calls = []
        self.cluster = None
        self.after_delete = []
        self.fail_post = False
        self.fail_after_delete = False
        self.in_progress = False
        self.site_success = True
        self.removes_runtime = True

    def request(self, method, path, *, etag=None, body=None, allow_missing=False):
        self.calls.append((method, path, etag, body))
        if (method, path) == ('GET', CONFIG + '?effective_attributes=true'):
            assert allow_missing
            return copy.deepcopy(self.host), self.host_etag
        if (method, path) == ('GET', RUNTIME):
            assert allow_missing
            return ({'id': NAME} if self.runtime else None), None
        if (method, path) == ('GET', CHECKMK.HOSTS):
            hosts = [host for host in (self.host, self.cluster) if host is not None]
            return {'value': copy.deepcopy(hosts)}, None
        if (method, path) == ('GET', CHECKMK.PENDING):
            if self.host is None and self.fail_after_delete:
                raise CHECKMK.Stop('error', 'Prüfe die Checkmk-Erreichbarkeit.')
            return {'value': copy.deepcopy(self.changes)}, self.pending_etag()
        if (method, path) == ('DELETE', CONFIG):
            assert etag == self.host_etag
            assert self.host is not None and not self.changes
            self.host = None
            self.changes = [
                {'id': CHANGE, 'action_name': 'delete-host', 'text': f'Deleted host {NAME}', 'user_id': USER},
                *self.after_delete,
            ]
            return None, None
        if (method, path) == ('POST', CHECKMK.ACTIVATE):
            assert etag == self.pending_etag()
            assert [item['id'] for item in self.changes] == [CHANGE]
            assert body == {'sites': [SITE], 'force_foreign_changes': False, 'redirect': False}
            if self.fail_post:
                raise CHECKMK.Stop('error', 'Prüfe den Start des Checkmk-Aktivierungslaufs.')
            self.activation = copy.deepcopy(self.changes)
            return {'domainType': 'activation_run', 'id': RUN}, None
        if (method, path) == ('GET', CHECKMK.ACTIVATION + RUN):
            if not self.in_progress and self.site_success:
                self.changes = []
                if self.removes_runtime:
                    self.runtime = False
            return {
                'domainType': 'activation_run',
                'id': RUN,
                'extensions': {
                    'changes': self.activation,
                    'is_running': self.in_progress,
                    'sites': [SITE],
                    'force_foreign_changes': False,
                    'status_per_site': [
                        {
                            'site': SITE,
                            'phase': 'done',
                            'state': 'success' if self.site_success else 'error',
                        }
                    ],
                },
            }, None
        raise AssertionError((method, path))

    def pending_etag(self):
        return f'"pending-{len(self.changes)}"'

    @property
    def writes(self):
        return [method for method, *_ in self.calls if method != 'GET']


@pytest.fixture
def api(monkeypatch):
    fake = FakeAPI()
    transport = Mock(return_value=fake)
    monkeypatch.setattr(CHECKMK, 'API', transport)
    return fake


def preview(variables=None):
    result = CHECKMK.plan(ROOT, HOST, HOSTVARS if variables is None else variables)
    assert USER not in json.dumps(result) and PASSWORD not in json.dumps(result)
    return result


def apply(plan, variables=None):
    result = CHECKMK.apply(ROOT, HOST, HOSTVARS if variables is None else variables, plan)
    assert USER not in json.dumps(result) and PASSWORD not in json.dumps(result)
    return result


@pytest.mark.parametrize('created_at', [1720000000.1, '2026-02-28T13:14:15+00:00'])
def test_read_only_plan_safe_activation_and_idempotence(api, created_at):
    api.host['extensions']['attributes']['meta_data']['created_at'] = created_at
    reviewed = json.loads(json.dumps(preview()))
    assert reviewed['status'] == 'ready'
    assert api.writes == []
    assert apply(reviewed)['status'] == 'removed'
    assert api.writes == ['DELETE', 'POST']
    assert apply(reviewed)['status'] == 'absent'
    assert apply(preview())['status'] == 'absent'
    assert api.writes == ['DELETE', 'POST']


@pytest.mark.parametrize('mismatch', ['id', 'folder', 'cluster', 'source', 'address', 'alias', 'site'])
def test_foreign_objects_require_manual_review(api, mismatch):
    ext = api.host['extensions']
    if mismatch == 'id':
        api.host['id'] += '-other'
    elif mismatch == 'folder':
        ext['folder'] = '/external/linux'
    elif mismatch == 'cluster':
        ext['is_cluster'] = True
    elif mismatch == 'source':
        ext['attributes']['meta_data']['created_by'] = 'another-user'
    elif mismatch == 'address':
        ext['attributes']['ipaddress'] = '192.0.2.2'
    elif mismatch == 'alias':
        ext['attributes']['alias'] = 'other'
    else:
        ext['effective_attributes']['site'] = 'another-site'
    assert preview()['status'] == 'manual'
    assert api.writes == []


def test_iso_timestamp_with_different_creator_stays_manual(api):
    api.host['extensions']['attributes']['meta_data']['created_at'] = '2026-02-28T13:14:15+00:00'
    reviewed = preview()
    assert reviewed['status'] == 'ready'
    api.host['extensions']['attributes']['meta_data']['created_by'] = 'a-different-creator'
    for result in (preview(), apply(reviewed)):
        assert result['status'] == 'manual'
        assert 'Ersteller' in result['message'] and 'API-Konto' in result['message']
        assert 'a-different-creator' not in result['message']
    assert api.writes == []


@pytest.mark.parametrize(
    'created_at',
    [
        True,
        None,
        float('nan'),
        float('inf'),
        float('-inf'),
        '1720000000',
        '2025-02-29T13:14:15+00:00',
        '2026-02-28T24:14:15+00:00',
        '2026-02-28T13:14:15',
        '2026-02-28 13:14:15+00:00',
        '2026-02-28T13:14:15+00:60',
        '2026-02-28T13:14:15+24:00',
        '2026-02-28T13:14:15+00:00\n',
    ],
)
def test_invalid_creation_time_blocks_preview_and_apply(api, created_at):
    reviewed = preview()
    api.host['extensions']['attributes']['meta_data']['created_at'] = created_at
    for result in (preview(), apply(reviewed)):
        assert result['status'] == 'manual'
        assert 'Erstellungszeitpunkt' in result['message']
    assert api.writes == []


def test_cluster_member_requires_manual_review(api):
    api.cluster = {'id': 'cluster', 'extensions': {'is_cluster': True, 'cluster_nodes': [NAME, 'other']}}
    assert preview()['status'] == 'manual'
    assert api.writes == []


def test_existing_pending_changes_never_activated_even_from_same_account(api):
    reviewed = preview()
    api.changes = [OTHER]
    assert preview()['status'] == 'manual'
    assert apply(reviewed)['status'] == 'manual'
    assert api.writes == []


@pytest.mark.parametrize(
    ('created_at', 'replacement'),
    [(1720000000.1, 1720000001.1), ('2026-02-28T13:14:15+00:00', '2026-02-28T14:14:15+01:00')],
)
def test_revision_rechecked_at_apply_and_immediately_before_delete(api, monkeypatch, created_at, replacement):
    api.host['extensions']['attributes']['meta_data']['created_at'] = created_at
    reviewed = preview()
    api.host_etag = '"replacement"'
    assert apply(reviewed)['status'] == 'manual'
    reviewed = preview()
    request = api.request

    def race(method, path, **kwargs):
        result = request(method, path, **kwargs)
        if path == CHECKMK.PENDING:
            api.host['extensions']['attributes']['meta_data']['created_at'] = replacement
        return result

    monkeypatch.setattr(api, 'request', race)
    assert apply(reviewed)['status'] == 'manual'
    assert api.writes == []


def test_pending_concurrent_change_blocks_activation_and_retry_uses_only_original_delete(api):
    reviewed = preview()
    api.after_delete = [OTHER]
    blocked = apply(reviewed)
    assert blocked['status'] == 'manual'
    assert blocked['retry']['change'] == CHANGE
    assert api.writes == ['DELETE']
    assert preview()['status'] == 'manual'
    assert apply(reviewed)['status'] == 'manual'
    api.changes.remove(OTHER)
    assert apply(dict(reviewed, retry=blocked['retry']))['status'] == 'removed'
    assert api.writes == ['DELETE', 'POST']


def test_retry_after_transport_failure_before_pending_read(api):
    reviewed = preview()
    api.fail_after_delete = True
    first = apply(reviewed)
    assert first['status'] == 'error'
    assert 'change' not in first['retry']
    api.fail_after_delete = False
    assert apply(dict(reviewed, retry=first['retry']))['status'] == 'removed'
    assert api.writes == ['DELETE', 'POST']


def test_retry_rejects_replaced_pending_delete(api):
    reviewed = preview()
    api.fail_post = True
    first = apply(reviewed)
    assert first['status'] == 'error'
    api.changes[0]['id'] = OTHER['id']
    api.fail_post = False
    assert apply(dict(reviewed, retry=first['retry']))['status'] == 'manual'
    assert api.writes == ['DELETE', 'POST']


def test_retry_after_failed_site_activation(api):
    reviewed = preview()
    api.site_success = False
    first = apply(reviewed)
    assert first['status'] == 'error'
    assert 'activation' not in first['retry']
    api.site_success = True
    assert apply(dict(reviewed, retry=first['retry']))['status'] == 'removed'
    assert api.writes == ['DELETE', 'POST', 'POST']


def test_resume_polling_without_starting_a_second_activation(api, monkeypatch):
    monkeypatch.setattr(CHECKMK, 'POLL_ATTEMPTS', 1)
    api.in_progress = True
    reviewed = preview()
    first = apply(reviewed)
    assert first['status'] == 'error'
    assert first['retry']['activation'] == RUN
    api.in_progress = False
    assert apply(dict(reviewed, retry=first['retry']))['status'] == 'removed'
    assert api.writes == ['DELETE', 'POST']


def test_successful_activation_requires_runtime_absence(api):
    api.removes_runtime = False
    result = apply(preview())
    assert result['status'] == 'error'
    assert result['retry']['activation'] == RUN


@pytest.mark.parametrize(
    ('variables', 'expected'),
    [
        ({}, 'skip'),
        (dict(HOSTVARS, features={'checkmk': False}), 'skip'),
        (dict(HOSTVARS, checkmk_exclude=True), 'skip'),
        (dict(HOSTVARS, group_names=['checkmk_inventory_hosts']), 'manual'),
        (dict(HOSTVARS, checkmk_api_password=''), 'error'),
        (dict(HOSTVARS, checkmk_server_url='http://monitor.example.invalid'), 'error'),
        (dict(HOSTVARS, checkmk_server_url=f'https://{USER}:{PASSWORD}@monitor.example.invalid'), 'error'),
        (dict(HOSTVARS, tls_validate_certs={'checkmk_agent_activation': False}), 'error'),
    ],
)
def test_no_api_with_unconfigured_or_untrusted_target(api, variables, expected):
    assert preview(variables)['status'] == expected
    assert api.calls == []


def test_api_network_errors_do_not_leak_credentials(monkeypatch):
    opener = Mock()
    opener.open.side_effect = urllib.error.URLError(PASSWORD)
    build = Mock(return_value=opener)
    monkeypatch.setattr(CHECKMK.urllib.request, 'build_opener', build)
    result = preview()
    assert result['status'] == 'error'
    redirect, handler = build.call_args.args
    assert redirect.redirect_request(None, None, 303, None, {}, 'https://foreign.invalid') is None
    assert handler._context.verify_mode == ssl.CERT_REQUIRED and handler._context.check_hostname
    request = opener.open.call_args.args[0]
    assert request.get_method() == 'GET'
    assert request.get_header('Authorization') == f'Bearer {USER} {PASSWORD}'


def test_non_checkmk_404_is_an_error(monkeypatch):
    opener = Mock()
    opener.open.side_effect = urllib.error.HTTPError(
        'https://monitor.example.invalid', 404, 'Not Found', {}, io.BytesIO(PASSWORD.encode())
    )
    monkeypatch.setattr(CHECKMK.urllib.request, 'build_opener', Mock(return_value=opener))
    assert preview()['status'] == 'error'
