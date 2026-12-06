function Send-SecurityAlertQueue {
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][hashtable]$Config,
        [string]$ReportId,
        [ValidateRange(1,1000)][int]$Limit = 100
    )
    $selected = @(Get-SecurityAlertChannels -Config $Config)
    $channels = @($selected | ForEach-Object { ConvertTo-JobSqlLiteral $_ }) -join ','
    $pendingFilter = "p.category='security' AND d.status!='sent'"
    $activeFilter = "$pendingFilter AND d.channel COLLATE NOCASE IN ($channels)"
    if ($Config.ContainsKey('WINDOWS_LOGOFF_CHANNELS')) {
        $logoffChannels = @(Get-SecurityAlertChannels -Config $Config -Logoff |
            ForEach-Object { ConvertTo-JobSqlLiteral $_ }) -join ','
        # The stable key remains available when retention removes the associated run.
        $activeFilter += " AND (d.channel COLLATE NOCASE IN ($logoffChannels) OR NOT EXISTS (SELECT 1 FROM security_alerts a WHERE a.report_id=p.id AND a.event_key GLOB 'windows-logoff:*'))"
    }
    $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
    $selection = if ($ReportId) { ' AND p.id=' + (ConvertTo-JobSqlLiteral $ReportId) } else { '' }
    $rows = @(Invoke-JobSql -Store $Store -Sql "SELECT p.id,p.body,d.channel,COALESCE(a.event_key,'') AS event_key FROM reports p JOIN deliveries d ON d.report_id=p.id LEFT JOIN security_alerts a ON a.report_id=p.id WHERE $activeFilter AND d.lease_until<$now$selection ORDER BY p.created,d.channel LIMIT $Limit;")
    $failed = Invoke-SecurityAlertWorkers -Store $Store -Config $Config -Rows $rows -Channels $selected
    $now = ConvertTo-JobSqlLiteral (Get-JobTimestamp)
    $notices = @(Invoke-JobSql -Store $Store -Sql "SELECT p.id,p.body,d.channel,'' AS event_key FROM reports p JOIN deliveries d ON d.report_id=p.id WHERE p.category='notification-health' AND d.status!='sent' AND d.channel COLLATE NOCASE IN ($channels) AND d.lease_until<$now ORDER BY p.created,p.id,d.channel LIMIT $Limit;")
    if (Invoke-SecurityAlertWorkers -Store $Store -Config $Config -Rows $notices -Channels $selected -HealthNotice) {
        $failed = $true
    }
    $null = Invoke-JobSql -Store $Store -Sql "DELETE FROM reports WHERE category='notification-health' AND NOT EXISTS(SELECT 1 FROM deliveries WHERE report_id=reports.id AND status!='sent');"
    $count = @(Invoke-JobSql -Store $Store -Sql "SELECT COUNT(*) AS pending FROM deliveries d JOIN reports p ON p.id=d.report_id WHERE $activeFilter;")
    return @{ pending = [int]$count[0].pending; failed = $failed }
}
