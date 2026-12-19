#!/usr/bin/env bash
set -euo pipefail
BACKUP_NOTIFY_OPERATION=0 exec "${CONTROL_PROJECT_ROOT:?}/bin/control.d/backup.sh" "$@"
