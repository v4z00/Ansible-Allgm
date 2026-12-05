function Get-SecurityAlertChannels {
    param([Parameter(Mandatory)][hashtable]$Config, [switch]$Logoff)
    $registry = Get-NotificationRegistry
    $known = @($registry.channels.Keys | Sort-Object)
    if ($Config['notification_routes'] -and $Config['notification_routes'].ContainsKey('security_alert')) {
        $channels = @($Config['notification_routes']['security_alert'])
    }
    elseif ($Config.ContainsKey('SECURITY_CHANNELS')) { $channels = @($Config['SECURITY_CHANNELS']) }
    else {
        $channels = @($known | Where-Object { (Get-NotificationSettings -Channel $_ -Config $Config)['enabled'] })
        if ($Config.ContainsKey('notification_channels')) { $channels = @($registry.routes['security_alert']) }
    }
    if ($channels.Count -eq 0 -or @($channels | Select-Object -Unique).Count -ne $channels.Count) {
        throw 'Explicit security notification channels required.'
    }
    foreach ($channel in $channels) {
        if ($channel -cnotin $known) { throw 'Invalid security channel.' }
    }
    if ($Logoff -and $Config.ContainsKey('WINDOWS_LOGOFF_CHANNELS')) {
        $selected = $Config['WINDOWS_LOGOFF_CHANNELS']
        if ($selected -isnot [array] -or @($selected | Where-Object { $_ -cnotin $known }).Count) {
            throw 'Invalid Windows logoff channels.'
        }
        return $channels | Where-Object { $_ -in $selected }
    }
    return $channels
}
