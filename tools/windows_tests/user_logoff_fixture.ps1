param([string]$Root, [string]$Database, [string]$Sqlite)
$ErrorActionPreference = 'Stop'
$path = Join-Path $Root 'artifacts/script-library/windows/lib/ScriptLibrary.psm1'
$module = Import-Module $path -PassThru -DisableNameChecking

function New-FakeEvent($Id, $Record, $Type, $Sid, $Account) {
    $event = [pscustomobject]@{
        Id = $Id; RecordId = $Record; TimeCreated = [datetime]::UtcNow.AddSeconds(-15)
        Payload = "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><EventData><Data Name='TargetUserName'>$Account</Data><Data Name='TargetUserSid'>$Sid</Data><Data Name='TargetDomainName'>EXAMPLE</Data><Data Name='LogonType'>$Type</Data></EventData></Event>"
    }
    $event | Add-Member ScriptMethod ToXml { $this.Payload }
    return $event
}

$userSid = 'S-1-5-21-100-200-300-1001'
$rdp = New-FakeEvent 4634 40 10 $userSid "Test&apos;; DROP TABLE runs;--"
$console = New-FakeEvent 4634 41 2 $userSid 'LocalUser'
$network = New-FakeEvent 4634 42 3 $userSid 'NetworkUser'
$system = New-FakeEvent 4634 43 2 'S-1-5-18' 'SYSTEM'
$machine = New-FakeEvent 4634 44 2 $userSid 'PILOT$'
$initiated = New-FakeEvent 4647 45 2 $userSid 'LocalUser'
$events = @($rdp,$console,$network,$system,$machine,$initiated)
$good = @($events | ForEach-Object { ConvertTo-JobUserLogoff -Event $_ })
if ($good.Count -ne 2 -or $good[0].account -cne "EXAMPLE\Test'; DROP TABLE runs;--" -or $good[1].account -cne 'EXAMPLE\LocalUser') {
    throw 'The reader must accept only completed interactive human logoffs.'
}
if ((ConvertTo-JobUserLogoff -Event $rdp).key -ne $good[0].key) {
    throw 'The same event must have a stable deduplication key.'
}

& $module {
    param($Database, $Sqlite, $Events)
    $store = New-JobStore -Database $Database -Sqlite $Sqlite
    $word = "'windows_user_logoff_watermark'"
    $null = Update-JobUserLogoffs -Store $store -Initialize
    $first = @(Invoke-JobSql -Store $store -Sql "SELECT value FROM meta WHERE key=$word;")[0].value
    $null = Update-JobUserLogoffs -Store $store -Initialize
    $again = @(Invoke-JobSql -Store $store -Sql "SELECT value FROM meta WHERE key=$word;")[0].value
    if ($first -ne $again) { throw 'A deployment must not reset an existing scan cursor.' }
    $old = ConvertTo-JobSqlLiteral ([string][datetime]::UtcNow.AddMinutes(-10).Ticks)
    $null = Invoke-JobSql -Store $store -Sql "UPDATE meta SET value=$old WHERE key=$word;"

    $scannedEvents = $Events
    $transport = @{ Available = $false; Messages = [Collections.Generic.List[string]]::new() }
    # Dispatch in process so the fake transport stays visible to the workers.
    function Invoke-SecurityAlertWorkers {
        param($Store, $Config, $Rows, $Channels, [switch]$HealthNotice)
        Send-SecurityAlertDeliveries -Store $Store -Config $Config -Rows $Rows -Channels $Channels -HealthNotice:$HealthNotice
    }
    function Get-JobUserLogoffEvents { param($From,$Until) $scannedEvents }
    function Send-JobNotification {
        param($Channel, $Body, $Config)
        if (-not $transport.Available) { throw 'Synthetic transport outage.' }
        $transport.Messages.Add("${Channel}: $Body")
    }
    $config = @{ SECURITY_CHANNELS = @('telegram') }
    $one = Update-JobUserLogoffs -Store $store -Config $config
    $two = Update-JobUserLogoffs -Store $store -Config $config
    if ($one.scanned -ne 2 -or $two.scanned -ne 2 -or $one.pending -ne 2) {
        throw 'The event scan or persisted queue returned unexpected counts.'
    }
    $runs = @(Invoke-JobSql -Store $store -Sql "SELECT status,exit_code,category FROM runs ORDER BY started;")
    if ($runs.Count -ne 2 -or @($runs | Where-Object { $_.status -ne 'success' -or $_.exit_code -ne 0 -or $_.category -ne 'security' }).Count) {
        throw 'Repeated logoffs must be deduplicated and recorded as informational events.'
    }
    $deliveries = @(Invoke-JobSql -Store $store -Sql "SELECT channel,status FROM deliveries;")
    if ($deliveries.Count -ne 2 -or @($deliveries | Where-Object { $_.channel -ne 'telegram' -or $_.status -ne 'pending' }).Count) {
        throw 'The selected channel must get two pending deliveries.'
    }
    $reports = @(Invoke-JobSql -Store $store -Sql "SELECT body FROM reports;")
    if ($reports[0].body -notlike "*DROP TABLE runs*") {
        throw 'The account text must survive as inert notification data.'
    }

    $transport.Available = $true
    $config.SECURITY_CHANNELS = @('mail', 'telegram')
    $config.WINDOWS_LOGOFF_CHANNELS = @()
    $scannedEvents = @(New-FakeEvent 4634 46 2 $userSid 'RecordedOnly')
    $alert = Send-SecurityAlert -Store $store -Config $config -EventKey 'genuine-alert' -Job 'security-check' -Summary 'An alert'
    $silent = Update-JobUserLogoffs -Store $store -Config $config
    $run = @(Invoke-JobSql -Store $store -Sql "SELECT status FROM runs WHERE job='windows-user-logoff';")
    if ($alert.pending -ne 0 -or $silent.scanned -ne 1 -or $silent.pending -ne 0 -or
        $run.Count -ne 3 -or $transport.Messages.Count -ne 2 -or
        @($transport.Messages | Where-Object { $_ -notlike '*An alert*' }).Count) {
        throw 'Disabling both logoff channels must preserve local records and genuine alarm delivery.'
    }

    $config.WINDOWS_LOGOFF_CHANNELS = @('mail')
    $scannedEvents = @(New-FakeEvent 4634 47 10 $userSid 'MailOnly')
    $mailOnly = Update-JobUserLogoffs -Store $store -Config $config
    if ($mailOnly.pending -ne 0 -or $transport.Messages.Count -ne 3 -or $transport.Messages[2] -notlike 'mail:*MailOnly*') {
        throw 'Mail-only logoff delivery must keep previously queued Telegram messages held.'
    }

    $transport.Messages.Clear()
    $null = Invoke-JobSql -Store $store -Sql "DELETE FROM report_runs WHERE report_id IN (SELECT report_id FROM security_alerts WHERE event_key GLOB 'windows-logoff:*');"
    $held = Send-SecurityAlertQueue -Store $store -Config $config
    if ($held.pending -ne 0 -or $transport.Messages.Count -ne 0) {
        throw 'A held logoff must stay held after its run association is pruned.'
    }
    $config.WINDOWS_LOGOFF_CHANNELS = @('telegram')
    $released = Send-SecurityAlertQueue -Store $store -Config $config
    if ($released.pending -ne 0 -or $transport.Messages.Count -ne 2 -or
        @($transport.Messages | Where-Object { $_ -notlike 'telegram:*' }).Count) {
        throw 'Reactivating Telegram must release only the two previously held Telegram logoffs.'
    }
} $Database $Sqlite $events
'User logoff filtering and SQLite deduplication passed'
