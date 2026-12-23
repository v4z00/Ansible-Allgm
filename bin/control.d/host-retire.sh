#!/usr/bin/env bash
set -euo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1
cd "${CONTROL_PROJECT_ROOT:?}"
exec python3 -B scripts/host_retire.py "$@"
