#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
exec python3 - "$@" <<'PY'
import argparse
import hashlib
import os
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import yaml


def plugin_names(settings, key, pattern):
    names = settings.get(key, [])
    if not isinstance(names, list) or not all(
        isinstance(name, str) and re.fullmatch(pattern, name) for name in names
    ):
        raise ValueError(f"{key} must list valid plugin filenames.")
    if len(set(names)) != len(names):
        raise ValueError(f"{key} contains repeated plugin filenames.")
    return names


def downloads(settings, platform):
    artifacts = {}
    if platform != "windows":
        version = settings.get("checkmk_agent_version", "")
        if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", version):
            raise ValueError("checkmk_agent_version must be a non-empty package version.")
        artifacts["check-mk-agent.deb"] = (f"check-mk-agent_{version}-1_all.deb", 0o600)
        for name in plugin_names(settings, "checkmk_linux_plugins", r"[A-Za-z0-9][A-Za-z0-9_.-]*"):
            artifacts[f"plugins/{name}"] = (f"plugins/{name}", 0o755)
    if platform != "linux":
        artifacts["check_mk_agent.msi"] = ("windows/check_mk_agent.msi", 0o600)
        for name in plugin_names(
            settings, "checkmk_windows_plugins", r"[A-Za-z0-9][A-Za-z0-9_.-]*\.(ps1|exe|cmd|bat|vbs)"
        ):
            artifacts[f"windows/plugins/{name}"] = (f"windows/plugins/{name}", 0o600)
    return artifacts


def main(platform):
    settings = yaml.safe_load(Path("group_vars/all/settings.yml").read_text(encoding="utf-8"))
    if not isinstance(settings, dict):
        raise ValueError("group_vars/all/settings.yml must be a YAML mapping.")
    base = settings.get("checkmk_download_base_url", "")
    if not isinstance(base, str):
        raise ValueError("checkmk_download_base_url must be an HTTPS URL.")
    base = base.rstrip("/")
    url = urlsplit(base)
    if (
        url.scheme != "https" or not url.hostname or url.username is not None
        or url.query or url.fragment or re.search(r"\s", base)
    ):
        raise ValueError("checkmk_download_base_url must be an HTTPS URL without credentials, query or fragment.")
    tls = settings.get("tls_validate_certs", {})
    if not isinstance(tls, dict):
        raise ValueError("tls_validate_certs must be a YAML mapping.")
    default_verify = settings.get("tls_validate_certs_default", True)
    if (
        os.environ.get("CHECKMK_DOWNLOAD_INSECURE", "0") != "0"
        or any(tls.get(key, default_verify) is not True for key in ("checkmk_agent_download", "checkmk_plugin_download"))
    ):
        raise ValueError("Checkmk downloads require TLS certificate verification. Configure a trusted CA.")

    artifacts = downloads(settings, platform)
    pins = settings.get("checkmk_artifact_sha256", {})
    if not isinstance(pins, dict):
        raise ValueError("checkmk_artifact_sha256 must be a YAML mapping.")
    for name in artifacts:
        digest = pins.get(name, "")
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Set an independently trusted SHA-256 in checkmk_artifact_sha256 for {name}.")

    destination = Path("artifacts/checkmk")
    destination.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".download-", dir=destination) as workspace:
        staging = Path(workspace)
        for name, (source, mode) in artifacts.items():
            path = staging / name
            path.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["curl", "--disable", "--fail", "--location", "--show-error", "--globoff",
                 "--proto", "=https", "--proto-redir", "=https", "--output", str(path),
                 "--url", f"{base}/{source}"],
                check=True,
            )
            checksum = hashlib.sha256()
            with path.open("rb") as handle:
                for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                    checksum.update(chunk)
            if checksum.hexdigest() != pins[name]:
                raise ValueError(f"Checkmk artifact checksum mismatch: {name}")
            path.chmod(mode)
        for name in artifacts:
            target = destination / name
            target.parent.mkdir(parents=True, exist_ok=True)
            (staging / name).replace(target)
    print(f"Verified Checkmk artifacts saved under {destination.resolve()}.")


parser = argparse.ArgumentParser(description="Download and verify Checkmk artifacts.")
parser.add_argument("--platform", choices=("linux", "windows", "all"), default="linux")
try:
    main(parser.parse_args().platform)
except (OSError, ValueError, subprocess.CalledProcessError, yaml.YAMLError) as exc:
    parser.exit(1, f"{exc}\n")
PY
