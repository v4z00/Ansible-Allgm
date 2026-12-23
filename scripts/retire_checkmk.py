"""Retire one controller-managed host through the Checkmk REST API."""

from datetime import datetime
import hashlib
import http.client
import json
import math
import re
import ssl
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


PENDING = '/domain-types/activation_run/collections/pending_changes'
ACTIVATE = '/domain-types/activation_run/actions/activate-changes/invoke'
HOSTS = '/domain-types/host_config/collections/all'
ACTIVATION = '/objects/activation_run/'
UUID = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')
ETAG = re.compile(r'"[!#-\x7e]+"')
REVISION = re.compile(r'[0-9a-f]{64}')
POLL_ATTEMPTS = 30


class Stop(Exception):
    """A fixed, operator-facing result; never include exceptions or API text."""

    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


class NoRedirect(urllib.request.HTTPRedirectHandler):
    # Do not forward authentication or repeat a write to an API-provided URL.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class API:
    def __init__(self, base, user, secret):
        self.base = base
        self.authorization = f'Bearer {user} {secret}'
        self.opener = urllib.request.build_opener(
            NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context())
        )

    def request(self, method, path, *, etag=None, body=None, allow_missing=False):
        headers = {'Accept': 'application/json', 'Accept-Language': 'en'}
        if etag is not None:
            headers['If-Match'] = etag
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers['Content-Type'] = 'application/json'
        # The verified HTTPS base comes from local controller hostvars. Paths are fixed
        # or use validated/quoted identifier segments. Redirects are disabled.
        request = urllib.request.Request(  # noqa: S310
            self.base + path, data=data, headers=headers, method=method
        )
        request.add_unredirected_header('Authorization', self.authorization)
        try:
            with self.opener.open(request, timeout=15) as response:
                status = response.status
                if method == 'DELETE' and status == 204:
                    return None, None
                if status != 200 or method == 'DELETE':
                    raise Stop('error', 'Prüfe den unerwarteten Checkmk-API-Ergebnisstatus.')
                return _read_json(response), response.headers.get('ETag')
        except urllib.error.HTTPError as exc:
            with exc:
                if allow_missing and exc.code == 404 and _read_json(exc).get('status') == 404:
                    return None, None
                if exc.code in (409, 412, 423, 428):
                    raise Stop('error', 'Prüfe konkurrierende Checkmk-Änderungen und wiederhole den Schritt.') from None
                raise Stop('error', f'Prüfe den Checkmk-API-Zugriff (HTTP {exc.code}).') from None
        except (OSError, ValueError, http.client.HTTPException):
            raise Stop('error', 'Prüfe Checkmk-Endpunkt, TLS-Vertrauen und Erreichbarkeit.') from None


def _read_json(response):
    limit = 8 * 1024 * 1024
    try:
        raw = response.read(limit + 1)
        if len(raw) <= limit:
            return _mapping(json.loads(raw))
    except (ValueError, OSError, http.client.HTTPException):
        pass
    raise Stop('error', 'Prüfe die ungültige Checkmk-API-Antwort.')


def _mapping(value):
    if not isinstance(value, dict):
        raise Stop('error', 'Prüfe die unerwartete Struktur der Checkmk-API-Antwort.')
    return value


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _text(value):
    return (
        isinstance(value, str)
        and bool(value.strip())
        and not any(marker in value for marker in ('{{', '{%', '\r', '\n', '\x00'))
    )


def _flag(value):
    if isinstance(value, str):
        value = value.strip().lower()
    if value in (True, 1, 'true', 'yes', 'on', '1'):
        return True
    if value in (False, 0, 'false', 'no', 'off', '0'):
        return False
    raise Stop('error', 'Korrigiere einen ungültigen Checkmk-Schalter im Inventory.')


def _digest(*values):
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


