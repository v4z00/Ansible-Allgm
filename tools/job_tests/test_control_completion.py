from contextlib import suppress
import fcntl
import json
import os
from pathlib import Path
import pty
import select
import shutil
import signal
import struct
import subprocess
import sys
import termios
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
import control_completion as completion  # noqa: E402

sys.path.insert(0, str(ROOT / "tools"))
import controller_shell  # noqa: E402


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "project"
    for folder in ("bin/control.d", "descriptions/commands", "group_vars/all", "inventory"):
        (root / folder).mkdir(parents=True)
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.delenv("ANSIBLE_INVENTORY", raising=False)
    for command in ("inventory-check", "docker-networks-import", "update-check", "notify-test", "host-retire"):
        shutil.copyfile(ROOT / "bin/control.d" / f"{command}.json", root / "bin/control.d" / f"{command}.json")
        shutil.copyfile(
            ROOT / "descriptions/commands" / f"{command}.md", root / "descriptions/commands" / f"{command}.md"
        )
        entry = json.loads((root / "bin/control.d" / f"{command}.json").read_text())["commands"][0]
        for path in [entry["handler"], *entry.get("requires", [])]:
            (root / path).parent.mkdir(parents=True, exist_ok=True)
            (root / path).write_text("exit 101\n")
    (root / "group_vars/all/settings.yml").write_text("features: {docker: true}\n")
    (root / "inventory/10_static.yml").write_text("p6_a: {hosts: {p6-a01: {}}}\n")
    (root / "group_vars/all/secrets.yml").write_text("!vault deliberately unreadable\n")
    return root


def answer(root, line):
    return completion.candidates(root, root, line)


def test_registry_help_options_and_fixed_alias(project):
    runtime_root = completion.runtime.ROOT
    for command in ("control", "my-help", "myhelp", "bin/control", "./bin/control"):
        assert answer(project, f"{command} inventory-ch") == ["inventory-check"]
    assert answer(project, "control help docker-net-") == ["docker-net-import"]
    assert answer(project, "control docker-net-import --man") == ["--managed"]
    assert answer(project, "docker-net-import --li") == ["--limit"]
    assert answer(project, "module-versions --ver") == []
    assert answer(project, "control update-check --ver") == ["--versions"]
    assert answer(project, "myhelp --lang e") == ["en"]
    assert answer(project, "control notify-test --channel n") == ["ntfy"]
    assert runtime_root == completion.runtime.ROOT


def test_static_inventory_override_and_immediate_invalidation(project):
    other = project / "other inventory.yml"
    other.write_text("p6_b: {hosts: {p6-b01: {}}}\n")
    prefix = 'control docker-networks-import --inventory "other inventory.yml" --limit '
    assert answer(project, prefix + "p6-") == ["p6-b01"]
    assert answer(project, prefix + "p6_") == ["p6_b"]
    assert answer(project, "docker-net-import --limit=p6-") == ["--limit=p6-a01"]
    assert answer(project, "docker-net-import --limit p6-a01,p6_") == ["p6-a01,p6_a"]
    other.write_text("p6_b: {hosts: {p6-b02: {}}}\n")
    assert answer(project, prefix + "p6-") == ["p6-b02"]
    # The source exists, but using it would execute code; it is never offered or run.
    script = project / "inventory" / "dynamic"
    marker = project / "never-created"
    script.write_text(f"#!/bin/sh\n: > '{marker}'\n")
    script.chmod(0o700)
    assert answer(project, "docker-net-import --limit p6-") == ["p6-a01"]
    assert answer(project, "control docker-net-import -i inventory/dynamic --limit ") == []
    assert not marker.exists()
    assert answer(project, "control docker-net-import -i missing --limit ") == []


def test_disabled_and_changed_addon_and_broken_registry(project):
    assert answer(project, "control docker-net-") == ["docker-net-import"]
    (project / "group_vars/all/settings.yml").write_text("features: {docker: false}\n")
    assert answer(project, "control docker-net-") == []
    # The actual help dispatcher supports disabled commands.
    assert answer(project, "control help docker-net-") == ["docker-net-import"]
    handler = project / "bin/control.d/test-addon.sh"
    handler.write_text("exit 101\n")
    module = project / "bin/control.d/test-addon.json"
    module.write_text(
        json.dumps(
            {
                "schema": 1,
                "commands": [
                    {
                        "name": "test-addon",
                        "handler": "bin/control.d/test-addon.sh",
                        "aliases": [{"name": "addon-shortcut"}],
                    }
                ],
            }
        )
    )
    assert answer(project, "myhelp addon-sh") == ["addon-shortcut"]
    handler.unlink()
    assert answer(project, "myhelp addon-sh") == []
    module.write_text("{bad")
    with pytest.raises(ValueError):
        answer(project, "control inv")
    proc = subprocess.run(
        [
            sys.executable,
            "-I",
            "-B",
            str(ROOT / "scripts/control_completion.py"),
            str(project),
            str(project),
            "control inv",
        ],
        text=True,
        capture_output=True,
        check=True,
    )
    assert proc.stdout == proc.stderr == ""
    module.write_text(
        json.dumps(
            {
                "schema": 1,
                "commands": [
                    {
                        "name": "test-addon",
                        "handler": "bin/control.d/test-addon.sh",
                        "aliases": [{"name": "docker-net-import"}],
                    }
                ],
            }
        )
    )
    with pytest.raises(ValueError):
        answer(project, "control inv")
    module.unlink()
    assert answer(project, "control inventory-ch") == ["inventory-check"]


