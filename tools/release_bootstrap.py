"""Install a controller from SSH-signed releases after independent provisioning."""

import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

BASE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BASE / "tools"), str(BASE / "scripts")]
from controller_i18n import configure, release_error_text, tr  # noqa: E402 - Load the provisioned catalog.
import release_trust as trust  # noqa: E402 - Load the independently provisioned verifier.
import release_policy  # noqa: E402 - Same independently provisioned bootstrap.


def assignments(values):
    result = {}
    for pair in values:
        name, sep, value = pair.partition("=")
        if not sep or not value or not trust.NAME.fullmatch(name) or name.casefold() in result:
            raise trust.ReleaseError("release.bad_source")
        result[name.casefold()] = (name, value)
    return result


def add_to_installed(args, policy, target):
    receipt = trust.load_json(target / ".controller-install.json", trust.RECEIPT_LIMIT)
    if receipt.get("verification") == "unverified":
        raise trust.ReleaseError("release.install")
    modules = receipt["modules"]
    installed = {name.casefold(): meta for name, meta in modules.items()}
    if not args.addon_url or any(name in installed for name in assignments(args.addon_url)):
        raise trust.ReleaseError("release.bad_source")
    args.staging = modules["Allgm"]["release"]["channel"] == "staging"
    args.profile = "Allgm"
    channel = "staging" if args.staging else "stable"
    saved = {}
    for line in trust.read_protected(target / "versions.txt", trust.RECEIPT_LIMIT).decode().splitlines():
        if not line.startswith("#") and len(parts := line.split("|")) == 4:
            saved[parts[0].casefold()] = parts[3]
    for name, meta in modules.items():
        release = trust.Release.from_record(name, meta["release"])
        if release.channel != channel:
            raise trust.ReleaseError("release.install")
        policy.rule(name, release.url, channel)
        if meta["kind"] == "addon":
            args.addon_url.append(f"{name}={release.url}")
            if token := saved.get(name.casefold()):
                args.addon_token_file.append(f"{name}={token}")
        elif meta["kind"] == "profile":
            args.profile = name
            args.token_file = saved.get(name.casefold(), "")
    args.update = True


