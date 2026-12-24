#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
playbook_target_args=()
prepare_playbook_targets playbooks/checkmk.yml true "$@"
if [[ "${ALLGM_SUPPRESS_CHECKMK_NOTICE:-0}" == 1 ]]; then
  run_playbook_logged checkmk playbooks/checkmk.yml "${playbook_target_args[@]}"
else
  run_playbook_notified checkmk Checkmk playbooks/checkmk.yml "${playbook_target_args[@]}"
fi
