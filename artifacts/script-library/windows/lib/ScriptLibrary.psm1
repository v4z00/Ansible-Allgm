#requires -Version 5.1
Set-StrictMode -Version Latest
$script:LibraryRoot = $PSScriptRoot
$script:PrivateValues = @()
# Reviewed source hashes; only these files are loaded. Refresh after a library change:
# python3 scripts/windows_signing_bundle.py library-manifest --library artifacts/script-library --write
$script:LibraryManifest = @(
    # BEGIN LIBRARY MANIFEST
    'd7e169bf3c1f3920259dbbcf28985e1e3b15bbe3b662653a0bf98a1d397670ba  lib/functions/Assert-JobPrivatePath.ps1'
    'bc57772e978fd3e5087458a42ecb52e198b301a1be972e6186c1b43b7ee47061  lib/functions/Complete-ScriptJob.ps1'
    'bc02f170c1380984dd85abd57cd508bfbdf061f7c3a9d62d95de4082b292ebe8  lib/functions/ConvertTo-JobAsciiMail.ps1'
    '88aae340f43382639b0da7c1d24578cd2556d259abdcd32122fb700abb294b1c  lib/functions/ConvertTo-JobSafeText.ps1'
    'e5af539dbf6faec3564f60b9dad418bf96f6287b09caa6aaf8bc2d576a863865  lib/functions/ConvertTo-JobSqlLiteral.ps1'
    '1bc32ebb7c2a55123c561d757099ac1243f2cd870926dc39de05d59d9900959d  lib/functions/ConvertTo-JobUserLogoff.ps1'
    'e9755c57a7e2c3777dc148f06999e0d80c72d75f5623c5d12712d4b786263bf5  lib/functions/Export-JobEvents.ps1'
    '333850c3d356a5f09f1e8c3b5a34538b4e4474b76c45c512c0191eaef43e4b18  lib/functions/Get-JobConfig.ps1'
    '6d9216447874dfc9017ee9439bd615eed6118275acaa02485701f26fb042a49e  lib/functions/Get-JobEventSql.ps1'
    '57596b81a186589c17a85e517bd12bb4cb4052e01eb3a5fe7e89ca5853e64af1  lib/functions/Get-JobLocalCheck.ps1'
    '7e83f3d5b2666caee4f14264afad2ff31c625114ac6d20d1201ca3d6f45b6d53  lib/functions/Get-JobSigningCertificate.ps1'
    '3571b2af49e1189d5635e835da9ab286ae70274c63abeb95990f47dd52ca4e52  lib/functions/Get-JobState.ps1'
    '91eb07d1ef9a5158235856a499cf7b8aca9cba8200101e3d1728104aa8493aea  lib/functions/Get-JobTimestamp.ps1'
    'eb98b1a48786e97b71f97723601b9ee460575bf6e04615bb8db3830fc67274b9  lib/functions/Get-JobUserLogoffEvents.ps1'
    '2c84fa7b74eb6361bde44a58ef3f6c6d486b6c5468e939a00dc5dd77070fae7b  lib/functions/Get-NotificationRegistry.ps1'
    '388862d5a6033a466bc7a04e736ce1b070e6c081c5d234918c8d9dbdf655f516  lib/functions/Get-NotificationSettings.ps1'
    '46ea6f8fac4632e9bb53b2213cab497f6e217aba805f738921db61a3fe298196  lib/functions/Get-SecurityAlertChannels.ps1'
    '2c363399a3822e81336d4a80e959368ea215ece63b01b41c2805b492ffbb2ab5  lib/functions/Invoke-JobSql.ps1'
    '8d617feff1e61e82201d3b4cb17073057372b1bf4c814ef527fde622042cc3e3  lib/functions/Invoke-ScriptJob.ps1'
    '51285d64f66fe57e54483b2743dbd394746f628a3505e06ac9cbc74c8e54197a  lib/functions/Invoke-SecurityAlertWorkers.ps1'
    'a19dd4bf8b4b80a659a98057458be166fba9d3b585b25163cb7d0d5c2df47ce6  lib/functions/New-JobStore.ps1'
    '54a186aacfe4980408b336700e26d6018d2988cff70b98ebe08bd231a2695545  lib/functions/Open-JobStore.ps1'
    '61f7b5c28f57bb1e1a9aa073f09c11d45dbff10129af061e98dac41ccc1a427b  lib/functions/Remove-JobHistory.ps1'
    'aa91ecfdef0b728d37408c5204747b1c47e84664a2774d290aa75c609be5ad45  lib/functions/Resolve-JobSigningPath.ps1'
    '4dd8f30f768ddd44e36242dc8fb11373b69d6c59afdc8fb6d1cad2b4e66c09e8  lib/functions/Save-NotificationOutcome.ps1'
    'c270099d5597f021461a9685f93315b75788b750de8960b689b816824793178a  lib/functions/Save-SecurityAlert.ps1'
    '3f77d84ac8310279dbaa9cb3373b27754b9412a369a2a80b38fa7ebbff3c73fa  lib/functions/Send-JobNotification.ps1'
    '9128b1f94a898f388dcd3d56b302a3a43e35861da1a0daf42399edd1f4222b1b  lib/functions/Send-Notification.ps1'
    'c6e5e5ed4cf39e3f19622293f9a5f10ef0318a7ef64a22fc0430aff8024f0f59  lib/functions/Send-SecurityAlert.ps1'
    'ea87bbdbac82a17a712c970f094068807ca06a8c0c0474b4dd19794209fdbd92  lib/functions/Send-SecurityAlertDeliveries.ps1'
    'b26be0fc7d125bd0fb5021591de3aba5a27e1373499f226400955c295d16fd84  lib/functions/Send-SecurityAlertQueue.ps1'
    'c30018cf1a93cdbb21a8d9bad9ecb13a79c426b0fb346d03a4d40649590d42a5  lib/functions/Set-JobItem.ps1'
    '5e659de304d1be69c2d4ce18411c52485038538a7bbe12f3a0e9ba582de74f91  lib/functions/Set-JobScriptSignature.ps1'
    'fbedfb018f998f38f4453232f5b926d17fcb3752cb6452d571291b4f5cc644ab  lib/functions/Start-ScriptJob.ps1'
    '45558a8d57cb77bfeb62131ee4159193cc1fc50232bc408c321d9174bd48f111  lib/functions/Test-JobSignedBundle.ps1'
    '861b68eccb2e2341238af11bfc7083a4581123169f97e4291a4d29390e9c1615  lib/functions/Update-JobUserLogoffs.ps1'
    '462d9fd9dfbfc91cbbeda436f342237ad6ae2cacbbf5dfab4d73b31ab5058b3d  lib/data/job-schema.sql'
    '096a0b685ea912fe192d7550114a200d7f42f7bcf94105c110d6f82bfb1125ac  lib/data/mail-translations.json'
    '1cd2c44ba2f7ae07b36b9f0143bdd00938e177651ceb278e04445d030d5b45c2  lib/data/notification-channels.tsv'
    # END LIBRARY MANIFEST
)

