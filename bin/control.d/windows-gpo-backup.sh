#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"
args=()
backup=false
for arg in "$@"; do
  case "$arg" in
    --backup) backup=true ;;
    *) args+=("$arg") ;;
  esac
done
if [[ "$backup" == true ]]; then
  args+=(-e '{"windows_gpo_backup_write":true}')
else
  args+=(--check)
fi
run_base windows-gpo-backup playbooks/windows/gpo_backup.yml "${args[@]}"
