function Send-JobNotification {
    param(
        [Parameter(Mandatory)][string]$Channel,
        [Parameter(Mandatory)][string]$Body,
        [Parameter(Mandatory)][hashtable]$Config,
        [string]$Severity = 'critical',
        [hashtable]$Store,
        [string]$ReportId
    )
    $message = @{ title = ($Body -split '[\r\n]')[0]; text = $Body; severity = $Severity; legacy_body = $true }
    $result = Send-Notification -Channel $Channel -Message $message -Config $Config -Store $Store -ReportId $ReportId
    if (-not $result.ok) { throw 'Notification delivery failed.' }
}
