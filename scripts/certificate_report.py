"""Read-only certificate service for the controller report orchestrator."""

import base64
from contextlib import suppress
from datetime import UTC, datetime
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path, PureWindowsPath
import re
import shlex
import shutil
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

if __package__:
    from . import certificate_report_probe as public
else:
    import certificate_report_probe as public


GROUPS = {"checkmk_webserver_hosts", "crl_distribution_hosts", "opnsense_firewall"}
SAFE_HOST = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
VAR_REF = re.compile(r"\{\{\s*([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\}\}")
DAY = 86400
SYSTEM_CA = "/etc/ssl/certs/ca-certificates.crt"
DEFAULT_SSH_ARGS = "-C -o ControlMaster=auto -o ControlPersist=60s"
GUIDANCE = "Öffentliche Zertifikatsquelle, Vertrauen und Konfiguration prüfen und den Bericht erneut ausführen."
PROBLEMS = {
    "configuration": ("error", "Konfiguration fehlt, ist ungültig oder nicht aufgelöst."),
    "measurement": ("error", "Der Kollektor hat fehlerhafte oder unvollständige Messdaten geliefert."),
    "unreadable": ("error", "Öffentliche Datei fehlt, ist unlesbar oder hat ein unzulässiges Format."),
    "transport": (
        "error",
        "Keine Messung über den vorhandenen Ansible-Kanal; Erreichbarkeit, Anmeldung und Ansible prüfen.",
    ),
    "winrm_guard": (
        "error",
        "Kein freigegebener WinRM-HTTPS-Kanal mit Zertifikatsprüfung und konfigurierter Authentifizierung.",
    ),
    "endpoint": ("error", "TLS-Gegenstelle unerreichbar oder kein öffentliches Zertifikat empfangen."),
    "handshake": ("error", "TLS-Handshake konnte nicht vollständig geprüft werden."),
    "timeout": ("error", "Zeitüberschreitung beim TLS- oder Dateitest."),
    "verification": ("error", "Die Vertrauenskette konnte nicht geprüft werden."),
    "listener_certificate": ("crit", "Der HTTPS-Listener hat keinen lesbaren Zertifikatseintrag in LocalMachine\\My."),
}
VERIFY = {
    9: "Ein Zertifikat der Kette ist noch nicht gültig.",
    10: "Ein Zertifikat der Kette ist abgelaufen.",
    23: "Ein Zertifikat der Kette ist gesperrt.",
    26: "Das Zertifikat ist für den Verwendungszweck ungeeignet.",
    62: "Der DNS-Name stimmt nicht mit dem Zertifikat überein.",
    64: "Die IP-Adresse stimmt nicht mit dem Zertifikat überein.",
}


def flag(value):
    if type(value) is bool:
        return value
    if type(value) in (str, int):
        switch = str(value).strip().lower()
        if switch in {"yes", "on", "true", "1"}:
            return True
        if switch in {"no", "off", "false", "0"}:
            return False
    raise ValueError("invalid or unresolved switch")


class HostValues(dict):
    """Resolve plain inventory references without evaluating arbitrary Jinja or lookups."""

    def resolve(self, value, seen=()):
        if not isinstance(value, str) or not VAR_REF.search(value):
            return value

        def lookup(match):
            key = match[1]
            if key in seen or len(seen) >= 20:
                return match[0]
            item = self
            for segment in key.split("."):
                if not isinstance(item, dict) or segment not in item:
                    return match[0]
                item = dict.__getitem__(item, segment)
            return self.resolve(item, (*seen, key))

        full = VAR_REF.fullmatch(value.strip())
        if full:
            return lookup(full)

        def substitute(match):
            item = lookup(match)
            return str(item) if type(item) in (str, int) else match[0]

        return VAR_REF.sub(substitute, value)

    def get(self, key, default=None):
        return self.resolve(super().get(key, default))

    def switch(self, mapping, key, default=False):
        if not isinstance(mapping, dict):
            raise ValueError("invalid feature mapping")
        return flag(self.resolve(mapping.get(key, default)))


def configured(value):
    return value is not None and value != ""


def literal(value):
    if not isinstance(value, str) or not value.strip() or re.search(r"[\x00-\x1f\x7f]|\{\{|\{%", value):
        raise ValueError
    return value


def hostname(value):
    value = literal(value)
    try:
        return str(ipaddress.ip_address(value))
    except ValueError:
        ascii_name = value.rstrip(".").encode("idna").decode("ascii")
        if not re.fullmatch(r"[a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?", ascii_name) or ".." in ascii_name:
            raise ValueError from None
        return ascii_name


def port(value):
    if not re.fullmatch(r"[0-9]+", str(value)) or not 1 <= int(value) <= 65535:
        raise ValueError
    return int(value)


def endpoint(url):
    parts = urlsplit(literal(url))
    if parts.scheme != "https" or not parts.hostname or parts.username is not None or parts.password is not None:
        raise ValueError
    return hostname(parts.hostname), port(parts.port if parts.port is not None else 443)


def file_path(value, windows=False):
    value = literal(value)
    if windows:
        path = PureWindowsPath(value)
        if (
            not re.match(r"^[A-Za-z]:[\\/]", value)
            or path.suffix.lower() not in public.PUBLIC_SUFFIXES
            or ".." in path.parts
        ):
            raise ValueError
    else:
        public.public_path(value)
    return value


