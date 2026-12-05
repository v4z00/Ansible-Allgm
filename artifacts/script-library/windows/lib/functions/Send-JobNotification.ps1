function Send-JobNotification {
    param(
        [Parameter(Mandatory)][string]$Channel,
        [Parameter(Mandatory)][string]$Body,
        [Parameter(Mandatory)][hashtable]$Config,
        [string]$Severity = 'critical'
    )
    $message = @{ title = ($Body -split '[\r\n]')[0]; text = $Body; severity = $Severity; legacy_body = $true }
    $result = Send-Notification -Channel $Channel -Message $message -Config $Config
    if (-not $result.ok) { throw 'Notification delivery failed.' }
}