class Target:
    def __init__(self, host, variables):
        keys = ('checkmk_server_url', 'checkmk_site', 'checkmk_api_user', 'checkmk_api_password')
        server, self.site, self.user, secret = (variables.get(key) for key in keys)
        features = variables.get('features', {})
        if not isinstance(features, dict):
            raise Stop('error', 'Korrigiere die Feature-Einstellungen im Inventory.')
        enabled = features.get('checkmk')
        if enabled is None:
            enabled = any((server, self.site, self.user, secret))
        if not _flag(enabled):
            raise Stop('skip', 'Überspringe Checkmk, da es nicht aktiviert oder konfiguriert ist.')
        if _flag(variables.get('checkmk_exclude', False)):
            raise Stop('skip', 'Überspringe den für Checkmk ausgeschlossenen Inventory-Host.')
        groups = variables.get('group_names')
        if not isinstance(groups, list) or not all(isinstance(group, str) for group in groups):
            raise Stop('manual', 'Belege die Checkmk-Gruppenzuordnung aus dem Inventory.')
        if 'checkmk_managed_hosts' not in groups:
            raise Stop('manual', 'Prüfe die Stilllegung des nicht zentral verwalteten Checkmk-Hosts manuell.')
        if not all(_text(value) for value in (server, self.site, self.user, secret)):
            raise Stop('error', 'Vervollständige Checkmk-Endpunkt, Site und API-Zugang am Controller.')
        if not re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_-]*', self.site) or any(
            not value.isascii() or any(char.isspace() or not char.isprintable() for char in value)
            for value in (self.user, secret)
        ):
            raise Stop('error', 'Korrigiere die Checkmk-Site oder den API-Zugang am Controller.')
        self.base = _api_base(server, self.site)
        tls = variables.get('tls_validate_certs', {})
        if not isinstance(tls, dict):
            raise Stop('error', 'Korrigiere die Checkmk-TLS-Einstellungen am Controller.')
        for key in ('checkmk_managed_host', 'checkmk_agent_activation'):
            if not _flag(tls.get(key, variables.get('tls_validate_certs_default', True))):
                raise Stop('error', 'Richte überprüfbares TLS für die Checkmk-Stilllegung ein.')

        name = variables.get('checkmk_hostname', host)
        self.folder = variables.get('checkmk_target_folder', variables.get('checkmk_default_folder'))
        self.address = variables.get('ansible_host')
        self.alias = variables.get('checkmk_alias', host)
        if not (
            _text(name)
            and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*', name.strip())
            and _text(self.folder)
            and self.folder.startswith('/')
            and all(part not in ('', '.', '..') for part in self.folder[1:].split('/'))
            and _text(self.address)
            and _text(self.alias)
        ):
            raise Stop('manual', 'Belege Checkmk-Hostname, Zielordner, Adresse und Alias im Inventory.')
        self.name = name.strip()
        self.config = '/objects/host_config/' + urllib.parse.quote(self.name, safe='')
        self.runtime = '/objects/host/' + urllib.parse.quote(self.name, safe='')
        self.binding = _digest(self.base, host, self.name, self.folder, self.address, self.alias)
        self.api = API(self.base, self.user, secret)


def _api_base(server, site):
    try:
        url = urllib.parse.urlsplit(server)
        if (
            url.scheme == 'https'
            and url.hostname
            and url.username is None
            and url.password is None
            and url.port != 0
            and not any(char in server for char in '?#')
            and all(part not in ('.', '..') for part in url.path.split('/'))
            and '%' not in url.path
            and not any(char.isspace() or not char.isprintable() or char == '\\' for char in server)
        ):
            return f'{server.rstrip("/")}/{site}/check_mk/api/v1'
    except ValueError:
        pass
    raise Stop('error', 'Konfiguriere eine gültige Checkmk-HTTPS-URL ohne Anmeldedaten.')


