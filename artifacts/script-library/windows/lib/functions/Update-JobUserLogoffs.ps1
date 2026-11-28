function Update-JobUserLogoffs {
    param(
        [Parameter(Mandatory)]$Store,
        [hashtable]$Config,
        [switch]$Initialize
    )

    $cursor = "'windows_user_logoff_watermark'"
    $now = [datetime]::UtcNow
    $timestamp = ConvertTo-JobSqlLiteral ([string]$now.Ticks)
    if ($Initialize) {
        $null = Invoke-JobSql -Store $Store -Sql "INSERT OR IGNORE INTO meta VALUES($cursor,$timestamp);"
        return @{ ready = $true }
    }

    $rows = @(Invoke-JobSql -Store $Store -Sql "SELECT value FROM meta WHERE key=$cursor;")
    if ($rows.Count -ne 1) { throw 'Initialize the user logoff cursor before scheduling the watcher.' }
    $from = [datetime]::new([long]$rows[0].value, [DateTimeKind]::Utc)
    # Leave a short margin for the event to become visible and overlap the previous scan.
    $until = $now.AddSeconds(-2)
    if ($until -le $from) { return @{ scanned = 0; pending = 0 } }
    $start = if ($from -lt $now.AddDays(-1)) { $now.AddDays(-1) } else { $from }
    $channels = @(Get-SecurityAlertChannels -Config $Config -Logoff)
    $count = 0
    Get-JobUserLogoffEvents -From $start -Until $until | ForEach-Object {
        $notice = ConvertTo-JobUserLogoff -Event $_
        if ($notice) {
            $notification = @{
                Store = $Store; EventKey = $notice.key; Job = 'windows-user-logoff'; Severity = 'notice'
                Summary = 'Windows user signed out'; Details = $notice.account + ' / ' + $notice.time; Channels = $channels
            }
            $null = Save-SecurityAlert @notification
            $count++
        }
    }
    $checkpoint = ConvertTo-JobSqlLiteral ([string]$until.AddSeconds(-3).Ticks)
    $null = Invoke-JobSql -Store $Store -Sql "UPDATE meta SET value=$checkpoint WHERE key=$cursor AND value<$checkpoint;"
    $result = Send-SecurityAlertQueue -Store $Store -Config $Config
    return @{ scanned = $count; pending = $result.pending }
}
