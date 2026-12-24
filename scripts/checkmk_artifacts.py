"""Resolve Checkmk artifacts against explicit pins or the installed site's files."""

import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from trusted_source import audit, cache_path, locked_cache, matches, ssh_command

ROOT = Path(__file__).resolve().parents[1]
DEB = 'check-mk-agent.deb'
MSI = 'check_mk_agent.msi'
NAME = r'[A-Za-z0-9][A-Za-z0-9_.-]*'
PIN = r'[0-9a-f]{64}'
DEB_ARM = 'check-mk-agent-arm64.deb'
DEB_NAME = rf'check-mk-agent_{NAME}-1_{{arch}}\.deb'
PLUGIN_GROUPS = ('base', 'docker', 'smart', 'cups', 'webserver', 'database')


class ArtifactError(ValueError):
    def __init__(self, message, code=45):
        super().__init__(message)
        self.code = code


# Arguments and output are validated on the controller. Read from the installed
# site's filesystem, never from the web endpoint used for the package download.
SITE_MANIFEST = r"""
set -euo pipefail
export LC_ALL=C
site=$1
shift
cd -- "/omd/sites/$site/share/check_mk/agents"
for path; do
    if [[ $path == check-mk-agent.deb || $path == check-mk-agent-arm64.deb ]]; then
        shopt -s nullglob
        candidates=(check-mk-agent_*-1_all.deb)
        if [[ $path == check-mk-agent-arm64.deb ]]; then
            arm_packages=(check-mk-agent_*-1_arm64.deb)
            if [[ ${#arm_packages[@]} -gt 0 ]]; then
                candidates=("${arm_packages[@]}")
            fi
        fi
        if [[ ${#candidates[@]} != 1 ]]; then
            echo 'Expected exactly one versioned Checkmk Debian package for the selected architecture.' >&2
            exit 1
        fi
        path=${candidates[0]}
    fi
    if [[ ! -f $path || ! -s $path ]]; then
        printf 'Missing or empty Checkmk artifact: %s\n' "$path" >&2
        exit 1
    fi
    digest=$(sha256sum < "$path")
    printf '%s %s\n' "${digest%% *}" "$path"
done
"""


