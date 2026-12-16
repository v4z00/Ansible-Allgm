"""Complete a standalone installation from the verified temporary Allgm checkout."""

import argparse
import fcntl
import os
from pathlib import Path
import stat
import subprocess
import sys
import tempfile

import github_https
import install_controller as installer

BASE = Path(__file__).resolve().parents[1]
TARGET = Path("/root/ansible")
sys.path.insert(0, str(BASE / "update_check"))
import staging_manifest  # noqa: E402 - Resolve checkout-local imports after setting up the module search path.


def verify_checkout(repo, name):
    installer.verify_checkout(repo, name)
    print(f"{name}: SHA-256 geprüft.", flush=True)


def save_token(source, destination):
    # Walk from the trusted root home. A symlink must never redirect the private file.
    path = Path(destination)
    if not path.is_relative_to("/root/.config") or ".." in path.parts or path.is_relative_to(TARGET):
        raise ValueError("Ungültiger Ablageort für den Token")
    for folder in reversed(path.parents):
        if folder == Path("/"):
            continue
        folder.mkdir(mode=0o700, exist_ok=True)
        info = folder.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise ValueError("Token-Verzeichnis muss root gehören und gegen fremde Schreibzugriffe geschützt sein")
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1:
            raise ValueError("Unsichere vorhandene Token-Datei")
    value = github_https.read_token(source, TARGET)
    if path == Path(source):
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as output:
        tmp = Path(output.name)
        try:
            os.fchmod(output.fileno(), 0o600)
            output.write(value + b"\n")
            output.flush()
            os.fsync(output.fileno())
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


def install(profile, token_file, destination, addon_urls=(), addon_tokens=(), lang=None):
    urls = installer.addon.assignments(addon_urls)
    tokens = installer.addon.assignments(addon_tokens)
    if not tokens.keys() <= urls.keys():
        raise ValueError("A token requires the corresponding add-on URL")
    requested = {value.partition("=")[0].casefold(): value.partition("=")[0] for value in addon_urls}
    if "allgm" in urls or profile.casefold() in urls:
        raise ValueError("Duplicate module name")
    if profile != "Allgm" and not os.environ.get("ANSIBLE_VERIFIED_RELEASES"):
        # A branch clone only proves its own consistency. Stop before fetching it or storing a token.
        raise installer.release_trust.ReleaseError("release.install")
    if TARGET.is_symlink() or (TARGET.exists() and not TARGET.is_dir()):
        raise ValueError("Eigenes Controller-Verzeichnis ohne Symlink erforderlich")
    fresh = not TARGET.exists() or not any(TARGET.iterdir())
    if not fresh:
        receipt = TARGET / installer.RECEIPT
        if not receipt.is_file() or receipt.is_symlink():
            raise ValueError("Bestandscontroller zuerst mit dem passenden Checkout-Installer und --update migrieren")
        if installer.read_json(receipt).get("profile") not in {"allgm", profile.lower()}:
            raise ValueError("Dieses Profil passt nicht zum installierten Controller")
        state = installer.parse_versions(installer.version_lines(TARGET / installer.VERSIONS, optional=True))
        for module in {"Allgm", profile} & state.keys():
            url = state[module][1]
            if url and url.removesuffix(".git").lower() != installer.module_url(module).removesuffix(".git").lower():
                raise ValueError("GitHub-Konto und vorhandene versions.txt passen nicht zusammen")

    verify_checkout(BASE, "Allgm")
    command = [str(BASE / "bin/install-controller"), "--target", str(TARGET)]
    env = dict(os.environ)
    env.pop("ANSIBLE_STAGING_SOURCE", None)
    env.pop("ANSIBLE_STAGING_OVERLAY", None)
    if profile != "Allgm":
        overlay = BASE.parent / f"Ansible-{profile}"
        github_https.clone_main(installer.module_url(profile), overlay, token_file, TARGET)
        verify_checkout(overlay, profile)
        # The base installer treats the overlay as data and binds it to its signed release.
        env.update(ANSIBLE_STAGING_SOURCE=str(overlay), ANSIBLE_STAGING_OVERLAY=profile)
    if lang:
        command += ["--lang", lang]
    for key, url in urls.items():
        name = requested[key]
        checkout = BASE.parent / ("addon-" + name)
        github_https.clone_main(url, checkout, tokens.get(key, ""), TARGET)
        installer.addon.descriptor(checkout, name)
        command += ["--addon", str(checkout), "--addon-url", f"{name}={url}"]
        if key in tokens:
            command += ["--addon-token-file", f"{name}={tokens[key]}"]
    if token_file:
        if destination:
            save_token(token_file, destination)
        command += ["--token-file", destination or token_file]
    # All modules are prepared together and committed in one operation.
    subprocess.run(command, env=env, check=True)  # noqa: S603 - Run the base installer with separate arguments.


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=staging_manifest.profile_name)
    parser.add_argument("--token-file", default="")
    parser.add_argument("--save-token-to")
    parser.add_argument("--lang", choices=("de", "en"))
    parser.add_argument("--addon", action="append", default=[], metavar="NAME=HTTPS_URL")
    parser.add_argument("--addon-token-file", action="append", default=[], metavar="NAME=PATH")
    args = parser.parse_args()
    try:
        # Serialize concurrent pipe installers.
        fd = os.open(TARGET.parent, os.O_DIRECTORY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            install(args.profile, args.token_file, args.save_token_to, args.addon, args.addon_token_file, args.lang)
        finally:
            os.close(fd)
    except BlockingIOError:
        sys.exit("Ein Pipe-Installer läuft bereits.")
    except subprocess.CalledProcessError:
        sys.exit("Controllerinstallation fehlgeschlagen.")
    except installer.release_trust.ReleaseError as error:
        sys.exit(installer.release_error_text(error))
    except (ValueError, OSError) as error:
        sys.exit(str(error))