def group_members(data, group):
    pending = [group]
    seen = set()
    members = set()
    while pending:
        name = pending.pop()
        if name in seen:
            continue
        seen.add(name)
        entry = data.get(name, {})
        members.update(entry.get("hosts", []))
        pending.extend(entry.get("children", []))
    return members


def ansible_env(project):
    env = os.environ.copy()
    if (project / "ansible.cfg").is_file():
        env["ANSIBLE_CONFIG"] = str(project / "ansible.cfg")
    env.update(
        ANSIBLE_HOST_KEY_CHECKING="True",
        ANSIBLE_SSH_HOST_KEY_CHECKING="True",
        ANSIBLE_NOCOLOR="1",
        ANSIBLE_VERBOSITY="0",
        ANSIBLE_DEBUG="0",
        ANSIBLE_STDOUT_CALLBACK="default",
        ANSIBLE_CALLBACKS_ENABLED="",
        SCRIPT_JOBS_CALLBACK="0",
    )
    return env


def ansible_bin(project, tool):
    runtime = project / ".venv/bin" / tool
    return str(runtime) if runtime.is_file() else shutil.which(tool)


def membership(project, hosts):
    """Magic group_names is optional in the orchestrator's effective-vars input."""
    known = {}
    for host, values in hosts.items():
        groups = values.get("group_names", values.get("_report_groups"))
        if isinstance(groups, (list, tuple, set)) and all(isinstance(group, str) for group in groups):
            known[host] = set(groups) & GROUPS
    missing = set(hosts) - set(known)
    if not missing:
        return known
    binary = ansible_bin(project, "ansible-inventory")
    if binary:
        try:
            proc = subprocess.run(  # noqa: S603 - fixed Ansible inventory query
                [binary, "--list", "--playbook-dir", str(project)],
                cwd=project,
                env=ansible_env(project),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=30,
                check=True,
            )
            inventory = json.loads(proc.stdout)
            groups = {name: group_members(inventory, name) for name in GROUPS}
            for host in missing:
                known[host] = {group for group, members in groups.items() if host in members}
        except (OSError, ValueError, AttributeError, TypeError, subprocess.SubprocessError):
            pass
    return known


def command_hint(command, host):
    if not SAFE_HOST.fullmatch(host) or host == "all":
        return None
    target = f"localhost,{host}" if command == "crl-renew" and host != "localhost" else host
    return f"bin/control {command} --limit {shlex.quote(target)}"


class Plan:
    def __init__(self, host, values):
        self.host = host
        self.values = values = HostValues(values)
        values.setdefault("inventory_hostname", host)
        self.checks = []
        signing = values.get("windows_script_signing")
        self.private_paths = tuple(
            path
            for path in (
                values.get("apache_private_key_source"),
                values.get("apache_encrypted_key_source"),
                values.get("apache_private_key_target"),
                values.resolve(signing.get("pfx_src")) if isinstance(signing, dict) else None,
            )
            if isinstance(path, str)
        )

    def add(self, name, kind, location, where, **options):
        self.checks.append(
            dict(id=str(len(self.checks)), name=name, kind=kind, location=location, where=where, **options)
        )

    def problem(self, name, command=None):
        self.add(name, "configuration", "Hostvariablen", "none", command=command)

    def skip(self, name, reason):
        self.add(name, "skip", "Hostvariablen", "none", reason=reason)

    def public_path(self, value, windows=False):
        path = file_path(value, windows)
        path_type = PureWindowsPath if windows else Path
        if any(path_type(path) == path_type(private) for private in self.private_paths):
            raise ValueError
        return path

    def file(self, name, kind, path, where, **options):
        windows = where == "remote" and self.values["_report_platform"] == "windows"
        try:
            path = self.public_path(path, windows)
            for key in ("ca_file", "chain_file", "reference", "issuer"):
                if key in options:
                    options[key] = self.public_path(options[key])
        except (TypeError, ValueError):
            self.problem(name, options.get("command"))
        else:
            self.add(name, kind, path, where, **options)

    def tls(self, name, address, number, where, kind="https", tls_name=None, ca_file=None, command=None):
        try:
            address, number = hostname(address), port(number)
            tls_name = hostname(tls_name if tls_name is not None else address)
            ca = {"ca_file": self.public_path(ca_file)} if ca_file is not None else {}
        except (TypeError, ValueError):
            self.problem(name, command)
            return
        protocol = "smtp+starttls" if kind == "smtp" else "https"
        authority = f"[{address}]" if ":" in address else address
        self.add(
            name,
            kind,
            f"{protocol}://{authority}:{number}",
            where,
            address=address,
            port=number,
            tls_name=tls_name,
            command=command,
            **ca,
        )

    def url(self, name, value, where, ca_file=None, command=None):
        try:
            address, number = endpoint(value)
        except (TypeError, ValueError):
            self.problem(name, command)
        else:
            self.tls(name, address, number, where, ca_file=ca_file, command=command)