def _host(target):
    payload, etag = target.api.request('GET', target.config + '?effective_attributes=true', allow_missing=True)
    if payload is None:
        return None
    extensions = _mapping(payload.get('extensions'))
    attrs = _mapping(extensions.get('attributes'))
    effective = _mapping(extensions.get('effective_attributes'))
    metadata = attrs.get('meta_data')
    if (
        payload.get('domainType') != 'host_config'
        or payload.get('id') != target.name
        or extensions.get('is_cluster') is not False
        or extensions.get('cluster_nodes')
        or extensions.get('folder') != target.folder
        or effective.get('site') not in (None, '', target.site)
        or attrs.get('ipaddress') != target.address
        or attrs.get('alias') != target.alias
        or not isinstance(metadata, dict)
    ):
        raise Stop('manual', 'Prüfe Eigentümer, Zuordnung und Clusterstatus des Checkmk-Objekts manuell.')
    if metadata.get('created_by') != target.user:
        raise Stop(
            'manual',
            'Der Ersteller des Checkmk-Objekts stimmt nicht mit dem API-Konto überein; prüfe die Zuordnung manuell.',
        )
    created_at = metadata.get('created_at')
    if not _valid_creation_time(created_at):
        raise Stop('manual', 'Prüfe den fehlenden oder ungültigen Erstellungszeitpunkt des Checkmk-Objekts manuell.')
    if not _matches(ETAG, etag):
        raise Stop('error', 'Prüfe den fehlenden oder ungültigen Checkmk-Host-ETag.')
    # The server ETag omits the folder and creation metadata in Checkmk 2.5.
    identity = {'target': target.binding, 'revision': _digest(etag, created_at)}
    return identity, etag


def _valid_creation_time(value):
    if type(value) is int or (type(value) is float and math.isfinite(value)):
        return True
    if not isinstance(value, str) or not re.fullmatch(
        r'[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}[+-](?:[01][0-9]|2[0-3]):[0-5][0-9]', value
    ):
        return False
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _check_cluster_nodes(target):
    # A regular host may still be a node of a different (cluster) host.
    payload, _ = target.api.request('GET', HOSTS)
    seen = 0
    for item in _collection(payload):
        if item.get('id') == target.name:
            seen += 1
        extensions = _mapping(item.get('extensions'))
        if extensions.get('is_cluster') is True:
            nodes = extensions.get('cluster_nodes')
            if not isinstance(nodes, list):
                raise Stop('manual', 'Prüfe die Checkmk-Clusterknoten manuell.')
            if target.name in nodes:
                raise Stop('manual', 'Entferne die Checkmk-Clusterzuordnung vor der Stilllegung.')
        elif extensions.get('is_cluster') is not False:
            raise Stop('manual', 'Prüfe die Checkmk-Clusterzuordnung manuell.')
    if seen != 1:
        raise Stop('manual', 'Prüfe die fehlende oder mehrdeutige Checkmk-Hostzuordnung.')


def _collection(payload):
    value = payload.get('value')
    if isinstance(value, list) and all(isinstance(item, dict) for item in value):
        return value
    raise Stop('error', 'Prüfe die unerwartete Checkmk-API-Liste.')


def _pending(target):
    payload, etag = target.api.request('GET', PENDING)
    if not _matches(ETAG, etag):
        raise Stop('error', 'Prüfe den fehlenden oder ungültigen Checkmk-Änderungs-ETag.')
    return _collection(payload), etag


def _deletion(target, changes):
    deletion_texts = {f'Deleted host {target.name}', f'Host {target.name} gelöscht'}
    matches = [
        item['id']
        for item in changes
        if item.get('action_name') == 'delete-host'
        and item.get('user_id') == target.user
        and isinstance(item.get('text'), str)
        and item['text'] in deletion_texts
        and _matches(UUID, item.get('id'))
    ]
    return matches[0] if len(matches) == 1 else None


def _is_monitored(target):
    payload, _ = target.api.request('GET', target.runtime, allow_missing=True)
    return payload is not None


