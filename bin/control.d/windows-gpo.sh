#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
prepare_playbook_targets playbooks/windows/gpo.yml false "$@"
run_playbook_logged windows-gpo playbooks/windows/gpo.yml "${playbook_target_args[@]}"
