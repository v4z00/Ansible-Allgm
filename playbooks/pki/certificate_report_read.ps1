param([string]$Payload)

$Ansible.Changed = $false
$ErrorActionPreference = 'Stop'
$request = ConvertFrom-Json -InputObject $Payload
$verificationTime = [DateTimeOffset]::FromUnixTimeSeconds([long]$request.now).LocalDateTime
$results = @{}
$x509 = [Security.Cryptography.X509Certificates.X509Certificate2]

function Read-PublicFile([string]$Path) {
    if ($Path -notmatch '^[A-Za-z]:[\\/].+\.(crt|cer|cert|pem|der|crl)$') { throw 'public path' }
    $item = Get-Item -LiteralPath $Path -Force
    for ($parent = $item; $parent; $parent = $(if ($parent -is [IO.FileInfo]) { $parent.Directory } else { $parent.Parent })) {
        if ($parent.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'reparse point' }
    }
    if ($item -isnot [IO.FileInfo] -or $item.Length -lt 1 -or $item.Length -gt 2097152) { throw 'public file' }
    $bytes = [IO.File]::ReadAllBytes($item.FullName)
    if ($bytes.Length -ne $item.Length) { throw 'file changed' }
    return ,$bytes
}

function Read-PublicObjects([string]$Path, [string]$Label) {
    $bytes = Read-PublicFile $Path
    $text = [Text.Encoding]::ASCII.GetString($bytes)
    $pattern = "-----BEGIN $Label-----\s+([A-Za-z0-9+/=\r\n]+)-----END $Label-----"
    $blocks = [regex]::Matches($text, $pattern)
    if ($blocks.Count) {
        if ([regex]::Replace($text, $pattern, '').Trim()) { throw 'mixed public PEM file' }
        foreach ($block in $blocks) {
            ,([Convert]::FromBase64String($block.Groups[1].Value))
        }
    } else {
        ,$bytes
    }
}

function Read-PublicCertificates([string]$Path) {
    foreach ($bytes in (Read-PublicObjects $Path 'CERTIFICATE')) {
        if ($x509::GetCertContentType($bytes) -ne 'Cert') { throw 'public certificate' }
        $x509::new($bytes)
    }
}

function Read-DerField([byte[]]$Bytes, [int]$Start, [int]$Tag) {
    if ($Start + 2 -gt $Bytes.Length -or $Bytes[$Start] -ne $Tag) { throw 'unexpected DER field' }
    $size = [long]$Bytes[$Start + 1]
    $head = $Start + 2
    if ($size -ge 128) {
        $count = $size -band 127
        $size = 0
        if ($count -lt 1 -or $count -gt 4 -or $head + $count -gt $Bytes.Length) { throw 'DER size' }
        foreach ($index in 1..$count) {
            $size = ($size * 256) + $Bytes[$head]
            $head++
        }
    }
    if ($size -lt 1 -or $head + $size -gt $Bytes.Length) { throw 'DER field bounds' }
    return @{head = $head; end = $head + $size}
}

function Read-PublicCrls([string]$Path) {
    foreach ($bytes in (Read-PublicObjects $Path 'X509 CRL')) {
        # A signed public X.509 envelope has two sequences followed by a BIT STRING.
        # Key and PFX envelopes do not have this structure.
        $outer = Read-DerField $bytes 0 0x30
        $body = Read-DerField $bytes $outer.head 0x30
        $algorithm = Read-DerField $bytes $body.end 0x30
        $signature = Read-DerField $bytes $algorithm.end 0x03
        if ($signature.end -ne $outer.end -or $outer.end -ne $bytes.Length) { throw 'unexpected envelope' }
        [Convert]::ToBase64String($bytes)
    }
}

function Encode-Public($Certificate) {
    [Convert]::ToBase64String($Certificate.RawData)
}

function Measure-Chain($Certificate, [string]$Purpose) {
    $chain = [Security.Cryptography.X509Certificates.X509Chain]::new($true)
    try {
        $chain.ChainPolicy.RevocationMode = 'NoCheck'
        $chain.ChainPolicy.VerificationTime = $verificationTime
        $chain.ChainPolicy.UrlRetrievalTimeout = [TimeSpan]::FromSeconds(5)
        $null = $chain.ChainPolicy.ApplicationPolicy.Add([Security.Cryptography.Oid]::new($Purpose))
        $valid = $chain.Build($Certificate)
        @{
            chain_valid = $valid
            objects = @((Encode-Public $Certificate); $chain.ChainElements |
                Select-Object -Skip 1 | ForEach-Object { Encode-Public $_.Certificate })
        }
    } finally { $chain.Dispose() }
}

foreach ($check in $request.checks) {
    try {
        if ($check.kind -eq 'crl') {
            $results[$check.id] = @{objects = @(Read-PublicCrls $check.location)}
            continue
        }
        if ($check.kind -eq 'winrm') {
            $listeners = @(Get-WSManInstance -ResourceURI winrm/config/Listener -Enumerate |
                Where-Object { $_.Transport -eq 'HTTPS' })
            $entries = @(foreach ($listener in $listeners) {
                $entry = @{
                    hostname = [string]$listener.Hostname
                    address = [string]$listener.Address
                    port = [string]$listener.Port
                    enabled = [string]$listener.Enabled -eq 'true'
                }
                $thumb = [string]$listener.CertificateThumbprint
                if ($thumb -notmatch '^[a-fA-F0-9]{40}$') {
                    $entry.problem = 'listener_certificate'
                } else {
                    $cert = Get-Item -LiteralPath "Cert:\LocalMachine\My\$thumb" -ErrorAction SilentlyContinue
                    if ($cert) {
                        $entry += Measure-Chain $cert '1.3.6.1.5.5.7.3.1'
                        $cert.Dispose()
                    } else { $entry.problem = 'listener_certificate' }
                }
                $entry
            })
            $results[$check.id] = @{listeners = $entries}
            continue
        }
        $certs = @(Read-PublicCertificates $check.location)
        try {
            $entry = @{objects = @($certs | ForEach-Object { Encode-Public $_ })}
            if ($check.kind -in @('publisher', 'windows_root')) {
                if ($certs.Count -ne 1) { throw 'single certificate expected' }
                $thumb = $certs[0].Thumbprint
                if ($check.kind -eq 'publisher') {
                    $entry = Measure-Chain $certs[0] '1.3.6.1.5.5.7.3.3'
                    $entry.publisher_trusted = Test-Path -LiteralPath "Cert:\LocalMachine\TrustedPublisher\$thumb"
                }
                if ($check.kind -eq 'windows_root' -or $check.require_root) {
                    $entry.root_trusted = Test-Path -LiteralPath "Cert:\LocalMachine\Root\$thumb"
                }
            }
            $results[$check.id] = $entry
        } finally { foreach ($cert in $certs) { $cert.Dispose() } }
    } catch { $results[$check.id] = @{problem = 'unreadable'} }
}
$Ansible.Result = $results