function Resolve-LibraryFile {
    param([string]$Root, [string]$RelativePath)
    $ErrorActionPreference = 'Stop'
    $current = [IO.Path]::GetFullPath($Root).TrimEnd([char[]]@('\','/'))
    $reparse = [IO.FileAttributes]::ReparsePoint
    if ([IO.File]::GetAttributes($current) -band $reparse) { throw 'Library paths must not contain reparse points.' }
    foreach ($part in ($RelativePath -split '/')) {
        if ($part -notmatch '^[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?\z') { throw 'Invalid library path.' }
        $next = [IO.Path]::GetFullPath($current + [IO.Path]::DirectorySeparatorChar + $part)
        if ([IO.Path]::GetDirectoryName($next) -ne $current) { throw 'Library path escapes its root.' }
        $current = $next
        if ([IO.File]::GetAttributes($current) -band $reparse) { throw 'Library paths must not contain reparse points.' }
    }
    if ([IO.Directory]::Exists($current)) { throw 'Library entries must be files.' }
    return $current
}

function Get-LibraryHash {
    param([IO.Stream]$Stream)
    return (Get-FileHash -InputStream $Stream -Algorithm SHA256 -ErrorAction Stop).Hash
}

function Assert-LibrarySignature {
    param([string]$Path, [string]$Thumbprint)
    $signature = Get-AuthenticodeSignature -LiteralPath $Path -ErrorAction Stop
    if ($signature.Status -ne 'Valid' -or -not $signature.SignerCertificate) { throw 'Invalid library signature.' }
    if ($Thumbprint -and $signature.SignerCertificate.Thumbprint -ne $Thumbprint) { throw 'Unexpected library publisher.' }
    return $signature.SignerCertificate.Thumbprint
}

function Get-LibraryReceipt {
    param([string]$Root, [string]$Thumbprint)
    $ErrorActionPreference = 'Stop'
    # The receipt is JSON and cannot carry Authenticode. A signed seal pins its exact bytes.
    $sealPath = Resolve-LibraryFile -Root $Root -RelativePath 'signed-manifest.psd1'
    $null = Assert-LibrarySignature -Path $sealPath -Thumbprint $Thumbprint
    $seal = [regex]::Match([IO.File]::ReadAllText($sealPath), "\A@\{ schema = 1; receipt_sha256 = '([0-9a-f]{64})' \}(?:\r?\n|\z)")
    $bytes = [IO.File]::ReadAllBytes((Resolve-LibraryFile -Root $Root -RelativePath 'signed-manifest.json'))
    $stream = New-Object IO.MemoryStream(,$bytes)
    try { $digest = Get-LibraryHash -Stream $stream }
    finally { $stream.Dispose() }
    if (-not $seal.Success -or $digest -ne $seal.Groups[1].Value) { throw 'Library receipt does not match its signed seal.' }
    $receipt = [Text.Encoding]::UTF8.GetString($bytes) | ConvertFrom-Json
    if ($receipt.schema -ne 1 -or $receipt.certificate_thumbprint -ne $Thumbprint) { throw 'Library receipt identity mismatch.' }
    $rows = @{}
    foreach ($row in $receipt.files) {
        if ($rows.ContainsKey([string]$row.path)) { throw 'Duplicate library receipt entry.' }
        $rows[[string]$row.path] = $row
    }
    return $rows
}

function Get-VerifiedLibraryFile {
    param([string]$Root, [string[]]$Manifest)
    $ErrorActionPreference = 'Stop'
    $loader = Resolve-LibraryFile -Root $Root -RelativePath 'lib/ScriptLibrary.psm1'
    $signed = [regex]::IsMatch([IO.File]::ReadAllText($loader), '(?m)^# SIG # Begin signature block')
    $receipt = @{}
    $thumbprint = ''
    $entries = @()
    if ($signed) {
        $thumbprint = Assert-LibrarySignature -Path $loader
        $receipt = Get-LibraryReceipt -Root $Root -Thumbprint $thumbprint
        $row = $receipt['lib/ScriptLibrary.psm1']
        if (-not $row) { throw 'Library loader is missing from the receipt.' }
        $entries += @{ Path=$loader; Hash=[string]$row.signed_sha256; Code=$false }
    }
    else {
        foreach ($name in @('signed-manifest.json','signed-manifest.psd1')) {
            if (Test-Path -LiteralPath (Join-Path $Root $name)) { throw 'Signing receipt found beside an unsigned library loader.' }
        }
    }
    $seen = @{}
    foreach ($line in $Manifest) {
        $match = [regex]::Match($line, '\A([0-9a-f]{64})  (lib/(?:functions/[A-Za-z][A-Za-z0-9-]*\.ps1|data/[a-z][a-z0-9-]*\.(?:sql|json|tsv)))\z')
        if (-not $match.Success -or $seen.ContainsKey($match.Groups[2].Value)) { throw 'Invalid library manifest entry.' }
        $hash = $match.Groups[1].Value
        $name = $match.Groups[2].Value
        $seen[$name] = $true
        $base = $Root
        # A source checkout shares its data directory with the Linux library.
        if (-not $signed -and $name.StartsWith('lib/data/') -and -not (Test-Path -LiteralPath (Join-Path $Root 'lib/data'))) {
            $base = Split-Path -Parent $Root
        }
        if ($signed) {
            $row = $receipt[$name]
            if (-not $row -or $row.source_sha256 -ne $hash) { throw 'Library receipt belongs to different source code.' }
            $hash = [string]$row.signed_sha256
        }
        $entries += @{ Path=(Resolve-LibraryFile -Root $base -RelativePath $name); Hash=$hash; Code=$name.EndsWith('.ps1') }
    }
    if (-not $seen.Count) { throw 'Library manifest is empty.' }
    foreach ($entry in $entries) {
        $stream = [IO.File]::Open($entry.Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        try { $digest = Get-LibraryHash -Stream $stream }
        finally { $stream.Dispose() }
        if ($digest -ne $entry.Hash) { throw ('Library file hash mismatch: ' + [IO.Path]::GetFileName($entry.Path)) }
        if ($signed -and $entry.Code) { $null = Assert-LibrarySignature -Path $entry.Path -Thumbprint $thumbprint }
    }
    return @($entries | Where-Object { $_.Code })
}

# Verify the complete set before any function file runs.
foreach ($libraryFile in @(Get-VerifiedLibraryFile -Root (Split-Path -Parent $PSScriptRoot) -Manifest $script:LibraryManifest)) {
    $libraryStream = $null
    try {
        # The shared read lock keeps the checked bytes unchanged while PowerShell loads them.
        $libraryStream = [IO.File]::Open($libraryFile.Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::Read)
        if ((Get-LibraryHash -Stream $libraryStream) -ne $libraryFile.Hash) { throw 'Library file changed during loading.' }
        . $libraryFile.Path
    }
    catch { throw }
    finally { if ($libraryStream) { $libraryStream.Dispose() } }
}
Export-ModuleMember -Function *-Job*, *-ScriptJob*, *-SecurityAlert*, Send-Notification
