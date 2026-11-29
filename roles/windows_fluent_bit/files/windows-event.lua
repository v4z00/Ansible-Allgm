local severities = { [1] = 2, [2] = 3, [3] = 4, [4] = 6, [5] = 7 }

function add_syslog_fields(tag, timestamp, record)
    local event_id = tostring(record.EventID or "-")
    local channel = tostring(record.Channel or "-")
    local message = tostring(record.Message or ""):gsub("[\r\n]+", " ")

    record.syslog_event_id = event_id
    record.syslog_severity = severities[tonumber(record.Level)] or 6
    record.syslog_message = string.format("[%s %s] %s", channel, event_id, message)
    return 2, timestamp, record
end