def invoke_installer(args, policy, history, target, scratch):
    addons = assignments(args.addon_url)
    addon_tokens = assignments(args.addon_token_file)
    publisher_keys = assignments(getattr(args, "publisher_key", []))
    bundles = assignments(args.bundle)
    profile = args.profile
    channel = "staging" if args.staging else "stable"
    origins = {"Allgm": policy.source("Allgm")}
    if profile != "Allgm":
        origins[profile] = policy.source(profile)
    if (
        set(addons) & {name.casefold() for name in origins}
        or (addon_tokens.keys() | publisher_keys.keys()) - addons.keys()
    ):
        raise trust.ReleaseError("release.bad_source")
    origins.update(addons.values())
    if set(bundles) - {name.casefold() for name in origins} or (args.token_file and profile in {"Allgm", "Homelab"}):
        raise trust.ReleaseError("release.bad_source")
    releases = {}
    for module, url in origins.items():
        _, bundle = bundles.get(module.casefold(), (module, ""))
        _, token = addon_tokens.get(module.casefold(), (module, ""))
        if module == profile and profile != "Allgm":
            token = args.token_file

        def verify(current, name, reference, *, url=url, token=token, bundle=bundle):
            options = {}
            if reference is not None:
                options = {"reference": reference, "checkout": False}
            result = trust.fetch_release(
                current,
                name,
                url,
                channel,
                scratch / name,
                controller=target,
                token_file=token,
                bundle=Path(bundle) if bundle else None,
                previous=history.previous(channel, name) if reference is None else None,
                **options,
            )
            if reference is None:
                releases[name] = result
            return result

        if module.casefold() in addons:
            sources = scratch / "Allgm/tools/release-publishers/sources.json"
            signed_catalog = trust.load_json(sources) if sources.is_file() else {}
            key = publisher_keys.get(module.casefold())
            policy = release_policy.authorize_addon(
                policy,
                module,
                url,
                channel,
                signed_catalog=signed_catalog,
                key_path=Path(key[1]) if key else None,
                verify=verify,
            )
        if module not in releases:
            verify(policy, module, None)

    base = scratch / "Allgm"
    env = {key: os.environ[key] for key in trust.NETWORK if key in os.environ}
    env.update(
        PATH="/usr/sbin:/usr/bin:/sbin:/bin",
        HOME="/root",
        TMPDIR=str(scratch),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_NO_REPLACE_OBJECTS="1",
    )
    # The installer uses the pinned tree and still validates manifests and local paths.
    for module in dict.fromkeys(("Allgm", profile)):
        subprocess.run(  # noqa: S603 - Fixed interpreter and previously authenticated checkout.
            [
                "/usr/bin/python3",
                "-I",
                "-B",
                str(base / "update_check/staging_manifest.py"),
                "verify",
                module,
                releases[module].commit,
            ],
            cwd=scratch / module,
            env=env,
            stdin=subprocess.DEVNULL,
            check=True,
        )
    for module, release in releases.items():
        print(tr("release.verified", module=module, tag=release.tag, fingerprint=release.fingerprint), flush=True)
    provenance = scratch / "verified-releases.json"
    trust.write_json(
        provenance,
        {"generation": policy.generation, "modules": {name: release.record() for name, release in releases.items()}},
    )
    env["ANSIBLE_VERIFIED_RELEASES"] = str(provenance)
    command = [str(base / "bin/install-controller"), "--target", str(target)]
    if profile != "Allgm":
        env.update(ANSIBLE_STAGING_SOURCE=str(scratch / profile), ANSIBLE_STAGING_OVERLAY=profile)
    if args.lang:
        command.extend(("--lang", args.lang))
    if args.token_file:
        command.extend(("--token-file", args.token_file))
    for name, url in addons.values():
        command.extend(("--addon", str(scratch / name), "--addon-url", f"{name}={url}"))
        if name.casefold() in addon_tokens:
            command.extend(("--addon-token-file", f"{name}={addon_tokens[name.casefold()][1]}"))
    if args.update:
        command.append("--update")
    if args.apply:
        command.extend(("--apply", args.apply))
    if args.skip_runtime:
        command.append("--skip-runtime")
    return subprocess.run(command, cwd=base, env=env, check=False).returncode  # noqa: S603 - Authenticated installer.


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", default="Allgm")
    parser.add_argument("--target", type=Path, default=Path("/root/ansible"))
    parser.add_argument("--lang", choices=("de", "en"))
    parser.add_argument("--addon-url", "--addon", action="append", default=[], metavar="NAME=HTTPS_URL")
    parser.add_argument("--addon-token-file", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--publisher-key", action="append", default=[], metavar="ADDON=PUBLIC_KEY")
    parser.add_argument("--rotate-trust", type=Path, metavar="SIGNED_POLICY_DIRECTORY")
    parser.add_argument("--add-to-installed", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--token-file", default="")
    parser.add_argument("--bundle", action="append", default=[], metavar="NAME=PATH")
    parser.add_argument("--staging", action="store_true", help="Use signed staging releases")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--update", action="store_true")
    mode.add_argument("--skip-runtime", action="store_true")
    parser.add_argument("--apply", metavar="PLAN_SHA256")
    args = parser.parse_args()
    configure(args.target, args.lang or ("en" if os.environ.get("LANG", "").startswith("en") else None))
    os.umask(0o077)
    try:
        if os.geteuid() != 0:
            raise trust.ReleaseError("release.root")
        if (
            not trust.NAME.fullmatch(args.profile)
            or args.target.is_symlink()
            or (args.apply and not (args.update or args.add_to_installed))
        ):
            raise trust.ReleaseError("release.install")
        target = args.target.resolve()
        if args.rotate_trust:
            release_policy.rotate(trust.Policy(), args.rotate_trust)
            return 0
        policy = release_policy.load_or_provision()
        if args.add_to_installed:
            add_to_installed(args, policy, target)
        with tempfile.TemporaryDirectory(prefix="controller-bootstrap-") as temporary:
            return invoke_installer(args, policy, trust.History(policy, target), target, Path(temporary))
    except trust.ReleaseError as error:
        print(release_error_text(error), file=sys.stderr)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print(tr("release.install"), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
