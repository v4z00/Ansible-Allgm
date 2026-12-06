#!/usr/bin/env bash
set -euo pipefail
exec python3 "${CONTROL_PROJECT_ROOT:?}/scripts/control_notify.py" "$@"
