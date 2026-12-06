function Invoke-SecurityAlertWorkers {
    param(
        [hashtable]$Store,
        [hashtable]$Config,
        [object[]]$Rows,
        [string[]]$Channels,
        [switch]$HealthNotice
    )
    $groups = @($Rows | Group-Object -Property channel)
    if ($groups.Count -le 1) {
        return Send-SecurityAlertDeliveries -Store $Store -Config $Config -Rows $Rows -Channels $Channels -HealthNotice:$HealthNotice
    }
    $module = Join-Path $script:LibraryRoot 'ScriptLibrary.psm1'
    $jobs = @()
    $failed = $false
    try {
        foreach ($group in $groups) {
            # Each worker gets its own process-level TLS settings. Arguments travel through job IPC.
            try {
                $jobs += Start-Job -ErrorAction Stop -ArgumentList @($module, $Store, $Config, @($group.Group), $Channels, [bool]$HealthNotice) -ScriptBlock {
                    param($ModulePath, $JobStore, $JobConfig, $Batch, $Peers, $Notice)
                    $ErrorActionPreference = 'Stop'
                    Import-Module $ModulePath -DisableNameChecking
                    Send-SecurityAlertDeliveries -Store $JobStore -Config $JobConfig -Rows $Batch -Channels $Peers -HealthNotice:$Notice
                }
            }
            catch {
                $failed = $true
            }
        }
        foreach ($job in $jobs) {
            try {
                if (Receive-Job -Job $job -Wait -ErrorAction Stop) { $failed = $true }
                if ($job.State -ne 'Completed') { $failed = $true }
            }
            catch { $failed = $true }
        }
    }
    finally {
        if ($jobs.Count) { Remove-Job -Job $jobs -Force -ErrorAction SilentlyContinue }
    }
    return $failed
}
