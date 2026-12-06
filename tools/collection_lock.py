"""Install or refresh exact Ansible Galaxy artifacts listed in the controller lock."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
from urllib.request import urlopen

import yaml


GALAXY = "https://galaxy.ansible.com/api/v3/plugin/ansible/content/published/collections"
NAME = re.compile(r"[a-z0-9_]+\.[a-z0-9_]+")
VERSION = re.compile(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}")
HASH = re.compile(r"[a-f0-9]{64}")


def requirements(path):
    entries = yaml.safe_load(path.read_text(encoding="utf-8"))["collections"]
    versions = {}
    for entry in entries:
        name, version = entry["name"], entry["version"]
        if not (NAME.fullmatch(name) and VERSION.fullmatch(version)) or name in versions:
            raise ValueError(f"Expected a unique collection with an exact version: {name}")
        versions[name] = version
    return versions


def filename(name, version):
    return f"{name.replace('.', '-')}-{version}.tar.gz"


def fetch_archive(name, version, digest, scratch):
    if not isinstance(digest, str) or not HASH.fullmatch(digest):
        raise ValueError(f"Missing or invalid SHA-256 for {name} {version}")
    archive = scratch / filename(name, version)
    actual = hashlib.sha256()
    with urlopen(f"{GALAXY}/artifacts/{archive.name}", timeout=60) as source, archive.open("wb") as target:  # noqa: S310 - URL is fixed HTTPS with validated name and version.
        for block in iter(lambda: source.read(1024 * 1024), b""):
            actual.update(block)
            target.write(block)
    if actual.hexdigest() != digest:
        raise ValueError(f"SHA-256 mismatch for {name} {version}")
    return archive


def install(versions, lock, galaxy, destination):
    entries = json.loads(lock.read_text(encoding="utf-8")) if lock.is_file() else {}
    artifacts = entries.get("collections", {})
    if entries.get("schema") != 1 or artifacts.keys() != versions.keys():
        raise ValueError("Collection lock must contain exactly the collections in requirements-extra.yml")
    with tempfile.TemporaryDirectory(prefix="controller-collections-") as directory:
        archives = []
        for name, version in versions.items():
            entry = artifacts[name]
            if entry.get("version") != version:
                raise ValueError(f"Collection lock version mismatch for {name}")
            archives.append(fetch_archive(name, version, entry.get("sha256"), Path(directory)))
        if archives:
            subprocess.run(  # noqa: S603 - controlled Galaxy executable and verified archive paths.
                [
                    str(galaxy),
                    "collection",
                    "install",
                    "--no-deps",
                    "--force",
                    "-p",
                    str(destination),
                    *map(str, archives),
                ],
                check=True,
            )


def refresh(versions, lock):
    artifacts = {}
    with tempfile.TemporaryDirectory(prefix="controller-collection-lock-") as directory:
        for name, version in versions.items():
            with urlopen(f"{GALAXY}/index/{name.replace('.', '/')}/versions/{version}/", timeout=60) as response:  # noqa: S310 - fixed HTTPS origin and validated path components.
                artifact = json.load(response)["artifact"]
            if artifact.get("filename") != filename(name, version):
                raise ValueError(f"Unexpected Galaxy artifact name for {name}")
            digest = artifact.get("sha256")
            fetch_archive(name, version, digest, Path(directory))
            artifacts[name] = {"version": version, "sha256": digest}
    lock.write_text(
        json.dumps({"schema": 1, "collections": artifacts}, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--requirements", type=Path, default=Path("requirements-extra.yml"))
    parser.add_argument("--lock", type=Path, default=Path("collections.lock.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("refresh")
    installer = commands.add_parser("install")
    installer.add_argument("--galaxy", type=Path, required=True)
    installer.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    try:
        versions = requirements(args.requirements)
        if args.command == "install":
            install(versions, args.lock, args.galaxy, args.destination)
        else:
            refresh(versions, args.lock)
    except (AttributeError, KeyError, OSError, TypeError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Collection lock: {error}\n")


if __name__ == "__main__":
    main()