def plan_pki(plan, groups, crl_hosts):
    values = plan.values
    controller = values["_report_platform"] == "controller"
    root = values.get("pki_root_ca_source")
    if configured(root):
        plan.file("Root-CA Quelle", "root", root, "local")
        root_name = values.get("pki_root_ca_name", "managed-root")
        if isinstance(root_name, str) and re.fullmatch(r"[A-Za-z0-9_-]+", root_name):
            plan.file(
                "Root-CA Verteilung und Systemvertrauen",
                "installed_root",
                f"/usr/local/share/ca-certificates/{root_name}.crt",
                "local" if controller else "remote",
                ca_file=SYSTEM_CA,
                reference=root,
            )
        else:
            plan.problem("Root-CA Verteilung und Systemvertrauen")

    ca_dir = values.get("ca_dir")
    issuer = {"issuer": root} if configured(root) else {"issuer_missing": True}
    if controller and configured(ca_dir):
        command = "bin/control crl-renew --limit " + ",".join(["localhost", *crl_hosts])
        try:
            folder = Path(literal(ca_dir)) / "crl"
        except ValueError:
            plan.problem("Root-CRL Quelle", command)
        else:
            plan.file("Root-CRL Quelle (PEM)", "crl", str(folder / "root.crl.pem"), "local", command=command, **issuer)
            plan.file(
                "Root-CRL Quelle (DER)",
                "crl",
                str(folder / "root.crl"),
                "local",
                reference=str(folder / "root.crl.pem"),
                command=command,
                **issuer,
            )
    if not controller and "crl_distribution_hosts" in (groups or set()):
        command = command_hint("crl-renew", plan.host)
        try:
            # Use the deployment playbook's exact concatenation (including its configured separator).
            path = literal(values.get("crl_docker_target_dir")) + "root.crl"
            reference = (
                {"reference": str(Path(literal(ca_dir)) / "crl/root.crl")}
                if configured(ca_dir)
                else {"reference_missing": True}
            )
        except ValueError:
            plan.problem("Root-CRL Verteilung", command)
        else:
            plan.file(
                "Root-CRL Verteilung",
                "crl",
                path,
                "local" if controller else "remote",
                command=command,
                **reference,
                **issuer,
            )


def plan_apache(plan, groups):
    values = plan.values
    managed = "checkmk_webserver_hosts" in (groups or set())
    controller = values["_report_platform"] == "controller"
    if not managed and not controller:
        return
    command = command_hint("apache-certificate", plan.host) if managed else None
    ca = values.get("certificate_report_apache_ca_file")
    options = {"ca_file": ca} if configured(ca) else {}
    tls_name = values.get("certificate_report_apache_tls_name")
    url = values.get("checkmk_server_url")
    if tls_name is None and configured(url):
        # The separately reported Checkmk endpoint records an invalid HTTPS URL.
        with suppress(ValueError):
            tls_name, _ = endpoint(url)
    if tls_name is not None:
        try:
            options["tls_name"] = hostname(tls_name)
        except (ValueError, TypeError):
            plan.problem("Apache TLS-Name", command)
    if "tls_name" not in options:
        options["tls_name_missing"] = True
    if managed:
        target = values.get("apache_certificate_target")
        if target is None:
            try:
                directory = Path(literal(values.get("apache_certificate_directory", "/cert")))
                target = str(directory / literal(values.get("apache_certificate_target_filename", "cert.cert")))
            except ValueError:
                target = None
        plan.file(
            "Apache Server- und Zwischenzertifikate",
            "server",
            target,
            "local" if controller else "remote",
            command=command,
            **options,
        )

    source = values.get("apache_certificate_source")
    chain = values.get("apache_intermediate_source")
    directory = values.get("apache_certificate_source_directory")
    root, year = values.get("apache_certificate_root"), values.get("apache_certificate_year")
    if any(map(configured, (source, chain, directory, root, year))):
        try:
            if source is None or chain is None:
                if directory is None:
                    directory = str(Path(literal(root)) / literal(str(year) if year is not None else None))
                folder = Path(literal(directory))
                if source is None:
                    source = str(folder / literal(values.get("apache_certificate_filename", "certificate.crt")))
                if chain is None:
                    chain = str(folder / literal(values.get("apache_intermediate_filename", "intermediate1.crt")))
        except ValueError:
            plan.problem("Apache Quelle (Server- und Zwischenzertifikate)", command)
        else:
            plan.file(
                "Apache Quelle (Server- und Zwischenzertifikate)",
                "server",
                source,
                "local",
                command=command,
                chain_file=chain,
                **options,
            )


def plan_linux(plan, groups):
    values = plan.values
    features = values.get("features", {})
    if "opnsense_firewall" in (groups or set()):
        plan.skip("Postfix", "Postfix-Rolle ist für die Inventargruppe opnsense_firewall ausgeschlossen.")
        return
    relay = values.get("postfix_relay_host")
    try:
        if isinstance(features, dict) and "postfix" not in features and configured(relay):
            raise ValueError("the deployment play requires the feature switch")
        enabled = values.switch(features, "postfix")
    except ValueError:
        plan.problem("Postfix · features.postfix")
        return
    if not enabled:
        plan.skip("Postfix", "Postfix-Prüfungen sind deaktiviert (features.postfix).")
        return
    if not configured(relay):
        plan.skip("Postfix", "Die Postfix-Rolle hat keinen Relayhost konfiguriert.")
        return
    if groups is None:
        plan.problem("Postfix · Inventarzuständigkeit")
        return
    ca = values.get("postfix_relay_ca_src")
    ca_file = "/etc/postfix/relay-ca.pem" if configured(ca) else SYSTEM_CA
    if configured(ca):
        plan.file("Postfix Relay-CA Quelle", "ca", ca, "local")
        plan.file("Postfix Relay-CA installiert", "ca", ca_file, "remote", reference=ca)
    plan.tls(
        "Postfix Relay STARTTLS",
        relay,
        values.get("postfix_relay_port"),
        "remote",
        kind="smtp",
        tls_name=values.get("postfix_relay_tls_name"),
        ca_file=ca_file,
    )


