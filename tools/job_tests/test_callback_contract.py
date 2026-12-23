"""Callback contract used by Homelab backups: synthetic playbooks, no hosts, backups or transports."""

from contextlib import closing
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))
from job_store import Store  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which('ansible-playbook'), reason='ansible-playbook is not installed')

PLAY = """- hosts: all
  gather_facts: false
  tasks:
    - ansible.builtin.command: /usr/bin/true
      changed_when: false
    - ansible.builtin.fail:
        msg: synthetic
      when: inventory_hostname == broken | default('')
"""
# Same order as the Homelab runner: Ansible exit first, then separate proof of publication.
PART = """set -uo pipefail
source lib/control/helpers.sh
run_playbook_with_jobs play.yml "$@" || exit 1
[[ -s "$RECEIPT" ]] && exit 0
record_control_failure ansible:backup-inventory Fixture 'Kein veroeffentlichtes Archiv bestaetigt.'
exit 1
"""


@pytest.fixture
def project(tmp_path):
    for name in ('artifacts', 'tools'):
        (tmp_path / name).symlink_to(ROOT / name)
    for name in ('lib/control', 'config'):
        (tmp_path / name).mkdir(parents=True)
    shutil.copyfile(ROOT / 'lib/control/helpers.sh', tmp_path / 'lib/control/helpers.sh')
    (tmp_path / 'config/script_jobs_controller.json').write_text(json.dumps({'database': str(tmp_path / 'db')}))
    (tmp_path / 'play.yml').write_text(PLAY)
    (tmp_path / 'inventory').write_text(
        f'[all:vars]\nansible_python_interpreter={sys.executable}\n'
        '[local]\none ansible_connection=local\ntwo ansible_connection=local\n'
        '[down]\ngone ansible_connection=ssh ansible_host=127.0.0.1 ansible_port=1\n'
        '[empty]\n'
    )
    return tmp_path


def run(project, *args, parent_run=None):
    env = {
        key: value for key, value in os.environ.items() if not key.startswith(('ANSIBLE_', 'SCRIPT_JOBS_', 'HM_JOB_'))
    }
    env.update(
        LC_ALL='en_US.UTF-8' if sys.platform == 'darwin' else 'C.UTF-8',
        CONTROL_PROJECT_ROOT=str(project),
        RECEIPT=str(project / 'receipt'),
        ANSIBLE_INVENTORY=str(project / 'inventory'),
        ANSIBLE_LOCAL_TEMP=str(project / 'tmp'),
        ANSIBLE_REMOTE_TEMP=str(project / 'tmp'),
        ANSIBLE_SSH_RETRIES='0',
    )
    if parent_run:
        env['HM_JOB_RUN_ID'] = parent_run
    return subprocess.run(['bash', '-c', PART, 'part', *args], cwd=project, env=env, capture_output=True, text=True)


def results(project):
    with closing(Store(project / 'db')) as store:
        rows = {}
        for row in store.runs():
            assert row['category'] == 'ansible'
            items = {item['item_id']: item['status'] for item in store.details(row['run_id'])[0]['items']}
            rows[row['job']] = (row['status'], items)
        report = store.report(reserve=False)
        return rows, report['body'] if report else ''


def test_published_backup_is_healthy(project):
    (project / 'receipt').write_text('published\n')
    result = run(project, '--limit', 'local')
    assert result.returncode == 0, result.stdout + result.stderr
    assert results(project)[0] == {'ansible:play.yml': ('success', {'one': 'success', 'two': 'success'})}


def test_scheduled_wrapper_and_callback_share_one_line_with_host_error(project):
    (project / 'receipt').write_text('published\n')
    with closing(Store(project / 'db', 'fixture-controller')) as store:
        wrapper = store.begin('controller.linux-backup')
        result = run(project, '--limit', 'local', '-e', 'broken=two', parent_run=wrapper)
        assert result.returncode == 1, result.stdout + result.stderr
        store.update(wrapper, 'failed', exit_code=1)
        report = store.report(reserve=False)
        assert 'Fixture-controller Linux-Host-Backup ❌' in report['body']
        assert 'two: Ansible tasks failed' in report['body']
        assert 'Ansible Play ❌' not in report['body']
        assert len(store.runs()) == 2


def test_missing_publication_stays_visible_after_callback_success(project):
    result = run(project, '--limit', 'local')
    assert result.returncode == 1, result.stdout + result.stderr
    rows, body = results(project)
    assert rows['ansible:play.yml'][0] == 'success'
    assert rows['ansible:backup-inventory'] == ('failed', {'Fixture': 'failed'})
    assert '❌' in body and 'Kein veroeffentlichtes Archiv' in body


@pytest.mark.parametrize(
    ('arguments', 'expected'),
    [
        (('--limit', 'local', '-e', 'broken=two'), {'one': 'success', 'two': 'failed'}),
        (('--limit', 'one,gone'), {'one': 'success', 'gone': 'failed'}),
    ],
)
def test_partial_failures_and_unreachable_hosts_are_unhealthy(project, arguments, expected):
    (project / 'receipt').write_text('published\n')
    result = run(project, *arguments)
    assert result.returncode == 1, result.stdout + result.stderr
    assert results(project)[0] == {'ansible:play.yml': ('failed', expected)}


def test_empty_selection_is_never_healthy(project):
    (project / 'play.yml').write_text(PLAY.replace('hosts: all', 'hosts: empty'))
    (project / 'receipt').write_text('published\n')
    run(project)
    assert results(project)[0] == {'ansible:play.yml': ('failed', {})}


def test_preview_records_nothing(project):
    (project / 'receipt').write_text('published\n')
    result = run(project, '--limit', 'local', '--check')
    assert result.returncode == 0, result.stdout + result.stderr
    assert results(project) == ({}, '')
