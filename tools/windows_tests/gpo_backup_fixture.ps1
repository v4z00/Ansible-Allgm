param([string]$Script)
$ErrorActionPreference = 'Stop'
function Import-Module {}
function Get-ADDomain { @{DNSRoot='example.test';PDCEmulator='pdc.example.test'} }
$global:gpoBackupFixturePolicy = [pscustomobject]@{DisplayName='Manual sample';Id=[guid]::NewGuid()}
function Get-GPO { param([switch]$All,$Domain,$Server,$ErrorAction); return $global:gpoBackupFixturePolicy }
$global:gpoBackupFixtureWrites = 0
function Backup-GPO {
    param([guid]$Guid,$Path,$Domain,$Server,$ErrorAction)
    if ($Guid -ne $global:gpoBackupFixturePolicy.Id) { throw 'Wrong policy' }
    $global:gpoBackupFixtureWrites++
    return [pscustomobject]@{Id=[guid]::NewGuid()}
}
# Windows PowerShell 5.1 emits a JSON array as a single object.
function ConvertFrom-Json {
    param([string]$InputObject)
    Microsoft.PowerShell.Utility\ConvertFrom-Json -InputObject $InputObject -NoEnumerate
}
$Ansible=[pscustomobject]@{CheckMode=$true;Changed=$false;Result=@{}}
& $Script -NamesJson '["Manual sample"]' -BackupRoot '/tmp'
if ($global:gpoBackupFixtureWrites -or $Ansible.Changed -or $Ansible.Result.selected[0] -ne 'Manual sample') { throw 'Preview attempted to write' }
$Ansible.CheckMode=$false
try {
    & $Script -NamesJson '["Manual sample","Missing policy"]' -BackupRoot '/tmp'
    throw 'Missing policy was accepted'
} catch { if ($_ -notlike '*missing or ambiguous: Missing policy*') { throw } }
if ($global:gpoBackupFixtureWrites) { throw 'Backup started before resolving all exact names' }
& $Script -NamesJson '["Manual sample"]' -BackupRoot '/tmp'
if ($global:gpoBackupFixtureWrites -ne 1 -or -not $Ansible.Changed -or $Ansible.Result.backups.Count -ne 1) { throw 'Backup result missing' }
'Backup preview, exact selection, all-name preflight and write passed'
