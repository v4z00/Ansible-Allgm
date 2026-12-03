param([string]$Root,[string]$Directory,[string]$Manager)
$ErrorActionPreference='Stop'
. (Join-Path $Root 'roles/windows_gpo/files/Read-GpoPolicyString.ps1')
. (Join-Path $Root 'roles/windows_gpo/files/Read-GpoRegistryPolicy.ps1')
$stream=New-Object IO.MemoryStream
$writer=New-Object IO.BinaryWriter($stream)
$writer.Write([uint32]0x67655250);$writer.Write([uint32]1)
function Add-Value([string]$Name,[uint32]$Type,[byte[]]$Data) {
    $writer.Write([uint16]91)
    $writer.Write([Text.Encoding]::Unicode.GetBytes('Software\Example'+[char]0));$writer.Write([uint16]59)
    $writer.Write([Text.Encoding]::Unicode.GetBytes($Name+[char]0));$writer.Write([uint16]59)
    $writer.Write($Type);$writer.Write([uint16]59);$writer.Write([uint32]$Data.Length);$writer.Write([uint16]59)
    $writer.Write($Data);$writer.Write([uint16]93)
}
Add-Value 'Enabled' 4 ([BitConverter]::GetBytes([uint32]1))
Add-Value 'String' 1 ([Text.Encoding]::Unicode.GetBytes('private fixture'+[char]0))
$writer.Flush();$bytes=$stream.ToArray()
$parsed=Read-GpoRegistryPolicy $bytes
if ($parsed.Count -ne 1 -or $parsed['hklm\software\example\enabled'] -ne 1) {throw 'Registry comparison failed'}
$chosen=Read-GpoRegistryPolicy $bytes -StringNames @('hklm\software\example\string')
if ($chosen.Count -ne 2 -or $chosen['hklm\software\example\string'] -cne 'private fixture') {throw 'Selected string comparison failed'}
$bad=$bytes.Clone();$bad[0]=0
try { $null=Read-GpoRegistryPolicy $bad;throw 'Invalid header accepted' } catch {if ($_.Exception.Message -eq 'Invalid header accepted'){throw}}
try { $null=Read-GpoRegistryPolicy $bytes[0..($bytes.Length-2)];throw 'Truncated policy accepted' } catch {if ($_.Exception.Message -eq 'Truncated policy accepted'){throw}}
# Mock AD/GroupPolicy APIs only. No domain, credentials or network is used.
function Import-Module {param($Name,$ErrorAction)}
function Get-ADDomain {param($Identity);[pscustomobject]@{DNSRoot='example.invalid';PDCEmulator='dc.example.invalid'}}
$global:Objects=@();$global:Writes=0;$global:BackupCount=0;$global:Values=@{'hklm\manual\keep'=19}
$global:Imports=0
function Get-GPO {param([switch]$All,$Guid,$Domain,$Server,$ErrorAction)
    if ($All) { return $global:Objects }
    return $global:Objects | Where-Object Id -eq $Guid
}
function New-GPO {param($Name,$Comment,$Domain,$Server,$ErrorAction)
    $object=[pscustomobject]@{Id=[guid]::NewGuid();DisplayName=$Name;Description=$Comment}
    $global:Objects+=@($object);return $object
}
function Backup-GPO {param($Guid,$Path,$Domain,$Server,$ErrorAction);$global:BackupCount++;[pscustomobject]@{Id=[guid]::NewGuid()}}
function Import-GPO {param($BackupId,$Path,$TargetGuid,$Domain,$Server,$ErrorAction);$global:Imports++}
function Set-GPRegistryValue {param($Guid,$Key,$ValueName,$Type,$Value,$Domain,$Server,$ErrorAction);$global:Writes++;$global:Values[($Key+'\'+$ValueName).ToLowerInvariant()]=$Value}
function Get-GpoRegistrySnapshot {param($Root);return $global:Values}
$plan=@{schema=1;profiles=@(@{id='security';name='Ansible: Security';values=@(@{feature='test';key='HKLM\Software\Example';name='Enabled';value=1})})}|ConvertTo-Json -Depth 10
$global:Ansible=@{CheckMode=$true}
& $Manager -Plan $plan -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if (-not $Ansible.Changed -or $Objects.Count -or $Writes) {throw 'Check mode mutated state'}
$Ansible.CheckMode=$false
& $Manager -Plan $plan -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Objects.Count -ne 1 -or $Writes -ne 1) {throw 'Creation failed'}
& $Manager -Plan $plan -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Ansible.Changed -or $Writes -ne 1 -or $BackupCount) {throw 'Second deployment was not idempotent'}
$plan=$plan -replace '"value": 1','"value": 0'
& $Manager -Plan $plan -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($BackupCount -ne 1 -or $Writes -ne 2 -or $Values['hklm\manual\keep'] -ne 19) {throw 'Update lost a manual value or skipped its backup'}
$Objects[0].Description='Manual policy'
try { & $Manager -Plan $plan -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false;throw 'Foreign object accepted' } catch {if ($_.Exception.Message -eq 'Foreign object accepted'){throw}}
$origin = [pscustomobject]@{Id=[guid]'22222222-2222-4222-8222-222222222222';DisplayName='Original';Computer=@{DSVersion=9;SysvolVersion=9};User=@{DSVersion=4;SysvolVersion=4}}
$Objects += $origin
$seeded = @{schema=1;profiles=@(@{id='audit';name='Ansible: Security Audit';values=@();initial_source=@{id=$origin.Id;computer_version=9;user_version=4}})} | ConvertTo-Json -Depth 10
$Ansible.CheckMode=$true
& $Manager -Plan $seeded -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if (-not $Ansible.Result.changes[0].initial_import -or $BackupCount -ne 1 -or $Imports) {throw 'Seed preview must be read-only'}
$origin.Computer.SysvolVersion=8
try { & $Manager -Plan $seeded -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false;throw 'Outdated source accepted' } catch {if ($_.Exception.Message -eq 'Outdated source accepted'){throw}}
$origin.Computer.SysvolVersion=9
$Ansible.CheckMode=$false
& $Manager -Plan $seeded -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
& $Manager -Plan $seeded -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Ansible.Changed -or $Objects.Count -ne 3 -or $BackupCount -ne 2 -or $Imports -ne 1) {throw 'First import or idempotence failed'}
$existingOnly = @{
    schema = 1
    profiles = @(@{
        id = 'winrm-live'; name = 'WIN-RM'; adopt_existing = $true; require_existing = $true
        values = @(@{feature='winrm_basic';key='HKLM\Software\Example';name='AllowBasic';value=0})
    })
} | ConvertTo-Json -Depth 10
try {
    & $Manager -Plan $existingOnly -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
    throw 'Missing existing-only profile was created'
}
catch {
    if ($_.Exception.Message -ne 'The existing GPO was not found: WIN-RM') { throw }
}
$remote = [pscustomobject]@{Id=[guid]::NewGuid();DisplayName='WIN-RM';Description='Manual policy'}
$Objects += $remote
& $Manager -Plan $existingOnly -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Objects.Count -ne 4 -or $BackupCount -ne 3 -or $Values['hklm\software\example\allowbasic'] -ne 0) {
    throw 'A profile could not update a single opted-in literal GPO'
}
$verifyOnly = @{schema=1;profiles=@(@{id='inventory-only';name='WIN-RM';require_existing=$true;values=@()})} |
    ConvertTo-Json -Depth 10