def valid(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def plugin_names(names, pattern):
    if not isinstance(names, list) or not all(valid(name, pattern) for name in names):
        raise ValueError('Checkmk plugins must be a list of supported filenames.')
    if len(set(names)) != len(names):
        raise ValueError('Repeated Checkmk plugin filenames.')
    return names


def selected_artifacts(settings, platform):
    artifacts = {}
    if platform != 'windows':
        pins = settings.get('checkmk_artifact_sha256', {})
        automatic = site_destination(settings) and DEB not in pins
        version = '' if automatic else settings.get('checkmk_agent_version', '')
        if version != '' and not valid(version, NAME):
            raise ValueError('checkmk_agent_version must be an exact package version or empty.')
        if version:
            artifacts[DEB] = f'check-mk-agent_{version}-1_all.deb'
        else:
            artifacts[DEB] = DEB_ARM if automatic and settings.get('checkmk_agent_deb_arch') == 'arm64' else DEB
        for name in plugin_names(settings.get('checkmk_linux_plugins', []), NAME):
            artifacts[f'plugins/{name}'] = f'plugins/{name}'
    if platform != 'linux':
        artifacts[MSI] = f'windows/{MSI}'
        for name in plugin_names(settings.get('checkmk_windows_plugins', []), rf'{NAME}\.(ps1|exe|cmd|bat|vbs)'):
            artifacts[f'windows/plugins/{name}'] = f'windows/plugins/{name}'
    return artifacts


def site_destination(settings):
    explicit = settings.get('checkmk_artifact_ssh')
    if explicit:
        return explicit
    server = settings.get('checkmk_server', '')
    if not isinstance(server, str):
        return None
    try:
        return str(ipaddress.ip_address(server))
    except ValueError:
        pass
    match = re.fullmatch(r'(\[[0-9a-fA-F:]+\]|[0-9.]+)(?::([0-9]{1,5}))?', server)
    if not match or match[2] and not 1 <= int(match[2]) <= 65535:
        return None
    try:
        return str(ipaddress.ip_address(match[1].strip('[]')))
    except ValueError:
        return None


def site_command(settings, arguments):
    destination = site_destination(settings)
    if not destination:
        raise ValueError('Set checkmk_artifact_ssh or use a literal Receiver IP with a preverified SSH host key.')
    site = settings.get('checkmk_site')
    if not valid(site, NAME):
        raise ValueError('Set checkmk_site to the installed Checkmk site name.')
    mode = settings.get('checkmk_backup_mode', 'docker')
    if mode not in ('docker', 'native'):
        raise ValueError('checkmk_backup_mode must be docker or native.')
    remote = arguments
    if mode == 'docker':
        container = settings.get('checkmk_container_name')
        if not valid(container, NAME):
            raise ValueError('Set checkmk_container_name for the Docker checksum source.')
        remote = ['docker', 'exec', '-i', container, *remote]
    return ssh_command(destination, remote, config=settings.get('checkmk_artifact_ssh_config'))


def site_manifest(settings, sources):
    command = site_command(settings, ['bash', '-s', '--', settings.get('checkmk_site') or '', *sources.values()])
    result = subprocess.run(  # noqa: S603 - Fixed SSH client, validated and quoted remote arguments.
        command, input=SITE_MANIFEST, capture_output=True, text=True, timeout=120, check=False
    )
    if result.returncode:
        if 'Host key verification failed' in result.stderr or 'REMOTE HOST IDENTIFICATION HAS CHANGED' in result.stderr:
            raise ArtifactError('Host key verification failed on the Checkmk SSH source.', 41)
        if 'Expected exactly one versioned Checkmk Debian package' in result.stderr:
            raise ArtifactError('Expected exactly one versioned Checkmk Debian package for the selected architecture.')
        if 'Missing or empty Checkmk artifact' in result.stderr:
            raise ArtifactError('The Checkmk source artifact is missing or empty.')
        raise ArtifactError('The Checkmk SSH source is unreachable or could not read its artifacts.', 42)
    lines = result.stdout.splitlines()
    if len(lines) != len(sources):
        raise ValueError('Incomplete or unexpected Checkmk SSH checksum manifest.')
    manifest = {}
    for (name, requested), line in zip(sources.items(), lines, strict=True):
        digest, _, source = line.partition(' ')
        if requested in (DEB, DEB_ARM):
            arch = '(?:all|arm64)' if requested == DEB_ARM else 'all'
            correct_source = valid(source, DEB_NAME.format(arch=arch))
        else:
            correct_source = source == requested
        if not valid(digest, PIN) or not correct_source:
            raise ValueError(f'Invalid Checkmk SSH checksum entry for {name}.')
        manifest[name] = (source, digest)
    return manifest


def download_base(settings):
    base = settings.get('checkmk_download_base_url', '')
    if not base:
        server = settings.get('checkmk_server_url', '')
        site = settings.get('checkmk_site')
        if isinstance(server, str) and server and valid(site, NAME):
            base = f'{server.rstrip("/")}/{site}/check_mk/agents'
    if not isinstance(base, str):
        raise ValueError('checkmk_download_base_url must be an HTTPS URL.')
    base = base.rstrip('/')
    url = urlsplit(base)
    if (
        url.scheme != 'https'
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
        or re.search(r'[\s\\]', base)
    ):
        raise ValueError('Checkmk downloads need an HTTPS URL without credentials, query or fragment.')
    tls = settings.get('tls_validate_certs', {})
    default_verify = settings.get('tls_validate_certs_default', True)
    keys = ('checkmk_agent_download', 'checkmk_plugin_download')
    if not isinstance(tls, dict) or os.environ.get('CHECKMK_DOWNLOAD_INSECURE', '0') != '0':
        raise ValueError('Configure Checkmk download TLS verification in the task settings.')
    verify = tuple(tls.get(key, default_verify) for key in keys)
    if not all(type(value) is bool for value in verify):
        raise ValueError('Checkmk download TLS verification settings must be booleans.')
    return base, verify


def fetch(base, source, path, verify):
    result = subprocess.run(  # noqa: S603 - Fixed curl options and validated HTTPS URL and filename.
        [  # noqa: S607 - Use the controller's curl from PATH.
            'curl',
            '--disable',
            '--fail',
            '--location',
            '--silent',
            '--show-error',
            '--globoff',
            *([] if verify else ['--insecure']),
            '--proto',
            '=https',
            '--proto-redir',
            '=https',
            '--connect-timeout',
            '15',
            '--max-time',
            '180',
            '--output',
            str(path),
            '--url',
            f'{base}/{source}',
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        if result.returncode in (51, 60, 77):
            raise ArtifactError(f'Checkmk HTTPS certificate verification failed for {source}.', 43)
        raise ArtifactError(f'Checkmk HTTPS download failed for {source}.', 42)


def resolve(settings, platform, root, local=None, preview=False):
    pins = settings.get('checkmk_artifact_sha256', {})
    if not isinstance(pins, dict):
        raise ValueError('checkmk_artifact_sha256 must be a mapping.')
    artifacts = selected_artifacts(settings, platform)
    for name in artifacts.keys() & pins.keys():
        if not valid(pins[name], PIN):
            raise ValueError(f'Invalid independently trusted SHA-256 in checkmk_artifact_sha256 for {name}.')
    pins = {name: pins[name] for name in artifacts if name in pins}

    cli = local is None
    destination = root / 'artifacts/checkmk'
    local = {name: str(destination / name) for name in artifacts} if cli else local
    existing = {}
    for name, pin in pins.items():
        path = root / local[name]
        if matches(path, pin):
            existing[name] = path
        elif not cli and os.path.lexists(path):
            raise ArtifactError(f'Checkmk artifact checksum mismatch: {name}.', 47)
    needed = {
        name: source
        for name, source in artifacts.items()
        if name not in pins or (source == DEB and name not in existing)
    }
    if needed and not site_destination(settings):
        missing = next(iter(needed))
        raise ValueError(f'Set checkmk_artifact_ssh or configure the trusted pin and package version for {missing}.')
    for name, (source, digest) in (site_manifest(settings, needed) if needed else {}).items():
        if name in pins and pins[name] != digest:
            raise ArtifactError(f'Installed Checkmk site package does not match the explicit SHA-256 for {name}.', 47)
        pins[name] = digest
        artifacts[name] = source

    # Every downloaded byte must still match an independently obtained pin.
    # A role with verified local files needs no download endpoint.
    if cli or set(existing) != set(artifacts):
        base, (verify_agent, verify_plugin) = download_base(settings)
    if preview:
        return {'paths': {key: str(path) for key, path in existing.items()}, 'pins': pins}

    with locked_cache(root) as cache, TemporaryDirectory(prefix='prepare-', dir=cache) as workspace:
        staging = Path(workspace)
        paths = {name: cache_path(cache, pins[name], f'checkmk/{name}') for name in artifacts}
        pending = {}
        for name, source in artifacts.items():
            if matches(paths[name], pins[name]):
                continue
            staged = staging / name
            staged.parent.mkdir(parents=True, exist_ok=True)
            if name in existing:
                shutil.copyfile(existing[name], staged)
            else:
                fetch(base, source, staged, verify_plugin if '/plugins/' in f'/{name}' else verify_agent)
            if not matches(staged, pins[name]):
                raise ArtifactError(f'Checkmk artifact checksum mismatch: {name}', 47)
            staged.chmod(0o700 if name.startswith('plugins/') else 0o600)
            pending[name] = staged
        for name, staged in pending.items():
            paths[name].parent.mkdir(parents=True, exist_ok=True)
            staged.replace(paths[name])
        for name, source in artifacts.items():
            version = None
            if name == DEB and (versioned := re.fullmatch(rf'check-mk-agent_({NAME})-1_(?:all|arm64)\.deb', source)):
                version = versioned[1]
            audit(cache, 'checkmk-ssh' if name in needed else 'checkmk-pin', f'checkmk/{name}', version, pins[name])
        if cli:
            for name, path in paths.items():
                target = destination / name
                if matches(target, pins[name]):
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                staged = staging / name
                staged.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, staged)
                staged.chmod(0o755 if name.startswith('plugins/') else 0o600)
                staged.replace(target)
    return {'paths': {key: str(path) for key, path in paths.items()}, 'pins': pins}


def cli_settings(platform):
    import yaml

    settings = yaml.safe_load(Path('group_vars/all/settings.yml').read_text(encoding='utf-8'))
    if not isinstance(settings, dict):
        raise ValueError('group_vars/all/settings.yml must be a YAML mapping.')
    if site_destination(settings) and platform != 'windows':
        defaults = yaml.safe_load(Path('roles/checkmk_agent/defaults/main.yml').read_text(encoding='utf-8'))
        names = plugin_names(settings.get('checkmk_linux_plugins', []), NAME)
        for group in PLUGIN_GROUPS:
            flag = 'checkmk_enable_base_plugins' if group == 'base' else f'checkmk_enable_{group}'
            enabled = settings.get(flag, group == 'base')
            if not isinstance(enabled, bool):
                raise ValueError(f'{flag} must be a YAML boolean.')
            if enabled:
                key = 'checkmk_linux_base_plugins' if group == 'base' else f'checkmk_{group}_plugins'
                names += [item['name'] for item in settings.get(key, defaults[key])]
        settings['checkmk_linux_plugins'] = list(dict.fromkeys(names))
    return settings


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--platform', choices=('linux', 'windows', 'all'), default='linux')
    parser.add_argument('--role-input', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--preview', action='store_true', help=argparse.SUPPRESS)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.role_input:
            request = json.load(sys.stdin)
            result = resolve(request['settings'], args.platform, ROOT, request['paths'], args.preview)
            print(json.dumps(result))
        else:
            resolve(cli_settings(args.platform), args.platform, ROOT)
            print(f'Verified Checkmk artifacts saved under {ROOT / "artifacts/checkmk"}.')
    except ArtifactError as exc:
        parser.exit(exc.code, f'{exc}\n')
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        parser.exit(1, f'{exc}\n')


if __name__ == '__main__':
    main()
