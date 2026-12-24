#!/usr/bin/env bash
set -euo pipefail
exec python3 -B "${CONTROL_PROJECT_ROOT:?}/scripts/first_run.py" "$@"
