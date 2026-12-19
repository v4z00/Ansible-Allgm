#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
playbook_target_args=()
prepare_playbook_targets playbooks/windows/gpo.yml false "$@"
run_playbook_notified windows-gpo 'Windows-Gruppenrichtlinien' playbooks/windows/gpo.yml "${playbook_target_args[@]}"
