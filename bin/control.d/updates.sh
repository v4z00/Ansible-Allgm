#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
prepare_playbook_targets playbooks/maintenance/update_hosts.yaml false "$@"
run_playbook_logged updates playbooks/maintenance/update_hosts.yaml "${playbook_target_args[@]}"
