"""Use the trusted Checkmk artifact SSH source for Standard-Pull enrollment."""

import hashlib
import json
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys

from checkmk_artifacts import site_command
from checkmk_registration_site import EnrollmentError, endpoint_tls, require_receiver
from trusted_source import ROOT, SourceError, audit, locked_cache, verify_override


SITE_HELPER = Path(__file__).with_name('checkmk_registration_site.py')
SERVER = re.compile(r'(?P<host>[A-Za-z0-9][A-Za-z0-9_.-]*|\[[0-9a-fA-F:]+\])(?::(?P<port>[0-9]{1,5}))?')


def site_request(settings, request):
    command = site_command(settings, ['/usr/bin/python3', '-c', SITE_HELPER.read_text(), settings['checkmk_site']])
    result = subprocess.run(  # noqa: S603 - Fixed site helper via the preverified OpenSSH configuration.
        command, input=json.dumps(request), capture_output=True, text=True, timeout=160, check=False
    )
    if result.returncode:
        # Never pass remote stderr, which need not have been written by our site helper.
        if result.returncode == 255:
            code = 41 if 'Host key verification failed' in result.stderr else 42
        elif result.returncode in (43, 44, 45, 46):
            code = result.returncode
        else:
            code = 42
        raise EnrollmentError('The trusted Checkmk site did not complete the requested operation.', code)
    return json.loads(result.stdout)


def run(request):
    settings = request['settings']
    if request['operation'] == 'enroll':
        anchor = site_request(settings, {'operation': 'anchor'})
        fingerprint = hashlib.sha256(ssl.PEM_cert_to_DER_cert(anchor['leaf'])).hexdigest()
        try:
            verify_override(fingerprint, request.get('receiver_sha256'))
        except SourceError:
            raise EnrollmentError(
                'The trusted Receiver does not match the explicit certificate fingerprint.', 43
            ) from None
        server = SERVER.fullmatch(request['server'])
        if not server:
            raise EnrollmentError('Invalid configured Checkmk Agent Receiver address.')
        host = server['host'].strip('[]')
        port = int(server['port']) if server['port'] else anchor['port']
        with (
            socket.create_connection((host, port), timeout=12) as stream,
            endpoint_tls(anchor['ca']).wrap_socket(stream, server_hostname=host) as tls,
        ):
            require_receiver(tls, anchor['leaf'])
        site = settings['checkmk_site']
        with locked_cache(ROOT) as cache:
            audit(cache, 'checkmk-ssh', f'checkmk/{site}/receiver.pem', request['version'], fingerprint)
        request = {**request, 'leaf': anchor['leaf']}
    return site_request(settings, {key: value for key, value in request.items() if key != 'settings'})


if __name__ == '__main__':
    try:
        print(json.dumps(run(json.load(sys.stdin))))
    except EnrollmentError as error:
        print(str(error), file=sys.stderr)
        sys.exit(error.code)
    except ssl.SSLError:
        sys.exit(43)
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        sys.exit(45)
