#!/usr/bin/env python3
"""Read-only shell completion: no command handlers, Ansible plugins or network.

For private diagnostics, invoke the helper directly from the project directory:
    ALLGM_COMPLETION_DEBUG=1 .venv/bin/python3 -I -B scripts/control_completion.py . . 'control ping --limit '
Skip reasons go to stderr; regular shell completion remains quiet.
"""

import configparser
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import stat
import sys
import tempfile
import time

import yaml

# The shell invokes Python in isolated mode; import code only from this installation.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import control_runtime as runtime  # noqa: E402
from controller_local_settings import contributions, load  # noqa: E402

TTL = 2
MAX_FILE = 2 * 1024 * 1024
ENTRY = {"control", "my-help", "myhelp"}
NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*")
OPTION = re.compile(r"--?[A-Za-z][A-Za-z0-9-]*")
INVENTORY = {"-i", "--inventory"}
LIMIT = {"-l", "--limit"}
STATIC_YAML = {".yml", ".yaml", ".json"}
PLAYBOOK_FORWARDER = re.compile(r'(?m)^[ \t]*(?:\w+=\S+[ \t]+)*run_playbook_logged[ \t]+\S+[ \t]+\S+[ \t]+"\$@"')


def regular(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
        raise ValueError("Not a bounded regular file")
    return path.read_text()


def stamp(path, *, follow_symlinks):
    try:
        info = path.stat(follow_symlinks=follow_symlinks)
        return [info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns]
    except OSError:
        return None


def cached(root, kind, paths, build, *, follow_symlinks=True):
    """Cache only names and option metadata, never file contents or variable values."""
    snapshot = [[str(path), stamp(path, follow_symlinks=follow_symlinks)] for path in paths]
    home = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")
    cache = home / "allgm-completion"
    key = hashlib.sha256(f"{root}\0{kind}".encode()).hexdigest()
    target = cache / f"{key}.json"
    try:
        cache.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = cache.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o077:
            return build()
        try:
            loaded = json.loads(regular(target))
            if loaded["snapshot"] == snapshot and 0 <= time.time() - loaded["created"] < TTL:
                return loaded["data"]
        except (OSError, ValueError, TypeError, KeyError):
            pass
    except OSError:
        return build()
    data = build()
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=cache, delete=False) as stream:
            temporary = Path(stream.name)
            try:
                json.dump({"created": time.time(), "snapshot": snapshot, "data": data}, stream)
                stream.flush()
                os.replace(temporary, target)
            finally:
                temporary.unlink(missing_ok=True)
    except OSError:
        pass
    return data


def options(root, name, entry):
    usage = entry.get("usage", "")
    flags = {flag: [] for flag in re.findall(r"(?<![\w-])--?[A-Za-z][A-Za-z0-9-]*", usage)}
    if entry.get("menu", {}).get("target") or name in {"core-dc", "ping"}:
        flags.setdefault("--limit", [])
    for key in ("option", "preview", "apply"):
        flag = entry.get("menu", {}).get(key)
        if isinstance(flag, str) and OPTION.fullmatch(flag):
            flags[flag] = []
    try:
        page = regular(root / "descriptions/commands" / f"{name}.md")
        block = re.search(r"^```json\s*\n(.*?)\n```", page, re.M | re.S)
        contract = json.loads(block[1]) if block else {}
        if contract.get("ref") == name:
            for field in contract.get("fields", []):
                binding = field.get("binding")
                if not binding or not OPTION.fullmatch(binding.get("name", "")):
                    continue
                values = [] if field.get("sensitive") else field.get("choices", [])
                flags[binding["name"]] = [
                    str(value) for value in values if isinstance(value, (str, int)) and NAME.fullmatch(str(value))
                ]
    except (OSError, ValueError, TypeError, AttributeError):
        pass
    if not LIMIT & flags.keys() and entry["handler"].endswith(".sh"):
        try:
            handler = regular(runtime.inside(entry["handler"], root=root))
            if PLAYBOOK_FORWARDER.search(handler):
                flags["--limit"] = []
        except (OSError, ValueError):
            pass
    return flags


def metadata(root):
    registry = sorted((root / "bin/control.d").glob("*.json"))
    if len(registry) > 512:
        return {}, {}, []
    # Validate before trusting any handler paths or offering cached command names.
    for item in registry:
        info = item.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE:
            raise ValueError("Invalid registry file")
    commands, aliases = runtime.registry(root=root)
    paths = [
        root / "bin/control.d",
        *registry,
        root / ".local/controller-settings.yml",
        root / "group_vars/all/settings.yml",
        Path(__file__),
    ]
    for name, entry in commands.items():
        paths.extend(runtime.inside(p, root=root) for p in (entry["handler"], *entry.get("requires", [])))
        paths.append(root / "descriptions/commands" / f"{name}.md")
        if entry.get("settings"):
            paths.append(runtime.inside(entry["settings"], root=root))

    def build():
        supplement = load(root)

        def feature_settings(path):
            # Only the registry's feature file is read; never load group_vars/all as a directory.
            if path.name != "settings.yml":
                raise ValueError("Unsupported feature source")
            return yaml.safe_load(regular(path))

        def local_reader(settings, keys):
            return contributions(settings, supplement).get(keys[0]) if supplement else None

        ready = {
            name: options(root, name, entry)
            for name, entry in commands.items()
            if runtime.command_state(entry, root=root, local_reader=local_reader, settings_reader=feature_settings)[0]
            == "ready"
        }
        shortcuts = {alias: [name, fixed] for alias, (name, fixed) in aliases.items() if name in ready}
        return [ready, shortcuts, sorted(commands.keys() | aliases.keys())]

    return cached(root, "registry", paths, build)


