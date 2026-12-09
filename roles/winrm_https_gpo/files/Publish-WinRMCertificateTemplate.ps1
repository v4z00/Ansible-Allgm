[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Domain,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$Name
)

$ErrorActionPreference = 'Stop'
$Ansible.Changed = $false
if (([DirectoryServices.ActiveDirectory.Domain]::GetComputerDomain()).Name -ne $Domain) {
    throw 'The issuing CA host belongs to a different domain.'
}
if ((Get-Service -Name CertSvc).Status -ne 'Running') { throw 'The configured issuing CA service is not running.' }
Import-Module ADCSAdministration
$before = @(Get-CATemplate | ForEach-Object Name)
$Ansible.Changed = $Name -notin $before
if ($Ansible.Changed -and $PSCmdlet.ShouldProcess($env:COMPUTERNAME, "Publish certificate template '$Name'")) {
    $configuration = 'HKLM:\SYSTEM\CurrentControlSet\Services\CertSvc\Configuration'
    $caName = (Get-ItemProperty -LiteralPath $configuration -Name Active).Active
    if (-not $caName) { throw 'The local CA has no active configuration.' }
    $certutil = Join-Path $env:SystemRoot 'System32\certutil.exe'
    $templatePrefix = '^' + [regex]::Escape($Name) + ':'
    for ($attempt = 0; $attempt -lt 7; $attempt++) {
        if ($attempt -gt 0) { Start-Sleep -Seconds 5 }
        $lookup = & $certutil -ADTemplate -mt $Name
        if ($LASTEXITCODE -eq 0 -and ($lookup | Where-Object { $_ -match $templatePrefix })) { break }
    }
    if ($attempt -eq 7) {
        throw "The issuing CA cannot see machine template '$Name'. Verify AD replication and retry."
    }
    # The additive operation targets only the active CA on this machine.
    $publication = & $certutil -config "$env:COMPUTERNAME\$caName" -SetCATemplates "+$Name"
    if ($LASTEXITCODE -ne 0) { throw "Certificate template publication failed: $($publication -join ' ')" }
    $after = @(Get-CATemplate | ForEach-Object Name)
    if ($Name -notin $after -or ($before | Where-Object { $_ -notin $after })) {
        throw 'The issuing CA did not report the expected template list after publication.'
    }
}
$Ansible.Result = @{ Template = $Name; CAHost = $env:COMPUTERNAME }