def plan_checkmk(plan, groups):
    values = plan.values
    central = values["_report_platform"] == "controller" or "checkmk_webserver_hosts" in (groups or set())
    try:
        excluded = flag(values.get("checkmk_exclude", False))
    except ValueError:
        excluded = None
    if excluded is True:
        plan.skip("Checkmk", "Checkmk-Prüfungen sind für diesen Host ausgeschlossen (checkmk_exclude).")
        return
    if not central:
        if excluded is None:
            plan.problem("Checkmk · checkmk_exclude")
        return
    try:
        enabled = values.switch(values.get("features", {}), "checkmk")
    except ValueError:
        plan.problem("Checkmk · features.checkmk")
        return
    if not enabled:
        plan.skip("Checkmk", "Checkmk-Prüfungen sind deaktiviert (features.checkmk).")
        return
    if excluded is None:
        plan.problem("Checkmk · checkmk_exclude")
        return
    ca = values.get("certificate_report_checkmk_ca_file")
    plan.url("Checkmk HTTPS", values.get("checkmk_server_url"), "local", ca_file=ca)
    if values["_report_platform"] == "controller":
        for field, label in (
            ("checkmk_download_base_url", "Checkmk TLS-Agenten-Download"),
            ("checkmk_agent_download_url", "Checkmk TLS-Agenten-Download (explizit)"),
        ):
            if configured(values.get(field)):
                plan.url(label, values.get(field), "local", ca_file=ca)
    receiver_ca = values.get("certificate_report_checkmk_receiver_ca_file")
    if configured(receiver_ca):
        try:
            authority = urlsplit("//" + literal(values.get("checkmk_server")))
            if authority.path or authority.query or authority.fragment or authority.username is not None:
                raise ValueError
            plan.tls(
                "Checkmk Agent Receiver TLS",
                authority.hostname,
                authority.port if authority.port is not None else 8000,
                "local",
                tls_name=values.get("certificate_report_checkmk_receiver_tls_name"),
                ca_file=receiver_ca,
            )
        except ValueError:
            plan.problem("Checkmk Agent Receiver TLS")


def plan_windows(plan):
    values = plan.values
    plan.add("WinRM HTTPS Listener", "winrm", "WSMan:\\localhost\\Listener", "remote")
    signing = values.get("windows_script_signing", {})
    try:
        signing_enabled = values.switch(signing, "enabled")
        require_root = signing_enabled and values.switch(signing, "trust_self_signed_certificate")
    except ValueError:
        plan.problem("Windows Codesigning · Schalter")
        signing_enabled = False
    else:
        if not signing_enabled:
            plan.skip("Windows Codesigning", "Codesigning ist deaktiviert (windows_script_signing.enabled).")
    if signing_enabled:
        source = values.resolve(signing.get("public_certificate_src"))
        roots = values.resolve(signing.get("trusted_root_certificates", []))
        work = values.resolve(signing.get("work_root", r"C:\ProgramData\ScriptSigning"))
        if not isinstance(work, str) or not isinstance(roots, list):
            plan.problem("Windows Codesigning")
        else:
            folder = PureWindowsPath(work) / "certificates"
            plan.file("Windows Codesigning-Publisher Quelle", "signer", source, "local")
            plan.file(
                "Windows Codesigning-Publisher und Trust",
                "publisher",
                str(folder / "publisher.cer"),
                "remote",
                reference=source,
                require_root=require_root,
            )
            for index, root in enumerate(roots, 1):
                root = values.resolve(root)
                plan.file(f"Windows Codesigning Root-CA Quelle {index}", "ca", root, "local")
                if isinstance(root, str):
                    digest = hashlib.sha256(root.encode()).hexdigest()
                    plan.file(
                        f"Windows Codesigning Root-CA Trust {index}",
                        "windows_root",
                        str(folder / f"{digest}.cer"),
                        "remote",
                        reference=root,
                    )
    transport = values.get("windows_fluent_bit_transport", "tls")
    try:
        fluent_bit_enabled = flag(values.get("windows_fluent_bit_enabled", False))
    except ValueError:
        plan.problem("Fluent Bit · windows_fluent_bit_enabled")
        return
    if not fluent_bit_enabled or transport == "udp":
        plan.skip("Fluent Bit Receiver-CA", "Fluent Bit ist deaktiviert oder verwendet UDP ohne TLS.")
    elif transport != "tls":
        plan.problem("Fluent Bit Receiver-CA")
    else:
        ca_path = values.get("windows_fluent_bit_ca_src")
        root = values.get("windows_fluent_bit_root", r"C:\ProgramData\AnsibleFluentBit")
        plan.file("Fluent Bit Receiver-CA Quelle", "ca", ca_path, "local")
        if isinstance(root, str):
            plan.file(
                "Fluent Bit Receiver-CA installiert",
                "ca",
                str(PureWindowsPath(root) / "receiver-ca.pem"),
                "remote",
                reference=ca_path,
            )
        else:
            plan.problem("Fluent Bit Receiver-CA installiert")


