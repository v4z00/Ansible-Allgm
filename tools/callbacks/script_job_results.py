"""Opt-in aggregate Ansible results. Never persist task arguments or hostvars."""

import os
import sys
import time
from pathlib import Path

from ansible import context
from ansible.plugins.callback import CallbackBase


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'artifacts/script-library/lib/python'))


class CallbackModule(CallbackBase):
    CALLBACK_VERSION = 2.0
    CALLBACK_TYPE = 'aggregate'
    CALLBACK_NAME = 'script_job_results'
    CALLBACK_NEEDS_ENABLED = True

    def __init__(self):
        super().__init__()
        self.store = None
        self.run = None
        self.failures = {}

    def v2_runner_on_failed(self, result, ignore_errors=False):
        task = result._task
        if (
            ignore_errors
            or task.name != 'Report collected Allgm operation failures'
            or task._role is None
            or task._role.get_name() != 'operation_results'
        ):
            return
        # This task's input is exclusively the sanitized operation result contract.
        host = result._host.get_name()
        message = result._result.get('msg')
        if not isinstance(message, str) or not message:
            return
        self.failures[host] = message
        if notice := os.environ.get('ALLGM_OPERATION_NOTICE_FILE'):
            with open(notice, 'a', encoding='utf-8') as output:
                print(f'{host}: {message}', file=output)

    def v2_playbook_on_start(self, playbook):
        if os.environ.get('SCRIPT_JOBS_CALLBACK') != '1' or context.CLIARGS.get('check'):
            return
        path = Path(playbook._file_name).resolve()
        if path in {ROOT / 'playbooks/scripts/summary_jobs.yml', ROOT / 'playbooks/scripts/show_status.yml'}:
            return

        from job_store import Store

        self.store = Store(os.environ.get('SCRIPT_JOBS_CONTROLLER_DB', '/var/lib/script-jobs/controller.sqlite3'))
        self.started = time.monotonic()
        self.run = self.store.begin('ansible:' + path.name, 'ansible', parent_run=os.environ.get('HM_JOB_RUN_ID'))

    def v2_playbook_on_stats(self, stats):
        if not self.store:
            return

        try:
            statuses = set()
            for host in stats.processed:
                state = stats.summarize(host)
                if state.get('unreachable', 0):
                    status, message = 'failed', 'Unreachable'
                elif state.get('failures', 0):
                    status, message = 'failed', self.failures.get(host, 'Ansible tasks failed')
                elif state.get('ok', 0):
                    status, message = 'success', 'Ansible host result'
                else:
                    status, message = 'skipped', 'No Ansible tasks executed'
                statuses.add(status)
                self.store.update(self.run, status, message, item=host)

            if not statuses:
                status, message = 'failed', 'No Ansible hosts processed'
            elif 'failed' in statuses:
                status, message = 'failed', 'Ansible playbook failed'
            elif 'success' in statuses:
                status, message = 'success', 'Ansible playbook completed'
            else:
                status, message = 'skipped', 'No Ansible tasks executed'
            self.store.update(
                self.run,
                status,
                message,
                exit_code=int(status == 'failed'),
                duration_seconds=time.monotonic() - self.started,
            )
        finally:
            self.store.close()
            self.store = None
