#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
args=(-e '{"windows_update_state":"searched","windows_update_apply":false}')
for arg in "$@"; do
  case "$arg" in
    --install) args+=(-e '{"windows_update_state":"installed","windows_update_apply":true}') ;;
    *) args+=("$arg") ;;
  esac
done
playbook=playbooks/windows/updates.yml
prepare_playbook_targets "$playbook" false "${args[@]}"
run_playbook_logged windows-updates "$playbook" "${playbook_target_args[@]}"
