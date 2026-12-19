#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="${CONTROL_PROJECT_ROOT:?}"
cd "${ROOT_DIR}"
LOG_DIR="${ROOT_DIR}/logs"

record_control_failure() {
  [[ -f config/script_jobs_controller.json ]] || return 0
  local job_db run_id
  job_db=$(python3 -c 'import json; print(json.load(open("config/script_jobs_controller.json"))["database"])') || return
  run_id=$(python3 artifacts/script-library/bin/script-jobs --db "$job_db" begin \
    --job "$1" --category ansible | python3 -c 'import json,sys; print(json.load(sys.stdin)["run_id"])') || return
  python3 artifacts/script-library/bin/script-jobs --db "$job_db" item --run "$run_id" \
    --item "$2" --status failed --message "$3" >/dev/null || return
  python3 artifacts/script-library/bin/script-jobs --db "$job_db" finish --run "$run_id" \
    --status failed --exit-code 1 --message 'Ansible-Voraussetzung fehlt' >/dev/null
}

run_playbook_with_jobs() {
  if [[ -f config/script_jobs_controller.json && "${SCRIPT_JOBS_CALLBACK:-1}" != 0 ]]; then
    local job_db
    job_db=$(python3 -c 'import json; print(json.load(open("config/script_jobs_controller.json"))["database"])') || return
    python3 artifacts/script-library/bin/script-jobs --db "$job_db" init >/dev/null || return
    SCRIPT_JOBS_CALLBACK=1 SCRIPT_JOBS_CONTROLLER_DB="$job_db" \
      ANSIBLE_CALLBACK_PLUGINS="$ROOT_DIR/tools/callbacks${ANSIBLE_CALLBACK_PLUGINS:+:$ANSIBLE_CALLBACK_PLUGINS}" \
      ANSIBLE_CALLBACKS_ENABLED="${ANSIBLE_CALLBACKS_ENABLED:+$ANSIBLE_CALLBACKS_ENABLED,}script_job_results" \
      ansible-playbook "$@"
  else
    if [[ -n "${ALLGM_OPERATION_NOTICE_FILE:-}" ]]; then
      ANSIBLE_CALLBACK_PLUGINS="$ROOT_DIR/tools/callbacks${ANSIBLE_CALLBACK_PLUGINS:+:$ANSIBLE_CALLBACK_PLUGINS}" \
        ANSIBLE_CALLBACKS_ENABLED="${ANSIBLE_CALLBACKS_ENABLED:+$ANSIBLE_CALLBACKS_ENABLED,}script_job_results" \
        ansible-playbook "$@"
    else
      ansible-playbook "$@"
    fi
  fi
}

run_playbook_logged() {
  local category=$1
  local playbook=$2
  shift 2
  local log_file
  mkdir -p "${LOG_DIR}"
  log_file="${LOG_DIR}/${category}-$(date -u +'%Y%m%dT%H%M%SZ').log"
  printf 'Log: %s\n' "${log_file}"
  ANSIBLE_LOG_PATH="${log_file}" run_playbook_with_jobs "${playbook}" "$@"
}

run_check_with_addons() {
  local check=$1 playbook=$2
  shift 2
  local status=0 hook hook_status names arg
  run_playbook_logged "$check-check" "$playbook" "$@" || status=$?
  for arg in "$@"; do
    case "$arg" in
      --syntax-check|--list-hosts|--list-tasks|--list-tags|--help|-h) return "$status" ;;
    esac
  done
  names=$(python3 "$ROOT_DIR/scripts/addon_extensions.py" "$check") || return 2
  while IFS= read -r hook; do
    [[ -n "$hook" ]] || continue
    hook_status=0
    "$ROOT_DIR/bin/control" "$hook" "$@" || hook_status=$?
    if (( status == 0 )); then status=$hook_status; fi
  done <<< "$names"
  return "$status"
}

