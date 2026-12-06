# shellcheck shell=bash
# send_notification CHANNEL TITLE TEXT [SEVERITY [SOURCE [TIMESTAMP [LINK]]]]
# Standalone settings come from the existing private host configuration loader.
hm_notification_registry() {
    local kind name value
    while IFS=$'\t' read -r kind name value; do
        if [[ "$kind" == "$1" && "$name" == "$2" ]]; then
            printf '%s\n' "$value"
            return 0
        fi
    done < "${HM_LIB_DIR:?}/data/notification-channels.tsv"
    return 1
}

hm_notification_clip() {
    local text=$1 limit=$2 suffix=$'\n[gekürzt / truncated]'
    if (( $(LC_ALL=C; printf '%s' "${#text}") > limit )); then
        text=${text:0:limit-24}
        while (( $(LC_ALL=C; printf '%s' "${#text}") + 24 > limit )); do text=${text:0:${#text}-1}; done
        text+=$suffix
    fi
    printf '%s' "$text"
}

hm_notification_config_quote() {
    local value=$1
    value=${value//\\/\\\\}
    value=${value//\"/\\\"}
    printf '"%s"' "$value"
}

hm_notification_http() {
    local endpoint=$1 auth=$2
    shift 2
    {
        printf 'url = '; hm_notification_config_quote "$endpoint"; printf '\n'
        if [[ -n "$auth" ]]; then printf 'header = "Authorization: Bearer %s"\n' "$auth"; fi
    } | curl --disable --config - --silent --fail --connect-timeout 10 --max-time 25 \
        --retry 2 --retry-max-time 55 --proto '=https,http' --request POST "$@" 2>/dev/null
}

hm_notification_mail() {
    local title=$1 body=$2 recipient=${NOTIFICATION_MAIL_TO:-${EMAIL:-${MAIL_TO:-}}}
    local host=${SMTP_HOST:-} sender=${SMTP_FROM:-} mode=${SMTP_TLS:-starttls}
    local port=${SMTP_PORT:-} auth=${SMTP_AUTH:-none} mail_cmd scheme
    [[ -n "$recipient" && "$recipient" != -* && "$recipient" != *[$'\r\n']* ]] || return 78
    title=$(printf '%s' "$title" | hm_mail_ascii) || return
    body=$(printf '%s' "$body" | hm_mail_ascii) || return
    body=$(hm_notification_clip "$body" 65536) || return
    if [[ -z "$host" ]]; then
        mail_cmd=$(type -P mail) || mail_cmd=$(type -P mailx) || return 69
        printf '%s\n' "$body" | "$mail_cmd" -s "$title" "$recipient" >/dev/null 2>&1
        return
    fi
    [[ "$host" =~ ^[A-Za-z0-9.-]+$ && -n "$sender" && "$sender" != *[$'\r\n']* ]] || return 78
    local -a options
    scheme=smtp
    case "$mode" in
        none) port=${port:-25}; options=() ;;
        starttls) port=${port:-587}; options=(--ssl-reqd) ;;
        tls) port=${port:-465}; scheme=smtps; options=() ;;
        *) return 78 ;;
    esac
    [[ "$port" =~ ^[0-9]{1,5}$ ]] && (( 10#$port >= 1 && 10#$port <= 65535 )) || return 78
    case "$auth" in
        none) ;;
        password)
            [[ -n "${SMTP_USERNAME:-}" && -n "${SMTP_PASSWORD:-}" &&
                "$SMTP_USERNAME$SMTP_PASSWORD" != *[$'\r\n']* ]] || return 78 ;;
        *) return 78 ;;
    esac
    {
        if [[ "$auth" == password ]]; then
            printf 'user = '; hm_notification_config_quote "$SMTP_USERNAME:$SMTP_PASSWORD"; printf '\n'
        fi
    } | curl --disable --config - --silent --fail --connect-timeout 10 --max-time 30 \
        --retry 2 --retry-max-time 55 --proto '=smtp,smtps' "${options[@]}" --mail-from "$sender" --mail-rcpt "$recipient" \
        --upload-file <(printf 'From: %s\r\nTo: %s\r\nSubject: %s\r\n\r\n%s\r\n' "$sender" "$recipient" "$title" "$body") \
        "$scheme://$host:$port" >/dev/null 2>&1
}

