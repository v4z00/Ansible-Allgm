"""Refresh release metadata from staged code bytes before sealing the Git package."""

import argparse
from functools import cache
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys


HERE = 'update_check/'
CATALOG_REFERENCES = 'descriptions/reference/'
FENCE = re.compile(r'^(```json\s*\n)(\{.*?\})(\n```)', re.M | re.S)
NEW_COMPONENT_FILES = {
    'controller_basis': (
        'scripts/addon_extensions.py',
        'tools/update_check/security_balance_review.py',
        'tools/release_policy.py',
        'tools/release-publishers/sources.json',
        'tools/release-publishers/stable.pub',
        'tools/release-publishers/staging.pub',
        'scripts/trusted_source.py',
        'descriptions/configurations/group_vars__all__host_credentials.example.md',
        'descriptions/configurations/group_vars__all__settings.md',
        CATALOG_REFERENCES + 'access/credentials.example.yml',
        CATALOG_REFERENCES + 'first_run/access.yml.example',
        CATALOG_REFERENCES + 'settings/all_settings.example.yml',
        CATALOG_REFERENCES + 'settings/controller_paths.example.yml',
        'roles/security_ssh/files/ssh_guard.py',
        'roles/security_ssh/templates/ansible-ssh-rollback.service.j2',
        'roles/security_ssh/templates/ansible-ssh-rollback.timer.j2',
        'roles/security_ssh/vars/main.yml',
        'bin/control.d/notify-test.json',
        'bin/control.d/notify-test.sh',
        'playbooks/windows/read_hyperv_inventory.yml',
        'scripts/control_notify.py',
        'scripts/hyperv_inventory.py',
        'scripts/controller_local_settings.py',
        'lib/ansible_plugins/vars/controller_local_settings.py',
        'bin/control.d/docker-networks-import.json',
        'bin/control.d/docker-networks-import.sh',
        'playbooks/docker/import_networks.yml',
        'playbooks/docker/tasks/load_network_imports.yml',
        'playbooks/docker/tasks/check_network_imports.yml',
        'scripts/docker_network_import.py',
        'scripts/docker_network_inventory.py',
        'bin/control.d/host-participation.json',
        'bin/control.d/host-participation.sh',
        'descriptions/commands/host-participation.md',
        'scripts/host_participation.py',
        'scripts/health_report_state.py',
        'scripts/health_reports.py',
        'bin/control.d/host-retire.json',
        'bin/control.d/host-retire.sh',
        'descriptions/commands/host-retire.md',
        'scripts/host_retire.py',
        'scripts/host_retire_files.py',
        'scripts/host_retire_state.py',
        'tools/job_tests/test_host_retire.py',
    ),
    'host_updates': (
        'bin/control.d/update-report.json',
        'bin/control.d/update-report.sh',
        'descriptions/commands/update-report.md',
        'playbooks/update_report_collect/files/update_report_linux.py',
        'playbooks/update_report_collect/files/update_report_windows.ps1',
        'playbooks/update_report_collect/read.yml',
        'playbooks/update_report_collect/save.yml',
        'scripts/update_report.py',
        'tools/job_tests/test_update_report.py',
    ),
    'tls_tasks': (
        'bin/control.d/certificate-report.json',
        'bin/control.d/certificate-report.sh',
        'descriptions/commands/certificate-report.md',
        'playbooks/pki/certificate_report_read.ps1',
        'playbooks/pki/certificate_report_read.yml',
        'playbooks/pki/tasks/install_root_ca.yml',
        'roles/postfix/tasks/configure.yml',
        'roles/postfix/tasks/verify_relay_tls.yml',
        'roles/checkmk_agent/tasks/managed.yml',
        'roles/checkmk_agent/tasks/verify_artifacts.yml',
        'roles/checkmk_agent/tasks/verify_registration.yml',
        'scripts/certificate_report.py',
        'scripts/certificate_report_probe.py',
        'scripts/retire_checkmk.py',
        'tools/job_tests/test_certificate_report.py',
        'tools/job_tests/test_retire_checkmk.py',
    ),
    'script_jobs': (
        'roles/script_jobs_checkmk/tasks/health.yml',
        'scripts/health_checkmk.py',
        'tools/job_tests/conftest.py',
        'tools/job_tests/test_health_checkmk.py',
        'tools/job_tests/test_health_reports.py',
        'roles/script_jobs/tasks/cron_apply.yml',
        'roles/script_jobs/tasks/cron_guard.yml',
        'artifacts/script-library/lib/common/send_notification.sh',
        'artifacts/script-library/lib/data/notification-channels.tsv',
        'artifacts/script-library/lib/python/notify_channels.py',
        'artifacts/script-library/lib/python/notify_config.py',
        'artifacts/script-library/lib/python/notification_delivery.py',
        'artifacts/script-library/lib/python/notify_shell.py',
    ),
    'windows_foundation': (
        'artifacts/script-library/lib/data/notification-channels.tsv',
        'artifacts/script-library/windows/lib/functions/Get-NotificationRegistry.ps1',
        'artifacts/script-library/windows/lib/functions/Get-NotificationSettings.ps1',
        'artifacts/script-library/windows/lib/functions/Send-Notification.ps1',
        'artifacts/script-library/windows/lib/functions/Invoke-SecurityAlertWorkers.ps1',
        'artifacts/script-library/windows/lib/functions/Save-NotificationOutcome.ps1',
        'artifacts/script-library/windows/lib/functions/Send-SecurityAlertDeliveries.ps1',
        'roles/winrm_https_gpo/defaults/main.yml',
        'roles/winrm_https_gpo/files/Publish-WinRMCertificateTemplate.ps1',
        'roles/winrm_https_gpo/files/Set-WinRMCertificateTemplate.ps1',
        'roles/winrm_https_gpo/files/Set-WinRMHttpsGpo.ps1',
        'roles/winrm_https_gpo/files/sysvol/Sync-WinRMHttpsListener.ps1',
        'roles/winrm_https_gpo/tasks/certificate.yml',
        'roles/winrm_https_gpo/tasks/main.yml',
        'roles/winrm_https_gpo/tasks/manage.yml',
        'roles/windows_gpo/files/Resolve-GpoOwnership.ps1',
        'roles/windows_gpo/tasks/read_receipts.yml',
        'roles/windows_gpo/tasks/save_receipts.yml',
        'roles/windows_admx/tasks/archive.yml',
        'roles/windows_admx/tasks/publish.yml',
        'scripts/gpo_receipts.py',
    ),
}