operation_notification_enabled() {
  [[ ! -f config/script_jobs_controller.json ]] ||
    python3 -c 'import json,sys
with open("config/script_jobs_controller.json", encoding="utf-8") as settings:
    sys.exit(0 if json.load(settings).get("notify_operations") is True else 1)'
}

run_playbook_notified() {
  local category=$1
  local label=$2
  local playbook=$3
  shift 3
  local log_file notification_file status result details arg

  for arg in "$@"; do
    case "$arg" in
      --check|-C|--syntax-check|--list-hosts|--list-tasks|--list-tags|--help|-h)
        run_playbook_logged "$category" "$playbook" "$@"
        return
        ;;
    esac
  done

  mkdir -p "${LOG_DIR}"
  log_file="${LOG_DIR}/${category}-$(date -u +'%Y%m%dT%H%M%SZ').log"
  notification_file=$(mktemp)
  printf 'Log: %s\n' "${log_file}"

  if ALLGM_OPERATION_NOTICE_FILE="${notification_file}" ANSIBLE_LOG_PATH="${log_file}" run_playbook_with_jobs "${playbook}" "$@"; then
    status=0
    result="✅ ERFOLGREICH"
  else
    status=$?
    result="❌ FEHLERHAFT (Exit ${status})"
  fi

  details=$(<"${notification_file}")
  printf '%s\nStatus: %s\nLog: %s\n%s\n' "${label}" "${result}" "${log_file}" "${details}" > "${notification_file}"
  if operation_notification_enabled && [[ -f playbooks/maintenance/notify.yml ]] && ! ansible-playbook playbooks/maintenance/notify.yml \
      -e "notification_file=${notification_file}"; then
    [[ ${status} -ne 0 ]] || status=1
  fi
  rm -f "${notification_file}"
  return "${status}"
}

run_base() {
  local category=$1 playbook=$2
  shift 2
  local explicit_all=false has_limit=false
  local -a playbook_args=()

  while (($#)); do
    case "$1" in
      --all)
        explicit_all=true
        ;;
      --limit|-l)
        has_limit=true
        playbook_args+=("$1")
        shift
        [[ $# -gt 0 && -n "$1" && "$1" != -* ]] || {
          echo 'Fehler: Hinter --limit/-l fehlt das Ziel.' >&2
          return 2
        }
        playbook_args+=("$1")
        ;;
      --limit=)
        echo 'Fehler: Hinter --limit= fehlt das Ziel.' >&2
        return 2
        ;;
      --limit=*|-l?*)
        has_limit=true
        playbook_args+=("$1")
        ;;
      *)
        playbook_args+=("$1")
        ;;
    esac
    shift
  done

  if [[ "${explicit_all}" == true && "${has_limit}" == true ]]; then
    printf 'Fehler: Fuer %s entweder --limit ZIEL oder --all verwenden, nicht beides.\n' "$category" >&2
    return 2
  fi
  if [[ "${explicit_all}" == false && "${has_limit}" == false ]]; then
    printf 'Sicherheitsstopp: bin/control %s benoetigt --limit ZIEL oder --all.\n' "$category" >&2
    return 2
  fi

  if [[ "${explicit_all}" == true ]]; then
    playbook_args+=(--limit all)
  fi

  prepare_playbook_targets "$playbook" "${CONTROL_INCLUDE_LOCALHOST:-false}" "${playbook_args[@]}" || return
  if [[ -n "${CONTROL_OPERATION_NOTIFICATION_LABEL:-}" ]]; then
    run_playbook_notified "$category" "$CONTROL_OPERATION_NOTIFICATION_LABEL" "$playbook" "${playbook_target_args[@]}"
    return
  fi
  run_playbook_logged "$category" "$playbook" "${playbook_target_args[@]}"
}

