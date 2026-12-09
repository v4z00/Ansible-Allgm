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
    Add-CATemplate -Name $Name -Force
    $after = @(Get-CATemplate | ForEach-Object Name)
    if ($Name -notin $after -or ($before | Where-Object { $_ -notin $after })) {
        throw 'The issuing CA did not report the expected template list after publication.'
    }
}
$Ansible.Result = @{ Template = $Name; CAHost = $env:COMPUTERNAME }
