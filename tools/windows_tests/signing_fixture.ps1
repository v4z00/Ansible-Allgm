param([string]$Root,[string]$Directory)
$ErrorActionPreference = 'Stop'
Import-Module (Join-Path $Root 'artifacts/script-library/windows/lib/ScriptLibrary.psm1') -DisableNameChecking
$module = Get-Module ScriptLibrary
& $module {
    $script:signCount = 0
    $script:rejectSignature = $false
    function script:Set-AuthenticodeSignature {
        [CmdletBinding()]
        param($LiteralPath,$Certificate,$HashAlgorithm,$IncludeChain,$TimestampServer)
        $script:signCount++
        [IO.File]::AppendAllText($LiteralPath, "`n# SIG # Begin signature block`n# synthetic signature", [Text.Encoding]::UTF8)
        $status = if ($script:rejectSignature) { 'NotTrusted' } else { 'Valid' }
        return [pscustomobject]@{ Status=$status; SignerCertificate=$Certificate }
    }
    function script:Get-AuthenticodeSignature {
        param($LiteralPath)
        return [pscustomobject]@{ Status='Valid'; SignerCertificate=[pscustomobject]@{Thumbprint=('A' * 40)} }
    }
}
$certificate = [pscustomobject]@{ HasPrivateKey=$true; Thumbprint=('A' * 40) }
$null = New-Item -ItemType Directory -Path (Join-Path $Directory 'lib/data') -Force
$rows = @()
foreach ($name in @("quote' script.ps1",'lib/module.psm1','lib/data/mail-translations.json')) {
    $path = Join-Path $Directory $name
    [IO.File]::WriteAllText($path, '# synthetic source', [Text.Encoding]::UTF8)
    $rows += @{ path=$name; sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant() }
}
$receipt = Set-JobScriptSignature -Root $Directory -Files $rows -Certificate $certificate
if (@($receipt.files).Count -ne 3) { throw 'Signing receipt incomplete.' }
if (-not (Test-JobSignedBundle -Root $Directory -Files $rows -Thumbprint $certificate.Thumbprint)) { throw 'Signed bundle failed validation.' }
$null = Set-JobScriptSignature -Root $Directory -Files $rows -Certificate $certificate
if ((& $module { $script:signCount }) -ne 2) { throw 'Unchanged cache was re-signed.' }
[IO.File]::AppendAllText((Join-Path $Directory $rows[0].path), 'tamper')
if (Test-JobSignedBundle -Root $Directory -Files $rows -Thumbprint $certificate.Thumbprint) { throw 'Tampered artifact accepted.' }
$failed = $false
try { $null = Set-JobScriptSignature -Root $Directory -Files $rows -Certificate $certificate }
catch { $failed = $true }
if (-not $failed -or (& $module { $script:signCount }) -ne 2) { throw 'Source tampering was signed.' }
foreach ($path in @('../escape.ps1','lib/file.ps1:stream','C:\escape.ps1','lib/NUL.ps1','lib/SCRIPT~1.PS1')) {
    $failed = $false
    try { $null = Resolve-JobSigningPath -Root $Directory -RelativePath $path -AllowMissing }
    catch { $failed = $true }
    if (-not $failed) { throw 'Unsafe signing path accepted.' }
}
$fresh = Join-Path $Directory 'fresh'
$null = New-Item -ItemType Directory -Path $fresh
$path = Join-Path $fresh 'script.ps1'
[IO.File]::WriteAllText($path, '# unsigned source', [Text.Encoding]::UTF8)
$entries = @(@{path='script.ps1';sha256=(Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash.ToLowerInvariant()})
& $module { $script:rejectSignature = $true }
$failed = $false
try { $null = Set-JobScriptSignature -Root $fresh -Files $entries -Certificate $certificate }
catch { $failed = $true }
if (-not $failed -or (Test-Path -LiteralPath (Join-Path $fresh 'signed-manifest.json'))) { throw 'Untrusted signing result was marked ready.' }

# Import disposable library copies in fresh runspaces, so no case can reuse loaded functions.
function New-LibraryCopy([string]$Name) {
    $copy = Join-Path $Directory $Name
    $null = New-Item -ItemType Directory -Path (Join-Path $copy 'lib') -Force
    $source = Join-Path $Root 'artifacts/script-library'
    Copy-Item -LiteralPath (Join-Path $source 'windows/bin') -Destination $copy -Recurse
    Copy-Item -LiteralPath (Join-Path $source 'windows/lib/functions') -Destination (Join-Path $copy 'lib') -Recurse
    Copy-Item -LiteralPath (Join-Path $source 'windows/lib/ScriptLibrary.psm1') -Destination (Join-Path $copy 'lib')
    Copy-Item -LiteralPath (Join-Path $source 'lib/data') -Destination (Join-Path $copy 'lib') -Recurse
    return $copy
}
function Get-LibraryRow([string]$Copy) {
    foreach ($file in Get-ChildItem -LiteralPath $Copy -Recurse -File) {
        $relative = $file.FullName.Substring((Get-Item -LiteralPath $Copy).FullName.Length + 1).Replace('\','/')
        @{ path=$relative; sha256=(Get-FileHash -LiteralPath $file.FullName -Algorithm SHA256).Hash.ToLowerInvariant() }
    }
}
function Import-LibraryCopy([string]$Copy, [string]$Status = 'Valid', [string]$Publisher = ('A' * 40)) {
    $shell = [PowerShell]::Create()
    try {
        $null = $shell.AddScript({
            param($Module, $Status, $Publisher)
            $ErrorActionPreference = 'Stop'
            $global:fixtureStatus = $Status
            $global:fixturePublisher = $Publisher
            $global:staleFileLoaded = $false
            function global:Get-AuthenticodeSignature {
                [CmdletBinding()]
                param($LiteralPath)
                # Only function files change publisher, so the loader remains the trust anchor.
                $thumbprint = if ($LiteralPath -like '*.ps1') { $global:fixturePublisher } else { 'A' * 40 }
                [pscustomobject]@{ Status=$global:fixtureStatus; SignerCertificate=[pscustomobject]@{Thumbprint=$thumbprint} }
            }
            try { Import-Module $Module -DisableNameChecking }
            catch { return $_.Exception.Message }
            if ($global:staleFileLoaded) { return 'STALE' }
            if (-not (Get-Command New-JobStore -ErrorAction SilentlyContinue)) { return 'EMPTY' }
            'LOADED'
        }.ToString()).AddArgument((Join-Path $Copy 'lib/ScriptLibrary.psm1')).AddArgument($Status).AddArgument($Publisher)
        return [string]($shell.Invoke() | Select-Object -Last 1)
    }
    finally { $shell.Dispose() }
}
function Assert-LibraryImport([string]$Case, [string]$Actual, [string]$Expected) {
    if ($Actual -notlike $Expected) { throw ('Loader case ' + $Case + ' returned: ' + $Actual) }
}

$copy = New-LibraryCopy 'unsigned'
[IO.File]::WriteAllText((Join-Path $copy 'lib/functions/Stale-Function.ps1'), '$global:staleFileLoaded = $true')
Assert-LibraryImport 'unsigned with stale file' (Import-LibraryCopy $copy) 'LOADED'
[IO.File]::WriteAllText((Join-Path $copy 'signed-manifest.json'), '{}')
Assert-LibraryImport 'receipt beside unsigned loader' (Import-LibraryCopy $copy) 'Signing receipt found*'
Remove-Item -LiteralPath (Join-Path $copy 'signed-manifest.json')
$function = Join-Path $copy 'lib/functions/Get-JobState.ps1'
$outside = Join-Path $Directory 'outside.ps1'
Move-Item -LiteralPath $function -Destination $outside
$linked = $true
try { $null = New-Item -ItemType SymbolicLink -Path $function -Target $outside }
catch { $linked = $false }
if ($linked) {
    Assert-LibraryImport 'symlink' (Import-LibraryCopy $copy) '*reparse points*'
    Remove-Item -LiteralPath $function
}
Move-Item -LiteralPath $outside -Destination $function
[IO.File]::AppendAllText($function, '# tamper')
Assert-LibraryImport 'tampered function' (Import-LibraryCopy $copy) 'Library file hash mismatch*'

$copy = New-LibraryCopy 'traversal'
$loader = Join-Path $copy 'lib/ScriptLibrary.psm1'
$text = [IO.File]::ReadAllText($loader)
[IO.File]::WriteAllText($loader, $text.Replace('lib/functions/Get-JobState.ps1', 'lib/functions/../Get-JobState.ps1'))
Assert-LibraryImport 'traversal' (Import-LibraryCopy $copy) 'Invalid library manifest entry*'

& $module { $script:rejectSignature = $false }
$copy = New-LibraryCopy 'signed'
$rows = @(Get-LibraryRow $copy)
$null = Set-JobScriptSignature -Root $copy -Files $rows -Certificate $certificate
if (-not (Test-JobSignedBundle -Root $copy -Files $rows -Thumbprint $certificate.Thumbprint)) { throw 'Sealed library failed validation.' }
[IO.File]::WriteAllText((Join-Path $copy 'lib/functions/Stale-Function.ps1'), '$global:staleFileLoaded = $true')
Assert-LibraryImport 'signed with stale file' (Import-LibraryCopy $copy) 'LOADED'
Assert-LibraryImport 'invalid signature' (Import-LibraryCopy $copy -Status 'HashMismatch') 'Invalid library signature*'
Assert-LibraryImport 'other publisher' (Import-LibraryCopy $copy -Publisher ('B' * 40)) 'Unexpected library publisher*'
$receiptPath = Join-Path $copy 'signed-manifest.json'
$receiptText = [IO.File]::ReadAllText($receiptPath)
[IO.File]::WriteAllText($receiptPath, $receiptText + ' ')
Assert-LibraryImport 'changed receipt' (Import-LibraryCopy $copy) '*does not match its signed seal*'
if (Test-JobSignedBundle -Root $copy -Files $rows -Thumbprint $certificate.Thumbprint) { throw 'Changed receipt accepted.' }
[IO.File]::WriteAllText($receiptPath, $receiptText)
Assert-LibraryImport 'restored receipt' (Import-LibraryCopy $copy) 'LOADED'
[IO.File]::AppendAllText((Join-Path $copy 'lib/data/job-schema.sql'), ' ')
Assert-LibraryImport 'tampered data' (Import-LibraryCopy $copy) 'Library file hash mismatch*'
Remove-Item -LiteralPath (Join-Path $copy 'signed-manifest.psd1')
if (Test-JobSignedBundle -Root $copy -Files $rows -Thumbprint $certificate.Thumbprint) { throw 'Library without a seal accepted.' }
$imported = Import-LibraryCopy $copy
if ($imported -in @('LOADED','STALE','EMPTY')) { throw 'Library without a seal was loaded.' }
'SIGNING_FIXTURE_OK'
