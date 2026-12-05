function Send-SecurityAlert {
    param(
        [Parameter(Mandatory)]$Store,
        [Parameter(Mandatory)][hashtable]$Config,
        [Parameter(Mandatory)][string]$EventKey,
        [Parameter(Mandatory)][string]$Job,
        [Parameter(Mandatory)][string]$Summary,
        [string]$Details = ''
    )
    $channels = @(Get-SecurityAlertChannels -Config $Config)
    $secrets = @(Get-JobPrivateValues $Config)
    $Summary = ConvertTo-JobSafeText $Summary -Limit 200 -Secrets $secrets
    $Details = ConvertTo-JobSafeText $Details -Secrets $secrets
    $id = Save-SecurityAlert -Store $Store -EventKey $EventKey -Job $Job -Summary $Summary -Details $Details -Channels $channels
    return Send-SecurityAlertQueue -Store $Store -Config $Config -ReportId $id
}