def plan_extras(plan, platform):
    values = plan.values
    for key in ("certificate_report_files", "certificate_report_https_endpoints"):
        entries = values.get(key, [])
        if not isinstance(entries, list):
            plan.problem(key)
            continue
        for index, entry in enumerate(entries, 1):
            entry = values.resolve(entry)
            label = f"{key} {index}"
            if isinstance(entry, str):
                entry = {"path" if key.endswith("_files") else "url": entry}
            if not isinstance(entry, dict):
                plan.problem(label)
                continue
            entry = {key: values.resolve(value) for key, value in entry.items()}
            try:
                label += " · " + literal(entry.get("name", "Datei" if key.endswith("_files") else "HTTPS"))
                on_controller = flag(entry.get("controller", False))
            except ValueError:
                plan.problem(label)
                continue
            if key.endswith("_files"):
                kind = entry.get("kind", "cert")
                where = "local" if platform == "controller" or on_controller else "remote"
                if kind not in ("cert", "ca", "root", "crl"):
                    plan.problem(label)
                else:
                    issuer = {"issuer": entry["issuer"]} if entry.get("issuer") is not None else {}
                    plan.file(label, kind, entry.get("path"), where, **issuer)
            else:
                where = "remote" if platform == "linux" and not on_controller else "local"
                if "url" in entry:
                    plan.url(label, entry["url"], where, ca_file=entry.get("ca_file"))
                else:
                    plan.tls(
                        label,
                        entry.get("host"),
                        entry.get("port", 443),
                        where,
                        tls_name=entry.get("tls_name"),
                        ca_file=entry.get("ca_file"),
                    )


def make_plans(hosts, group_data):
    plans = []
    crl_hosts = sorted(
        host
        for host, groups in group_data.items()
        if "crl_distribution_hosts" in groups
        and SAFE_HOST.fullmatch(host)
        and host not in {"localhost", "all"}
        and host in hosts
        and isinstance(hosts.get(host), dict)
        and hosts[host].get("_report_platform") == "linux"
    )
    for host, values in hosts.items():
        if not isinstance(values, dict):
            plan = Plan(host, {})
            plan.problem("Zertifikate · Hostvariablen")
            plans.append(plan)
            continue
        plan = Plan(host, values)
        plans.append(plan)
        platform = values.get("_report_platform")
        groups = group_data.get(host)
        components = []
        if platform in ("linux", "controller"):
            if groups is None:
                plan.problem("Inventargruppen für Apache- und CRL-Verteilung")
            components += [
                ("Root-CA und CRL", plan_pki, (groups, crl_hosts)),
                ("Apache", plan_apache, (groups,)),
                ("Checkmk", plan_checkmk, (groups,)),
            ]
        if platform == "linux":
            components.append(("Postfix", plan_linux, (groups,)))
        if platform == "windows":
            components += [("Windows-Zertifikate", plan_windows, ()), ("Checkmk", plan_checkmk, (groups,))]
        if platform not in ("linux", "windows", "controller"):
            plan.problem("Zertifikate · _report_platform")
            continue
        components.append(("Zusätzliche Zertifikatsprüfungen", plan_extras, (platform,)))
        for name, add_checks, args in components:
            try:
                add_checks(plan, *args)
            except (TypeError, ValueError, OverflowError):
                plan.problem(name)
    return plans


