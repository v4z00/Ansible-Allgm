#!/usr/bin/env bash
set -euo pipefail
exec python3 -B "${CONTROL_PROJECT_ROOT:?}/scripts/health_reports.py" certificate-report "$@"
