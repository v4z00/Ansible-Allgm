"""Checkmk 2.5 standard-Pull enrollment, executed on the trusted OMD host."""

import base64
from contextlib import ExitStack, contextmanager, suppress
import fcntl
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import ssl
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import quote
from uuid import UUID, uuid4


NAME = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,254}'
PEM = re.compile(rb'-----BEGIN CERTIFICATE-----\r?\n[\s\S]+?-----END CERTIFICATE-----')


class EnrollmentError(Exception):
    """An error safe to report without any request or response body."""

    def __init__(self, message, code=45):
        super().__init__(message)
        self.code = code


def certificate(path):
    with path.open('rb') as source:
        content = source.read(131072)
    match = PEM.search(content)
    if not match:
        raise EnrollmentError('Missing OMD certificate.')
    return match[0].decode('ascii') + '\n'


def uuid(text):
    result = str(UUID(text))
    if text != result:
        raise EnrollmentError('Invalid Checkmk agent UUID.')
    return result


def endpoint_tls(ca):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False  # Identity is verified explicitly by certificate or UUID.
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_verify_locations(cadata=ca)
    return context


def require_receiver(sock, expected):
    if sock.getpeercert(binary_form=True) != ssl.PEM_cert_to_DER_cert(expected):
        raise EnrollmentError('Agent Receiver certificate does not match the OMD site file.', 43)


class PinnedReceiver(http.client.HTTPSConnection):
    def __init__(self, port, context, expected):
        super().__init__('localhost', port, timeout=15, context=context)
        self.expected = expected

    def connect(self):
        # Use literal loopback addresses, never DNS, environment proxy settings or redirects.
        try:
            raw = socket.create_connection(('127.0.0.1', self.port), self.timeout)
        except ConnectionRefusedError:
            raw = socket.create_connection(('::1', self.port), self.timeout)
        with raw:
            self.sock = self._context.wrap_socket(raw, server_hostname='localhost')
        try:
            require_receiver(self.sock, self.expected)
        except EnrollmentError:
            self.close()
            raise


def receiver_request(site, port, ca, leaf, action, *, body=None, auth=None, identity=None):
    context = endpoint_tls(ca)
    if identity:
        context.load_cert_chain(*identity)
    conn = PinnedReceiver(port, context, leaf)
    headers = {'Accept': 'application/json'}
    if auth is not None:
        headers['Authorization'] = 'Basic ' + base64.b64encode(auth.encode()).decode('ascii')
    if body is not None:
        headers['Content-Type'] = 'application/json'
    try:
        conn.request(
            'GET' if body is None else 'POST',
            f'/{site}/agent-receiver/{action}',
            body=None if body is None else json.dumps(body),
            headers=headers,
        )
        response = conn.getresponse()
        if response.status != 200:
            raise EnrollmentError(f'Agent Receiver rejected {action.split("/")[0]} (HTTP {response.status}).')
        return json.loads(response.read(65536))
    finally:
        conn.close()