def test_shell_registration_is_additive_and_keeps_first_project(tmp_path):
    etc = tmp_path / "etc"
    (etc / "ansible-controller").mkdir(parents=True)
    (etc / "zsh").mkdir()
    bashrc, zshrc = etc / "bash.bashrc", etc / "zsh/zshrc"
    for path in (bashrc, zshrc):
        path.write_text("# existing system text\n")
    root = tmp_path / "one"
    other = tmp_path / "two"
    for target in (root, other):
        (target / "config").mkdir(parents=True)
        (target / "config/completion.sh").touch()

    def writer(path, update):
        path.write_text(update(path.read_text() if path.exists() else ""))

    for target in (root, root, other):
        controller_shell.register(target, etc, writer=writer)
    assert (etc / controller_shell.PROJECT).read_text() == f"{root}\n"
    for path in (bashrc, zshrc):
        assert path.read_text().startswith("# existing system text\n")
        assert path.read_text().count(controller_shell.MARKER) == 1


@pytest.mark.parametrize("shell", ["bash", "zsh", "zsh-initialized"])
def test_real_tab_in_isolated_prompt(project, tmp_path, shell):
    initialized = shell.endswith("-initialized")
    shell = shell.partition("-")[0]
    executable = shutil.which(shell)
    if not executable:
        pytest.skip(f"{shell} is not available")
    home = tmp_path / "home"
    home.mkdir()
    rc = home / (".bashrc" if shell == "bash" else ".zshrc")
    lines = [
        "p6_prompt_number=0",
        'p6_prompt() { p6_prompt_number=$((p6_prompt_number + 1)); PS1="P6-${p6_prompt_number}> "; }',
        "PROMPT_COMMAND=p6_prompt" if shell == "bash" else "autoload -Uz add-zsh-hook; add-zsh-hook precmd p6_prompt",
        f"export ANSIBLE_PROJECT_ROOT={project!s}",
        "alias docker-net-import='control docker-networks-import'",
        "_CONTROL_MANAGED_ALIASES=docker-net-import",
        *(
            ["autoload -Uz compinit", "compinit -i -D", "compinit() { print UNEXPECTED_COMPINIT; }"]
            if initialized
            else []
        ),
        f"source {ROOT / 'config/completion.sh'}",
        f"_ALLGM_COMPLETION_ROOT={ROOT!s}",
    ]
    rc.write_text("\n".join(lines) + "\n")
    (project / "p6-native-file").touch()
    (project / "other inventory.yml").write_text("p6_b: {hosts: {p6-b01: {}}}\n")
    # No user's environment or startup files, no OMZ, and no Enter in a probe.
    pid, fd = pty.fork()
    if pid == 0:
        args = ["--noprofile", "--rcfile", str(rc), "-i"] if shell == "bash" else ["-d", "-i"]
        os.chdir(project)
        os.execve(
            executable,
            [shell, *args],
            {
                "HOME": str(home),
                "ZDOTDIR": str(home),
                "TERM": "xterm",
                "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
                "XDG_CACHE_HOME": str(tmp_path / "cache"),
                "LC_ALL": "C",
            },
        )

    def read_until(expected, seconds=6):
        data = b""
        end = time.monotonic() + seconds
        while time.monotonic() < end and expected not in data:
            if select.select([fd], [], [], 0.1)[0]:
                data += os.read(fd, 65536)
        assert expected in data, data
        return data

    try:
        fcntl.ioctl(fd, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 160, 0, 0))
        assert b"UNEXPECTED_COMPINIT" not in read_until(b"P6-1> ")
        probes = (
            (b"my-help inventory-ch", b"eck"),
            (b"cat p6-native-fi", b"le"),
            (b"control inventory-check -i oth", b"er\\ inventory.yml"),
            (b"control inventory-check --inventory=oth", b"er\\ inventory.yml"),
            (b'control inventory-check -i "other i', b'nventory.yml"'),
            (b'control docker-networks-import -i "other inventory.yml" --limit p6-', b"b01"),
            (b'control docker-networks-import --inventory="other inventory.yml" --limit=p6-', b"b01"),
            (b"docker-net-import --man", b"aged"),
        )
        for prompt, (line, suffix) in enumerate(probes, start=2):
            os.write(fd, line)
            read_until(line[-4:])
            os.write(fd, b"\t")
            try:
                read_until(suffix)
            except AssertionError as error:
                pytest.fail(f"{line!r}: {error}")
            os.write(fd, b"\x03")
            read_until(f"P6-{prompt}> ".encode())
    finally:
        os.close(fd)
        with suppress(ProcessLookupError):
            os.kill(pid, signal.SIGTERM)
        os.waitpid(pid, 0)
