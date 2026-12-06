# Compatibility for both old log_message MESSAGE and log_message LEVEL MESSAGE.
log_message() {
    local level=INFO message
    if (( $# > 1 )); then level=$1; message=$2; else message=${1-}; fi
    hm_log "$level" "$message" || return
    if [[ "${LOG_NOTIFY_ERRORS:-false}" == true && ( "$level" == ERROR || "$level" == CRITICAL ) ]]; then
        if [[ -n "${NOTIFICATION_JOB_ALERT_CHANNELS+x}" ]]; then
            send_notifications "${HOSTNAME:-Host} - $level" "$message" critical "${NOTIFICATION_JOB_ALERT_CHANNELS[@]}" || true
        else
            send_telegram_message "$message" &
            local telegram_pid=$!
            send_email "${HOSTNAME:-Host} - $level" "$message" || true
            wait "$telegram_pid" || true
        fi
    fi
}