@contextmanager
def receiver_directory(site_root, *, create=False):
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    with ExitStack() as stack:

        def opened(path, *, dir_fd=None):
            fd = os.open(path, flags, dir_fd=dir_fd)
            stack.callback(os.close, fd)
            return fd

        site = opened(site_root)
        var = opened('var', dir_fd=site)
        site_info = os.fstat(site)
        site_owner = site_info.st_uid
        parent = os.fstat(var)
        if (
            parent.st_uid != site_owner
            or (site_info.st_mode | parent.st_mode) & 0o022
            or os.geteuid() not in (0, site_owner)
        ):
            raise EnrollmentError('The OMD site var directory is not privately controlled by the site.')
        if create:
            if os.geteuid() != site_owner:
                # The root-side Docker command may read an existing site path,
                # but must create it with the site account's identity.
                try:
                    os.stat('agent-receiver', dir_fd=var, follow_symlinks=False)
                except FileNotFoundError:
                    subprocess.run(  # noqa: S603 - Fixed command, numeric site identity and pinned parent.
                        [
                            '/usr/bin/setpriv',
                            f'--reuid={site_owner}',
                            f'--regid={parent.st_gid}',
                            '--clear-groups',
                            '/bin/mkdir',
                            '-m',
                            '0700',
                            '--',
                            f'/proc/self/fd/{var}/agent-receiver',
                        ],
                        pass_fds=(var,),
                        check=False,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
            else:
                with suppress(FileExistsError):
                    os.mkdir('agent-receiver', mode=0o700, dir_fd=var)
        receiver = opened('agent-receiver', dir_fd=var)
        info = os.fstat(receiver)
        if info.st_uid != site_owner or info.st_mode & 0o022:
            raise EnrollmentError('The Checkmk receiver directory has unexpected ownership or permissions.')
        yield receiver


@contextmanager
def locked(site_root, hostname, *, create_receiver=False):
    with receiver_directory(site_root, create=create_receiver) as receiver:
        with suppress(FileExistsError):
            os.mkdir('.ansible-registration', mode=0o700, dir_fd=receiver)
        directory = os.open('.ansible-registration', os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=receiver)
        try:
            info = os.fstat(directory)
            if info.st_uid != os.geteuid() or info.st_mode & 0o077:
                raise EnrollmentError('The Checkmk registration lock directory is not private.')
            fd = os.open(
                hostname.lower(), os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=directory
            )
        finally:
            os.close(directory)
    with os.fdopen(fd, 'rb') as lock:
        info = os.fstat(lock.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            raise EnrollmentError('The Checkmk registration lock file is not private.')
        deadline = time.monotonic() + 55
        while True:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise EnrollmentError('Another enrollment is holding the site/host lock.') from None
                time.sleep(0.25)
        yield


def lookup(site_root, hostname):
    directory = site_root / 'var/agent-receiver'
    lookup_dir = directory / 'uuid-lookup'
    reverse_dir = directory / 'received-outputs'
    link = lookup_dir / hostname
    try:
        forward = uuid(os.readlink(link))
    except FileNotFoundError:
        forward = None
    target_dir = (site_root / 'tmp/check_mk/data_source_cache/push-agent').resolve()
    # Checkmk puts inactive (pull) links one level below active push links.
    pull = target_dir / 'inactive' / hostname
    push = target_dir / hostname
    reverse = set()
    if reverse_dir.exists():
        for candidate in reverse_dir.iterdir():
            if candidate.is_symlink() and (target := candidate.resolve()).name.lower() == hostname.lower():
                if target not in (pull, push) or target == push:
                    raise EnrollmentError('A conflicting or non-Pull site assignment exists.', 44)
                reverse.add(uuid(candidate.name))
    if reverse != ({forward} if forward else set()):
        raise EnrollmentError('Inconsistent Checkmk host/UUID assignment.', 44)
    return forward


def receiver_port(site_root):
    conf = (site_root / 'etc/omd/site.conf').read_text(encoding='ascii')
    ports = re.findall(r'^CONFIG_AGENT_RECEIVER_PORT=[\'"]?([0-9]+)[\'"]?\s*$', conf, re.M)
    if len(ports) != 1 or not 1 <= int(ports[0]) <= 65535:
        raise EnrollmentError('Could not determine the local OMD Agent Receiver port.')
    return int(ports[0])


def verify_host_on_site(site, site_root, hostname, auth):
    conf = (site_root / 'etc/omd/site.conf').read_text(encoding='ascii')
    options = dict(re.findall(r"^CONFIG_APACHE_TCP_(ADDR|PORT)=['\"]?([^'\"\s]+)['\"]?$", conf, re.M))
    address = options.get('ADDR', '127.0.0.1').strip('[]')
    if address == 'localhost':
        address = '127.0.0.1'
    listen = ipaddress.ip_address(address)
    if listen.is_unspecified:
        address = '::1' if listen.version == 6 else '127.0.0.1'
    elif not listen.is_loopback:
        raise EnrollmentError('The SSH site does not provide a loopback-only Checkmk API.')
    port = int(options.get('PORT', '80'))
    if not 1 <= port <= 65535:
        raise EnrollmentError('Invalid port for the site-local Checkmk API.')
    conn = http.client.HTTPConnection(address, port, timeout=15)
    try:
        conn.request(
            'GET',
            f'/{site}/check_mk/api/1.0/objects/host_config/{quote(hostname)}?effective_attributes=true',
            headers={'Accept': 'application/json', 'Authorization': 'Bearer ' + auth},
        )
        response = conn.getresponse()
        if response.status != 200:
            raise EnrollmentError(f'Site-local host configuration request failed (HTTP {response.status}).')
        host = json.loads(response.read(262144))
        properties = host['extensions']
        if (
            host['id'] != hostname
            or properties['is_cluster'] is not False
            or properties['effective_attributes'].get('cmk_agent_connection', 'pull-agent') != 'pull-agent'
        ):
            raise EnrollmentError('The site-local API did not confirm the intended Standard Pull host.')
    finally:
        conn.close()


def enroll(site, site_root, hostname, request, site_ca, leaf):
    user, password = request['user'], request['password']
    if not isinstance(user, str) or not user or ':' in user or not isinstance(password, str) or not password:
        raise EnrollmentError('Invalid Checkmk registration credentials.')
    if request.get('local_api_auth'):
        verify_host_on_site(site, site_root, hostname, request['local_api_auth'])
    agent_uuid = str(uuid4())
    with TemporaryDirectory(prefix='checkmk-enroll-') as name:
        key = Path(name) / 'key.pem'
        cert = Path(name) / 'cert.pem'
        csr = subprocess.run(  # noqa: S603 - Fixed OpenSSL tool and locally generated UUID.
            [
                '/usr/bin/openssl',
                'req',
                '-new',
                '-newkey',
                'rsa:4096',
                '-nodes',
                '-subj',
                f'/CN={agent_uuid}',
                '-keyout',
                str(key),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=True,
        ).stdout
        port = receiver_port(site_root)
        # Read under the same lock as the assignment, right before the mutating request.
        if lookup(site_root, hostname) is not None:
            raise EnrollmentError('The Checkmk host already has an agent UUID. Enrollment refused.', 44)
        result = receiver_request(
            site,
            port,
            site_ca,
            leaf,
            'register_existing',
            body={'uuid': agent_uuid, 'csr': csr, 'host_name': hostname},
            auth=f'{user}:{password}',
        )
        if (
            result['connection_mode'] != 'pull-agent'
            or ssl.PEM_cert_to_DER_cert(result['root_cert']) != ssl.PEM_cert_to_DER_cert(site_ca)
            or lookup(site_root, hostname) != agent_uuid
        ):
            raise EnrollmentError('New Checkmk assignment or site CA did not match; review the site.')
        cert.write_text(result['agent_cert'], encoding='ascii')
        status = receiver_request(
            site, port, site_ca, leaf, f'registration_status_v2/{agent_uuid}', identity=(cert, key)
        )
        if status != {'status': 'Registered', 'hostname': hostname, 'connection_mode': 'pull-agent'}:
            raise EnrollmentError('Agent Receiver did not confirm the registered Pull host and UUID.')
        return {
            # The 2.5 import format uses the controller version as informational metadata.
            'agent_controller_version': request['version'],
            'connection': {
                'uuid': agent_uuid,
                'private_key': key.read_text(encoding='ascii'),
                'certificate': result['agent_cert'],
                'root_cert': site_ca,
            },
        }


def verify_pull(site_root, site, hostname, request):
    expected = uuid(request['uuid'])
    if lookup(site_root, hostname) != expected:
        raise EnrollmentError('The local Pull UUID is not assigned to the exact host on this site.', 44)
    endpoint = request['address']
    port = request['port']
    if not isinstance(endpoint, str) or not endpoint or not isinstance(port, int) or not 1 <= port <= 65535:
        raise EnrollmentError('Invalid address for the Checkmk TLS Pull probe.')
    context = endpoint_tls(certificate(site_root / 'etc/ssl/agents/ca.pem'))
    context.load_cert_chain(site_root / 'etc/ssl/sites' / f'{site}.pem')
    with socket.create_connection((endpoint, port), timeout=12) as stream:
        if stream.recv(2, socket.MSG_WAITALL) != b'16':
            raise EnrollmentError('Agent did not offer the Checkmk TLS Pull protocol.', 46)
        with context.wrap_socket(stream, server_hostname=expected) as secured:
            names = [value for rdn in secured.getpeercert()['subject'] for key, value in rdn if key == 'commonName']
            # Reading a byte also detects a deferred TLS 1.3 client-auth rejection.
            if names != [expected] or not secured.recv(1):
                raise EnrollmentError('Agent did not prove the expected Pull certificate and UUID.', 46)
    if lookup(site_root, hostname) != expected:
        raise EnrollmentError('Site assignment changed during the Pull verification.', 44)
    return {'uuid': expected}


def run(site_root, site, request):
    operation = request['operation']
    if operation == 'anchor':
        return {
            'ca': certificate(site_root / 'etc/ssl/ca.pem'),
            'leaf': certificate(site_root / 'etc/ssl/sites' / f'{site}.pem'),
            'port': receiver_port(site_root),
        }
    hostname = request['hostname']
    if not isinstance(hostname, str) or not re.fullmatch(NAME, hostname):
        raise EnrollmentError('Unsupported Checkmk hostname for automatic Pull enrollment.')
    if operation not in ('enroll', 'verify'):
        raise EnrollmentError('Unknown Checkmk enrollment operation.')
    with locked(site_root, hostname, create_receiver=operation == 'enroll'):
        if operation == 'enroll':
            anchors = run(site_root, site, {'operation': 'anchor'})
            if anchors['leaf'] != request['leaf']:
                raise EnrollmentError('The OMD Receiver certificate changed during enrollment.', 43)
            return enroll(site, site_root, hostname, request, anchors['ca'], anchors['leaf'])
        return verify_pull(site_root, site, hostname, request)


def main():
    os.umask(0o077)
    try:
        site = sys.argv[1]
        if not re.fullmatch(NAME, site):
            raise EnrollmentError('Invalid OMD site name.')
        print(json.dumps(run(Path('/omd/sites') / site, site, json.load(sys.stdin))))
    except EnrollmentError as error:
        print(str(error), file=sys.stderr)
        sys.exit(error.code)
    except ssl.SSLError:
        sys.exit(43)
    except (OSError, ValueError, TypeError, KeyError, http.client.HTTPException, subprocess.SubprocessError):
        # Receiver errors or parsing errors can contain credentials or private keys.
        sys.exit(45)


if __name__ == '__main__':
    main()
