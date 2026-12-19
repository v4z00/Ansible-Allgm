"""Provision and rotate the controller's public release verification policy."""

from contextlib import contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import release_trust as trust


CHANNELS = ('stable', 'staging')
KEYGEN = '/usr/bin/ssh-keygen'
PUBLISHERS = Path(__file__).with_name('release-publishers')
PUBLIC = re.compile(rb'(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp(?:256|384|521)) ([A-Za-z0-9+/]+={0,2})')


def public_key(path):
    raw = path.read_bytes()
    fields = raw.strip().split(maxsplit=2)
    if len(raw) > 16384 or len(raw.splitlines()) != 1 or len(fields) < 2:
        raise ValueError('Expected exactly one public SSH release key.')
    key = b' '.join(fields[:2])
    if not PUBLIC.fullmatch(key):
        raise ValueError('Expected a supported public SSH release key.')
    check = subprocess.run(  # noqa: S603 - Fixed OpenSSH tool for public key fingerprinting.
        [KEYGEN, '-lf', '-'],
        input=key + b'\n',
        capture_output=True,
        check=True,
    )
    match = re.search(rb'\bSHA256:[A-Za-z0-9+/]+', check.stdout)
    if not match:
        raise ValueError('The public key fingerprint could not be calculated.')
    return key, match[0].decode('ascii')


def confirm(message):
    if not sys.stdin.isatty():
        raise ValueError('Release publisher trust requires one interactive fingerprint confirmation.')
    print(message, file=sys.stderr)
    return input('Compare the fingerprints with the authorized release publisher. Type yes to confirm: ') == 'yes'


