param([string]$Manager)
$ErrorActionPreference = 'Stop'
$policy = [pscustomobject]@{
    Id = [guid]::NewGuid()
    DisplayName = 'Existing policy'
    Description = '[Ansible-Allgm-Owner:windows_gpo:management]'
    ModificationTime = [datetime]::UtcNow
    Computer = @{DSVersion = 1; SysvolVersion = 1}
    User = @{DSVersion = 0; SysvolVersion = 0}
}
$state = @{
    Ansible = @{CheckMode = $true}
    StoredRules = @(@{Name = 'ManualRule'; Description = 'Manual policy'})
    Backups = 0
    Saves = 0
    EditDuringBackup = $false
}
$Ansible = $state.Ansible
function Import-Module { param($Name, $ErrorAction) }
function Get-ADDomain {
    param($Identity)
    @{DNSRoot = 'example.invalid'; PDCEmulator = 'dc.example.invalid'}
}
function Get-GPO {
    param([switch]$All, [guid]$Guid, $Domain, $Server, $ErrorAction)
    if ($Domain -ne 'example.invalid' -or $Server -ne 'dc.example.invalid') { throw 'GPO access was not pinned' }
    $policy
}
function Assert-PolicyStore($PolicyStore) {
    if ($PolicyStore -ne 'example.invalid\Existing policy') { throw 'Wrong policy store' }
}
function Get-NetFirewallRule {
    param($PolicyStore)
    Assert-PolicyStore $PolicyStore
    $state.StoredRules
}
function Get-NetFirewallPortFilter { param([Parameter(ValueFromPipeline)]$Rule); $Rule }
function Get-NetFirewallAddressFilter { param([Parameter(ValueFromPipeline)]$Rule); $Rule }
$state.Catalog = @()
function Backup-GPO {
    param($Guid, $Path, $Comment, $Domain, $Server, $ErrorAction)
    $state.Backups++
    if ($state.EditDuringBackup) { $policy.Computer.DSVersion++ }
    $entry = [pscustomobject]@{
        Id = [guid]::NewGuid(); GpoId = [guid]$Guid; Comment = $Comment
        Timestamp = ([datetime]'2026-01-01').AddMinutes($state.Backups)
    }
    $state.Catalog += @($entry)
    $entry
}
function Get-GpoBackupCatalog { param($BackupRoot) $state.Catalog }
function Remove-GpoBackupEntry { param($Entry) $state.Catalog = @($state.Catalog | Where-Object Id -ne $Entry.Id) }
function New-NetFirewallRule {
    param($PolicyStore, $Name, $Enabled, $Direction, $Action, $Profile, $Protocol, $LocalPort, $RemotePort,
          $LocalAddress, $RemoteAddress, $DisplayName, $Description)
    Assert-PolicyStore $PolicyStore
    if ($state.StoredRules.Count -gt 1 -or -not $state.Backups) { throw 'Duplicate rule or missing backup' }
    $state.StoredRules += @(@{} + $PSBoundParameters)
    $state.Saves++
}
function Set-NetFirewallRule {
    param($PolicyStore, $Name, $Enabled, $Direction, $Action, $Profile, $Protocol, $LocalPort, $RemotePort,
          $LocalAddress, $RemoteAddress)
    Assert-PolicyStore $PolicyStore
    if ($Name -ne $state.StoredRules[1].Name -or $state.Backups -lt 2) { throw 'Wrong rule update or missing backup' }
    $state.StoredRules[1] = (@{} + $PSBoundParameters) + @{Description = $state.StoredRules[1].Description}
    $state.Saves++
}

$params = @{Name = 'Existing policy'; RemoteAddresses = @('192.0.2.10', '2001:db8:1::/64', '198.51.100.0/24')
            Domain = ''; Server = ''; BackupRoot = 'fixture'}
& $Manager @params
if ($Ansible.Result.operation -ne 'create' -or $state.Backups -or $state.Saves) { throw 'Check mode wrote to the policy' }

$Ansible.CheckMode = $false
& $Manager @params
$rule = $state.StoredRules[1]
if ($state.Backups -ne 1 -or $state.Saves -ne 1 -or -not $Ansible.Result.backup_id -or
    $rule.Direction -ne 'Inbound' -or $rule.LocalPort -ne '5986' -or $rule.Profile -ne 'Domain') {
    throw 'Initial rule creation failed'
}
$rule.Protocol = 6
$rule.RemoteAddress = @('192.0.2.10/32', '198.51.100.0/255.255.255.0', '2001:0db8:0001::/64')
& $Manager @params
if ($Ansible.Changed -or $state.Saves -ne 1 -or $state.Backups -ne 1) { throw 'Equivalent remote addresses were changed' }

$params.RemoteAddresses = @('192.0.2.11')
& $Manager @params
if ($Ansible.Result.operation -ne 'update' -or $state.Saves -ne 2 -or $state.Backups -ne 2 -or
    $state.StoredRules[0].Name -ne 'ManualRule' -or $state.StoredRules[1].RemoteAddress -ne '192.0.2.11') {
    throw 'Managed rule update failed'
}

$params.RemoteAddresses = @('192.0.2.12')
$state.EditDuringBackup = $true
try {
    & $Manager @params
    throw 'Concurrent edit accepted'
} catch {
    if ($_.Exception.Message -notlike 'The GPO changed during planning*') { throw }
}
$state.StoredRules[1].Description = 'Manual collision'
try {
    & $Manager @params
    throw 'Foreign rule accepted'
} catch {
    if ($_.Exception.Message -notlike 'The WinRM firewall rule name is already in use*') { throw }
}
$params.Name = 'Missing policy'
& $Manager @params
if (-not $Ansible.Result.error) { throw 'Missing GPO accepted' }
if ($state.Saves -ne 2 -or $state.Backups -ne 3) { throw 'Failure path wrote to the policy' }
'WinRM firewall lifecycle fixture OK'
