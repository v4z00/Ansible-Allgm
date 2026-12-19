"""Verify controller release tags with a policy provisioned outside the checkout."""

import base64
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
import time

TRUST = Path("/etc/ansible-controller/release-trust")
STATE = Path("/var/lib/ansible-controller/releases")
VERSION = r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)"
TAG = {
    "stable": re.compile(r"v" + VERSION),
    "staging": re.compile(r"staging/v" + VERSION + r"-test\.([1-9][0-9]*)"),
}
OID = re.compile(rb"(?:[a-f0-9]{40}|[a-f0-9]{64})")
ORIGIN = re.compile(r"https://github\.com/[a-zA-Z0-9-]+/[a-zA-Z0-9_.-]+")
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,62}")
POLICY_FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}")
FINGERPRINT = re.compile(rb" (SHA256:[A-Za-z0-9+/]+)\r?$", re.M)
SIGNATURE = b"-----BEGIN SSH SIGNATURE-----\n"
TAG_LIMIT = 16 * 1024
API_LIMIT = 128 * 1024
RECEIPT_LIMIT = 4 * 1024 * 1024
NETWORK = {
    "http_proxy",
    "https_proxy",
    "all_proxy",
    "no_proxy",
    "HTTP_PROXY",
    "HTTPS_PROXY",
    "ALL_PROXY",
    "NO_PROXY",
    "GIT_SSL_CAINFO",
    "SSL_CERT_FILE",
    "SSL_CERT_DIR",
}


class ReleaseError(ValueError):
    def __init__(self, code, module="", tag=""):
        super().__init__(f"{code}: {module} {tag}".rstrip())
        self.code = code
        self.module = module
        self.tag = tag


def canonical_url(url):
    if not isinstance(url, str) or not ORIGIN.fullmatch(url) or "github_pat_" in url:
        raise ReleaseError("release.bad_source")
    repo = url.removesuffix(".git").rsplit("/", 1)[-1]
    if repo in {"", ".", ".."}:
        raise ReleaseError("release.bad_source")
    return url.removesuffix(".git").lower() + ".git"


def tag_version(channel, tag):
    # Bound integers and memory when reading untrusted names from ls-remote.
    match = TAG[channel].fullmatch(tag) if len(tag) < 70 else None
    return tuple(map(int, match.groups())) if match else None


def check_floor(name, channel, tag, tag_oid, minimum, previous):
    """Reject releases below the policy or installed version, and replaced tags."""
    version = tag_version(channel, tag)
    old = tag_version(channel, previous["tag"]) if previous else None
    if (
        version is None
        or version < minimum
        or old is not None
        and (version < old or version == old and tag_oid != previous["tag_oid"])
    ):
        raise ReleaseError("release.regression", name, tag)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return obj


def read_protected(path, limit, *, private=False):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.geteuid()
            or info.st_nlink != 1
            or info.st_mode & (0o077 if private else 0o022)
        ):
            raise OSError("Unsafe release file")
        content = stream.read(limit + 1)
        if len(content) > limit:
            raise OSError("Oversize release file")
        return content


def secure_directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
        raise OSError("Unsafe release directory")


def load_json(path, limit=256 * 1024):
    return json.loads(read_protected(path, limit), object_pairs_hook=unique)


