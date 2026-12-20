#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
# The helper is not executable; run it with the controller runtime python3 like other handlers.
exec python3 scripts/plan_checkmk_migration.py "$@"
