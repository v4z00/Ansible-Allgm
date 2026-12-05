# Deprecated compatibility wrapper. Use send_notification for new scripts.
hm_send_telegram() (
    case $- in *x*) set +x ;; esac
    [[ -n "${BOT_TOKEN:-${TELEGRAM_BOT_TOKEN:-${TELEGRAM_TOKEN:-}}}${CHAT_ID:-${TELEGRAM_CHAT_ID:-}}" ]] || return 0
    ENABLE_TELEGRAM_NOTIFICATION=${ENABLE_TELEGRAM_NOTIFICATION:-yes} send_notification telegram '' "${1-}"
)
