#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "${CONTROL_PROJECT_ROOT:?}"
exec python3 scripts/controller_backup.py restore "$@"
