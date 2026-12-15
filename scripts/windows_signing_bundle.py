#!/usr/bin/env python3
"""Prepare explicit code-only signing batches; verify returned bytes without keys."""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import ssl
import sys
from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.x509.oid import ExtendedKeyUsageOID


CODE_SUFFIXES = ('.ps1', '.psm1', '.psd1', '.ps1xml')
LIBRARY_LOADER = 'lib/ScriptLibrary.psm1'
LIBRARY_COMMANDS = ('bin/checkmk-jobs.ps1', 'bin/job-status.ps1', 'bin/script-jobs.ps1')
LIBRARY_DATA = ('lib/data/job-schema.sql', 'lib/data/mail-translations.json', 'lib/data/notification-channels.tsv')
LIBRARY_BLOCK = re.compile(r'(    # BEGIN LIBRARY MANIFEST\n)(.*?)(    # END LIBRARY MANIFEST\n)', re.S)
LIBRARY_ENTRY = re.compile(
    r"    '([0-9a-f]{64})  (lib/(?:functions/[A-Za-z][A-Za-z0-9-]*\.ps1|data/[a-z][a-z0-9-]*\.(?:sql|json|tsv)))'"
)
RECEIPT_SEAL = re.compile(rb"\A(?:\xef\xbb\xbf)?@\{ schema = 1; receipt_sha256 = '([0-9a-f]{64})' \}(?:\r?\n|\Z)")


def relative(value):
    if not isinstance(value, str):
        raise ValueError('Artifact path must be text')
    path = PurePosixPath(value)
    if not isinstance(value, str) or path.is_absolute() or path.as_posix() != value or not path.parts:
        raise ValueError('Explicit relative artifact path required')
    for part in path.parts:
        if part in ('.', '..') or re.search(r'[\\:*?"<>|\x00-\x1f]', part) or part.rstrip(' .') != part:
            raise ValueError('Unsafe Windows artifact path')
        # Device names and 8.3 aliases address something other than the listed file.
        if re.match(r'(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])(?:\.|\Z)', part, re.I) or re.search(r'~[0-9]', part):
            raise ValueError('Unsafe Windows artifact path')
    return value


def code_files(root):
    """Inventory explicit code without opening private JSON/YAML/configuration files."""
    root = Path(root).absolute()
    if not root.is_dir() or any(p.is_symlink() for p in (root, *root.parents)):
        raise ValueError('Regular code root required')
    entries = []
    for current, dirs, files in os.walk(root, followlinks=False):
        current = Path(current)
        for name in dirs:
            if (current / name).is_symlink():
                raise ValueError('Code directory symlink refused')
        dirs[:] = sorted(
            d
            for d in dirs
            if not d.startswith('.')
            and d.lower() not in ('config', 'private', 'secrets', 'logs', 'state', 'archive', 'old')
        )
        for name in sorted(files):
            source = current / name
            if source.suffix.lower() not in CODE_SUFFIXES:
                continue
            if source.is_symlink():
                raise ValueError('Code file symlink refused')
            path = relative(source.relative_to(root).as_posix())
            entries.append(
                {'source': str(source), 'path': path, 'sha256': hashlib.sha256(source.read_bytes()).hexdigest()}
            )
    if not entries:
        raise ValueError('No PowerShell code in selected root')
    return sorted(entries, key=lambda row: row['path'])


def library_file(library, path):
    """Locate one library file without following links below the library root."""
    source = Path(library) / ('' if path in LIBRARY_DATA else 'windows') / relative(path)
    current = source
    while current != Path(library):
        if current.is_symlink():
            raise ValueError('Library symlink refused')
        current = current.parent
    if current.is_symlink() or not source.is_file():
        raise ValueError('Regular library file required')
    return source


def library_manifest(library):
    """Read the reviewed function and data hashes pinned inside the library loader."""
    text = library_file(library, LIBRARY_LOADER).read_bytes().decode('utf-8')
    blocks = LIBRARY_BLOCK.findall(text)
    if len(blocks) != 1:
        raise ValueError('One library manifest required in the loader')
    result = {}
    for line in blocks[0][1].splitlines():
        match = LIBRARY_ENTRY.fullmatch(line)
        if not match or match[2].casefold() in {path.casefold() for path in result}:
            raise ValueError('Invalid library manifest entry')
        result[match[2]] = match[1]
    if not set(LIBRARY_DATA) <= result.keys() or len(result) == len(LIBRARY_DATA):
        raise ValueError('Incomplete library manifest')
    return result