& $Manager -Plan $verifyOnly -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Ansible.Changed -or $BackupCount -ne 3) { throw 'Existence checks must not adopt or update a policy' }
$cipher = @{
    schema = 1
    profiles = @(@{
        id = 'winrm-live'; name = 'WIN-RM'; adopt_existing = $true; require_existing = $true
        values = @(@{feature='tls_cipher_suite_order';key='HKLM\Software\Example';name='Functions';value='TLS_A,TLS_B,';type='String'})
    })
} | ConvertTo-Json -Depth 10
$Values['hklm\software\example\functions'] = 'TLS_A,TLS_B'
& $Manager -Plan $cipher -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
if ($Ansible.Changed -or $BackupCount -ne 3) { throw 'TLS terminal comma caused a write' }
'GPO parser/check/update fixture OK'

$known = $Objects[0]
$known.Description = 'Previously reviewed policy'
$details = @{
    schema=1
    profiles=@(@{id='security';name=$known.DisplayName;require_existing=$true;expected_gpo_id=$known.Id.ToString();values=@(
        @{feature='test';key='HKLM\Software\Example';name='Enabled';type='DWord';value=7},
        @{feature='security_registry';key='HKLM\Software\Example';name='SiteValue';type='String';value='private test value'}
    )})
} | ConvertTo-Json -Depth 10
$Ansible.CheckMode=$true
& $Manager -Plan $details -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false -ShowDiff $true
$r = $Ansible.Result.profiles[0]
if ($r.gpo_id -ne $known.Id -or $r.status -ne 'update_pending' -or
        $r.registry_checked -ne 2 -or $r.registry_drift -ne 2 -or $r.settings[0].before -ne 0 -or
        $r.settings[0].desired -ne 7 -or $r.settings[1].desired -ne '<private>') {
    throw 'Preview lacked the verified GPO GUID, bounded values or status.'
}
$Ansible.CheckMode=$false
& $Manager -Plan $details -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false -ShowDiff $true
$r = $Ansible.Result.profiles[0]
if ($r.status -ne 'updated' -or $r.settings[0].state -ne 'applied') {
    throw 'Apply failed to report the verified update.'
}
& $Manager -Plan $details -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $false
$r = $Ansible.Result.profiles[0]
if ($Ansible.Changed -or $r.status -ne 'matching' -or $r.registry_drift -or $r.ContainsKey('settings')) {
    throw 'A matching GPO must be visible and idempotent without logging detailed values.'
}
$guarded = $details.Replace($known.Id.ToString(), '11111111-1111-4111-8111-111111111111')
try {
    & $Manager -Plan $guarded -Domain '' -Server '' -BackupRoot $Directory -AdoptExisting $true
    throw 'A name match bypassed the pinned GUID.'
}
catch { if ($_.Exception.Message -notlike '*ownership GUID*') { throw } }
