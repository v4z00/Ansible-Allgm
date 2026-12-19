"""Cut over a verified legacy Homelab overlay without letting it replace Allgm."""

from copy import deepcopy
from hashlib import sha256
import os
from pathlib import Path
import re
import stat

import release_trust


CAPABILITY = 2
BLOCKED = (
    "Allgm update held: the installed Homelab overlay needs a compatible signed Homelab add-on. "
    "Use the signed controller bootstrap with --update and --addon-url Homelab=HTTPS_URL."
)
OLD_CONTRACT = "update_check/settings_contract.json"
KEY = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
SETTINGS_PATH = re.compile(r"(?:inventory/)?group_vars/all/[A-Za-z0-9_-][A-Za-z0-9_.-]*\.ya?ml")


def require(condition, message=BLOCKED):
    if not condition:
        raise ValueError(message)


def enabled(metadata):
    return metadata.get("addon_contract") == CAPABILITY


def validate(previous, addons, releases):
    require(previous.get("schema") == 2 and previous.get("profile") == "homelab")
    require(previous.get("verification") != "unverified")
    old_base = previous["modules"].get("Allgm", {})
    old_module = previous["modules"].get("Homelab", {})
    require(old_base.get("kind") == "base" and "release" in old_base)
    require(old_module.get("kind") == "profile" and "release" in old_module)
    require("Homelab" in addons and "Homelab" in releases and "Allgm" in releases)
    old_base_release = release_trust.Release.from_record("Allgm", old_base["release"])
    old = release_trust.Release.from_record("Homelab", old_module["release"])
    new = releases["Homelab"]
    require(
        old_base.get("commit") == old_base_release.commit
        and old_module.get("commit") == old.commit
        and release_trust.canonical_url(old.url) == release_trust.canonical_url(new.url)
        and new.channel == releases["Allgm"].channel
        and new.commit != old.commit
    )
    metadata = addons["Homelab"][1].get("legacy_homelab")
    require(isinstance(metadata, dict) and set(metadata) == {"retire_settings"})
    keys = metadata["retire_settings"]
    require(isinstance(keys, list) and all(isinstance(key, str) and KEY.fullmatch(key) for key in keys))
    require(len(keys) == len(set(keys)) and not any(b.startswith(a + ".") for a in keys for b in keys))
    return set(keys)


def settings(root, scratch, combined, previous, keys, sha, safe):
    """Preserve values in place; remove only fields attested by both release contracts."""
    import check
    import configure

    if not keys:
        return {}, []
    approved = check.load_json(combined["controller-base.json"]).get("legacy_homelab_settings", {})
    require(
        previous["modules"]["Allgm"].get("commit") == approved.get("base_commit")
        and previous["modules"]["Homelab"].get("commit") == approved.get("overlay_commit")
        and keys <= set(approved.get("keys", [])),
        "The signed Allgm release has not confirmed these retired settings for the installed Homelab pair.",
    )
    old = safe(root, OLD_CONTRACT, file_required=True)
    require(
        previous["owners"].get(OLD_CONTRACT) == "Homelab"
        and sha(old) == previous["files"].get(OLD_CONTRACT) == approved.get("overlay_contract_sha256"),
        "Cannot verify the installed Homelab settings contract. Allgm update held.",
    )
    prior = {rule["key"] for rule in check.load_json(old)["fields"]}
    active = {rule["key"] for rule in check.load_json(combined[OLD_CONTRACT])["fields"]}
    features = combined.get("scripts/feature_catalog.json")
    if features is not None:
        active.update("features." + key for key in check.load_json(features)["features"])
    for path, source in combined.items():
        if Path(path).parent.as_posix() == check.addon_extensions.DIRECTORY:
            extension = check.load_json(source)
            active.update(rule["key"] for rule in extension.get("settings", {}).get("contract", []))
            active.update("features." + key for key in extension.get("features", {}))
    require(keys <= prior and not keys & active, "A retired Homelab setting is unmanaged or still in use.")
    require(
        not any(a.startswith(b + ".") or b.startswith(a + ".") for a in keys for b in active),
        "A retired Homelab setting overlaps the active settings contract.",
    )
    base = check.variable_base(root) / "all"
    values, errors = check.global_settings(root)
    require(not errors, "Resolve global settings errors before migrating the Homelab overlay.")
    pending = {key for key in keys if check.field(values, key)[0]}
    removed = []
    changes = {}
    for path in sorted(base.iterdir()):
        rel = path.relative_to(root).as_posix()
        if not SETTINGS_PATH.fullmatch(rel) or not path.is_file():
            continue
        document = check.read_yaml(path)
        selected = sorted(key for key in pending if check.field(document, key)[0])
        if not selected:
            continue
        location = settings_path(root, rel, file_required=True)
        original = location.read_bytes()
        text = original.decode("utf-8")
        mode = stat.S_IMODE(location.stat().st_mode)
        expected = deepcopy(document)
        for key in selected:
            node = expected
            parts = key.split(".")
            for part in parts[:-1]:
                node = node[part]
            del node[parts[-1]]
            try:
                text = configure.remove_field(text, key, check.UniqueLoader)
            except configure.ConfigureError:
                raise ValueError("Cannot safely edit a retired Homelab setting.") from None
        if not expected:
            text = text.rstrip() + "\n{}\n"
        output = scratch / rel
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(text)
        output.chmod(mode)
        require(check.read_yaml(output) == expected, "Cannot remove Homelab settings without changing other values.")
        changes[rel] = (output, sha256(original).hexdigest(), mode)
        removed.extend(selected)
        pending.difference_update(selected)
    require(not pending, "Cannot locate confirmed retired Homelab settings safely.")
    return changes, sorted(removed)


def retired_code(previous, combined):
    return {
        path
        for path, owner in previous["owners"].items()
        if owner == "Homelab" and path not in combined and not path.startswith("examples/") and path != "README.md"
    }


def settings_path(root, rel, *, file_required=False):
    require(SETTINGS_PATH.fullmatch(rel), "Invalid Homelab migration settings path.")
    path = root / rel
    require(
        not any(part.is_symlink() for part in (path, *path.parents) if part.is_relative_to(root)),
        "Cannot migrate settings through a symbolic link.",
    )
    if file_required:
        require(
            path.is_file() and path.stat().st_uid == os.geteuid() and not path.stat().st_mode & 0o077,
            "Homelab migration needs a regular private settings file.",
        )
    return path
