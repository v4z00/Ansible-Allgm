#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
playbook_target_args=()
prepare_playbook_targets playbooks/checkmk.yml true "$@"
run_playbook_notified checkmk Checkmk playbooks/checkmk.yml "${playbook_target_args[@]}"