def git(*args):
    return subprocess.check_output(['/usr/bin/git', *args])  # noqa: S603 - Fixed Git executable and argument vector.


@cache
def index_blob(path):
    return git('show', ':' + path)


def stage(path, original, new):
    if original == new:
        return
    target = Path(path)
    if target.is_symlink() or target.read_bytes() != original:
        raise ValueError(f'Additional unstaged edits to {path}; stage or preserve them before sealing.')
    target.write_bytes(new)
    git('add', '--', path)
    index_blob.cache_clear()


def serialized(data):
    return json.dumps(data, ensure_ascii=False, indent=2).encode() + b'\n'


def refresh(entries, changed, prefix='', additions=(), read=index_blob):
    entries = dict(entries)
    for path in additions:
        if prefix + path in changed:
            entries.setdefault(path, '')
    for name in entries:
        path = prefix + name
        if path in changed:
            entries[name] = hashlib.sha256(read(path)).hexdigest()
    return entries


def refresh_json(path, key, changed, prefix='', additions=(), read=index_blob):
    original = index_blob(path)
    data = json.loads(original)
    if key not in data:
        return False
    updated = refresh(data[key], changed, prefix, additions, read)
    if updated == data[key]:
        return False
    data[key] = updated
    stage(path, original, serialized(data))
    return True


def refresh_description(path, changed, read):
    original = index_blob(path)
    text = original.decode()
    match = FENCE.search(text)
    if not match:
        return
    data = json.loads(match[2])
    if 'sources' not in data or 'source_hashes' not in data:
        return
    # A newly documented command may reference sources committed in an earlier change.
    missing = {source for source in data['sources'] if path in changed and not data['source_hashes'].get(source)}
    updated = refresh(data['source_hashes'], changed | missing, additions=data['sources'], read=read)
    if updated == data['source_hashes']:
        return
    data['source_hashes'] = updated
    body = serialized(data).decode().rstrip('\n')
    stage(path, original, (text[: match.start(2)] + body + text[match.end(2) :]).encode())
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, help='Sibling Allgm checkout for profile metadata')
    args = parser.parse_args()
    tracked = set(git('ls-files', '-z').decode().strip('\0').split('\0'))
    since = os.environ.get('CONTROLLER_RESEAL_FROM')
    revisions = (since,) if since else ()
    changed = set(
        git('diff', '--cached', '--diff-filter=ACMRT', '--name-only', '-z', *revisions, '--')
        .decode()
        .strip('\0')
        .split('\0')
    )
    if args.base:
        base_changed = set(
            git('-C', str(args.base), 'diff', '--diff-filter=ACMRT', '--name-only', '-z', 'origin/staging', 'HEAD')
            .decode()
            .strip('\0')
            .split('\0')
        )
        changed.update(base_changed - tracked)

    def read(path):
        if not args.base or path in tracked:
            return index_blob(path)
        return git('-C', str(args.base), 'show', 'HEAD:' + path)

    # Bind the shipped references to the public examples in the same Git index.
    # Never update either copy from the working tree or a controller.
    for path in sorted(tracked):
        if path.startswith(CATALOG_REFERENCES):
            example = 'examples/' + path.removeprefix(CATALOG_REFERENCES)
            if read(path) != read(example):
                raise ValueError(f'Catalog reference must match its staged example: {path} != {example}')

    # Refresh the metadata in dependency order. A refreshed description or catalog
    # can also be listed as a component file.
    for path in sorted(tracked):
        if path.startswith('descriptions/') and path.endswith('.md') and refresh_description(path, changed, read):
            changed.add(path)
    catalog = HERE + 'settings_catalog.json'
    if catalog in tracked and refresh_json(catalog, 'example_sources', changed, read=read):
        changed.add(catalog)
    touched = set(changed)
    for path in sorted(tracked):
        if not path.startswith(HERE + 'manifests/') or not path.endswith('.json'):
            continue
        additions = NEW_COMPONENT_FILES.get(Path(path).stem, ())
        if Path(path).stem == 'script_jobs':
            additions += tuple(name for name in sorted(tracked) if name.startswith('roles/notification_channels/'))
        if refresh_json(path, 'files', changed, additions=additions, read=read):
            touched.add(path)
    seal = HERE + 'integrity.json'
    if seal in tracked:
        refresh_json(seal, 'files', touched, prefix=HERE, read=read)


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from None