def write_json(path, value):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        name = Path(stream.name)
        try:
            json.dump(value, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(name, path)
            fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
        finally:
            name.unlink(missing_ok=True)


@dataclass(frozen=True)
class Release:
    module: str
    channel: str
    url: str
    tag: str
    tag_oid: str
    commit: str
    fingerprint: str

    def record(self):
        return {key: getattr(self, key) for key in ("tag", "tag_oid", "commit", "fingerprint", "url", "channel")}

    @classmethod
    def from_record(cls, name, record):
        value = cls(module=name, **record)
        if (
            not NAME.fullmatch(name)
            or value.channel not in TAG
            or tag_version(value.channel, value.tag) is None
            or not all(OID.fullmatch(oid.encode("ascii")) for oid in (value.tag_oid, value.commit))
        ):
            raise ReleaseError("release.binding", name)
        return value


class Policy:
    def __init__(self, directory=TRUST):
        self.directory = directory
        try:
            if directory == TRUST:
                secure_directory(directory.parent)
            secure_directory(directory)
            self.data = load_json(directory / "policy.json")
            self.generation = self.data["generation"]
            if self.data["schema"] != 1 or type(self.generation) is not int or self.generation < 1:
                raise ValueError("Invalid policy generation")
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ReleaseError("release.policy") from error

    def rule(self, module, url, channel):
        url = canonical_url(url)
        try:
            if not NAME.fullmatch(module):
                raise ValueError("Invalid module")
            policy = self.data["modules"][module]
            if canonical_url(policy["url"]) != url:
                raise ValueError("Unexpected origin")
            rule = policy[channel]
            if "fingerprint" in rule and not re.fullmatch(r"SHA256:[A-Za-z0-9+/]{43}", rule["fingerprint"]):
                raise ValueError("Invalid publisher fingerprint")
            names = (rule["allowed_signers"], rule["revoked"])
            if not all(POLICY_FILE.fullmatch(name) for name in names):
                raise ValueError("Invalid policy filename")
            signers, revoked = (self.directory / name for name in names)
            if not read_protected(signers, 256 * 1024):
                raise ValueError("Empty signers")
            revocations = read_protected(revoked, 1024 * 1024)
            minimum = tag_version(channel, rule["minimum"])
            if minimum is None:
                raise ValueError("Invalid minimum version")
            return signers, revoked if revocations else None, minimum
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ReleaseError("release.policy", module) from error

    def source(self, module):
        try:
            return canonical_url(self.data["modules"][module]["url"])
        except (ValueError, KeyError, TypeError) as error:
            raise ReleaseError("release.policy", module) from error

    def check_fingerprint(self, module, channel, tag, fingerprint):
        expected = self.data["modules"][module][channel].get("fingerprint")
        if expected is not None and fingerprint != expected:
            raise ReleaseError("release.publisher_changed", module, tag)

    def warns_about_unsigned(self):
        value = self.data.get("unsigned_preview_until")
        try:
            today = datetime.now(timezone.utc).date()  # noqa: UP017 - Bootstrap can run before the Python 3.11+ runtime is installed.
            return bool(value and today <= date.fromisoformat(value))
        except (ValueError, TypeError):
            return False


class History:
    """Store the high-water marks outside the controller's rollback directory."""

    def __init__(self, policy, controller, directory=STATE):
        self.policy = policy
        self.directory = directory
        instance = hashlib.sha256(os.fsencode(controller.resolve())).hexdigest()
        self.path = directory / f"{instance}.json"
        self.preview = directory / f"{instance}.preview.json"
        self.data = {"generation": 0, "installed": {}}
        try:
            if directory.exists() or directory.is_symlink():
                secure_directory(directory)
            if self.path.exists() or self.path.is_symlink():
                self.data = load_json(self.path)
            if type(self.data["generation"]) is not int or self.data["generation"] > policy.generation:
                raise ValueError("Obsolete release policy")
            self.validate_blocks()
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise ReleaseError("release.policy") from error
        try:
            self.recover_receipt(controller)
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            raise ReleaseError("release.receipt") from error

    def validate_blocks(self):
        """Fail closed on damaged rollback state instead of silently lifting a block."""
        latest, blocks = self.data.get("rollback", {}), self.data.get("rollback_blocks", {})
        if not isinstance(latest, dict) or not isinstance(blocks, dict):
            raise ValueError("Invalid rollback state")
        for oids in ([oid] for oid in latest.values()):
            self.validate_oids(oids)
        for oids in blocks.values():
            self.validate_oids(oids)

    @staticmethod
    def validate_oids(oids):
        if not isinstance(oids, list) or not all(
            isinstance(oid, str) and OID.fullmatch(oid.encode("utf-8")) for oid in oids
        ):
            raise ValueError("Invalid rollback state")

    def admit(self, releases):
        """Repeat the version checks with current state while holding the controller lock."""
        for item in releases:
            _, _, minimum = self.policy.rule(item.module, item.url, item.channel)
            self.policy.check_fingerprint(item.module, item.channel, item.tag, item.fingerprint)
            check_floor(
                item.module, item.channel, item.tag, item.tag_oid, minimum, self.previous(item.channel, item.module)
            )

    def previous(self, channel, name):
        return self.data["installed"].get(channel, {}).get(name)

    def recover_receipt(self, controller):
        path = controller / ".controller-install.json"
        try:
            receipt = load_json(path, RECEIPT_LIMIT)
        except FileNotFoundError:
            return
        for name, metadata in receipt.get("modules", {}).items():
            if "release" not in metadata:
                continue
            candidate = Release.from_record(name, metadata["release"])
            old = self.previous(candidate.channel, name)
            if old is None or tag_version(candidate.channel, candidate.tag) > tag_version(
                candidate.channel, old["tag"]
            ):
                self.data["installed"].setdefault(candidate.channel, {})[name] = candidate.record()

    def store(self, releases):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_directory(self.directory)
        for release in releases:
            self.data["installed"].setdefault(release.channel, {})[release.module] = release.record()
        self.data["generation"] = self.policy.generation
        write_json(self.path, self.data)

    def blocked(self, module):
        """Return every withdrawn tag object, including one recorded by an older controller."""
        oids = set(self.data.get("rollback_blocks", {}).get(module, ()))
        latest = self.data.get("rollback", {}).get(module)
        return oids | {latest} if latest else oids

    def set_blocked(self, module, oids):
        latest, blocks = (self.data.setdefault(key, {}) for key in ("rollback", "rollback_blocks"))
        if not oids:
            latest.pop(module, None)
            blocks.pop(module, None)
            return
        blocks[module] = sorted(oids)
        # A rollback can restore a checker which reads only this single tag object.
        # Give it the stable high-water mark, the oldest release it can still fetch.
        highest = (self.previous("stable", module) or {}).get("tag_oid")
        if highest in oids:
            latest[module] = highest
        elif latest.get(module) not in oids:
            latest[module] = blocks[module][0]

    def hold_rollback(self, release_records):
        for release in release_records:
            self.set_blocked(release.module, self.blocked(release.module) | {release.tag_oid})
        self.store(())

    def blocks_auto(self, releases):
        return any(item.tag_oid in self.blocked(item.module) for item in releases)

    def clear_rollback_hold(self, releases):
        """Lift blocks only for the exact releases the operator applied."""
        changed = False
        for item in releases:
            oids = self.blocked(item.module)
            if item.tag_oid in oids:
                self.set_blocked(item.module, oids - {item.tag_oid})
                changed = True
        if changed:
            self.store(())

    def preview_changes(self, channel, plan):
        """Name the parts which differ from the stored preview, without exposing their values."""
        path = self.preview.with_suffix(f".{channel}.json")
        try:
            old = load_json(path)
        except FileNotFoundError:
            return ()
        except (ValueError, RecursionError):
            return ("unknown",)
        if not isinstance(old, dict):
            return ("unknown",)

        def text(value):
            # JSON keeps true, 1 and 1.0 apart, while Python compares them as equal.
            return json.dumps(value, sort_keys=True)

        if text(old) == text(plan):
            return ()
        changes = [
            key
            for key in ("plan", "releases", "generation")
            if type(old.get(key)) is type(plan[key]) and text(old[key]) != text(plan[key])
        ]
        if old.keys() != plan.keys() or any(type(old[key]) is not type(plan[key]) for key in plan):
            changes.append("unknown")
        return tuple(changes)

    def remember_preview(self, channel, plan):
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        secure_directory(self.directory)
        write_json(self.preview.with_suffix(f".{channel}.json"), plan)

    def clear_preview(self, channel):
        self.preview.with_suffix(f".{channel}.json").unlink(missing_ok=True)


class Git:
    def __init__(self, home, timeout=120):
        self.home = home
        self.deadline = time.monotonic() + timeout
        self.env = {key: os.environ[key] for key in NETWORK if key in os.environ}
        self.env.update(
            PATH="/usr/bin:/bin",
            HOME=str(home),
            XDG_CONFIG_HOME=str(home),
            LC_ALL="C",
            GIT_CONFIG_GLOBAL=os.devnull,
            GIT_CONFIG_NOSYSTEM="1",
            GIT_TERMINAL_PROMPT="0",
            GIT_ASKPASS="/bin/false",
            GIT_ALLOW_PROTOCOL="https",
            GIT_NO_REPLACE_OBJECTS="1",
            GIT_CEILING_DIRECTORIES=str(home.parent),
        )

    def remaining(self):
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise ReleaseError("release.fetch")
        return remaining

    def run(self, *args, cwd=None, config=(), local_bundle=False, data=None):
        env = self.env | {"GIT_ALLOW_PROTOCOL": "file"} if local_bundle else self.env
        try:
            return subprocess.run(  # noqa: S603 - Trusted Git executable, fixed configuration and separate arguments.
                [
                    "/usr/bin/git",
                    "-c",
                    "core.hooksPath=/dev/null",
                    "-c",
                    "fetch.fsckObjects=true",
                    "-c",
                    "http.followRedirects=false",
                    "-c",
                    "credential.helper=",
                    *config,
                    *args,
                ],
                cwd=cwd or self.home,
                env=env,
                stdin=subprocess.DEVNULL if data is None else None,
                input=data,
                capture_output=True,
                timeout=self.remaining(),
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise ReleaseError("release.fetch") from error


def release_token(token_file, controller):
    if not token_file:
        return b""
    try:
        path = Path(token_file)
        if not path.is_absolute() or path.resolve().is_relative_to(controller.resolve()):
            raise OSError("Token must be external")
        token = read_protected(path, 4096, private=True)
        if stat.S_IMODE(path.lstat().st_mode) != 0o600 or not re.fullmatch(
            rb"github_pat_[A-Za-z0-9_]+(?:\r?\n)?", token
        ):
            raise OSError("Invalid token file")
        return token.rstrip(b"\r\n")
    except (OSError, RuntimeError) as error:
        raise ReleaseError("release.token") from error


@contextmanager
def credential_config(git, url, token):
    if not token:
        yield ()
        return
    header = base64.b64encode(b"x-access-token:" + token).decode("ascii")
    with tempfile.NamedTemporaryFile(mode="w", dir=git.home) as stream:
        stream.write(f'[http "{url}"]\n\textraHeader = Authorization: Basic {header}\n')
        stream.flush()
        yield ("-c", f"include.path={stream.name}")


def remote_tag_data(git, url, token, name, tag, tag_oid):
    """Fetch only the bounded tag metadata, before requesting a Git pack."""
    repo = url.removeprefix("https://github.com/").removesuffix(".git")
    endpoint = f"https://api.github.com/repos/{repo}/git/tags/{tag_oid}"
    remaining = git.remaining()
    headers = b'header = "Accept: application/vnd.github+json"\n'
    if token:
        headers += b'header = "Authorization: Bearer ' + token + b'"\n'
    ca = git.env.get("GIT_SSL_CAINFO")
    ca_option = ["--cacert", ca] if ca else []
    try:
        result = subprocess.run(  # noqa: S603 - Fixed HTTPS destination and credentials passed on stdin.
            [
                "/usr/bin/curl",
                "-q",
                "--silent",
                "--proto",
                "=https",
                "--max-time",
                str(remaining),
                "--max-filesize",
                str(API_LIMIT),
                "--config",
                "-",
                "--write-out",
                "\n%{http_code}",
                *ca_option,
                "--url",
                endpoint,
            ],
            input=headers,
            cwd=git.home,
            env=git.env,
            capture_output=True,
            timeout=remaining,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ReleaseError("release.fetch", name, tag) from error
    body, _, status = result.stdout.rpartition(b"\n")
    if result.returncode or len(body) > API_LIMIT or status not in {b"200", b"404"}:
        raise ReleaseError("release.fetch", name, tag)
    if status == b"404":
        raise ReleaseError("release.signature_missing", name, tag)
    try:
        response = json.loads(body, object_pairs_hook=unique)
        if response["sha"] != tag_oid:
            raise ReleaseError("release.binding", name, tag)
        signature = response["verification"]["signature"]
        payload = response["verification"]["payload"]
        if (
            not isinstance(payload, str)
            or not isinstance(signature, str)
            or not signature.startswith(SIGNATURE.decode())
        ):
            raise ReleaseError("release.signature_missing", name, tag)
        raw = (payload + signature).encode("utf-8")
    except ReleaseError:
        raise
    except (ValueError, KeyError, TypeError) as error:
        raise ReleaseError("release.binding", name, tag) from error
    # GitHub may omit the last line break. The object ID authenticates the exact bytes.
    for candidate in (raw, raw + b"\n"):
        object_header = f"tag {len(candidate)}\0".encode("ascii")
        digest = hashlib.sha1 if len(tag_oid) == 40 else hashlib.sha256  # noqa: S324 - Git object ID, not signature trust.
        if len(candidate) <= TAG_LIMIT and digest(object_header + candidate).hexdigest() == tag_oid:
            return candidate
    raise ReleaseError("release.binding", name, tag)


def parse_tag(raw, name, url, channel, tag):
    if len(raw) > TAG_LIMIT:
        raise ReleaseError("release.binding", name, tag)
    header, separator, body = raw.partition(b"\n\n")
    message, signature, _armor = body.partition(SIGNATURE)
    fields = header.splitlines()
    if not separator or len(fields) != 4 or fields[1:3] != [b"type commit", b"tag " + tag.encode("ascii")]:
        raise ReleaseError("release.binding", name, tag)
    if not signature or not message.endswith(b"\n"):
        raise ReleaseError("release.signature_missing", name, tag)
    commit = fields[0].removeprefix(b"object ")
    if fields[0] != b"object " + commit or not OID.fullmatch(commit) or not fields[3].startswith(b"tagger "):
        raise ReleaseError("release.binding", name, tag)
    expected = {
        "schema": "ansible-controller-release-v1",
        "module": name,
        "origin": url,
        "channel": channel,
        "tag": tag,
    }
    try:
        if json.loads(message, object_pairs_hook=unique) != expected:
            raise ValueError("Unexpected signed release metadata")
    except (ValueError, UnicodeError) as error:
        raise ReleaseError("release.binding", name, tag) from error
    return commit.decode("ascii")


def latest_tag(git, config, url, name, channel, bundle=None, reference=None):
    if bundle is None:
        pattern = (
            f"refs/tags/{reference[0]}"
            if reference
            else ("refs/tags/v*" if channel == "stable" else "refs/tags/staging/v*")
        )
        remote = git.run("ls-remote", "--tags", "--refs", "--", url, pattern, config=config)
    else:
        remote = git.run("bundle", "list-heads", str(bundle))
    if remote.returncode:
        raise ReleaseError("release.fetch", name)
    candidates = []
    for line in remote.stdout.splitlines():
        oid, _, ref = line.partition(b" " if bundle is not None else b"\t")
        if OID.fullmatch(oid) and ref.startswith(b"refs/tags/"):
            tag = ref.removeprefix(b"refs/tags/").decode("ascii", errors="replace")
            version = tag_version(channel, tag)
            if version is not None and (reference is None or reference == (tag, oid.decode("ascii"))):
                candidates.append((version, tag, oid.decode("ascii")))
    if not candidates:
        raise ReleaseError("release.signature_missing", name)
    return max(candidates)


def fetch_release(
    policy,
    name,
    url,
    channel,
    destination,
    *,
    controller,
    token_file="",
    previous=None,
    checkout=True,
    fetch_objects=False,
    timeout=120,
    bundle=None,
    reference=None,
):
    url = canonical_url(url)
    signers, revoked, minimum = policy.rule(name, url, channel)
    if bundle is not None and not stat.S_ISREG(bundle.lstat().st_mode):
        raise ReleaseError("release.fetch", name)
    with tempfile.TemporaryDirectory(prefix="controller-release-") as temporary:
        git = Git(Path(temporary), timeout)
        token = release_token(token_file, controller)
        with credential_config(git, url, token) as config:
            version, tag, tag_oid = latest_tag(git, config, url, name, channel, bundle, reference)
            check_floor(name, channel, tag, tag_oid, minimum, previous)
            if git.run("init", "--quiet", "--template=", str(destination)).returncode:
                raise ReleaseError("release.fetch", name, tag)
            if bundle is None:
                raw = remote_tag_data(git, url, token, name, tag, tag_oid)
                stored = git.run("hash-object", "-t", "tag", "-w", "--stdin", cwd=destination, data=raw)
                if stored.returncode or stored.stdout.strip() != tag_oid.encode("ascii"):
                    raise ReleaseError("release.binding", name, tag)
            else:
                refspec = f"refs/tags/{tag}:refs/tags/{tag}"
                imported = git.run(
                    "fetch",
                    "--quiet",
                    "--no-tags",
                    "--",
                    str(bundle.absolute()),
                    refspec,
                    cwd=destination,
                    local_bundle=True,
                )
                if imported.returncode:
                    raise ReleaseError("release.fetch", name, tag)
                fetched = git.run("rev-parse", "--verify", f"refs/tags/{tag}", cwd=destination)
                if fetched.returncode or fetched.stdout.strip() != tag_oid.encode("ascii"):
                    raise ReleaseError("release.binding", name, tag)
                data = git.run("cat-file", "tag", tag_oid, cwd=destination)
                if data.returncode:
                    raise ReleaseError("release.signature_missing", name, tag)
                raw = data.stdout
        commit = parse_tag(raw, name, url, channel, tag)
        options = [
            "-c",
            "gpg.format=ssh",
            "-c",
            "gpg.minTrustLevel=fully",
            "-c",
            "gpg.ssh.program=/usr/bin/ssh-keygen",
            "-c",
            "gpg.openpgp.program=/bin/false",
            "-c",
            "gpg.x509.program=/bin/false",
            "-c",
            f"gpg.ssh.allowedSignersFile={signers}",
        ]
        if revoked:
            options += ["-c", f"gpg.ssh.revocationFile={revoked}"]
        verified = git.run("verify-tag", tag_oid, cwd=destination, config=options)
        key = FINGERPRINT.search(verified.stderr)
        if verified.returncode or key is None:
            raise ReleaseError("release.signature_untrusted", name, tag)
        fingerprint = key[1].decode("ascii")
        policy.check_fingerprint(name, channel, tag, fingerprint)
        if checkout or fetch_objects:
            if bundle is None:
                with credential_config(git, url, token) as config:
                    fetched = git.run(
                        "fetch", "--quiet", "--no-tags", "--depth=1", "--", url, commit, cwd=destination, config=config
                    )
                if fetched.returncode:
                    raise ReleaseError("release.fetch", name, tag)
            actual = git.run("show", f"{commit}:VERSION.txt", cwd=destination)
            semver = ".".join(map(str, version[:3])).encode("ascii")
            if actual.returncode or actual.stdout.strip() != semver:
                raise ReleaseError("release.binding", name, tag)
        if checkout:
            if git.run("checkout", "--quiet", "--detach", commit, cwd=destination).returncode:
                raise ReleaseError("release.fetch", name, tag)
            if git.run("config", "--local", "remote.origin.url", url, cwd=destination).returncode:
                raise ReleaseError("release.fetch", name, tag)
        return Release(name, channel, url, tag, tag_oid, commit, fingerprint)