@contextmanager
def policy_lock(directory):
    fd = os.open(directory / 'provision.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'rb') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        yield


def write_policy(directory, data, files):
    """Validate all channel rules, then switch the policy file atomically."""
    data = {**data, 'modules': {name: dict(module) for name, module in data['modules'].items()}}
    with tempfile.TemporaryDirectory(dir=directory) as work:
        staged = Path(work)
        for module in data['modules'].values():
            for channel in CHANNELS:
                if channel not in module:
                    continue
                rule = dict(module[channel])
                for field in ('allowed_signers', 'revoked'):
                    content = files[rule[field]]
                    filename = 'release-' + hashlib.sha256(content).hexdigest()
                    (staged / filename).write_bytes(content)
                    (staged / filename).chmod(0o600)
                    rule[field] = filename
                module[channel] = rule
        trust.write_json(staged / 'policy.json', data)
        candidate = trust.Policy(staged)
        for name, module in data['modules'].items():
            candidate.source(name)
            for channel in CHANNELS:
                if channel in module:
                    candidate.rule(name, module['url'], channel)
        for path in staged.glob('release-*'):
            destination = directory / path.name
            if destination.exists() or destination.is_symlink():
                if trust.read_protected(destination, 1024 * 1024) != path.read_bytes():
                    raise ValueError('Existing release policy file has different content.')
            else:
                os.replace(path, destination)
        trust.write_json(directory / 'policy.json', data)
    return trust.Policy(directory)


def files_for(data, read):
    names = {
        rule[field]
        for module in data['modules'].values()
        for channel in CHANNELS
        if (rule := module.get(channel))
        for field in ('allowed_signers', 'revoked')
    }
    if not all(trust.POLICY_FILE.fullmatch(name) for name in names):
        raise ValueError('Invalid release policy file name.')
    return {name: read(name) for name in names}


def first_party_rules(source):
    return {
        'url': trust.canonical_url(source['url']),
        'stable': {'minimum': f"v{source['floor']}", 'allowed_signers': 'stable', 'revoked': 'revoked'},
        'staging': {
            'minimum': f"staging/v{source['floor']}-test.1",
            'allowed_signers': 'staging',
            'revoked': 'revoked',
        },
    }


def load_or_provision(directory=trust.TRUST, *, publishers=PUBLISHERS, approve=confirm):
    directory.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    trust.secure_directory(directory.parent)
    directory.mkdir(mode=0o700, exist_ok=True)
    trust.secure_directory(directory)
    with policy_lock(directory):
        path = directory / 'policy.json'
        if path.exists() or path.is_symlink():
            return trust.Policy(directory)
        fingerprints = []
        files = {'revoked': b''}
        for channel in CHANNELS:
            key, fingerprint = public_key(publishers / f'{channel}.pub')
            files[channel] = b'ansible-controller-release namespaces="git" ' + key + b'\n'
            fingerprints.append(f'{channel}: {fingerprint}')
        # This is read from the reviewed bootstrap bundle, which may have
        # been unpacked by the operator before running the installer with sudo.
        sources = json.loads((publishers / 'sources.json').read_bytes(), object_pairs_hook=trust.unique)
        data = {
            'schema': 1,
            'generation': 1,
            'modules': {module: first_party_rules(source) for module, source in sources.items()},
        }
        if not approve('Allgm release publisher\n' + '\n'.join(fingerprints)):
            raise ValueError('Release publisher confirmation declined.')
        return write_policy(directory, data, files)


def authorize_addon(policy, module, url, channel, *, signed_catalog=None, key_path=None, approve=confirm):
    with policy_lock(policy.directory):
        return authorize_addon_locked(
            trust.Policy(policy.directory),
            module,
            url,
            channel,
            signed_catalog,
            key_path,
            approve,
        )


def authorize_addon_locked(policy, module, url, channel, signed_catalog, key_path, approve):
    url = trust.canonical_url(url)
    modules = policy.data['modules']
    if module in modules and channel in modules[module]:
        policy.rule(module, url, channel)
        return policy
    data = {**policy.data, 'generation': policy.generation + 1, 'modules': dict(modules)}
    files = files_for(policy.data, lambda name: trust.read_protected(policy.directory / name, 1024 * 1024))
    known = signed_catalog.get(module) if signed_catalog else None
    if known and trust.canonical_url(known['url']) == url and module not in modules:
        rule = first_party_rules(known)
        for kind in CHANNELS:
            for field in ('allowed_signers', 'revoked'):
                rule[kind][field] = modules['Allgm'][kind][field]
    else:
        if key_path is None or module in modules and policy.source(module) != url:
            raise ValueError('An unknown add-on publisher needs its reviewed public release key.')
        key, fingerprint = public_key(key_path)
        if not approve(f'{module} ({channel}) {url}\n{fingerprint}'):
            raise ValueError('Add-on publisher confirmation declined.')
        names = {'allowed_signers': f'new-{module}-{channel}', 'revoked': f'new-{module}-revoked'}
        files[names['allowed_signers']] = b'ansible-controller-addon namespaces="git" ' + key + b'\n'
        files[names['revoked']] = b''
        minimum = 'v0.0.0' if channel == 'stable' else 'staging/v0.0.0-test.1'
        rule = {**modules.get(module, {}), 'url': url, channel: {**names, 'minimum': minimum}}
    data['modules'][module] = rule
    return write_policy(policy.directory, data, files)


def verify_rotation(old, source, payload, channel):
    signers, revoked, _ = old.rule('Allgm', old.source('Allgm'), channel)
    signature = source / f'{channel}.sig'
    trust.read_protected(signature, 16384)
    common = ['-f', str(signers), '-s', str(signature)]
    principals = (
        subprocess.run(  # noqa: S603 - Fixed OpenSSH signature verification.
            [KEYGEN, '-Y', 'find-principals', *common],
            input=payload,
            capture_output=True,
            check=True,
        )
        .stdout.decode('ascii')
        .splitlines()
    )
    for principal in principals:
        command = [KEYGEN, '-Y', 'verify', *common, '-I', principal, '-n', 'git']
        if revoked:
            command.extend(('-r', str(revoked)))
        result = subprocess.run(command, input=payload, capture_output=True, check=False)  # noqa: S603
        if result.returncode == 0:
            return
    raise ValueError(f'The rotation is not signed by the currently authorized {channel} key.')


def rotate(old, source):
    with policy_lock(old.directory):
        return rotate_locked(trust.Policy(old.directory), source)


def rotate_locked(old, source):
    manifest_path = source / 'rotation.json'
    payload = trust.read_protected(manifest_path, 256 * 1024)
    manifest = json.loads(payload, object_pairs_hook=trust.unique)
    if manifest.get('schema') != 'ansible-controller-release-policy-v1':
        raise ValueError('Invalid release rotation manifest.')
    for channel in CHANNELS:
        verify_rotation(old, source, payload, channel)
    contents = {}
    for name, expected in manifest['files'].items():
        if not trust.POLICY_FILE.fullmatch(name):
            raise ValueError('Invalid rotation file name.')
        contents[name] = trust.read_protected(source / name, 1024 * 1024)
        if hashlib.sha256(contents[name]).hexdigest() != expected:
            raise ValueError('A rotation file does not match the previously signed manifest.')
    data = json.loads(contents['policy.json'], object_pairs_hook=trust.unique)
    if type(data['generation']) is not int or data['generation'] <= old.generation:
        raise ValueError('The rotated trust policy generation must increase.')
    return write_policy(old.directory, data, files_for(data, contents.__getitem__))
