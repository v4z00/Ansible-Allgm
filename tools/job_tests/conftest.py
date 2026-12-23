"""Local fixtures shared by the Controller job tests."""

import os
from pathlib import Path
import pwd
from tempfile import TemporaryDirectory

import pytest


@pytest.fixture
def checkmk_workspace():
    # Agent installation checks every ancestor. The Linux pytest base in
    # /tmp is intentionally rejected even when the immediate directory is private.
    home = Path(pwd.getpwuid(os.geteuid()).pw_dir).resolve()
    with TemporaryDirectory(prefix='.allgm-checkmk-test-', dir=home) as directory:
        yield Path(directory)
