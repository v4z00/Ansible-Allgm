function Test-JobSignedBundle {
    param(
        [Parameter(Mandatory)][string]$Root,
        [Parameter(Mandatory)][object[]]$Files,
        [Parameter(Mandatory)][string]$Thumbprint
    )
    try {
        $receiptPath = Resolve-JobSigningPath -Root $Root -RelativePath 'signed-manifest.json'
        $receiptHash = (Get-FileHash -LiteralPath $receiptPath -Algorithm SHA256 -ErrorAction Stop).Hash
        $receipt = [IO.File]::ReadAllText($receiptPath, [Text.Encoding]::UTF8) | ConvertFrom-Json
        if ($receipt.schema -ne 1 -or $receipt.certificate_thumbprint -ne $Thumbprint -or @($receipt.files).Count -ne $Files.Count) { return $false }
        # The library loader needs a signed seal over the receipt. Other bundles may omit it.
        $sealPath = Resolve-JobSigningPath -Root $Root -RelativePath 'signed-manifest.psd1' -AllowMissing
        if (@($Files | Where-Object { $_.path -eq 'lib/ScriptLibrary.psm1' }).Count -or (Test-Path -LiteralPath $sealPath)) {
            $signature = Get-AuthenticodeSignature -LiteralPath $sealPath -ErrorAction Stop
            if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $Thumbprint) { return $false }
            $seal = [regex]::Match([IO.File]::ReadAllText($sealPath), "\A@\{ schema = 1; receipt_sha256 = '([0-9a-f]{64})' \}(?:\r?\n|\z)")
            if (-not $seal.Success -or $seal.Groups[1].Value -ne $receiptHash) { return $false }
        }
        $seen = @{}
        foreach ($expected in $Files) {
            if ($seen.ContainsKey([string]$expected.path)) { return $false }
            $seen[[string]$expected.path] = $true
            $rows = @($receipt.files | Where-Object path -CEQ $expected.path)
            if ($rows.Count -ne 1 -or $rows[0].source_sha256 -ne $expected.sha256) { return $false }
            $path = Resolve-JobSigningPath -Root $Root -RelativePath $expected.path
            if ((Get-FileHash -LiteralPath $path -Algorithm SHA256 -ErrorAction Stop).Hash -ne $rows[0].signed_sha256) { return $false }
            if ([IO.Path]::GetExtension($path) -in @('.ps1','.psm1','.psd1','.ps1xml')) {
                $signature = Get-AuthenticodeSignature -LiteralPath $path -ErrorAction Stop
                if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $Thumbprint) { return $false }
            }
        }
        return $true
    }
    catch { return $false }
}