hm_notification_ntfy() {
    local title=$1 body=$2 severity=$3 topic=${NTFY_TOPIC:-}
    local server=${NTFY_SERVER_URL:-} token=${NTFY_TOKEN:-} priority
    [[ "$topic" =~ ^[A-Za-z0-9_-]{1,64}$ ]] || return 78
    local server_pattern='^https?://([A-Za-z0-9.-]+|\[[A-Fa-f0-9:]+\])(:[0-9]{1,5})?(/[A-Za-z0-9_./%:-]*)?$'
    [[ "$server" =~ $server_pattern ]] || return 78
    [[ "$server" == https://* || "${NTFY_ALLOW_HTTP:-false}" == true ]] || return 78
    if [[ -n "$token" ]]; then
        [[ "$token" =~ ^tk_[A-Za-z0-9_-]+$ ]] || return 78
    else
        [[ "${NTFY_ALLOW_ANONYMOUS:-false}" == true ]] || return 78
    fi
    case "$severity" in
        critical) priority=${NTFY_PRIORITY_CRITICAL:-5} ;;
        warning) priority=${NTFY_PRIORITY_WARNING:-4} ;;
        *) priority=${NTFY_PRIORITY_INFO:-3} ;;
    esac
    [[ "$priority" =~ ^[1-5]$ ]] || return 78
    local -a tls_options=()
    [[ "${NTFY_VALIDATE_CERTS:-true}" != false ]] || tls_options+=(--insecure)
    title=$(hm_notification_encoded_header "${title:0:200}") || return
    body=$(hm_notification_clip "$body" 4096) || return
    hm_notification_http "${server%/}/$topic" "$token" "${tls_options[@]}" \
        --header "Title: $title" --header "Priority: $priority" --header "Tags: $severity" \
        --header 'Content-Type: text/plain; charset=utf-8' --data-binary "$body" >/dev/null
}

