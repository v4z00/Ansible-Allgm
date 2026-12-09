[CmdletBinding()]
param(
    [ValidatePattern('^[0-9A-Fa-f]{40}$')]
    [string]$AdoptExistingThumbprint
)

$ErrorActionPreference = 'Stop'

$policyJson = (Get-ItemProperty -LiteralPath 'HKLM:\SOFTWARE\Policies\WinRMHttpsGpo' -ErrorAction SilentlyContinue).Settings
if (-not $policyJson) {
    return
}
$policy = $policyJson | ConvertFrom-Json

$computer = Get-CimInstance -ClassName Win32_ComputerSystem
if (-not $computer.PartOfDomain -or $computer.Domain -ne $policy.Domain) {
    throw "This computer is not a member of $($policy.Domain)."
}
$dns = [System.Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties()
$dnsSuffix = if ($dns.DomainName) { $dns.DomainName } else { $computer.Domain }
$fqdn = "$($computer.DNSHostName).$dnsSuffix"

$templateOid = $null
if ($policy.CertificateTemplate) {
    $rootDse = [ADSI]'LDAP://RootDSE'
    $configDn = $rootDse.Properties['configurationNamingContext'].Value
    $templateDn = "CN=$($policy.CertificateTemplate),CN=Certificate Templates,CN=Public Key Services,CN=Services,$configDn"
    $template = [ADSI]"LDAP://$templateDn"
    $templateOid = $template.Properties['msPKI-Cert-Template-OID'].Value
    if (-not $templateOid) {
        throw "Certificate template '$($policy.CertificateTemplate)' is not readable in AD."
    }
}

$now = Get-Date
$serverAuthentication = '1.3.6.1.5.5.7.3.1'
$candidates = Get-ChildItem -Path 'Cert:\LocalMachine\My' -SSLServerAuthentication |
    Where-Object {
        $_.HasPrivateKey -and $_.NotBefore -le $now -and $_.NotAfter -gt $now -and
        $_.Extensions['2.5.29.17'] -and $_.DnsNameList.Unicode -contains $fqdn -and
        $_.EnhancedKeyUsageList.ObjectId -contains $serverAuthentication -and $_.Subject -ne $_.Issuer
    } | Sort-Object -Property NotAfter, Thumbprint -Descending

$certificate = $null
foreach ($candidate in $candidates) {
    if ($templateOid) {
        $extension = $candidate.Extensions['1.3.6.1.4.1.311.21.7']
        if (-not $extension) { continue }
        $decodedTemplate = New-Object -ComObject X509Enrollment.CX509ExtensionTemplate
        # 1 = XCN_CRYPT_STRING_BASE64.
        $decodedTemplate.InitializeDecode(1, [Convert]::ToBase64String($extension.RawData))
        if ($decodedTemplate.TemplateOid.Value -ne $templateOid) { continue }
    }
    if ($candidate.Verify()) {
        $certificate = $candidate
        break
    }
}
if (-not $certificate) {
    $templateInfo = if ($policy.CertificateTemplate) { " from template '$($policy.CertificateTemplate)'" }
    throw "No eligible trusted server certificate for $fqdn$templateInfo was found."
}

Start-Service -Name WinRM
$resource = 'winrm/config/Listener'
$selector = @{ Address = '*'; Transport = 'HTTPS' }
$https = @(Get-WSManInstance -ResourceURI $resource -Enumerate | Where-Object Transport -eq 'HTTPS')
$statePath = $policy.ListenerStatePath
$lastThumbprint = (Get-ItemProperty -LiteralPath $statePath -ErrorAction SilentlyContinue).CertificateThumbprint

if ($https.Count -eq 0) {
    $values = @{ Hostname = $fqdn; Port = '5986'; CertificateThumbprint = $certificate.Thumbprint }
    New-WSManInstance -ResourceURI $resource -SelectorSet $selector -ValueSet $values | Out-Null
} else {
    if ($https.Count -ne 1 -or $https[0].Address -ne '*' -or $https[0].Port -ne '5986' -or
        $https[0].Enabled -ne 'true') {
        throw 'Review the existing WinRM HTTPS listeners before applying this configuration.'
    }
    $activeThumbprint = $https[0].CertificateThumbprint
    $explicitAdoption = $AdoptExistingThumbprint -and $activeThumbprint -eq $AdoptExistingThumbprint
    if ($https[0].Hostname -ne $fqdn -and -not $explicitAdoption) {
        throw 'The existing WinRM HTTPS listener hostname requires explicit adoption.'
    }
    if ($activeThumbprint -ne $certificate.Thumbprint -or $https[0].Hostname -ne $fqdn) {
        if ($activeThumbprint -ne $lastThumbprint -and -not $explicitAdoption) {
            throw 'An existing WinRM HTTPS listener is managed outside this policy.'
        }
        Set-WSManInstance -ResourceURI $resource -SelectorSet $selector `
            -ValueSet @{ Hostname = $fqdn; CertificateThumbprint = $certificate.Thumbprint } | Out-Null
    }
}

$active = Get-WSManInstance -ResourceURI $resource -SelectorSet $selector
if ($active.Port -ne '5986' -or $active.Hostname -ne $fqdn -or $active.CertificateThumbprint -ne $certificate.Thumbprint) {
    throw 'The WinRM HTTPS listener did not adopt the expected port, hostname and thumbprint.'
}
if ($lastThumbprint -ne $certificate.Thumbprint) {
    if (-not (Test-Path -LiteralPath $statePath)) {
        New-Item -Path $statePath -Force | Out-Null
    }
    New-ItemProperty -LiteralPath $statePath -Name CertificateThumbprint -PropertyType String `
        -Value $certificate.Thumbprint -Force | Out-Null
}
