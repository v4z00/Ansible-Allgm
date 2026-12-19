#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
# --local-only plans only the named schedules from .local/controller-settings.yml.
scope=all
args=()
for arg in "$@"; do
  if [[ "$arg" == --local-only ]]; then scope=local; else args+=("$arg"); fi
done
CONTROLLER_SCHEDULES_SCOPE="$scope" run_playbook_logged schedules playbooks/maintenance/manage_controller_schedules.yml "${args[@]}"
