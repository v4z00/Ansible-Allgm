param([string]$SourceScript, [string]$TestRoot)
$ErrorActionPreference = 'Stop'
$parseTokens = $null
$parseErrors = $null
$null = [System.Management.Automation.Language.Parser]::ParseFile($SourceScript, [ref]$parseTokens, [ref]$parseErrors)
if ($parseErrors) { throw ($parseErrors | Out-String) }
function Import-Module {}
function Get-ADDomain { return @{ PDCEmulator = 'testdc.example.test'; DNSRoot = 'example.test' } }
$env:COMPUTERNAME = 'testdc'
$store = Join-Path $TestRoot 'Policies'
$source = Join-Path $TestRoot 'source'
$null = New-Item -ItemType Directory -Path $store, (Join-Path $source 'en-US')
Set-Content -LiteralPath (Join-Path $source 'Windows.admx') -Value '<policyDefinitions><policyNamespaces><target namespace="Test.Windows" /></policyNamespaces></policyDefinitions>'
Set-Content -LiteralPath (Join-Path $source 'en-US/Windows.adml') -Value '<policyDefinitionResources />'
$old = Join-Path $store 'PolicyDefinitions'
$null = New-Item -ItemType Directory -Path (Join-Path $old 'en-US')
Set-Content -LiteralPath (Join-Path $old 'Windows.admx') -Value '<old />'
Set-Content -LiteralPath (Join-Path $old 'en-US/Windows.adml') -Value '<old />'

# Replace only the Windows share location and source path guard in this file-system fixture.
$code = Get-Content -LiteralPath $SourceScript -Raw
$code = $code -replace '(?m)^\$policies = .*$', '$policies = $env:ALLGM_ADMX_TEST_STORE'
$code = $code -replace '(?m)^if \(\$Source -notmatch .*$', 'if ($false) {'
$env:ALLGM_ADMX_TEST_STORE = $store
$publisher = [scriptblock]::Create($code)
$Ansible = [pscustomobject]@{ CheckMode = $true; Changed = $false; Result = @{} }
$candidate = Join-Path $store 'PolicyDefinitions-test-v2'
Set-Content -LiteralPath (Join-Path $source 'version.json') -Value '{"version":"test-v2"}'
& $publisher -Source $source
if ($Ansible.Result.action -ne 'stage' -or (Test-Path -LiteralPath $candidate)) { throw 'Preview stage did not stay read-only.' }
if ($Ansible.Result.version -ne 'test-v2') { throw 'Missing source version in the preview.' }
$Ansible.CheckMode = $false
& $publisher -Source $source -Version 'test-v2'
if ($Ansible.Result.action -ne 'stage' -or -not (Test-Path -LiteralPath $candidate)) { throw 'Stage failed.' }
& $publisher -Source $source -Version 'test-v2'
if ($Ansible.Changed -or $Ansible.Result.action -ne 'already_staged') { throw 'Stage is not idempotent.' }
$extra = Join-Path $old 'Vendor.admx'
Set-Content -LiteralPath $extra -Value '<vendor />'
$failed = $false
try { & $publisher -Source $source -Version 'test-v2' -Activate $true }
catch {
    if ($_ -notlike '*omits active templates*') { throw }
    $failed = $true
}
if (-not $failed -or -not (Test-Path -LiteralPath $extra)) { throw 'Activation lost an active add-on.' }
Remove-Item -LiteralPath $extra
$Ansible.CheckMode = $true
& $publisher -Source $source -Version 'test-v2' -Activate $true
if ($Ansible.Result.action -ne 'activate' -or -not (Test-Path -LiteralPath $candidate)) { throw 'Activation preview wrote files.' }
$Ansible.CheckMode = $false
& $publisher -Source $source -Version 'test-v2' -Activate $true
if ((Test-Path -LiteralPath $candidate) -or -not (Test-Path -LiteralPath $Ansible.Result.previous)) { throw 'Activation did not retain the old store.' }
& $publisher -Source $source -Version 'test-v2' -Activate $true
if ($Ansible.Changed -or $Ansible.Result.action -ne 'already_active') { throw 'Activation is not idempotent.' }
'Parser, stage preview, stage, stable rerun, retained third-party templates, activation preview, activation and stable rerun passed.'
