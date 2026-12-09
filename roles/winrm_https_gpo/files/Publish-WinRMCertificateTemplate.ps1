[CmdletBinding(SupportsShouldProcess)]
param([Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$Name)

$ErrorActionPreference = 'Stop'
Import-Module ADCSAdministration
$Ansible.Changed = $Name -notin @(Get-CATemplate | ForEach-Object Name)
if ($Ansible.Changed -and $PSCmdlet.ShouldProcess($Name, 'Publish certificate template on the local CA')) {
    Add-CATemplate -Name $Name -Force
    if ($Name -notin @(Get-CATemplate | ForEach-Object Name)) {
        throw "The issuing CA did not report '$Name' as published. Check AD replication."
    }
}
$Ansible.Result = @{ Template = $Name; CAHost = $env:COMPUTERNAME }
