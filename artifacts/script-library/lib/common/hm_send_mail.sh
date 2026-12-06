hm_send_mail() {
    local recipient=${3:-${EMAIL:-${MAIL_TO:-}}}
    [[ -n "$recipient" ]] || return 0
    NOTIFICATION_MAIL_TO=$recipient send_notification mail "${1:?subject required}" "${2-}"
}
