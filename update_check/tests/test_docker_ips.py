"""Exercise the source audit with the real Ansible shell task."""

import json
import re
import shutil
import subprocess

import pytest


@pytest.mark.skipif(not shutil.which("ansible-playbook"), reason="ansible-playbook required")
def test_docker_ips_accepts_complete_ipv4_values(tmp_path):
    source = tmp_path / "compose"
    source.mkdir()
    (source / "source.yml").write_text(
        "  ipv4_address: 192.0.2.1\n"
        "  ipv4_address: '192.0.2.2' # comment\n"
        '  ipv4_address: "192.0.2.3"\n'
        '  ipv4_address: "192.0.2.4\'\n'
        "  ipv4_address: 192.0.2.5/24\n"
        "  ipv4_address: 192.0.2.6x\n"
        "  ipv4_address: '192.0.2.7' trailing\n"
        "  ipv4_address: 192.0.2.8.9\n"
        "  ipv4_address: 192.0.2.256\n"
        "  ipv4_address: 192.0.2.010\n"
        "  # ipv4_address: 192.0.2.11\n"
    )
    result = subprocess.run(
        [
            "ansible-playbook",
            "-i",
            "localhost,",
            "playbooks/docker/get_docker_ips.yaml",
            "-e",
            json.dumps({"local_base_dir": str(source)}),
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert re.findall(r"- \[source\.yml\] -> ([^\"]+)", result.stdout) == [
        "192.0.2.1",
        "192.0.2.2",
        "192.0.2.3",
    ]
