#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"

playbook=playbooks/backup/backup_all.yml
args=()
playbook_target_args=()
preview=false
for arg in "$@"; do
  case "$arg" in
    -C|--check) preview=true; args+=(--list-hosts) ;;
    --list-hosts|--list-tasks|--list-tags|--syntax-check|--help|-h|--version) preview=true; args+=("$arg") ;;
    *) args+=("$arg") ;;
  esac
done
if [[ "$preview" == true ]]; then
  SCRIPT_JOBS_CALLBACK=0 ansible-playbook "$playbook" "${args[@]}"
  exit
fi

umask 077
summary=$(mktemp)
trap 'rm -f -- "$summary"' EXIT
status=0
details=''
if prepare_playbook_targets "$playbook" false "${args[@]}"; then
  ALLGM_OPERATION_NOTICE_FILE="$summary" run_playbook_logged backup "$playbook" "${playbook_target_args[@]}" || status=$?
  details=$(<"$summary")
else
  status=$?
  details='No suitable Linux hosts selected, or the inventory could not be read.'
  if [[ "${SCRIPT_JOBS_CALLBACK:-1}" != 0 ]]; then
    record_control_failure ansible:backup-inventory inventory "$details" ||
      printf 'Failed to record the backup inventory error in Script Jobs.\n' >&2
  fi
fi

if [[ "${BACKUP_NOTIFY_OPERATION:-1}" != 0 ]] &&
   { [[ "${SCRIPT_JOBS_CALLBACK:-1}" == 0 ]] || operation_notification_enabled; }; then
  result='Successful'
  if (( status != 0 )); then result="Failed (exit $status)"; fi
  printf 'Host configuration backup\nStatus: %s\n%s\n' "$result" "$details" >"$summary"
  SCRIPT_JOBS_CALLBACK=0 ansible-playbook playbooks/backup/notify.yml -e "backup_summary_file=$summary" || {
    if (( status == 0 )); then status=1; fi
  }
fi
exit "$status"