def yaml_names(data):
    groups, hosts = set(), set()
    visited = set()

    def walk(mapping, active):
        if not isinstance(mapping, dict) or id(mapping) in active or len(active) > 32:
            raise ValueError("Invalid group hierarchy")
        if id(mapping) in visited:
            return
        active.add(id(mapping))
        for group, spec in mapping.items():
            if not isinstance(group, str) or not NAME.fullmatch(group):
                continue
            if spec is None:
                groups.add(group)
                continue
            if not isinstance(spec, dict) or spec.keys() - {"hosts", "children", "vars"}:
                raise ValueError("Not static YAML inventory")
            groups.add(group)
            variables = spec.get("vars")
            if variables is not None and not isinstance(variables, dict):
                raise ValueError("Invalid group variables")
            members = spec.get("hosts")
            if members is not None and not isinstance(members, dict):
                raise ValueError("Invalid host list")
            for name, definitions in (members or {}).items():
                if definitions is not None and not isinstance(definitions, dict):
                    raise ValueError("Invalid host definition")
                if isinstance(name, str) and NAME.fullmatch(name):
                    hosts.add(name)
            children = spec.get("children")
            if children is not None:
                walk(children, active)
        active.remove(id(mapping))
        visited.add(id(mapping))

    if data is not None:
        walk(data, set())
    return hosts, groups


def ini_names(source):
    hosts, groups = set(), set()
    kind = ""
    for line in source.splitlines():
        line = line.strip()
        if not line or line.startswith(("#", ";")):
            continue
        if header := re.fullmatch(r"\[([A-Za-z0-9_][A-Za-z0-9_.-]*)(?::(vars|children))?\]\s*(?:[#;].*)?", line):
            groups.add(header[1])
            kind = header[2]
            continue
        if kind == "vars":
            if "=" not in line:
                raise ValueError("Invalid INI group variable")
            continue
        if kind == "children":
            child = re.fullmatch(r"([A-Za-z0-9_][A-Za-z0-9_.-]*)\s*(?:[#;].*)?", line)
            if child is None:
                raise ValueError("Invalid INI child group")
            groups.add(child[1])
            continue
        fields = shlex.split(line, comments=True)
        if not fields:
            continue
        name, *variables = fields
        if name == "---" or name.endswith(":") or any("=" not in field for field in variables):
            raise ValueError("Invalid INI host definition")
        host, separator, port = name.rpartition(":")
        if separator and port.isdecimal() and NAME.fullmatch(host):
            name = host
        if NAME.fullmatch(name):
            hosts.add(name)
        elif name.startswith("[") and ":" not in name:
            raise ValueError("Invalid INI section")
    return hosts, groups


def inventory_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE or info.st_mode & 0o111:
        return None
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or opened.st_mode & 0o111 or opened.st_size > MAX_FILE:
            return None
        data = stream.read(MAX_FILE + 1)
    if len(data) > MAX_FILE or b"\0" in data:
        return None
    return data.decode("utf-8-sig")


