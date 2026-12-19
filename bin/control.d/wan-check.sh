#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
run_check_with_addons wan playbooks/maintenance/wan_check.yaml "$@"
