[CmdletBinding(SupportsShouldProcess)]
param([string]$Plan, [string]$BackupRoot, [string]$Restore)
$ErrorActionPreference = 'Stop'

function Get-RegistrySetting($Setting) {
    $path = $Setting.key.Substring(5)
    $key = $hklm.OpenSubKey($path)
    try {
        if (-not $key -or $Setting.name -notin $key.GetValueNames()) {
            return @{ exists = $false; kind = ''; data = $null }
        }
        $kind = [string]$key.GetValueKind($Setting.name)
        if ($kind -notin @('DWord','String')) {
            throw 'An existing registry setting has an unsupported type.'
        }
        return @{ exists = $true; kind = $kind; data = $key.GetValue($Setting.name) }
    }
    finally { if ($key) { $key.Dispose() } }
}

function Set-RegistrySetting($Setting, $State) {
    $path = $Setting.key.Substring(5)
    if ($State.exists) {
        $key = $hklm.CreateSubKey($path)
        try { $key.SetValue($Setting.name, $State.data, [Microsoft.Win32.RegistryValueKind]$State.kind) }
        finally { $key.Dispose() }
    }
    else {
        $key = $hklm.OpenSubKey($path, $true)
        try { if ($key) { $key.DeleteValue($Setting.name, $false) } }
        finally { if ($key) { $key.Dispose() } }
    }
}

function Test-RegistryState($First, $Second) {
    return $First.exists -eq $Second.exists -and $First.kind -eq $Second.kind -and $First.data -ceq $Second.data
}

if ($Restore -and $Restore -notmatch '^profile-[a-f0-9]{32}\.json$') {
    throw 'Use the unqualified local rollback receipt name.'
}
$mutex = New-Object Threading.Mutex($false, 'Global\AnsibleAllgmLocalWindowsHardening')
$held = $false
$hklm = [Microsoft.Win32.RegistryKey]::OpenBaseKey('LocalMachine','Registry64')
try {
    try { $held = $mutex.WaitOne(30000) } catch [Threading.AbandonedMutexException] { $held = $true }
    if (-not $held) { throw 'Another local hardening operation is still running.' }
    $changes = @()
    if ($Restore) {
        $receipt = Get-Content -LiteralPath (Join-Path $BackupRoot $Restore) -Raw | ConvertFrom-Json
        if ($receipt.schema -ne 1 -or $receipt.computer -ne $env:COMPUTERNAME) {
            throw 'This receipt belongs to a different schema or host.'
        }
        foreach ($item in $receipt.changes) {
            $current = Get-RegistrySetting $item.setting
            if (Test-RegistryState $current $item.previous) { continue }
            if (-not (Test-RegistryState $current $item.desired)) {
                throw 'A managed setting changed since the receipt was created. Review the drift before restoring.'
            }
            $changes += @{ setting = $item.setting; previous = $current; desired = $item.previous }
        }
    }
    else {
        $profile = $Plan | ConvertFrom-Json
        if ($profile.schema -ne 1) { throw 'Unsupported local policy schema.' }
        foreach ($setting in @($profile.profiles | ForEach-Object { $_.values })) {
            $desired = if ($setting.type -eq 'String') { [string]$setting.value } else { [int]$setting.value }
            $state = @{ exists = $true; kind = $setting.type; data = $desired }
            $previous = Get-RegistrySetting $setting
            if (-not (Test-RegistryState $previous $state)) {
                $changes += @{ setting = $setting; previous = $previous; desired = $state }
            }
        }
    }

    $backup = ''
    $Ansible.Changed = $changes.Count -gt 0
    if ($changes.Count -and -not $Ansible.CheckMode) {
        $backup = 'profile-' + [guid]::NewGuid().ToString('N') + '.json'
        @{ schema = 1; computer = $env:COMPUTERNAME; changes = $changes } |
            ConvertTo-Json -Depth 8 | Set-Content -LiteralPath (Join-Path $BackupRoot $backup) -Encoding UTF8
        $applied = New-Object 'System.Collections.Generic.List[object]'
        try {
            foreach ($item in $changes) {
                $applied.Add($item)
                Set-RegistrySetting $item.setting $item.desired
            }
        }
        catch {
            for ($index = $applied.Count - 1; $index -ge 0; $index--) {
                $item = $applied[$index]
                Set-RegistrySetting $item.setting $item.previous
            }
            throw
        }
    }
    $Ansible.Result = @{ settings = @($changes | ForEach-Object { $_.setting.feature } | Select-Object -Unique); backup = $backup }
}
finally {
    $hklm.Dispose()
    if ($held) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
