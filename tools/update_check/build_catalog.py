"""Entwicklungshelfer: Katalog nur aus geprueften Beispiel-/Vorlagenquellen erzeugen."""

import hashlib
import json
from pathlib import Path
import re
import yaml


def build(package, home=False):
    examples = package / 'examples'
    # Die Nachschlagevorlage wird separat gepflegt. Sie enthält andere Vorschläge
    # als die Erstinstallation und darf beim Katalogaufbau nicht überschrieben werden.
    reference = examples / 'settings/all_settings.example.yml'
    base = yaml.safe_load(reference.read_text())
    paths_example = 'examples/settings/controller_paths.example.yml'
    contract = json.loads((package / 'update_check/settings_contract.json').read_text())
    sources = {}
    data = {}
    files = [
        'settings/all_settings.example.yml',
        'checkmk/settings.example.yml',
        'checkmk/plugins.example.yml',
        'access/host_access.example.yml',
        'access/credentials.example.yml',
        'bootstrap/settings.example.yml',
        'tls/settings.example.yml',
        'settings/controller_paths.example.yml',
    ]
    if home:
        files.append('homelab/settings.example.yml')

    def walk(obj, rel, prefix=''):
        for key, value in obj.items():
            full = prefix + key
            data[full] = (value, 'examples/' + rel)
            if isinstance(value, dict):
                walk(value, rel, full + '.')

    for rel in files:
        p = examples / rel
        values = yaml.safe_load(p.read_text()) or {}
        sources['examples/' + rel] = hashlib.sha256(p.read_bytes()).hexdigest()
        walk(values, rel)
    descriptions = {
        'portainer_check_enabled': 'Zusätzlichen TCP-Test für Portainer nach dem Pflichtcheck aktivieren.',
        'portainer_check_host': 'Optionales TCP-Ziel. Ohne Eintrag gilt die Ansible-Adresse des Docker-Hosts.',
        'portainer_check_port': 'TCP-Port für den optionalen Portainer-Test.',
        'portainer_check_timeout': 'Wartezeit für den Portainer-TCP-Test in Sekunden.',
        'checkmk_server': 'Adresse und Port des Checkmk-Agent-Receivers fuer die TLS-Registrierung.',
        'checkmk_receiver_sha256': 'Optionaler SHA-256-Pin für das Receiver-Zertifikat der SSH-geprüften Site.',
        'checkmk_server_url': 'HTTPS-Basisadresse der Checkmk-Weboberflaeche/API, ohne Site-Unterpfad.',
        'checkmk_site': 'Name der Checkmk-Site; wird fuer API- und Agentregistrierung verwendet.',
        'checkmk_download_base_url': 'Downloadverzeichnis fuer Agentpaket und Plugins auf deiner Checkmk-Site.',
        'checkmk_agent_version': (
            'Exakte Agent-Paketversion fuer den Download. Das Paket muss auf der Site vorhanden sein.'
        ),
        'checkmk_linux_plugins': (
            'Dateinamen fuer den Plugin-Download. Die Hostgruppen steuern weiterhin die Verteilung.'
        ),
        'checkmk_folders': 'Liste der anzulegenden Checkmk-Ordner mit path und name.',
        'checkmk_api_password': (
            'Automation-Secret fuer die Checkmk-REST-API. Neue Werte nur in lokale secrets.yml schreiben.'
        ),
        'checkmk_registration_password': (
            'Secret fuer die Agentregistrierung; lokale secrets.yml, nicht Beispielordner.'
        ),
        'tls_validate_certs_default': (
            'Standortstandard fuer die getrennten TLS-Aufgaben. Telegram wird getrennt konfiguriert.'
        ),
        'tls_validate_certs': 'Gezielte boolesche Ausnahmen pro TLS-Aufgabe; vorhandene Schluessel erhalten.',
        'tls_validate_certs.telegram_notification': (
            'TLS-Zertifikatspruefung beim Versand an die oeffentliche Telegram-API. Empfehlung true; lokale '
            'Ausnahmen bleiben erlaubt.'
        ),
        'tls_validate_certs.backup_telegram_notification': (
            'TLS-Zertifikatspruefung fuer die getrennte Backup-Telegram-Nachricht. Empfehlung true; lokale Ausnahmen '
            'bleiben erlaubt.'
        ),
        'rsyslog_protocol': 'Transportprotokoll der zentralen Syslog-Weiterleitung: tcp oder udp.',
        'rsyslog_target_host': 'Zielserver fuer die zentrale Syslog-Weiterleitung.',
        'rsyslog_target_port': 'Port des zentralen Syslog-Empfaengers.',
        'postfix_relay_ca_src': 'Optionales öffentliches CA-Bundle auf dem Controller; Standard ist Systemtrust.',
        'postfix_relay_tls_name': 'Optionaler DNS-Name im Relay-Zertifikat; Standard ist der Relay-Hostname.',
        'windows_telegraf_exe_src': 'Bereitgestellte Telegraf-Datei auf dem Controller; A0 ermittelt ihren SHA-256.',
        'windows_telegraf_exe_sha256': 'Optionaler SHA-256-Pin für die bereitgestellte Telegraf-Datei.',
        'windows_gpo_baselines': 'Zusätzliche GPO-Profile; werden mit windows_gpo_profiles zusammengeführt.',
        'windows_gpo_profiles': 'Domänen-GPO-Profile. Nach Migration ist eine passende alte GUID-Bindung optional.',
        'windows_gpo_backup_keep': 'Getaggte Backups je GPO-GUID (1–1000). Ungetaggte Backups bleiben erhalten.',
        'winrm_gpo_id': 'Optionale WinRM-HTTPS-GUID. Migration setzt einen früheren GUID-Nachweis voraus.',
        'winrm_gpo_backup_root': 'Geschütztes lokales Sicherungsverzeichnis auf dem GPO-Verwaltungshost.',
        'winrm_gpo_backup_keep': 'Anzahl getaggter WinRM-HTTPS-GPO-Backups je GUID (1–1000).',
        'features.backup': 'Explizit aktivierter Linux-Host-Backup- und Aufbewahrungspfad.',
        'features.zfs_optimize': 'Expliziter Abgleich konfigurierter ZFS-Eigenschaften auf ausgewählten Hosts.',
        'features.schedules': 'Verwaltete Controller-Zeitpläne ausdrücklich aktivieren.',
        'controller_schedules': 'Zeitpläne mit command und cron; optional mode, approval und legacy_command.',
        'controller_schedules_database': 'script_jobs_database_path oder /var/lib/script-jobs/jobs.sqlite3.',
        'controller_backup_target': 'Exakter lokaler Mountpunkt für Controller-Konfiguration und -Zustand.',
        'controller_backup_target_source': 'Optionale erwartete Controller-Backup-Quelle, wie von Linux gemeldet.',
        'controller_backup_target_fstype': 'Optional erwarteter Dateisystemtyp am Controller-Backup-Mount.',
        'controller_backup_retention': 'Controller-Fristen days, weeks, months; sonst gemeinsame Regeln.',
        'controller_backup_retention_enabled': 'Retention mit --rotate erlauben; sonst gilt der gemeinsame Schalter.',
        'controller_backup_smb_group_access': 'root:root-Gruppenrechte am exakt gebundenen CIFS-Ziel erlauben.',
        'backup_root': 'Exakter Controller-Mountpunkt für die Host-Sicherungen.',
        'backup_target_source': 'Optionale erwartete Mountquelle für die Host-Sicherungen.',
        'backup_target_fstype': 'Optional erwarteter Dateisystemtyp für die Host-Sicherungen.',
        'backup_smb_group_access': (
            'Expliziter Gruppenzugriff für Linux- und Add-on-Sicherungen auf exakt gebundenem root:root-CIFS. '
            'Retention nur mit unabhängig geprüftem lokalem Beleg.'
        ),
        'backup_controller_library_root': 'Alternative Script-Library statt der mitgelieferten Bibliothek.',
        'host_backup_paths': 'Absolute Host-Quellen je Sicherungstyp, etwa certificates oder bond-monitor.',
        'host_backup_kinds': 'Für diesen Host ausgewählte Sicherungstypen.',
        'backup_retention': 'Aufbewahrungsregeln je Host-Sicherungstyp: days, weeks und months.',
        'backup_retention_enabled': 'Nur ältere verifizierte eigene Sicherungen nach Veröffentlichung rotieren.',
        'zfs_property_settings': 'Liste aus dataset, property und value pro ZFS-Host. Werte als Zeichenketten.',
        'windows_admx_source_ssh': 'Optionale hostkey-verifizierte SSH-Quelle für das ADMX-Archiv.',
        'windows_admx_source_sha256': 'Optionaler SHA-256-Pin für das ADMX-Archiv der SSH-Quelle.',
        'system_timezone': 'Zeitzone fuer die verwalteten Systeme, zum Beispiel Europe/Berlin.',
        'chrony_ntp_servers': 'Liste der Zeitserver. LXC-Ausnahmen der bestehenden Rolle bleiben erhalten.',
        'bootstrap_public_key_file': (
            'Controller-Public-Key fuer den einmaligen Erstzugang; Jinja wird hier nicht ausgefuehrt.'
        ),
        'ansible_auth_mode': 'SSH-Anmeldemodus der vorhandenen Zugangskonfiguration.',
        'host_updates_reboot': (
            'Veraltet und ohne Wirkung: Host-Updates starten nie neu. Ausstehende Neustarts werden gemeldet und nach '
            'Freigabe separat ausgefuehrt.'
        ),
        'controller_lang': 'Sprache für Controllerbefehle und Berichte (de oder en).',
        'notification_channels': 'Kanäle und private Zugangsdaten für Benachrichtigungen.',
        'notification_routes': 'Zustellkanäle für jede Nachrichtenart.',
        'notification_outage_seconds': 'Sekunden bis zur ersten Meldung über einen gestörten Benachrichtigungskanal.',
        'ssh_rollback_timeout_seconds': (
            'Sekunden bis zum automatischen SSH-Rueckweg nach einer Haertungsaenderung; mindestens 120.'
        ),
        'script_jobs_mail_to': (
            'Bisheriger Mail-Empfaenger fuer Jobberichte; neue Einrichtung ueber notification_channels.'
        ),
        'script_jobs_smtp': (
            'Bisherige SMTP-Einstellungen fuer Jobberichte; neue Einrichtung ueber notification_channels.'
        ),
        'script_security_channels': (
            'Bisherige Kanalliste fuer Sicherheitsmeldungen; neue Einrichtung ueber notification_routes.'
        ),
    }
    for key in (
        'chrony_prefer_default_gateway',
        'fail2ban_enable_notifications',
        'fail2ban_enable_ticket_notifications',
        'postfix_relay_user',
        'postfix_relay_password',
        'proxmox_api_token',
        'proxmox_token_secret',
    ):
        descriptions[key] = 'Optionaler Wert fuer die bestehende Implementierung; vorhandenen Standortwert beibehalten.'
    previous = ''
    for line in (package / paths_example).read_text().splitlines():
        match = re.match(r'^([a-z0-9_]+):', line)
        if match and previous.startswith('# '):
            descriptions[match[1]] = previous[2:]
        previous = line

    # Optional examples are intentionally commented out in the YAML reference.
    # Only the role's portable defaults may be suggested as defaults.
    optional_examples = {
        'docker_local_base_dir': ('/srv/docker-configs', True),
        'local_base_dir': ('{{ docker_local_base_dir }}', True),
        'checkmk_migration_plan': ('/srv/reports/checkmk_migration_plan.yml', True),
        'portainer_check_port': (9443, False),
        'portainer_check_timeout': (5, False),
        'postfix_relay_ca_src': ('/absolute/path/to/relay-ca.pem', True),
        'postfix_relay_tls_name': ('mail.example.invalid', True),
        'controller_backup_target': ('/mnt/controller-backup', True),
        'controller_backup_target_source': ('nas.example.invalid:/controllers', True),
        'controller_backup_target_fstype': ('nfs4', True),
        'controller_backup_retention': ({'days': 30, 'weeks': 12, 'months': 12}, True),
        'controller_backup_retention_enabled': (True, True),
        'controller_backup_smb_group_access': (False, True),
        'backup_root': ('/mnt/host-backups', True),
        'backup_target_source': ('nas.example.invalid:/hosts', True),
        'backup_target_fstype': ('nfs4', True),
        'backup_smb_group_access': (False, True),
        'backup_controller_library_root': ('/opt/script-library', True),
    }
    portable_defaults = {
        'windows_gpo_backup_keep': 10,
        'winrm_gpo_backup_root': r'C:\ProgramData\AnsibleGpo\Backups',
        'winrm_gpo_backup_keep': 10,
        'backup_retention_enabled': True,
    }
    descriptions['checkmk_artifact_ssh'] = (
        'OpenSSH-Alias oder USER@HOST der Checkmk-Site bzw. des Docker-Hosts; Hostschluessel vorab verifizieren.'
    )
    notification_doc = 'descriptions/configurations/notifications.md'
    tls_help = {}
    previous = ''
    for line in (examples / 'tls/settings.example.yml').read_text().splitlines():
        m = re.match(r'\s*#\s*([a-z0-9_]+):', line)
        if m:
            tls_help[m.group(1)] = previous.lstrip(' #')
        if line.strip():
            previous = line
    fields = {}
    for rule in contract['fields']:
        key = rule['key']
        info = {
            'description': descriptions.get(
                key,
                (
                    'Funktionsschalter fuer '
                    + key.split('.', 1)[1]
                    + '. Nur aktivieren, wenn dieses Modul eingerichtet werden soll.'
                )
                if key.startswith('features.')
                else 'Konfigurationswert '
                + key
                + ' fuer die bestehende Rolle; Bedeutung und Typ anhand des zugeordneten Beispiels pruefen.',
            ),
            'source': 'settings_contract.json',
        }
        if key in data:
            value, source = data[key]
            info['source'] = source
            sensitive = bool(
                re.search(r'password|secret|credential|private_key|token|notification_channels', key, re.I)
            )
            if not sensitive:
                info['example'] = value
                placeholder = isinstance(value, str) and (
                    not value
                    or 'example.invalid' in value
                    or value in ['template', 'Musterumgebung', 'IT-Administration']
                )
                info['example_only'] = placeholder
                if not placeholder and value not in (None,):
                    info['default'] = value
        if key.startswith('tls_validate_certs.'):
            task = key.split('.', 1)[1]
            info['description'] = (
                'Zertifikatspruefung fuer: '
                + tls_help.get(task, task)
                + '. true prueft, false ueberspringt nur diese Aufgabe.'
            )
            info['source'] = 'examples/tls/settings.example.yml'
            info.pop(
                'default', None
            )  # Kein hart codierter Aufgaben-/Standortwert; nur vorhandene Beispieldaten verwenden.
            if key in data:
                info['default'] = data[key][0]
            elif 'tls_validate_certs_default' in data:
                info['default'] = data['tls_validate_certs_default'][0]
            info['example_only'] = False
            if task == 'proxmox_update_check':
                info.pop('default', None)
                info['example_only'] = True
                info['description'] = (
                    'Nur TLS des lesenden API-Tests. Ohne Eintrag gilt validate_certs je Inventoryquelle. '
                    'Produktive Quellenkonfiguration bleibt getrennt.'
                )
            elif task == 'ntfy_notification':
                info['description'] = 'ntfy-Zertifikate prüfen.'
            elif task == 'postfix_relay':
                info['description'] = (
                    'SMTP-Relay-Zertifikat prüfen (erbt den TLS-Standard). false verlangt weiter STARTTLS.'
                )
        if key == 'rsyslog_protocol':
            info['choices'] = ['tcp', 'udp']
            info['default'] = 'tcp'
        if key == 'host_updates_reboot':
            info.update(default=False, example_only=False)
        if key in {'notification_routes', 'notification_outage_seconds'}:
            info['source'] = notification_doc
        if key == 'notification_outage_seconds':
            info['default'] = 900
        if key == 'portainer_check_host' and key not in data:
            info['source'] = 'examples/settings/all_settings.example.yml'
        if key in optional_examples and key not in data:
            value, example_only = optional_examples[key]
            info.update(source='examples/settings/all_settings.example.yml', example=value, example_only=example_only)
            if not example_only:
                info['default'] = value
        if key == 'ansible_auth_mode':
            info['choices'] = ['password_all', 'key_only', 'password_users_only']
        if key == 'managed_access_default_become_method':
            info['choices'] = ['sudo', 'su']
        if rule.get('choices'):
            info['choices'] = rule['choices']
        if key in portable_defaults:
            info['default'] = portable_defaults[key]
        if info.get('source') == paths_example:
            # This file only describes public path names and feature defaults.
            info['example'] = data[key][0]
            if key in (
                'docker_deploy_pause_summary',
                'checkmk_backup_mode',
                'apache_certificate_directory',
            ) or key.endswith('_filename'):
                info.update(default=data[key][0], example_only=False)
            else:
                info.pop('default', None)
                info['example_only'] = True
        fields[key] = info
    order = [
        'site_id',
        'site_name',
        'site_managed_by',
        'features',
        'ansible_auth_mode',
        'auth_method_description',
        'managed_access_default_user',
        'managed_access_default_port',
        'managed_access_default_become',
        'managed_access_default_become_method',
        'managed_access_default_become_user',
        'managed_host_access',
        'bootstrap_targets',
        'bootstrap_public_key_file',
        'bootstrap_disable_password_auth_after_key',
        'tls_validate_certs_default',
        'tls_validate_certs',
    ]
    ordered_examples = dict.fromkeys(
        [*base, *optional_examples, 'portainer_check_host', *yaml.safe_load((package / paths_example).read_text())]
    )
    order += [key for key in ordered_examples if key not in order]
    return {
        'schema': 1,
        'fields': fields,
        'example_sources': sources,
        'top_level_order': order,
        'policy': (
            'Beispielwerte sind Vorschlaege. Bestehende gueltige lokale Werte haben Vorrang und werden weder '
            'als Fehler gewertet noch automatisch ersetzt.'
        ),
    }


if __name__ == '__main__':
    print(json.dumps(build(Path(__file__).resolve().parents[2]), ensure_ascii=False, indent=2))
