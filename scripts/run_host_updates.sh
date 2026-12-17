#!/usr/bin/env bash
# Host-update starter 1.0.2; requires explicit inventory host names; the playbook never reboots.
set -euo pipefail
umask 077
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export PATH="${PATH:-/usr/local/bin:/usr/bin:/bin}:/usr/local/bin:/usr/local/sbin:/usr/sbin:/sbin"
export ANSIBLE_CONFIG="${ROOT_DIR}/ansible.cfg"
export ANSIBLE_NOCOLOR=1
cd "${ROOT_DIR}"

if [[ $# -ne 2 || "$1" != --limit || ! "$2" =~ ^[A-Za-z0-9_][A-Za-z0-9_.-]*(,[A-Za-z0-9_][A-Za-z0-9_.-]*)*$ ]]; then
  echo 'Aufruf: scripts/run_host_updates.sh --limit HOST[,HOST...] (Inventory-Hostnamen, keine Gruppen/Muster)' >&2
  exit 2
fi
target_limit=$2
for dependency in ansible-playbook flock awk sort; do
  command -v "${dependency}" >/dev/null || { echo "Fehlt: ${dependency}" >&2; exit 2; }
done
for required in ansible.cfg lib/control/helpers.sh playbooks/maintenance/update_hosts.yaml playbooks/maintenance/notify.yml; do
  [[ -r "${required}" ]] || { echo "Fehlt: ${required}" >&2; exit 2; }
done
mkdir -p logs
exec 9>"${ROOT_DIR}/logs/host-updates.lock"
flock -n 9 || { echo 'Host-Update laeuft bereits; dieser Aufruf wird abgebrochen.' >&2; exit 75; }
export CONTROL_PROJECT_ROOT="${ROOT_DIR}"
source "${ROOT_DIR}/lib/control/helpers.sh"

# Verify exact resolution inside the existing playbook's all_linux_systems scope.
# Ansible otherwise reports success even if a requested host does not exist.
if host_listing=$(ansible-playbook playbooks/maintenance/update_hosts.yaml --limit "${target_limit}" --list-hosts </dev/null); then
  resolved=$(printf '%s\n' "${host_listing}" | awk '/^    hosts \([0-9]+\):/ {active=1; next} active && /^      [^ ]/ {print $1}')
  requested=$(printf '%s\n' "${target_limit//,/$'\n'}" | sort -u)
  actual=$(printf '%s\n' "${resolved}" | sort -u)
  if [[ -n "${resolved}" && "${requested}" == "${actual}" ]]; then
    # The playbook never reboots. Hosts with /var/run/reboot-required are reported
    # in the output and the operations notice for a separately approved restart.
    # Same log, job and notice handling as run_playbook_notified, plus the report.
    mkdir -p "${LOG_DIR}"
    log_file="${LOG_DIR}/host-updates-$(date -u +'%Y%m%dT%H%M%SZ').log"
    reboot_report=$(mktemp "${LOG_DIR}/host-updates-reboot.XXXXXX")
    update_notice=$(mktemp)
    trap 'rm -f "${reboot_report}" "${update_notice}"' EXIT
    report_args=()
    if [[ "${reboot_report}" =~ ^/[A-Za-z0-9_./-]+$ ]]; then
      report_args=(--extra-vars "{\"host_updates_reboot_report\": \"${reboot_report}\"}")
    else
      echo 'Hinweis: Projektpfad nicht berichtsfaehig; ausstehende Neustarts stehen nur im Log.' >&2
    fi
    printf 'Log: %s\n' "${log_file}"
    if ANSIBLE_LOG_PATH="${log_file}" run_playbook_with_jobs playbooks/maintenance/update_hosts.yaml \
        --limit "${target_limit}" ${report_args[@]+"${report_args[@]}"} </dev/null; then
      status=0
      result='✅ ERFOLGREICH'
    else
      status=$?
      result="❌ FEHLERHAFT (Exit ${status})"
    fi
    printf 'Systemupdate: %s\nStatus: %s\nLog: %s\n' "${target_limit}" "${result}" "${log_file}" > "${update_notice}"
    if [[ -s "${reboot_report}" ]]; then
      cat -- "${reboot_report}"
      cat -- "${reboot_report}" >> "${update_notice}"
    fi
    if operation_notification_enabled && ! ansible-playbook playbooks/maintenance/notify.yml \
        -e "notification_file=${update_notice}" </dev/null; then
      [[ ${status} -ne 0 ]] || status=1
    fi
    exit "${status}"
  fi
  echo 'Zielauswahl stimmt nicht exakt mit den Linux-Hosts im Inventory ueberein.' >&2
else
  echo 'Inventory-/Playbook-Vorpruefung fehlgeschlagen.' >&2
fi

notification_file=$(mktemp)
trap 'rm -f "${notification_file}"' EXIT
printf 'Systemupdate: %s\nStatus: ❌ FEHLER bei Zielpruefung; kein Update gestartet.\nController-Ausgabe/Cronlog pruefen.\n' "${target_limit}" > "${notification_file}"
if [[ -f config/script_jobs_controller.json ]]; then
  record_control_failure ansible:host-updates Zielauswahl 'Inventory- oder Zielpruefung fehlgeschlagen; kein Update gestartet.'
fi
if operation_notification_enabled; then
  ansible-playbook playbooks/maintenance/notify.yml -e "notification_file=${notification_file}" </dev/null || true
fi
exit 2
