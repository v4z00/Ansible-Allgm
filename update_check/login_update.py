"""Show a short release notice in the interactive controller login shell."""

from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "tools")]
from controller_i18n import configure, tr  # noqa: E402 - Load the installed controller catalog.
import install_controller as install  # noqa: E402 - Reuse the local module registration parser.
import release_trust as trust  # noqa: E402 - Use the same verifier as manual update.

CACHE_SECONDS = 900
CHECK_SECONDS = 2.0


def known_releases(root, policy, history):
    receipt = trust.read_protected(root / install.RECEIPT, trust.RECEIPT_LIMIT, private=True)
    versions = trust.read_protected(root / install.VERSIONS, 32 * 1024, private=True)
    identity = hashlib.sha256(receipt + b"\0" + versions).hexdigest()
    cache = history.path.with_suffix(".login.json")
    try:
        saved = trust.load_json(cache)
        if (
            saved["identity"] == identity
            and saved["policy"] == policy.generation
            and 0 <= time.time() - saved["checked"] < CACHE_SECONDS
        ):
            return saved["updates"]
    except (OSError, KeyError, TypeError, ValueError):
        pass
    installed = json.loads(receipt)["modules"]
    rows = {name.casefold(): row for name, row in install.parse_versions(versions.decode().splitlines()).items()}
    deadline = time.monotonic() + CHECK_SECONDS
    with tempfile.TemporaryDirectory(prefix="controller-login-") as temporary, ThreadPoolExecutor(4) as worker:

        def check_module(item):
            name, metadata = item
            module = name.casefold()
            remaining = deadline - time.monotonic()
            current = trust.tag_version("stable", "v" + metadata["version"].removeprefix("s"))
            if remaining <= 0 or current is None or module not in rows:
                return None
            _, url, token = rows[module]
            try:
                release = trust.fetch_release(
                    policy,
                    name,
                    url,
                    "stable",
                    Path(temporary) / name,
                    controller=root,
                    token_file=token,
                    previous=history.previous("stable", name),
                    checkout=False,
                    timeout=remaining,
                )
            except trust.ReleaseError:
                return None
            if trust.tag_version("stable", release.tag) > current:
                return name, release.tag.removeprefix("v")
            return None

        updates = dict(item for item in worker.map(check_module, installed.items()) if item is not None)
    trust.write_json(
        cache, {"identity": identity, "policy": policy.generation, "checked": time.time(), "updates": updates}
    )
    return updates


def notice(root, updates):
    modules = ", ".join(f"{name} {version}" for name, version in updates.items())
    command = shlex.quote(str(root / "bin/control")) + " update-check "
    return (
        "\033[31m"
        + "\n".join(
            (
                tr("release.login", modules=modules),
                tr("release.login_preview", command=command + "--remote"),
                tr("release.login_apply", command=command + "--apply"),
            )
        )
        + "\033[0m"
    )


def main():
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    try:
        configure(ROOT)
        policy = trust.Policy()
        history = trust.History(policy, ROOT)
        history.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        trust.secure_directory(history.directory)
        lock = history.path.with_suffix(".login.lock")
        fd = os.open(lock, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600)
        with os.fdopen(fd, "r+"):
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            updates = known_releases(ROOT, policy, history)
        if updates:
            print(notice(ROOT, updates))
    except (OSError, ValueError, KeyError, TypeError):
        pass


if __name__ == "__main__":
    main()