def inventory_names(root, sources):
    debug = os.environ.get("ALLGM_COMPLETION_DEBUG") == "1"

    def skipped(reason):
        if debug:
            print(f"inventory completion: {reason}", file=sys.stderr)

    config = root / "ansible.cfg"
    if not sources:
        configured = os.environ.get("ANSIBLE_INVENTORY")
        parser = configparser.ConfigParser(interpolation=None)
        if not configured:
            try:
                if config.exists():
                    parser.read_string(regular(config))
                configured = parser.get("defaults", "inventory", fallback="inventory")
            except (OSError, ValueError, configparser.Error):
                skipped("unreadable or invalid configuration; using default inventory")
                configured = "inventory"
        sources = [part.strip() for part in configured.split(",")]
    paths, files = [config, root / "inventory_config.yml", Path(__file__)], []
    for source in sources:
        if not source or "://" in source:
            continue
        try:
            path = root / Path(source).expanduser()
            candidates = sorted(path.iterdir()) if stat.S_ISDIR(path.lstat().st_mode) else [path]
        except (OSError, RuntimeError, ValueError):
            skipped("unavailable source")
            continue
        paths.append(path)
        for candidate in candidates:
            paths.append(candidate)
            if candidate.name.startswith(".") or candidate.suffix.lower() not in STATIC_YAML | {".ini", ""}:
                continue
            if {"group_vars", "host_vars"} & set(candidate.parts) or re.search(
                r"(?:^|[_.-])(secrets?|credentials?|vault)(?:[_.-]|$)", candidate.name, re.I
            ):
                continue
            files.append(candidate)

    def build():
        hosts, groups = set(), set()
        for path in files:
            try:
                data = inventory_file(path)
                if data is None or data.lstrip().startswith("#!"):
                    skipped("unsafe or executable file")
                    continue
                if path.suffix.lower() in STATIC_YAML:
                    inventory = yaml.safe_load(data)
                    if isinstance(inventory, dict) and "plugin" in inventory:
                        skipped("dynamic plugin inventory")
                        continue
                    found_hosts, found_groups = yaml_names(inventory)
                else:
                    if re.search(r"""(?m)^[ \t]*(['"]?)plugin\1[ \t]*:""", data):
                        skipped("dynamic plugin inventory")
                        continue
                    found_hosts, found_groups = ini_names(data)
            except (OSError, ValueError, RecursionError, yaml.YAMLError):
                skipped("unreadable or invalid inventory file")
                continue
            hosts.update(found_hosts)
            groups.update(found_groups)
        return [sorted(hosts), sorted(groups)]

    if debug:
        return build()
    return cached(root, "inventory", paths, build, follow_symlinks=False)


def words(line):
    for end in ("", "'", '"'):
        try:
            parsed = shlex.split(line + end)
        except ValueError:
            continue
        if not end and line and line[-1].isspace() and (shlex.split(line + "allgm_cursor")[-1:] == ["allgm_cursor"]):
            parsed.append("")
        return parsed
    return []


def prior_sources(args):
    sources = []
    for index, word in enumerate(args):
        if word in INVENTORY and index + 1 < len(args):
            sources.append(args[index + 1])
        elif word.startswith("--inventory="):
            sources.append(word.partition("=")[2])
        elif word.startswith("-i") and len(word) > 2:
            sources.append(word[2:])
    return sources


def candidates(root, cwd, line):
    tokens = words(line)
    if len(tokens) < 2:
        return []
    executable, *args, current = tokens
    if executable.endswith("/bin/control") or executable == "bin/control":
        root = (cwd / executable).resolve().parent.parent
        executable = "control"
    ready, alias, help_names = metadata(root)
    if executable not in ENTRY and executable not in alias:
        return []
    if args[-1:] == ["--lang"]:
        return [value for value in ("de", "en") if value.startswith(current)]
    clean = []
    for index, arg in enumerate(args):
        if arg == "--lang" or arg.startswith("--lang=") or args[max(0, index - 1) : index] == ["--lang"]:
            continue
        clean.append(arg)
    args = clean
    if current.startswith("--lang="):
        return ["--lang=" + value for value in ("de", "en") if ("--lang=" + value).startswith(current)]
    if executable in ENTRY:
        if not args:
            names = ready.keys() | alias.keys() | runtime.BUILTINS | {"--lang", "--help"}
            return sorted(name for name in names if name.startswith(current))
        command, *args = args
        if command == "help":
            return [name for name in help_names if not args and name.startswith(current)]
        if command in alias and command not in ready:
            command, fixed = alias[command]
            args = fixed + args
    else:
        command, fixed = alias[executable]
        args = fixed + args
    if command not in ready or "--" in args:
        return []
    flags = ready[command] | {"--lang": ["de", "en"]}
    if (args and args[-1] in INVENTORY) or current.startswith("--inventory="):
        return ["@files"]  # Let the shell complete paths with its own quoting rules.
    option, sep, value = current.partition("=")
    previous = option if sep else (args[-1] if args else "")
    prefix = option + sep if sep else ""
    if (previous in LIMIT and LIMIT & flags.keys()) or (previous == "--host" and "--host" in flags):
        start = value if sep else current
        hosts, groups = inventory_names(root, prior_sources(args))
        names = hosts
        if previous in LIMIT:
            names = sorted(set(hosts) | set(groups))
            head = re.match(r"^.*[:,!&]", start)
            if head:
                prefix += head[0]
                start = start[len(head[0]) :]
        return [prefix + name for name in names if name.startswith(start)]
    if previous in flags and flags[previous]:
        start = value if sep else current
        return [prefix + name for name in flags[previous] if name.startswith(start)]
    if sep:
        return []
    used = {arg.partition("=")[0] for arg in args}
    repeatable = INVENTORY | {"--select", "--extra-vars", "-e"}
    return sorted(flag for flag in flags if flag.startswith(current) and (flag not in used or flag in repeatable))


def main():
    try:
        root, cwd, line = sys.argv[1:]
        for name in candidates(Path(root).resolve(), Path(cwd), line):
            print(name)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError, yaml.YAMLError, configparser.Error):
        pass


if __name__ == "__main__":
    main()
