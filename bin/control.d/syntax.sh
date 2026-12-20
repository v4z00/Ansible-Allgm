#!/usr/bin/env bash
set -euo pipefail
python3 - <<'PY'
import os
from pathlib import Path
import subprocess
import sys
import yaml

sys.path[:0] = ["update_check", "scripts"]
from addon_extensions import load as load_addons
from check import load_project_yaml

root = Path.cwd()
mounts = [Path(meta["mount_prefix"]) for meta in load_addons(root) if meta.get("mount_prefix")]

for file in sorted(Path("playbooks").rglob("*")):
    if file.suffix not in (".yaml", ".yml") or {"tasks", "vars"}.intersection(file.parts):
        continue
    data = load_project_yaml(file, file.read_text(), yaml.SafeLoader)
    if not isinstance(data, list):
        continue
    if any(isinstance(item, dict) and {"hosts", "import_playbook", "ansible.builtin.import_playbook"}.intersection(item) for item in data):
        env = os.environ.copy()
        mount = next((path for path in mounts if file.is_relative_to(path)), None)
        if mount is not None and (root / mount / "roles").is_dir():
            paths = [str(root / mount / "roles"), str(root / "roles")]
            if env.get("ANSIBLE_ROLES_PATH"):
                paths.append(env["ANSIBLE_ROLES_PATH"])
            env["ANSIBLE_ROLES_PATH"] = os.pathsep.join(paths)
        if subprocess.run(["ansible-playbook", "--syntax-check", str(file)], env=env).returncode:
            # Stop at the first failing playbook with a short message instead of a traceback.
            print(f"Syntaxprüfung fehlgeschlagen / Syntax check failed: {file}", file=sys.stderr)
            sys.exit(1)
PY
