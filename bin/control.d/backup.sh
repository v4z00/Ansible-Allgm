#!/usr/bin/env bash
set -euo pipefail
source "${CONTROL_PROJECT_ROOT:?}/lib/control/helpers.sh"

playbook=playbooks/backup/backup_all.yml
args=()
playbook_target_args=()
preview=false
coverage=false
for arg in "$@"; do
  case "$arg" in
    -C|--check) preview=true; args+=(--list-hosts) ;;
    --coverage) coverage=true ;;
    --list-hosts|--list-tasks|--list-tags|--syntax-check|--help|-h|--version) preview=true; args+=("$arg") ;;
    *) args+=("$arg") ;;
  esac
done
# The controller command checked features.backup before this handler started.
export ALLGM_BACKUP_FEATURE_GATE=1

backup_coverage() {
  # Status only: same hosts, kinds and sources as the backup, but no host
  # connection, mount check, archive, log file or job record. Output: counts.
  local limit='' expect_limit=false arg file status=0
  for arg in "$@"; do
    if [[ "$expect_limit" == true ]]; then
      limit+="${limit:+:}$arg"
      expect_limit=false
      continue
    fi
    case "$arg" in
      --limit|-l) expect_limit=true ;;
      --limit=*) limit+="${limit:+:}${arg#--limit=}" ;;
      -l?*) limit+="${limit:+:}${arg#-l}" ;;
      -i|--inventory|--inventory=*|-i?*) ;;
      -*)
        printf 'Backup coverage: only --limit (and an inventory) are accepted; nothing was checked.\n' >&2
        return 2
        ;;
    esac
  done
  if [[ "$preview" == true || -z "$limit" ]]; then
    printf 'Backup coverage: use --coverage with --limit and without --check; nothing was checked.\n' >&2
    return 2
  fi
  umask 077
  file=$(mktemp)
  # The handler exits right after the check; remove the private summary then.
  # shellcheck disable=SC2064
  trap "rm -f -- '$file'" EXIT
  if ! prepare_playbook_targets playbooks/backup/coverage.yml true "$@" >/dev/null 2>&1; then
    printf 'Backup coverage: FAILED (no_targets) - --limit selects no backup target, or the inventory is unreadable.\n'
    return 1
  fi
  ALLGM_BACKUP_COVERAGE_FILE="$file" ALLGM_BACKUP_COVERAGE_LIMIT="$limit" SCRIPT_JOBS_CALLBACK=0 \
    ANSIBLE_LOG_PATH=/dev/null ANSIBLE_STDOUT_CALLBACK=ansible.builtin.default \
    ANSIBLE_CALLBACKS_ENABLED=ansible.builtin.default \
    ansible-playbook playbooks/backup/coverage.yml "${playbook_target_args[@]}" >/dev/null 2>&1 || status=$?
  if (( status != 0 )) || [[ ! -s "$file" ]]; then
    printf 'Backup coverage: FAILED (evaluation_failed) - run bin/control doctor; no values are shown here.\n'
    return 2
  fi
  python3 - "$file" <<'PYTHON'
import json
import sys

with open(sys.argv[1], encoding='utf-8') as handle:
    report = json.load(handle)
print('Backup coverage (status only; no host contacted, nothing written):')
print(f"  expected targets: {report['expected_targets']}, selected by --limit: {report['selected_targets']}")
print(f"  expected targets outside --limit: {report['targets_outside_limit']}")
print(f"  unknown names in --limit: {report['unknown_limit_names']}")
for group, counts in report['legacy_groups'].items():
    if counts['expected'] == 0:
        print(f'  {group}: empty (expected skip)')
    else:
        print(f"  {group}: {counts['covered']}/{counts['expected']} selected, {counts['planned']} with planned kind")
kinds = ', '.join(f'{kind} {count}' for kind, count in report['planned_kinds'].items()) or 'none'
print(f'  planned kinds: {kinds}')
if report['deselected_default_kinds']:
    print(f"  default kinds narrowed by host_backup_kinds: {report['deselected_default_kinds']} (note)")
if report.get('scripts_excluded'):
    print(f"  scripts excluded by central_script_backup_enabled: {report['scripts_excluded']}")
if report.get('legacy_backup_vars_used'):
    print(f"  playbooks/backup/vars/settings.yml used for targets: {report['legacy_backup_vars_used']}")
if report.get('legacy_backup_keys_without_effect'):
    print(f"  legacy keys without effect (controller-backup replaces them): {report['legacy_backup_keys_without_effect']} (note)")
for reason, count in report['reasons'].items():
    print(f'  not planned: {reason}: {count}')
if report['problems']:
    print('Result: FAILED (' + ', '.join(report['problems']) + ')')
    sys.exit(1)
print('Result: OK')
PYTHON
}

if [[ "$coverage" == true ]]; then
  backup_coverage "${args[@]}"
  exit
fi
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