hm_notification_encoded_header() {
    # RFC 2047 Base64 encoded-word, using only Bash for byte encoding.
    local LC_ALL=C value=$1 alphabet=ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/
    local output='' block i byte second third
    if [[ "$value" != *[![:print:]]* && "$value" != *'=?'* ]]; then
        printf '%s' "$value"
        return
    fi
    for ((i=0; i<${#value}; i+=3)); do
        printf -v byte '%d' "'${value:i:1}"
        second=0 third=0
        if ((i+1 < ${#value})); then printf -v second '%d' "'${value:i+1:1}"; fi
        if ((i+2 < ${#value})); then printf -v third '%d' "'${value:i+2:1}"; fi
        block=$(( byte<<16 | second<<8 | third ))
        output+=${alphabet:block>>18&63:1}${alphabet:block>>12&63:1}
        if ((i+1 < ${#value})); then output+=${alphabet:block>>6&63:1}; else output+='='; fi
        if ((i+2 < ${#value})); then output+=${alphabet:block&63:1}; else output+='='; fi
    done
    printf '=?UTF-8?B?%s?=' "$output"
}

hm_notification_telegram() {
    local body=$2 token=${BOT_TOKEN:-${TELEGRAM_BOT_TOKEN:-${TELEGRAM_TOKEN:-}}}
    local chat=${CHAT_ID:-${TELEGRAM_CHAT_ID:-}} result i
    [[ "$token" =~ ^[0-9]+:[A-Za-z0-9_-]+$ && -n "$chat" && "$chat" != *[[:space:]]* ]] || return 78
    local -a tls_options=()
    [[ "${TELEGRAM_VALIDATE_CERTS:-true}" != false ]] || tls_options+=(--insecure)
    body=$(hm_notification_clip "$body" 65536) || return
    for ((i=0; i<${#body}; i+=1800)); do
        result=$(hm_notification_http "https://api.telegram.org/bot$token/sendMessage" '' "${tls_options[@]}" \
            --data-urlencode "chat_id=$chat" --data-urlencode "text=${body:i:1800}") || return
        [[ "$result" =~ ^\{[[:space:]]*\"ok\"[[:space:]]*:[[:space:]]*true[[:space:]]*[,\}] ]] || return 1
    done
}

send_notification() (
    # Secret-bearing curl options are configured on stdin, outside tracing and argv.
    case $- in *x*) set +x ;; esac
    [[ "${HM_JOB_MANAGED:-0}" != 1 ]] || return 0
    local channel=${1-} title=${2-} body=${3-} severity=${4:-info}
    local source=${5-} timestamp=${6-} link=${7-} default enabled
    default=$(hm_notification_registry channel "$channel") || return 64
    [[ "$title" != *[[:cntrl:]]* ]] || return 64
    case "$severity" in info|warning|critical) ;; *) return 64 ;; esac
    case "$channel" in
        mail) enabled=${ENABLE_EMAIL_NOTIFICATION:-$default} ;;
        ntfy) enabled=${ENABLE_NTFY_NOTIFICATION:-$default} ;;
        telegram) enabled=${ENABLE_TELEGRAM_NOTIFICATION:-$default} ;;
    esac
    case "$enabled" in no|false|0) return 0 ;; yes|true|1) ;; *) return 78 ;; esac
    local secret field
    for secret in "${NTFY_TOKEN:-}" "${BOT_TOKEN:-}" "${TELEGRAM_BOT_TOKEN:-}" "${TELEGRAM_TOKEN:-}" "${SMTP_PASSWORD:-}"; do
        [[ -n "$secret" ]] || continue
        for field in title body source timestamp link; do
            printf -v "$field" '%s' "${!field//"$secret"/[redacted]}"
        done
    done
    body=${body//$'\r'/}
    # Keep line breaks and tabs in plain text, discard other ASCII controls.
    local control
    for control in $'\001' $'\002' $'\003' $'\004' $'\005' $'\006' $'\007' $'\010' $'\013' $'\014' \
        $'\016' $'\017' $'\020' $'\021' $'\022' $'\023' $'\024' $'\025' $'\026' $'\027' $'\030' \
        $'\031' $'\032' $'\033' $'\034' $'\035' $'\036' $'\037' $'\177'; do
        body=${body//"$control"/}
    done
    if [[ -n "$title" && "$channel" != mail ]]; then body="$title"$'\n'"$body"; fi
    if [[ -n "$source$timestamp" ]]; then body="$source $timestamp"$'\n'"$body"; fi
    if [[ -n "$link" ]]; then body+=$'\n'"$link"; fi
    if "hm_notification_$channel" "$title" "$body" "$severity"; then return 0; fi
    printf '%s\n' 'Notification delivery failed / Benachrichtigung fehlgeschlagen' >&2
    return 1
)

# Send one message over the selected channels. All fields, including credentials,
# travel through stdin to the same protected queue used by script-jobs.
send_notifications() (
    case $- in *x*) set +x ;; esac
    [[ "${HM_JOB_MANAGED:-0}" != 1 ]] || return 0
    local title=${1-} text=${2-} severity=${3:-info}
    shift 3 || return 64
    local channel mail=false ntfy=false telegram=false enabled
    for channel in "$@"; do
        case "$channel" in
            mail) enabled=${ENABLE_EMAIL_NOTIFICATION:-yes} ;;
            ntfy) enabled=${ENABLE_NTFY_NOTIFICATION:-no} ;;
            telegram) enabled=${ENABLE_TELEGRAM_NOTIFICATION:-no} ;;
            *) return 64 ;;
        esac
        case "$enabled" in yes|true|1) printf -v "$channel" '%s' true ;; no|false|0) ;; *) return 78 ;; esac
    done
    [[ "$mail" == true || "$ntfy" == true || "$telegram" == true ]] || return 0
    local database=${NOTIFICATION_STATE_DB:-${XDG_STATE_HOME:-${HOME:?}/.local/state}/script-jobs/notifications.sqlite3}
    local -a args=(--db "$database" notify-shell)
    if [[ -n "${NOTIFICATION_MESSAGE_ID:-}" ]]; then args+=(--message-id "$NOTIFICATION_MESSAGE_ID"); fi
    printf '%s\0' "$title" "$text" "$severity" "${HOSTNAME:-}" '' '' \
        "$mail" "${NOTIFICATION_MAIL_TO:-${EMAIL:-${MAIL_TO:-}}}" "${SMTP_HOST:-}" "${SMTP_FROM:-}" \
        "${SMTP_PORT:-}" "${SMTP_TLS:-starttls}" "${SMTP_AUTH:-none}" "${SMTP_USERNAME:-}" "${SMTP_PASSWORD:-}" "${SMTP_CA_FILE:-}" \
        "$telegram" "${BOT_TOKEN:-${TELEGRAM_BOT_TOKEN:-${TELEGRAM_TOKEN:-}}}" "${CHAT_ID:-${TELEGRAM_CHAT_ID:-}}" \
        "${TELEGRAM_VALIDATE_CERTS:-true}" \
        "$ntfy" "${NTFY_SERVER_URL:-}" "${NTFY_TOPIC:-}" "${NTFY_TOKEN:-}" "${NTFY_ALLOW_HTTP:-false}" \
        "${NTFY_ALLOW_ANONYMOUS:-false}" "${NTFY_VALIDATE_CERTS:-true}" "${NTFY_PRIORITY_INFO:-3}" \
        "${NTFY_PRIORITY_WARNING:-4}" "${NTFY_PRIORITY_CRITICAL:-5}" "${NOTIFICATION_OUTAGE_SECONDS:-900}" |
        "${HM_LIB_DIR:?}/../bin/script-jobs" "${args[@]}"
)