def remote_observations(project, plans, now):
    binary = ansible_bin(project, "ansible-playbook")
    selected = {}
    results = {}
    for slot, plan in enumerate(plans):
        checks = [check for check in plan.checks if check["where"] == "remote"]
        if not checks:
            continue
        platform = plan.values["_report_platform"]
        ssh_args = ""
        if platform == "linux":
            ssh_args = plan.values.get("ansible_ssh_args", os.environ.get("ANSIBLE_SSH_ARGS", DEFAULT_SSH_ARGS))
        if (
            not SAFE_HOST.fullmatch(plan.host)
            or plan.host in {"all", "ungrouped"}
            or not isinstance(ssh_args, str)
            or re.search(r"\{\{|\{%|[\x00-\x1f\x7f]", ssh_args)
        ):
            results[plan.host] = {check["id"]: {"problem": "configuration"} for check in checks}
            continue
        selected[plan.host] = {
            "platform": platform,
            "slot": slot,
            "ssh_args": ssh_args,
            "payload": {"now": now, "checks": checks},
        }
    if not binary or not selected:
        return results
    with TemporaryDirectory(prefix="certificate-report-") as directory:
        stage = Path(directory)
        params = stage / "params.json"
        with os.fdopen(os.open(params, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
            json.dump({"certificate_read_plan": selected, "certificate_read_spool": str(stage)}, stream)
        command = [
            binary,
            str(project / "playbooks/pki/certificate_report_read.yml"),
            "--limit",
            ",".join(selected),
            "--extra-vars",
            "@" + str(params),
        ]
        # Completed hosts keep their measurements, even if another host timed out.
        with suppress(OSError, subprocess.SubprocessError):
            subprocess.run(  # noqa: S603 - fixed collector playbook with separate parameters
                command,
                cwd=project,
                env=ansible_env(project),
                stdin=subprocess.DEVNULL,
                capture_output=True,
                timeout=300,
                check=False,
            )
        for host, plan in selected.items():
            path = stage / f"{plan['slot']}.json"
            try:
                if path.stat().st_size > 16 * 1024 * 1024:
                    results[host] = {"observations": None}
                    continue
                value = json.loads(path.read_text())
                results[host] = value if isinstance(value, dict) else {"observations": None}
            except OSError:
                continue
            except (ValueError, RecursionError):
                results[host] = {"observations": None}
        return results


def thresholds(values, kind):
    if kind == "crl":
        suffix, default_warn, default_crit = "crl_", 7, 2
    elif kind in {"root", "installed_root", "windows_root"}:
        suffix, default_warn, default_crit = "root_", 180, 90
    else:
        suffix, default_warn, default_crit = "", 30, 7
    warn = values.get(f"certificate_report_{suffix}warn_days", default_warn)
    crit = values.get(f"certificate_report_{suffix}crit_days", default_crit)
    if not all(re.fullmatch(r"[0-9]+", str(value)) for value in (warn, crit)) or int(crit) > int(warn):
        raise ValueError
    return int(warn), int(crit)


def name_matches(cert, name):
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        san = None
    try:
        address = ipaddress.ip_address(name)
    except ValueError:
        names = san.get_values_for_type(x509.DNSName) if san else []
        if not names:
            names = [entry.value for entry in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)]
        labels = name.lower().split(".")
        for candidate in names:
            pattern = candidate.lower().rstrip(".").split(".")
            if pattern == labels or (pattern[0] == "*" and len(pattern) == len(labels) and pattern[1:] == labels[1:]):
                return True
        return False
    return san is not None and address in san.get_values_for_type(x509.IPAddress)


def describe_dates(objects, start, end, now, limits):
    expires = min((value.timestamp() for value in end if value is not None), default=None)
    days = math.floor((expires - now) / DAY) if expires is not None else None
    issues = []
    if any(value.timestamp() > now for value in start):
        issues.append(("crit", f"{objects} noch nicht gültig."))
    if any(value is None for value in end):
        issues.append(("error", "Mindestens ein Objekt hat kein nextUpdate."))
    if expires is not None:
        warn, crit = limits
        if expires <= now:
            issues.append(("crit", f"{objects} abgelaufen."))
        elif expires - now <= crit * DAY:
            issues.append(("crit", f"{objects} höchstens noch {crit} Tage gültig."))
        elif expires - now <= warn * DAY:
            issues.append(("warn", f"{objects} höchstens noch {warn} Tage gültig."))
    return expires, days, issues


def reference_objects(path, crl, cache):
    key = path, crl
    if key not in cache:
        try:
            cache[key] = public.file_objects(path, b"X509 CRL" if crl else b"CERTIFICATE")
        except (OSError, ValueError, RuntimeError):
            cache[key] = None
    return cache[key]


def signed_by_root(crls, path, cache):
    issuers = reference_objects(path, False, cache)
    if not issuers or len(issuers) != 1:
        return ("error", "Konfiguriertes CA-Zertifikat zur CRL-Signaturprüfung nicht verfügbar.")
    root = x509.load_der_x509_certificate(issuers[0])
    if any(crl.issuer != root.subject or not crl.is_signature_valid(root.public_key()) for crl in crls):
        return ("crit", "CRL-Aussteller oder Signatur stimmt nicht mit der konfigurierten CA überein.")
    return None


def certificate_issues(objects, check, result):
    issues = []
    kind = check["kind"]
    leaf = objects[0]
    if kind in {"root", "installed_root", "ca", "windows_root"}:
        for cert in objects:
            try:
                is_ca = cert.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
            except x509.ExtensionNotFound:
                is_ca = False
            if not is_ca:
                issues.append(("crit", "Mindestens ein CA-Zertifikat ist nicht als CA zugelassen."))
                break
    if kind in {"root", "installed_root"}:
        if len(objects) != 1:
            issues.append(("error", "Für die Root-CA wird genau ein öffentliches Zertifikat erwartet."))
        try:
            leaf.verify_directly_issued_by(leaf)
        except (ValueError, UnsupportedAlgorithm, InvalidSignature):
            issues.append(("crit", "Root-CA ist nicht gültig selbstsigniert."))
    if kind in {"signer", "publisher"}:
        try:
            usage = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            code_signing = ExtendedKeyUsageOID.CODE_SIGNING in usage
        except x509.ExtensionNotFound:
            code_signing = False
        if not code_signing:
            issues.append(("crit", "Publisher-Zertifikat ist nicht für Codesigning ausgewiesen."))
    if result.get("chain_valid") is False:
        issues.append(("crit", "Windows kann die Zertifikatskette für diesen Verwendungszweck nicht bestätigen."))
    if result.get("publisher_trusted") is False:
        issues.append(("crit", "Publisher fehlt im Zertifikatsspeicher LocalMachine\\TrustedPublisher."))
    if result.get("root_trusted") is False:
        issues.append(("crit", "Zertifikat fehlt im Zertifikatsspeicher LocalMachine\\Root."))
    if check.get("tls_name") and not name_matches(leaf, check["tls_name"]):
        issues.append(("crit", "Der konfigurierte TLS-Name stimmt nicht mit dem Zertifikat überein."))
    return issues


def evaluate(plan, check, result, now, cache):
    kind = check["kind"]
    issues = []
    expires = days = None
    problem = result.get("problem")
    if problem:
        issues.append(PROBLEMS.get(problem, PROBLEMS["verification"]))
    code = result.get("verify")
    if code:
        issues.append(("crit", VERIFY.get(code, f"Vertrauenskette nicht bestätigt (OpenSSL-Prüfcode {code}).")))
    if result.get("objects"):
        if check.get("issuer_missing"):
            issues.append(("unknown", "CRL-Signatur nicht geprüft; pki_root_ca_source für den Aussteller setzen."))
        if check.get("reference_missing"):
            issues.append(("unknown", "Kein CRL-Quellvergleich möglich; ca_dir für den Verteiler setzen."))
        if check.get("tls_name_missing"):
            issues.append(("unknown", "Apache-Hostname nicht ableitbar; certificate_report_apache_tls_name setzen."))
        try:
            objects = [base64.b64decode(value, validate=True) for value in result["objects"]]
            if kind == "crl":
                crls = [x509.load_der_x509_crl(value) for value in objects]
                start = [crl.last_update_utc for crl in crls]
                end = [crl.next_update_utc for crl in crls]
                object_label = "CRL"
                if check.get("issuer"):
                    error = signed_by_root(crls, check["issuer"], cache)
                    if error:
                        issues.append(error)
            else:
                certificates = [x509.load_der_x509_certificate(value) for value in objects]
                start = [cert.not_valid_before_utc for cert in certificates]
                end = [cert.not_valid_after_utc for cert in certificates]
                object_label = "Mindestens ein Zertifikat"
                issues.extend(certificate_issues(certificates, check, result))
            try:
                limits = thresholds(plan.values, kind)
            except ValueError:
                issues.append(("error", "Ablaufschwellen sind ungültig."))
                limits = (0, 0)
            expires, days, date_issues = describe_dates(object_label, start, end, now, limits)
            issues.extend(date_issues)
            if check.get("reference"):
                reference = reference_objects(check["reference"], kind == "crl", cache)
                if reference is None:
                    issues.append(("error", "Konfigurierte öffentliche Vergleichsquelle nicht verfügbar."))
                else:
                    measured = objects[:1] if kind == "publisher" else objects
                    if set(reference) != set(measured):
                        issues.append(("crit", "Verteiltes Objekt weicht von der konfigurierten Quelle ab."))
        except (AttributeError, TypeError, ValueError, UnsupportedAlgorithm):
            issues.append(PROBLEMS["unreadable"])
    elif not issues:
        issues.append(PROBLEMS["verification"])
    return expires, days, issues


def make_row(host, check, expires, days, issues, previous):
    severity = {"warn": 1, "unknown": 2, "error": 3, "crit": 4}
    data = {"location": check["location"], "expires": expires, "days": days}
    if check["kind"] == "skip":
        state = "skip"
        message = check["reason"]
    elif issues:
        state = max((state for state, _ in issues), key=severity.__getitem__)
        message = " ".join(dict.fromkeys(message for _, message in issues))
        command = check.get("command")
        if command and command.startswith("bin/control crl-renew "):
            message += f" CA und Verteilung prüfen; eine nötige Erneuerung mit `{command}` separat freigeben lassen."
        elif command:
            message += f" Quelle und TLS-Ziel prüfen; eine nötige Apache-Bereitstellung mit `{command}` vorbereiten."
        else:
            message += " " + GUIDANCE
        if command:
            data["command"] = command
        if expires is None:
            for row in previous:
                if isinstance(row, dict) and row.get("name") == check["name"]:
                    last = row.get("data") or {}
                    stale = (
                        (last.get("expires") or last.get("last_known_expires"))
                        if (isinstance(last, dict) and last.get("location") == check["location"])
                        else None
                    )
                    if type(stale) in (float, int) and -62135596800 <= stale <= 253402300799:
                        data["last_known_expires"] = stale
                    break
    else:
        state = "ok"
        date = datetime.fromtimestamp(expires, tz=UTC).strftime("%Y-%m-%d %H:%M UTC")
        message = f"Geprüft; frühester Ablauf {date}."
    return {
        "host": host,
        "service": "certificates",
        "name": check["name"],
        "state": state,
        "message": message,
        "data": data,
    }


def measurement(value):
    if not isinstance(value, dict):
        return {"problem": "measurement"}
    for key in ("chain_valid", "publisher_trusted", "root_trusted"):
        if key in value and type(value[key]) is not bool:
            return {"problem": "measurement"}
    if "verify" in value and type(value["verify"]) is not int:
        return {"problem": "measurement"}
    if "problem" in value and not isinstance(value["problem"], str):
        return {"problem": "measurement"}
    if "objects" in value:
        objects = value["objects"]
        if not isinstance(objects, list) or not all(isinstance(obj, str) for obj in objects):
            return {"problem": "measurement"}
    return value


def winrm_observations(plan, check, result, remote, now):
    """Report each configured binding and verify the actual HTTPS peer separately."""
    listeners = result.get("listeners")
    valid_listeners = []
    if not isinstance(listeners, list):
        yield check, result if result.get("problem") else {"problem": "measurement"}
    elif not listeners:
        yield check, {"problem": "listener_certificate"}
    else:
        for index, listener in enumerate(listeners, 1):
            entry = {**check, "name": f"{check['name']} {index}"}
            location = f"{check['location']} #{index}"
            entry["location"] = location
            listener = measurement(listener)
            if listener.get("problem") == "measurement" or type(listener.get("enabled")) is not bool:
                yield entry, {"problem": "measurement"}
                continue
            valid_listeners.append(listener)
            listener = listener.copy()
            try:
                entry["tls_name"] = hostname(listener["hostname"])
                location += f" ({entry['tls_name']}:{port(listener['port'])})"
            except (KeyError, TypeError, ValueError):
                # WSMan permits an empty Hostname; use the verified connection name in that case.
                try:
                    entry["tls_name"] = hostname(remote.get("connection_name"))
                except ValueError:
                    listener["problem"] = "configuration"
            entry["location"] = location
            errors = []
            if not listener.get("enabled"):
                errors.append(("crit", "Der HTTPS-Listener ist deaktiviert."))
            yield entry, {**listener, "extra_issues": errors}
    if remote.get("guard_failed"):
        return
    values = plan.values
    address = remote.get("connection_name", values.get("ansible_winrm_host", values.get("ansible_host", plan.host)))
    number = remote.get("connection_port", values.get("ansible_port", 5986))
    ca = remote.get("connection_ca", values.get("ansible_winrm_ca_trust_path"))
    tls_plan = Plan(plan.host, values)
    tls_plan.tls("WinRM HTTPS TLS-Gegenstelle", address, number, "local", ca_file=ca)
    peer_check = tls_plan.checks[0]
    if peer_check["kind"] == "configuration":
        yield peer_check, {"problem": "configuration"}
        return
    peer = measurement(public.probe(peer_check, now))
    if peer.get("objects") and valid_listeners:
        expected = {
            listener["objects"][0]
            for listener in valid_listeners
            if str(listener.get("port")) == str(number) and listener.get("enabled") and listener.get("objects")
        }
        if peer["objects"][0] not in expected:
            peer["extra_issues"] = [
                ("crit", "TLS-Gegenstelle verwendet kein Zertifikat aus der aktiven WinRM-Listenerbindung.")
            ]
    yield peer_check, peer


def collect(project: Path, hosts: dict[str, dict], now: float, previous: dict) -> list[dict]:
    """Return one independent status per configured check without changing managed hosts."""
    if not hosts:
        return []
    project = project.resolve()
    linux = {
        host: values
        for host, values in hosts.items()
        if isinstance(values, dict) and values.get("_report_platform") in ("linux", "controller")
    }
    plans = make_plans(hosts, membership(project, linux))
    try:
        observations = remote_observations(project, plans, now)
    except (OSError, ValueError, TypeError, subprocess.SubprocessError):
        observations = {}
    if not isinstance(observations, dict):
        observations = {}
    rows = []
    cache = {}
    for plan in plans:
        remote = observations.get(plan.host, {})
        if not isinstance(remote, dict):
            remote = {"observations": None}
        measurements = remote.get("observations", remote)
        old_rows = previous.get(plan.host, []) if isinstance(previous, dict) else []
        if not isinstance(old_rows, list):
            old_rows = []
        if not plan.checks:
            rows.append(
                {
                    "host": plan.host,
                    "service": "certificates",
                    "name": "Zertifikate",
                    "state": "skip",
                    "message": "Keine vom Controller verwaltete Zertifikatsprüfung für diesen Host konfiguriert.",
                    "data": {"location": "Hostvariablen", "expires": None, "days": None},
                }
            )
        for check in plan.checks:
            if check["kind"] == "skip":
                rows.append(make_row(plan.host, check, None, None, [], old_rows))
                continue
            try:
                if check["where"] == "local":
                    result = public.probe(check, now)
                elif check["where"] == "remote":
                    missing = "winrm_guard" if remote.get("guard_failed") is True else "transport"
                    result = (
                        measurements.get(check["id"], {"problem": missing})
                        if isinstance(measurements, dict)
                        else {"problem": "measurement"}
                    )
                else:
                    result = {"problem": "configuration"}
                result = measurement(result)
                pairs = (
                    winrm_observations(plan, check, result, remote, now)
                    if check["kind"] == "winrm"
                    else [(check, result)]
                )
                for observed, measured in pairs:
                    expires, days, issues = evaluate(plan, observed, measured, now, cache)
                    issues.extend(measured.get("extra_issues", []))
                    rows.append(make_row(plan.host, observed, expires, days, issues, old_rows))
            except Exception:
                # This is the per-probe boundary. Unexpected inputs must not end the other probes;
                # raw exceptions may contain values that must not appear in the report.
                rows.append(make_row(plan.host, check, None, None, [PROBLEMS["measurement"]], old_rows))
    return rows
