param([switch]$Search)

$Ansible.Changed = $false
$result = @{}
$Ansible.Result = $result

if ($Search) {
    try {
        $flag = (New-Object -ComObject Microsoft.Update.SystemInfo).RebootRequired
        if ($flag -is [bool]) {
            $result.wua_pending = $flag
            $result.wua_reboot_status = 'ok'
        } else {
            $result.wua_reboot_status = 'unknown'
        }
    } catch {
        $result.wua_reboot_status = 'error'
    }

    try {
        $autoUpdate = New-Object -ComObject Microsoft.Update.AutoUpdate
        $lastSearch = $autoUpdate.Results.LastSearchSuccessDate
        if ($null -ne $lastSearch -and $lastSearch.Year -gt 1900) {
            # WUA documents the last successful automatic search date as UTC.
            if ($lastSearch.Kind -eq [DateTimeKind]::Unspecified) {
                $lastSearch = [datetime]::SpecifyKind($lastSearch, [DateTimeKind]::Utc)
            }
            $result.search_cache_time = ([datetimeoffset]$lastSearch).ToUnixTimeSeconds()
        }
    } catch {
        # Older policies and non-automatic scans may provide no freshness evidence.
    }

    try {
        $session = New-Object -ComObject Microsoft.Update.Session
        $searcher = $session.CreateUpdateSearcher()
        $searcher.Online = $false
        $found = $searcher.Search("IsInstalled=0 and IsHidden=0 and Type='Software' and BrowseOnly=0")
        # SucceededWithErrors can represent an incomplete set.
        if ($found.ResultCode -ne 2) {
            $result.updates_status = 'error'
            return
        }
        $total = 0
        $security = 0
        $unclassified = 0
        foreach ($update in $found.Updates) {
            if ($update.Title -match '\b(Preview|Vorschau)\b') { continue }
            $total++
            try {
                $classified = $false
                foreach ($category in $update.Categories) {
                    if ($category.CategoryID -eq '0fa1201d-4330-4fa8-8ae9-b877473b6441') {
                        $security++
                        $classified = $true
                        break
                    }
                    if ($category.Type -eq 'UpdateClassification' -and $category.CategoryID) {
                        $classified = $true
                    }
                }
                if (-not $classified) { $unclassified++ }
            } catch {
                $unclassified++
            }
        }
        if ($total -eq 0 -and -not $result.ContainsKey('search_cache_time')) {
            $result.updates_status = 'unknown'
            return
        }
        $result.updates_status = 'ok'
        $result.updates = $total
        $result.security_min = $security
        $result.security_unclassified = $unclassified
        if ($unclassified -eq 0) { $result.security = $security }
    } catch {
        $result.updates_status = 'error'
    }
    return
}

$pending = $false
$readFailed = $false
foreach ($key in @(
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Component Based Servicing\RebootPending',
    'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\WindowsUpdate\Auto Update\RebootRequired'
)) {
    try {
        $null = Get-Item -LiteralPath $key -ErrorAction Stop
        $pending = $true
    } catch [System.Management.Automation.ItemNotFoundException] {
        # A missing marker is normal; access failures are not.
    } catch {
        $readFailed = $true
    }
}
if ($pending -or -not $readFailed) {
    $result.registry_pending = $pending
    $result.registry_reboot_status = 'ok'
} else {
    $result.registry_reboot_status = 'error'
}

try {
    $boot = [datetimeoffset](Get-CimInstance -ClassName Win32_OperatingSystem).LastBootUpTime
    $result.boot_id = 'win:' + $boot.ToUnixTimeSeconds()
    $result.uptime_seconds = ([datetimeoffset]::UtcNow - $boot).TotalSeconds
    $result.uptime_status = 'ok'
} catch {
    $result.uptime_status = 'error'
}

$latest = $null
$readFailed = $false
foreach ($log in @('System', 'Microsoft-Windows-WindowsUpdateClient/Operational')) {
    try {
        $event = Get-WinEvent -FilterHashtable @{
            LogName = $log
            ProviderName = 'Microsoft-Windows-WindowsUpdateClient'
            Id = 19
        } -MaxEvents 1 -ErrorAction Stop
        if ($null -ne $event.TimeCreated) {
            $stamp = ([datetimeoffset]$event.TimeCreated).ToUnixTimeSeconds()
            if ($null -eq $latest -or $stamp -gt $latest) { $latest = $stamp }
        }
    } catch {
        if ($_.FullyQualifiedErrorId -notmatch '^(NoMatchingEventsFound|NoMatchingLogsFound),') {
            $readFailed = $true
        }
    }
}
if ($null -ne $latest) {
    $result.last_update = $latest
    $result.history_status = 'ok'
} elseif ($readFailed) {
    $result.history_status = 'error'
} else {
    $result.history_status = 'unknown'
}
