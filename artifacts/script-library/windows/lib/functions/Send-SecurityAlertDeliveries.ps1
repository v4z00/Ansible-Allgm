function Send-SecurityAlertDeliveries {
    param(
        [hashtable]$Store,
        [hashtable]$Config,
        [object[]]$Rows,
        [string[]]$Channels,
        [switch]$HealthNotice
    )
    $failed = $false
    $threshold = if ($Config.ContainsKey('notification_outage_seconds')) {
        [int]$Config['notification_outage_seconds']
    } else { 900 }
    foreach ($row in $Rows) {
        $id = ConvertTo-JobSqlLiteral $row.id
        $channel = ConvertTo-JobSqlLiteral $row.channel
        $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
        $claimed = @(Invoke-JobSql -Store $Store -Sql "BEGIN IMMEDIATE; UPDATE deliveries SET status='sending',attempts=attempts+1,lease_until=$now+300,updated=$now WHERE report_id=$id AND channel=$channel AND status!='sent' AND lease_until<$now; SELECT changes() AS claimed; COMMIT;")
        if ($claimed[0].claimed -ne 1) { continue }

        $logoff = $row.event_key -clike 'windows-logoff:*'
        $severity = if ($logoff) { 'info' } elseif ($HealthNotice) { 'warning' } else { 'critical' }
        $ok = $true
        try {
            Send-JobNotification -Channel $row.channel -Body $row.body -Config $Config -Severity $severity -Store $Store -ReportId $row.id
        }
        catch { $ok = $false; $failed = $true }
        $state = if ($ok) { 'sent' } else { 'pending' }
        $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
        $null = Invoke-JobSql -Store $Store -Sql "UPDATE deliveries SET status='$state',lease_until=0,updated=$now WHERE report_id=$id AND channel=$channel;"
        if (-not $HealthNotice) {
            $recipients = if ($logoff) { @(Get-SecurityAlertChannels -Config $Config -Logoff) } else { $Channels }
            Save-NotificationOutcome -Store $Store -Channel $row.channel -Success $ok -Recipients $recipients -Threshold $threshold
        }
    }
    return $failed
}
