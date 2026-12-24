"""Register a verified Debian controller for new interactive root shells."""

import os
from pathlib import Path
import re
import stat

from controller_login import managed_file

PROJECT = "ansible-controller/shell-project"
MARKER = "# allgm-shell-start"


def startup(previous):
    if MARKER in previous.splitlines():
        return previous
    boundary = "" if not previous or previous.endswith("\n") else "\n"
    return (
        previous
        + boundary
        + """# allgm-shell-start
case $- in
    *i*)
        if [ "${EUID:-1}" = 0 ] &&
           [ -r /etc/ansible-controller/shell-project ] &&
           IFS= read -r _allgm_start_root < /etc/ansible-controller/shell-project &&
           [ "${ANSIBLE_PROJECT_ROOT:-$_allgm_start_root}" = "$_allgm_start_root" ] &&
           [ -r "$_allgm_start_root/config/bashrc" ]; then
            ANSIBLE_PROJECT_ROOT=$_allgm_start_root
            export ANSIBLE_PROJECT_ROOT
            . "$_allgm_start_root/config/bashrc" 2>/dev/null
        fi
        unset _allgm_start_root
        ;;
esac
"""
    )


def register(target, etc, *, writer=managed_file):
    if not target.is_absolute() or "\n" in str(target) or "\r" in str(target):
        return
    if not (target / "config/completion.sh").is_file():
        return
    project = etc / PROJECT
    # Keep the first installation selected; never replace another controller.
    writer(project, lambda previous: previous or f"{target}\n")
    for profile in (etc / "bash.bashrc", etc / "zsh/zshrc"):
        if profile.exists() and not profile.is_symlink():
            try:
                writer(profile, startup)
            except OSError:
                continue


def install(target):
    if os.geteuid() != 0:
        return
    etc = Path("/etc")
    try:
        # A system startup hook must not execute a project that another account can replace.
        for directory in (target, *target.parents):
            info = directory.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                return
        if not re.search(r'^ID=(?:"debian"|debian)$', (etc / "os-release").read_text(), re.M):
            return
        parent = (etc / PROJECT).parent.lstat()
        if stat.S_ISDIR(parent.st_mode) and parent.st_uid == 0 and not parent.st_mode & 0o022:
            register(target, etc)
    except OSError:
        # A shell integration must not block an otherwise successful installation.
        return
