param([string]$Root, [string]$Directory)
$ErrorActionPreference = 'Stop'
. (Join-Path $Root 'roles/windows_gpo/files/Set-GpoNativeSettings.ps1')

function Get-AuthenticodeSignature { @{Status = $script:Signature} }
function Get-ADObject { $script:AD }
function Set-ADObject {
    param($Identity, $Server, $Replace, $ErrorAction)
    if ($script:RejectWrite) { throw 'Mock AD write failed.' }
    foreach ($key in $Replace.Keys) { $script:AD[$key] = $Replace[$key] }
}

$script:Signature = 'Valid'
$header = 'Machine Name,Policy Target,Subcategory,Subcategory GUID,Inclusion Setting,Exclusion Setting,Setting Value'
$auditGuid = '0cce9215-69ae-11d9-bed3-505054503030'
$otherAudit = ',System,Other,{0cce9216-69ae-11d9-bed3-505054503030},Success,,1'
$userAudit = ',S-1-5-21-1-2-3-1000,Other,{' + $auditGuid + '},Success,,1'
$rights = @('[Unicode]', 'Unicode=yes', '[Privilege Rights]', 'SeBackupPrivilege = *S-1-5-32-544',
    '[System Access]', 'MinimumPasswordLength = 14') -join "`r`n"
$source = '{"advanced_audit":{"0cce9215-69ae-11d9-bed3-505054503030":4},
"user_rights":[{"name":"SeDenyInteractiveLogonRight","sids":[]}],
"ps_wrapper":{"source":"Wrapper\\Wrapper.exe","destination":"C:\\Program Files\\Wrapper.exe",
"item_id":"{11111111-1111-4111-8111-111111111111}"}}' | ConvertFrom-Json
$auditPath = Join-Path $Directory 'Machine/Microsoft/Windows NT/Audit/audit.csv'
$rightsPath = Join-Path $Directory 'Machine/Microsoft/Windows NT/SecEdit/GptTmpl.inf'
$filesPath = Join-Path $Directory 'Machine/Preferences/Files/Files.xml'
$gptPath = Join-Path $Directory 'GPT.INI'
Write-GpoNativeFile $auditPath ([Text.Encoding]::UTF8.GetBytes(@($header,$otherAudit,$userAudit) -join "`r`n"))
Write-GpoNativeFile $rightsPath ([Text.Encoding]::Unicode.GetPreamble() + [Text.Encoding]::Unicode.GetBytes($rights))
Write-GpoNativeFile $gptPath ([Text.Encoding]::ASCII.GetBytes("[General]`r`nVersion=131075`r`n"))
$script:AD = @{
    versionNumber = 131075
    gPCMachineExtensionNames = '[{35378EAC-683F-11D2-A89A-00C04FBBCFA2}{0F6B957D-509E-11D1-A7CC-0000F87571E3}]'
}
$patch = @(Get-GpoNativePatch $source $Directory 'example.org' 'dc.example.org')
if ($patch.Count -ne 3 -or [IO.File]::Exists($filesPath)) { throw 'Preview changed SYSVOL.' }

$script:RejectWrite = $true
try {
    Set-GpoNativePatch $patch $Directory 'Fixture' 'dc.example.org'
    throw 'Expected a failed AD write.'
}
catch { if ($_.Exception.Message -ne 'Mock AD write failed.') { throw } }
if ([IO.File]::Exists($filesPath) -or $script:AD.versionNumber -ne 131075 -or
    -not ((Read-GpoText $gptPath).Contains('Version=131075'))) { throw 'Rollback failed.' }

$script:RejectWrite = $false
Set-GpoNativePatch $patch $Directory 'Fixture' 'dc.example.org'
$bytes = [IO.File]::ReadAllBytes($rightsPath)
if ($bytes[0] -ne 255 -or $bytes[1] -ne 254 -or
    -not ((Read-GpoText $rightsPath).Contains('SeDenyInteractiveLogonRight = ')) -or
    -not ((Read-GpoText $rightsPath).Contains('MinimumPasswordLength = 14'))) { throw 'INF merge or encoding failed.' }
$audit = Read-GpoText $auditPath
if (-not ($audit.Contains($otherAudit) -and $audit.Contains($userAudit) -and
    $audit.Contains(('{' + $auditGuid + '},No Auditing,,4')))) { throw 'Audit merge failed.' }
$wrapper = [xml](Read-GpoText $filesPath)
if (-not $wrapper.Files.File.Properties.fromPath.EndsWith('\scripts\Wrapper\Wrapper.exe')) { throw 'Wrapper path failed.' }
if ($script:AD.versionNumber -ne 131076 -or $script:AD.gPCMachineExtensionNames -notmatch '35378EAC' -or
    -not ((Read-GpoText $gptPath).Contains('Version=131076'))) { throw 'Extension or version update failed.' }

$again = @(Get-GpoNativePatch $source $Directory 'example.org' 'dc.example.org')
if (@($again | Where-Object { $_.Before -cne $_.After }).Count -or
    (Get-GpoNativeState $Directory 'Fixture' 'dc.example.org' $again).ExtensionsChanged) {
    throw 'Repeated preview is not idempotent.'
}
$script:Signature = 'NotSigned'
try {
    $null = Get-GpoNativePatch $source $Directory 'example.org' 'dc.example.org'
    throw 'Unsigned wrapper accepted.'
}
catch { if ($_.Exception.Message -notlike '*trusted Authenticode signature*') { throw } }

$script:Signature = 'Valid'
$source.ps_wrapper | Add-Member -NotePropertyName register_extension -NotePropertyValue $false
$patch = @(Get-GpoNativePatch $source $Directory 'example.org' 'dc.example.org')
$script:AD.gPCMachineExtensionNames = $script:AD.gPCMachineExtensionNames -replace '\[\{7150F9BF[^\]]+\]', ''
$state = Get-GpoNativeState $Directory 'Fixture' 'dc.example.org' $patch
if ($state.ExtensionsChanged -or $state.Extensions -match '7150F9BF') {
    throw 'Existing wrapper deployment must keep its extension registration.'
}