def _observe(target):
    current = _host(target)
    changes, _ = _pending(target)
    if current is None:
        if changes or _is_monitored(target):
            raise Stop('manual', 'Kläre die ausstehende Checkmk-Löschung oder nutze den belegten Wiederanlauf.')
        return {'status': 'absent', 'message': 'Überspringe den bereits fehlenden Checkmk-Host.'}
    if changes:
        raise Stop('manual', 'Kläre vorhandene ausstehende Änderungen in Checkmk vor der Stilllegung.')
    _check_cluster_nodes(target)
    return {
        'status': 'ready',
        'message': 'Entferne den eindeutig zugeordneten Checkmk-Host und aktiviere nur seine Löschung.',
        'identity': current[0],
    }


def _verify_activation(target, activation, change):
    for attempt in range(POLL_ATTEMPTS):
        status, _ = target.api.request('GET', ACTIVATION + activation)
        extensions = _mapping(status.get('extensions'))
        changes = _collection({'value': extensions.get('changes')})
        if (
            status.get('id') != activation
            or status.get('domainType') != 'activation_run'
            or extensions.get('sites') != [target.site]
            or extensions.get('force_foreign_changes') is not False
            or len(changes) != 1
            or _deletion(target, changes) != change
        ):
            raise Stop('error', 'Prüfe die Zuordnung des gestarteten Checkmk-Aktivierungslaufs.')
        if extensions.get('is_running') is False:
            return extensions.get('status_per_site')
        if extensions.get('is_running') is not True:
            break
        if attempt + 1 < POLL_ATTEMPTS:
            time.sleep(2)
    raise Stop('error', 'Prüfe den laufenden Checkmk-Aktivierungsschritt und wiederhole die Ergebnisprüfung.')


def _complete(target, retry):
    if retry.get('activation') is None:
        changes, etag = _pending(target)
        if not changes:
            if not _is_monitored(target):
                return {'status': 'absent', 'message': 'Überspringe den bereits fehlenden Checkmk-Host.'}
            raise Stop('error', 'Prüfe den weiterhin überwachten Checkmk-Host und den Aktivierungsverlauf.')
        change = _deletion(target, changes)
        if change is not None:
            retry.setdefault('change', change)
        if len(changes) != 1 or change is None or change != retry['change']:
            raise Stop('manual', 'Kläre die fremden oder mehrdeutigen Checkmk-Änderungen vor dem Wiederanlauf.')
        response, _ = target.api.request(
            'POST',
            ACTIVATE,
            etag=etag,
            body={
                'sites': [target.site],
                'force_foreign_changes': False,
                'redirect': False,
            },
        )
        if response.get('domainType') != 'activation_run' or not _matches(UUID, response.get('id')):
            raise Stop('error', 'Prüfe, ob Checkmk einen Aktivierungslauf gestartet hat.')
        retry['activation'] = response['id']

    sites = _verify_activation(target, retry['activation'], retry['change'])
    if (
        not isinstance(sites, list)
        or len(sites) != 1
        or not isinstance(sites[0], dict)
        or sites[0].get('site') != target.site
        or sites[0].get('phase') != 'done'
    ):
        raise Stop('error', 'Prüfe den unvollständigen Checkmk-Site-Aktivierungsstatus.')
    if sites[0].get('state') != 'success':
        del retry['activation']
        raise Stop('error', 'Behebe den Checkmk-Site-Aktivierungsfehler und wiederhole die Stilllegung.')
    if _host(target) is not None or _is_monitored(target):
        raise Stop('error', 'Prüfe den nach der Aktivierung weiterhin vorhandenen Checkmk-Host.')
    changes, _ = _pending(target)
    if any(item.get('id') == retry['change'] for item in changes):
        raise Stop('error', 'Prüfe die nach der Aktivierung weiterhin ausstehende Checkmk-Löschung.')
    return {
        'status': 'removed',
        'message': 'Schließe die Stilllegung ab; Checkmk-Löschung und Aktivierung sind bestätigt.',
    }