selected_playbook_hosts() {
  awk '
    /^  play #[0-9]+ \(localhost\):/ { controller=1; next }
    /^  play #[0-9]+ / { controller=0; next }
    /^    hosts \([0-9]+\):/ { rows=$2; gsub(/[^0-9]/, "", rows); next }
    rows > 0 { rows--; if (!controller && NF == 1 && !seen[$1]++) print $1 }
  ' | LC_ALL=C sort
}

prepare_playbook_targets() {
  local playbook=$1 include_controller=$2
  shift 2
  local arg selection targets
  playbook_target_args=("$@")
  for arg in "$@"; do
    case "$arg" in
      --syntax-check|--list-tasks|--list-tags|--help|-h|--version) return 0 ;;
    esac
  done

  selection=$(ANSIBLE_NOCOLOR=1 ansible-playbook "$playbook" "$@" --list-hosts) || return
  targets=$(selected_playbook_hosts <<< "$selection")
  if [[ -z "$targets" ]]; then
    if [[ "${CONTROL_ALLOW_ONLY_LOCALHOST:-false}" == true ]] && grep -Eq '^      localhost$' <<< "$selection"; then
      return 0
    fi
    printf 'Keine passenden Zielhosts / No matching hosts (%s). --limit HOST\n' "$playbook" >&2
    return 2
  fi

  if [[ "$include_controller" == true ]] && ! grep -Eq '^      localhost$' <<< "$selection"; then
    # Resolve Ansible's original limit before adding localhost, so intersections
    # and exclusions still select exactly the same managed hosts.
    if grep -Eqv '^[[:alnum:]_.-]+$' <<< "$targets"; then
      printf 'Bitte localhost im Limit angeben / Include localhost in --limit.\n' >&2
      return 2
    fi
    playbook_target_args+=(--limit "${targets//$'\n'/,},localhost")
    selection=$(ANSIBLE_NOCOLOR=1 ansible-playbook "$playbook" "${playbook_target_args[@]}" --list-hosts) || return
    if [[ "$(selected_playbook_hosts <<< "$selection")" != "$targets" ]] ||
        ! grep -Eq '^      localhost$' <<< "$selection"; then
      printf 'Controller und Zielhosts nicht eindeutig / Controller and target hosts are ambiguous.\n' >&2
      return 2
    fi
  fi
}

docker_deploy() {
  local deploy_users=false deploy_networks=false build='' arg
  local -a args=()
  for arg in "$@"; do
    case "$arg" in
      --all) deploy_users=true; deploy_networks=true ;;
      --users) deploy_users=true ;;
      --networks) deploy_networks=true ;;
      --build) build=true ;;
      --no-build) build=false ;;
      *) args+=("$arg") ;;
    esac
  done

  prepare_playbook_targets playbooks/docker/prepare_deployment.yml true "${args[@]}" || return
  run_playbook_logged docker-prepare playbooks/docker/prepare_deployment.yml "${playbook_target_args[@]}" || return
  [[ "$deploy_users" == false ]] || run_playbook_logged docker-users playbooks/docker/deploy_docker_users.yml "${playbook_target_args[@]}" || return
  [[ "$deploy_networks" == false ]] || run_playbook_logged docker-networks playbooks/docker/deploy_docker_networks.yaml "${playbook_target_args[@]}" || return
  if [[ -n "$build" ]]; then
    playbook_target_args+=(-e "{\"docker_compose_build\":$build}")
  fi
  run_playbook_logged docker-stacks playbooks/docker/deploy_docker_stacks.yml "${playbook_target_args[@]}"
}

show_last_log() {
  local pattern="${1:-*}"
  local latest
  [[ -d "${LOG_DIR}" ]] || { echo "Noch kein Logverzeichnis vorhanden." >&2; return 1; }
  latest=$(find "${LOG_DIR}" -maxdepth 1 -type f -name "${pattern}*.log" -exec ls -1t {} + 2>/dev/null | awk 'NR == 1 { first = $0 } END { print first }')
  [[ -n "${latest}" ]] || { echo "Kein passendes Log gefunden." >&2; return 1; }
  cat "${latest}"
}

