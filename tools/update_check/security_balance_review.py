"""Emit CI review warnings for changes covered by the controller automation contract."""

import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'tools'))
import release_policy  # noqa: E402
import release_trust  # noqa: E402


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, text=True)  # noqa: S603, S607


def reviewed_paths(diff):
    path = ''
    for line in diff.splitlines():
        if line.startswith('--- a/') or line.startswith('+++ b/'):
            path = line[6:]
        if not path.startswith(('roles/', 'playbooks/', 'scripts/', 'bin/')):
            continue
        if (
            line.startswith('-')
            and not line.startswith('---')
            and re.search(
                r'^\s*[- ]*\s*(?:name:.*(?:auto|discover|derive|enroll|register)'
                r'|ansible\.builtin\.(?:get_url|include_role):)',
                line[1:],
                re.I,
            )
        ):
            yield path, 'An automatic task changed or was removed; check the previous supported workflow.'
        if (
            line.startswith('+')
            and not line.startswith('+++')
            and re.search(r'\b(?:get_url|wget|curl|urlretrieve|Invoke-WebRequest)\b', line[1:])
        ):
            yield path, 'Review this download against A0 and the existing third-party trust boundary.'


def required_fields(data):
    return {row['key'] for row in data.get('fields', []) if row.get('required') is True}


def warnings_for(changed, diff, before, after, replaces):
    for path in sorted(set(changed) & set(replaces)):
        yield path, 'The currently signed Homelab release replaces this file.'
    yield from sorted(set(reviewed_paths(diff)))
    for key in sorted(required_fields(after) - required_fields(before)):
        yield 'update_check/settings_contract.json', f'New required setting {key}; document why it cannot be derived.'


def current_homelab_replaces():
    with tempfile.TemporaryDirectory(prefix='allgm-ci-homelab-') as name:
        root = Path(name)
        policy = release_policy.load_or_provision(root / 'trust', approve=lambda _: True)
        objects = root / 'homelab'
        release = release_trust.fetch_release(
            policy,
            'Homelab',
            policy.source('Homelab'),
            'stable',
            objects,
            controller=root,
            checkout=False,
            fetch_objects=True,
        )
        result = release_trust.Git(root).run('show', f'{release.commit}:controller-overlay.json', cwd=objects)
        if result.returncode or len(result.stdout) > 256 * 1024:
            raise ValueError('Missing or oversized Homelab overlay descriptor.')
        descriptor = json.loads(result.stdout, object_pairs_hook=release_trust.unique)
        if descriptor['profile'] != 'Homelab' or not isinstance(descriptor['replaces'], list):
            raise ValueError('Invalid Homelab overlay descriptor.')
        print(f'Verified Homelab {release.tag} ({release.commit}) for replacement-path review.')
        return descriptor['replaces']


def warn(message, path=None):
    file = f' file={path}' if path else ''
    print(f'::warning{file}::{message.replace("%", "%25").replace(chr(10), "%0A").replace(chr(13), "%0D")}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--offline', action='store_true')
    parser.add_argument('--base')
    args = parser.parse_args()
    before = args.base
    if not before and (event := os.environ.get('GITHUB_EVENT_PATH')):
        request = json.loads(Path(event).read_text())
        before = request.get('before') or request.get('pull_request', {}).get('base', {}).get('sha')
    if not before or not re.fullmatch(r'[0-9a-f]{40}', before) or not before.strip('0'):
        before = git('rev-parse', 'HEAD^').strip()
    try:
        changed = git('diff', '--name-only', before, 'HEAD', '--').splitlines()
    except subprocess.CalledProcessError:
        warn('Cannot compare the automation contract: the previous commit is not available.')
        return
    replaces = []
    if not args.offline:
        os.umask(0o077)
        try:
            replaces = current_homelab_replaces()
        except release_trust.ReleaseError as error:
            warn(f'Could not verify the current Homelab release for replacement-path review ({error.code}).')
        except (OSError, KeyError, ValueError, subprocess.SubprocessError):
            warn('Could not read the verified Homelab overlay descriptor or its trust policy.')
    old_contract = json.loads(git('show', f'{before}:update_check/settings_contract.json'))
    new_contract = json.loads((ROOT / 'update_check/settings_contract.json').read_text())
    diff = git('diff', '--no-ext-diff', '--unified=0', before, 'HEAD', '--')
    for path, message in warnings_for(changed, diff, old_contract, new_contract, replaces):
        warn(message, path)


if __name__ == '__main__':
    main()