def _observe_without_new_approval(target):
    observed = _observe(target)
    if observed['status'] == 'ready':
        raise Stop('manual', 'Erstelle eine neue Vorschau für den inzwischen vorhandenen Checkmk-Host.')
    return observed


def _apply(target, preview, retry):
    identity = preview.get('identity')
    if (
        not isinstance(identity, dict)
        or identity.get('target') != target.binding
        or not _matches(REVISION, identity.get('revision'))
    ):
        raise Stop('manual', 'Erstelle eine neue Vorschau für die aktuelle Checkmk-Zuordnung.')
    current = _host(target)
    if current is None:
        if not retry:
            return _observe_without_new_approval(target)
        return _complete(target, retry)
    if retry or current[0] != identity:
        raise Stop('manual', 'Prüfe den seit der Vorschau geänderten Checkmk-Host und erstelle eine neue Vorschau.')
    _check_cluster_nodes(target)
    changes, _ = _pending(target)
    if changes:
        raise Stop('manual', 'Kläre neu ausstehende Checkmk-Änderungen vor der Löschung.')

    # Checkmk 2.5 does not evaluate If-Match on DELETE. Re-read immediately
    # before the write, and also send If-Match for endpoints which enforce it.
    if _host(target) != current:
        raise Stop('manual', 'Erstelle eine neue Vorschau für den inzwischen geänderten Checkmk-Host.')
    target.api.request('DELETE', target.config, etag=current[1])
    retry.update(current[0])
    if _host(target) is not None:
        raise Stop('error', 'Prüfe die Checkmk-Löschung vor der Aktivierung.')
    return _complete(target, retry)


def plan(project: Path, host: str, hostvars: dict) -> dict:
    """Inspect only. The caller supplies resolved controller inventory variables."""
    try:
        return _observe(Target(host, hostvars))
    except Stop as exc:
        return {'status': exc.status, 'message': str(exc)}
    except (OSError, ValueError, TypeError):
        return {'status': 'error', 'message': 'Prüfe die Checkmk-Konfiguration am Controller.'}


def apply(project: Path, host: str, hostvars: dict, plan: dict) -> dict:
    """Apply a reviewed plan, optionally resuming with the returned retry data."""
    retry = {}
    try:
        if plan.get('status') in ('skip', 'absent'):
            return _observe_without_new_approval(Target(host, hostvars))
        if plan.get('status') != 'ready':
            return {'status': 'manual', 'message': 'Erstelle eine freigegebene Checkmk-Vorschau vor der Ausführung.'}
        target = Target(host, hostvars)
        previous = plan.get('retry')
        if previous is not None:
            identity = plan.get('identity')
            if (
                not isinstance(previous, dict)
                or not isinstance(identity, dict)
                or previous.get('target') != target.binding
                or identity.get('target') != target.binding
                or not _matches(REVISION, previous.get('revision'))
                or previous['revision'] != identity.get('revision')
                or ('change' in previous and not _matches(UUID, previous['change']))
                or (
                    'activation' in previous
                    and ('change' not in previous or not _matches(UUID, previous['activation']))
                )
            ):
                raise Stop('manual', 'Prüfe die Checkmk-Wiederanlaufdaten aus dem vorherigen Ergebnis.')
            retry.update(
                {key: previous[key] for key in ('target', 'revision', 'change', 'activation') if key in previous}
            )
        return _apply(target, plan, retry)
    except Stop as exc:
        result = {'status': exc.status, 'message': str(exc)}
    except (OSError, ValueError, TypeError):
        result = {'status': 'error', 'message': 'Prüfe die Checkmk-Konfiguration und den letzten API-Schritt.'}
    if retry:
        result['retry'] = retry
    return result
