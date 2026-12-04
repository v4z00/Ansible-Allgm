#!/usr/bin/env python3
"""Run the local summary play without turning a host filter into a localhost limit."""

import argparse
import json
import os
import subprocess
import tempfile
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--limit')
    p.add_argument('--config', type=Path)
    p.add_argument(
        '--failures-only', action='store_true', help='Collect and send only the configured individual job failures'
    )
    a = p.parse_args()
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='summary-') as tmp:
        values = {'script_jobs_query_override': a.limit} if a.limit else {}
        if a.config:
            values['script_jobs_controller_config_file'] = str(a.config.resolve())
        if a.failures_only:
            values['script_jobs_failures_only'] = True
        path = Path(tmp) / 'vars.json'
        path.write_text(json.dumps(values))
        path.chmod(0o600)
        env = os.environ.copy()
        env['SCRIPT_JOBS_CALLBACK'] = '0'
        return subprocess.call(  # noqa: S603 - Run the fixed controller playbook with separate arguments.
            ['ansible-playbook', 'playbooks/scripts/summary_jobs.yml', '-e', '@' + str(path)],  # noqa: S607
            cwd=root,
            env=env,
        )


if __name__ == '__main__':
    raise SystemExit(main())