def write_library_manifest(library):
    """Pin the current functions and shared data. Review the resulting diff before release."""
    loader = library_file(library, LIBRARY_LOADER)
    functions = sorted((Path(library) / 'windows/lib/functions').glob('*.ps1'), key=lambda item: item.name)
    paths = ['lib/functions/' + item.name for item in functions] + list(LIBRARY_DATA)
    lines = [
        f"    '{hashlib.sha256(library_file(library, path).read_bytes()).hexdigest()}  {path}'\n" for path in paths
    ]
    text, count = LIBRARY_BLOCK.subn(
        lambda match: match[1] + ''.join(lines) + match[3], loader.read_bytes().decode('utf-8')
    )
    if count != 1:
        raise ValueError('One library manifest required in the loader')
    loader.write_bytes(text.encode('utf-8'))


def source_files(library):
    """Select only manifest-listed files; unlisted or stale files never enter a deployment."""
    pinned = library_manifest(library)
    result = []
    for path in sorted([*pinned, LIBRARY_LOADER, *LIBRARY_COMMANDS]):
        source = library_file(library, path)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if pinned.get(path, digest) != digest:
            raise ValueError('Library file differs from its reviewed manifest')
        result.append({'source': str(source), 'path': path, 'sha256': digest})
    return result


def certificate_identity(path):
    if Path(path).suffix.lower() not in ('.cer', '.crt', '.pem'):
        raise ValueError('Public certificate file required; PFX is not a bundle input')
    if any(item.is_symlink() for item in (Path(path).absolute(), *Path(path).absolute().parents)):
        raise ValueError('Public certificate symlink refused')
    data = Path(path).read_bytes()
    if b'PRIVATE KEY' in data:
        raise ValueError('Only a public certificate may enter the artifact workflow')
    if b'-----BEGIN CERTIFICATE-----' in data:
        if data.count(b'-----BEGIN CERTIFICATE-----') != 1:
            raise ValueError('One publisher certificate required')
        data = ssl.PEM_cert_to_DER_cert(data.decode('ascii'))
    certificate = x509.load_der_x509_certificate(data)
    if certificate.public_bytes(serialization.Encoding.DER) != data:
        raise ValueError('Certificate contains trailing non-certificate data')
    # Thumbprint selects the exact Windows certificate, not a subject-name match.
    return hashlib.sha1(data, usedforsecurity=False).hexdigest().upper(), hashlib.sha256(data).hexdigest()


def certificate_info(path):
    thumbprint, digest = certificate_identity(path)
    data = Path(path).read_bytes()
    certificate = (
        x509.load_pem_x509_certificate(data)
        if b'-----BEGIN CERTIFICATE-----' in data
        else x509.load_der_x509_certificate(data)
    )
    try:
        code_signing = (
            ExtendedKeyUsageOID.CODE_SIGNING
            in certificate.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        )
    except x509.ExtensionNotFound:
        code_signing = False
    try:
        is_ca = certificate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    except x509.ExtensionNotFound:
        is_ca = False
    return {
        'thumbprint': thumbprint,
        'sha256': digest,
        'self_issued': certificate.subject == certificate.issuer,
        'code_signing': code_signing,
        'is_ca': is_ca,
    }


def private_directory(path):
    path = Path(path).absolute()
    if any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('Signing cache symlink refused')
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    if path.stat().st_mode & 0o077:
        raise ValueError('Signing cache requires private permissions')
    return path


def prepare(entries, certificate, cache, timestamp_server=''):
    if not isinstance(entries, list) or not entries or len(entries) > 2000:
        raise ValueError('Explicit bounded code manifest required')
    thumbprint, certificate_sha = certificate_identity(certificate)
    files = []
    seen = set()
    total = 0
    for entry in entries:
        path = relative(entry['path'])
        source = Path(entry['source']).absolute()
        if path.casefold() in seen:
            raise ValueError('Case-insensitive artifact collision')
        seen.add(path.casefold())
        if any(parent.is_symlink() for parent in (source, *source.parents)) or not source.is_file():
            raise ValueError('Regular source files required')
        if source.stat().st_size > 8 * 1024 * 1024:
            raise ValueError('Signing source file too large')
        if source.suffix.lower() not in CODE_SUFFIXES and path not in LIBRARY_DATA:
            raise ValueError('Only code and declared shared library data enter signing batches')
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        total += len(data)
        if total > 32 * 1024 * 1024:
            raise ValueError('Signing batch too large')
        if entry.get('sha256', digest) != digest:
            raise ValueError('Approved source hash changed')
        files.append({'path': path, 'sha256': digest, 'content_base64': base64.b64encode(data).decode('ascii')})
    files.sort(key=lambda value: value['path'])
    identity = {
        'schema': 1,
        'certificate_thumbprint': thumbprint,
        'certificate_sha256': certificate_sha,
        'timestamp_server': timestamp_server,
        'files': [{k: f[k] for k in ('path', 'sha256')} for f in files],
    }
    batch = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    directory = private_directory(private_directory(cache) / batch)
    signed = private_directory(directory / 'signed')
    for entry in files:
        private_directory(signed / PurePosixPath(entry['path']).parent)
    expected = directory / 'source-manifest.json'
    if expected.is_symlink():
        raise ValueError('Signing source manifest symlink refused')
    expected.write_text(json.dumps(identity, indent=2) + '\n')
    expected.chmod(0o600)
    return {**identity, 'batch_id': batch, 'files': files, 'signed_root': str(signed), 'source_manifest': str(expected)}


