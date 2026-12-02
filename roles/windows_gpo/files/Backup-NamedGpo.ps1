[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$NamesJson,
    [string]$Domain,
    [string]$Server,
    [Parameter(Mandatory)][string]$BackupRoot
)
$ErrorActionPreference = 'Stop'
$Ansible.Changed = $false
Import-Module ActiveDirectory
Import-Module GroupPolicy
$adDomain = if ($Domain) { Get-ADDomain -Identity $Domain } else { Get-ADDomain }
$context = @{
    Domain = $adDomain.DNSRoot
    Server = if ($Server) { $Server } else { $adDomain.PDCEmulator }
    ErrorAction = 'Stop'
}
# Windows PowerShell can emit the decoded array as one pipeline object.
$decodedNames = ConvertFrom-Json -InputObject $NamesJson
$names = @($decodedNames)
if (-not $names.Count -or @($names | Sort-Object -Unique).Count -ne $names.Count -or
    @($names | Where-Object { $_ -isnot [string] -or -not $_.Trim() }).Count) {
    throw 'Select one or more distinct exact GPO display names.'
}
$existing = @(Get-GPO -All @context)
$selected = New-Object 'System.Collections.Generic.List[object]'
foreach ($name in $names) {
    $matches = @($existing | Where-Object DisplayName -eq $name)
    if ($matches.Count -ne 1) { throw ('GPO name is missing or ambiguous: ' + $name) }
    $selected.Add($matches[0])
}
$Ansible.Result = @{ selected = $names; backups = @() }
if ($Ansible.CheckMode) { return }
foreach ($gpo in $selected) {
    $backup = Backup-GPO -Guid $gpo.Id -Path $BackupRoot @context
    $Ansible.Result.backups += @{
        name = $gpo.DisplayName
        id = $backup.Id.ToString()
        path = $BackupRoot
    }
    $Ansible.Changed = $true
}
