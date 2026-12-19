"""Persist controller-side GPO ownership by canonical domain and profile."""

import argparse
import fcntl
import json
import os
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from uuid import UUID


def update(root, scope, rows=None):
    if rows is None and not root.exists() and not root.is_symlink():
        return {}
    if rows is not None:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
        raise ValueError('The controller GPO receipt directory is not private.')
    path = root / f'{scope}.json'
    lock = os.open(root / f'{scope}.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    with os.fdopen(lock, 'rb') as guard:
        fcntl.flock(guard, fcntl.LOCK_EX)
        if path.exists() or path.is_symlink():
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
            with os.fdopen(fd, encoding='utf-8') as receipt:
                info = os.fstat(receipt.fileno())
                if info.st_uid != os.getuid() or info.st_mode & 0o077:
                    raise ValueError('A GPO receipt is not private.')
                data = json.load(receipt)
            if not isinstance(data, dict):
                raise ValueError('Invalid controller GPO receipts.')
        else:
            data = {}
        if rows is None:
            return data
        previous = json.dumps(data, sort_keys=True)
        for row in rows:
            domain, profile = row['domain'].lower(), row['profile']
            if not re.fullmatch(r'[a-z0-9][a-z0-9.-]{0,252}', domain) or not re.fullmatch(
                r'[a-z][a-z0-9_-]{0,63}', profile
            ):
                raise ValueError('Invalid GPO receipt domain or profile.')
            guid = str(UUID(row['guid']))
            entries = data.setdefault(domain, {})
            if profile in entries and entries[profile] != guid:
                raise ValueError('Refusing to replace an existing GPO ownership receipt.')
            if any(other != profile and value == guid for other, value in entries.items()):
                raise ValueError('The GPO GUID has an ownership receipt for another profile.')
            entries[profile] = guid
        if json.dumps(data, sort_keys=True) == previous:
            return False
        with NamedTemporaryFile(mode='w', dir=root, encoding='utf-8', delete=False) as receipt:
            temporary = Path(receipt.name)
            try:
                json.dump(data, receipt, sort_keys=True)
                receipt.write('\n')
                receipt.flush()
                os.fsync(receipt.fileno())
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scope', choices=('windows_gpo', 'winrm_https_gpo'))
    parser.add_argument('action', choices=('read', 'save'))
    args = parser.parse_args()
    os.umask(0o077)
    root = Path.home() / '.local/state/ansible-allgm/gpo'
    try:
        if args.action == 'save':
            result = update(root, args.scope, json.load(sys.stdin))
        else:
            result = {'current': update(root, args.scope), 'previous': update(root, args.scope + '.legacy')}
        print(json.dumps(result))
    except (OSError, ValueError, TypeError, KeyError):
        parser.exit(1, 'The controller could not read or save the GPO ownership receipts.\n')


if __name__ == '__main__':
    main()