def verify(directory, expected):
    directory = Path(directory).absolute()
    receipt_path = directory / 'signed-manifest.json'
    seal_path = directory / 'signed-manifest.psd1'
    if receipt_path.is_symlink() or seal_path.is_symlink():
        raise ValueError('Signing receipt symlink refused')
    receipt_data = receipt_path.read_bytes()
    if seal_path.exists() or any(source['path'] == LIBRARY_LOADER for source in expected['files']):
        seal = RECEIPT_SEAL.match(seal_path.read_bytes())
        if not seal or seal[1].decode('ascii') != hashlib.sha256(receipt_data).hexdigest():
            raise ValueError('Signing receipt does not match its seal')
    receipt = json.loads(receipt_data)
    if receipt.get('schema') != 1 or receipt.get('certificate_thumbprint') != expected['certificate_thumbprint']:
        raise ValueError('Signing receipt identity mismatch')
    rows = receipt.get('files', [])
    if not isinstance(rows, list) or len(rows) != len(expected['files']):
        raise ValueError('Signing receipt file set mismatch')
    indexed = {relative(row['path']): row for row in rows}
    if len({path.casefold() for path in indexed}) != len(rows):
        raise ValueError('Duplicate signed artifact')
    for source in expected['files']:
        row = indexed.get(source['path'])
        path = directory / relative(source['path'])
        if row is None or row.get('source_sha256') != source['sha256']:
            raise ValueError('Signing source identity mismatch')
        if any(parent.is_symlink() for parent in (path, *path.parents)):
            raise ValueError('Signed artifact symlink refused')
        if hashlib.sha256(path.read_bytes()).hexdigest() != row.get('signed_sha256'):
            raise ValueError('Signed artifact transport checksum mismatch')
    # Authenticode is verified on the signer and again on the execution host.
    # This controller-side check verifies receipt/source mapping and byte transport.
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    prepare_args = sub.add_parser('prepare')
    group = prepare_args.add_mutually_exclusive_group(required=True)
    group.add_argument('--library', type=Path)
    group.add_argument('--manifest', type=Path)
    group.add_argument('--code-root', type=Path)
    prepare_args.add_argument('--certificate', type=Path, required=True)
    prepare_args.add_argument('--cache', type=Path, required=True)
    prepare_args.add_argument('--timestamp-server', default='')
    verify_args = sub.add_parser('verify')
    verify_args.add_argument('--directory', type=Path, required=True)
    verify_args.add_argument('--expected', type=Path, required=True)
    cert_args = sub.add_parser('certificate')
    cert_args.add_argument('--path', type=Path, required=True)
    inventory_args = sub.add_parser('inventory')
    inventory_args.add_argument('--code-root', type=Path, required=True)
    library_args = sub.add_parser('library-manifest')
    library_args.add_argument('--library', type=Path, required=True)
    library_args.add_argument('--write', action='store_true')
    args = parser.parse_args()
    os.umask(0o077)
    if args.command == 'prepare':
        entries = (
            source_files(args.library)
            if args.library
            else code_files(args.code_root)
            if args.code_root
            else json.loads(args.manifest.read_text())
        )
        print(json.dumps(prepare(entries, args.certificate, args.cache, args.timestamp_server)))
    elif args.command == 'verify':
        verify(args.directory, json.loads(args.expected.read_text()))
        print('{"verified":true}')
    elif args.command == 'library-manifest':
        if args.write:
            write_library_manifest(args.library)
        print(json.dumps({'files': source_files(args.library)}))
    elif args.command == 'inventory':
        print(json.dumps(code_files(args.code_root)))
    else:
        print(json.dumps(certificate_info(args.path)))
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError):
        print('Signing artifact preparation/verification failed; no key material was read.', file=sys.stderr)
        sys.exit(1)
