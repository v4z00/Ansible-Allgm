[CmdletBinding(SupportsShouldProcess)]
param(
    [bool] $UpdateSchema,
    [bool] $ApplyDelegation,
    [string[]] $OrganizationalUnits = @(),
    [string] $ReaderGroup = '',
    [string] $ReaderGroupOu = '',
    [string] $ResetGroup = ''
)

$ErrorActionPreference = 'Stop'
$Ansible.Changed = $false
Import-Module ActiveDirectory
Import-Module LAPS

$computer = Get-CimInstance -ClassName Win32_ComputerSystem
if ($computer.DomainRole -notin 4, 5) {
    throw 'Select a Windows domain controller.'
}
$server = $computer.DNSHostName + '.' + $computer.Domain
$dc = Get-ADDomainController -Identity $server -Server $server
$domain = Get-ADDomain -Server $server
$root = Get-ADRootDSE -Server $server
$forest = Get-ADForest -Server $server
$schemaAttributes = @(
    'msLAPS-PasswordExpirationTime', 'msLAPS-Password', 'msLAPS-EncryptedPassword',
    'msLAPS-EncryptedPasswordHistory', 'msLAPS-EncryptedDSRMPassword',
    'msLAPS-EncryptedDSRMPasswordHistory'
)
$missing = @(
    foreach ($attribute in $schemaAttributes) {
        if (-not (Get-ADObject -SearchBase $root.schemaNamingContext -SearchScope OneLevel -Server $server -LDAPFilter "(lDAPDisplayName=$attribute)")) {
            $attribute
        }
    }
)

$Ansible.Result = [ordered]@{
    mode = 'inspect'
    domain_mode = [string] $domain.DomainMode
    encrypted_password_supported = [int] $domain.DomainMode -ge 7
    is_schema_master = $server -eq $forest.SchemaMaster
    writable_dc = -not $dc.IsReadOnly
    missing_schema_attributes = $missing
    reader_group_sid = $null
    organizational_units = @()
}

if ($UpdateSchema -and $ApplyDelegation) {
    throw 'Run schema preparation and OU delegation separately.'
}
if (($UpdateSchema -or $ApplyDelegation) -and $dc.IsReadOnly) {
    throw 'Select a writable domain controller.'
}
if ($UpdateSchema) {
    $Ansible.Result.mode = 'schema'
    if ($missing.Count -eq 0) { return }
    if (-not $Ansible.Result.is_schema_master) { throw 'Select the AD schema master.' }
    $Ansible.Changed = $true
    if (-not $Ansible.CheckMode -and $PSCmdlet.ShouldProcess($server, 'Extend the Windows LAPS schema')) {
        Update-LapsADSchema -Confirm:$false | Out-Null
        $Ansible.Result.mode = 'schema_updated'
    }
    return
}

$ous = @(
    foreach ($identity in $OrganizationalUnits) {
        Get-ADOrganizationalUnit -Identity $identity -Server $server
    }
)
$reader = $null
if ($ReaderGroup) {
    try {
        $reader = Get-ADGroup -Identity $ReaderGroup -Server $server
    } catch [Microsoft.ActiveDirectory.Management.ADIdentityNotFoundException] {
        if ($ApplyDelegation -and -not $ReaderGroupOu) { throw }
    }
}
if ($reader) { $Ansible.Result.reader_group_sid = $reader.SID.Value }
$reset = if ($ResetGroup) { Get-ADGroup -Identity $ResetGroup -Server $server }
foreach ($group in @($reader, $reset)) {
    if ($group -and $group.GroupCategory -ne 'Security') { throw 'Use security groups for LAPS access.' }
}

if ($ApplyDelegation) {
    if (-not $ReaderGroup -or $ous.Count -eq 0 -or $missing.Count -gt 0 -or -not $Ansible.Result.encrypted_password_supported) {
        throw 'Delegation requires a reader group, explicit OUs, a complete schema and support for encryption.'
    }
    $Ansible.Result.mode = 'preview_delegation'
    $Ansible.Result['reader_group_would_be_created'] = -not $reader
    if (-not $reader) {
        if ($ReaderGroup -notmatch '^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$') {
            throw 'Use a simple SAM account name for a new LAPS reader group.'
        }
        $groupOu = Get-ADOrganizationalUnit -Identity $ReaderGroupOu -Server $server
    }
    if (-not $Ansible.CheckMode -and $PSCmdlet.ShouldProcess($domain.DNSRoot, 'Delegate LAPS on the selected OUs')) {
        if (-not $reader) {
            $reader = New-ADGroup -Name $ReaderGroup -SamAccountName $ReaderGroup -GroupCategory Security -GroupScope Global -Path $groupOu.DistinguishedName -Server $server -PassThru
            $Ansible.Changed = $true
            $Ansible.Result.reader_group_sid = $reader.SID.Value
        }
        foreach ($ou in $ous) {
            $dn = $ou.DistinguishedName
            $before = (Get-ADOrganizationalUnit -Identity $dn -Server $server -Properties nTSecurityDescriptor).nTSecurityDescriptor.Sddl
            try {
                Set-LapsADComputerSelfPermission -Identity $dn -DomainController $server -Confirm:$false | Out-Null
                Set-LapsADReadPasswordPermission -Identity $dn -AllowedPrincipals $reader.SID.Value -DomainController $server -Confirm:$false | Out-Null
                if ($reset) {
                    Set-LapsADResetPasswordPermission -Identity $dn -AllowedPrincipals $reset.SID.Value -DomainController $server -Confirm:$false | Out-Null
                }
            } finally {
                $after = (Get-ADOrganizationalUnit -Identity $dn -Server $server -Properties nTSecurityDescriptor).nTSecurityDescriptor.Sddl
                $Ansible.Changed = $Ansible.Changed -or $before -cne $after
            }
        }
        $Ansible.Result.mode = 'delegation_reconciled'
    }
}

$Ansible.Result.organizational_units = @(
    foreach ($ou in $ous) {
        $dn = $ou.DistinguishedName
        $holders = if ($missing.Count -eq 0) {
            (Find-LapsADExtendedRights -Identity $dn -DomainController $server).ExtendedRightHolders
        }
        @{ distinguished_name = $dn; extended_right_holders = @($holders | Where-Object { $_ } | ForEach-Object { [string] $_ }) }
    }
)
