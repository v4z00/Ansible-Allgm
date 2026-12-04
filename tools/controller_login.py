"""Install the optional output hook for an authenticated default-path controller."""

import os
from pathlib import Path
import stat
import tempfile

TARGET = Path("/root/ansible")
HOOK = "/etc/profile.d/90-ansible-controller-updates.sh"
ZPROFILE = "/etc/zsh/zprofile"
ZSH_LINE = f'[ ! -r "{HOOK}" ] || . "{HOOK}" # ansible-controller-updates'
SH = """# Managed by the verified Ansible controller installer.
case $- in
  *i*)
    if [ -t 0 ] && [ -t 1 ] && [ "$(/usr/bin/id -u)" = 0 ] &&
       [ -r /root/ansible/update_check/login_update.py ]; then
      /usr/bin/env -i PATH=/usr/bin:/bin HOME=/root TERM="${TERM:-dumb}" \\
        /usr/bin/python3 -I -B /root/ansible/update_check/login_update.py 2>/dev/null || :
    fi
    ;;
esac
"""


def managed_file(path, content):
    parent = path.parent.lstat()
    if not stat.S_ISDIR(parent.st_mode) or parent.st_uid != 0 or parent.st_mode & 0o022:
        raise OSError("Unsafe shell profile directory")
    mode = 0o644
    if path.exists() or path.is_symlink():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
            raise OSError("Unsafe shell profile")
        previous = path.read_text()
        updated = content(previous)
        if previous == updated:
            return
        mode = stat.S_IMODE(info.st_mode)
    else:
        updated = content("")
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as stream:
        scratch = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(updated)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(scratch, path)
        finally:
            scratch.unlink(missing_ok=True)


def install(target):
    if target != TARGET or os.geteuid() != 0:
        return
    managed_file(Path(HOOK), lambda previous: SH)
    zprofile = Path(ZPROFILE)
    if zprofile.exists():
        managed_file(
            zprofile,
            lambda previous: (
                previous if ZSH_LINE in previous.splitlines() else previous.rstrip("\n") + "\n" + ZSH_LINE + "\n"
            ),
        )
