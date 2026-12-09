[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Domain,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$Name
)

$ErrorActionPreference = 'Stop'
$Ansible.Changed = $false
$ad = Get-ADDomain -Identity $Domain
$dc = $ad.PDCEmulator
$pki = 'CN=Public Key Services,CN=Services,' + (Get-ADRootDSE -Server $dc).configurationNamingContext
$templates = "CN=Certificate Templates,$pki"
$oidRoot = "CN=OID,$pki"
$templateDn = "CN=$Name,$templates"
$oidName = "$Name-Template-OID"
$marker = 'Managed by Ansible WinRM HTTPS certificate provisioning.'
$serverAuth = '1.3.6.1.5.5.7.3.1'

# Identify Domain Computers and Domain Controllers independently of locale.
$readSid = [Security.Principal.SecurityIdentifier]::new('S-1-5-11')
$sids = @("$($ad.DomainSID.Value)-515", "$($ad.DomainSID.Value)-516")

$templateFields = @{
    description = $marker
    displayName = $Name
    flags = 0x260 # Machine, autoenrollment, include template identity.
    revision = 100
    'msPKI-Enrollment-Flag' = 0x20
    'msPKI-Certificate-Name-Flag' = 0x18000000 # DNS subject and SAN from AD.
    'msPKI-Private-Key-Flag' = 0 # Non-exportable legacy RSA key, no archival.
    'msPKI-Minimal-Key-Size' = 2048
    'msPKI-RA-Signature' = 0
    'msPKI-Template-Schema-Version' = 2
    'msPKI-Template-Minor-Revision' = 0
    'msPKI-Certificate-Application-Policy' = $serverAuth
    pKIExtendedKeyUsage = $serverAuth
    pKICriticalExtensions = '2.5.29.15'
    pKIDefaultCSPs = '1,Microsoft RSA SChannel Cryptographic Provider'
    pKIDefaultKeySpec = 1
    pKIKeyUsage = [byte[]]@(0xa0, 0x00)
    pKIMaxIssuingDepth = 0
    pKIExpirationPeriod = [BitConverter]::GetBytes(-([TimeSpan]::FromDays(365)).Ticks)
    pKIOverlapPeriod = [BitConverter]::GetBytes(-([TimeSpan]::FromDays(42)).Ticks)
}

$template = Get-ADObject -Server $dc -SearchBase $templates -SearchScope OneLevel -Filter "Name -eq '$Name'" `
    -Properties (@($templateFields.Keys) + 'msPKI-Cert-Template-OID')
if ($template) {
    foreach ($key in $templateFields.Keys) {
        if ((@($template.$key) -join ',') -cne (@($templateFields[$key]) -join ',')) {
            throw "Certificate template '$Name' has different settings ($key). Use a new template name."
        }
    }
} else {
    $Ansible.Changed = $true
    if (-not $PSCmdlet.ShouldProcess("$Domain / $Name", 'Create WinRM certificate template and scoped enrollment ACL')) { return }
    $oid = Get-ADObject -Server $dc -SearchBase $oidRoot -SearchScope OneLevel -Filter "Name -eq '$oidName'" `
        -Properties description, 'msPKI-Cert-Template-OID'
    if ($oid -and $oid.description -ne $marker) { throw 'The certificate template OID name is already in use.' }
    if (-not $oid) {
        $prefix = (Get-ADObject -Server $dc -Identity $oidRoot -Properties 'msPKI-Cert-Template-OID').'msPKI-Cert-Template-OID'
        if ($prefix -notmatch '^\d+(\.\d+)+$') { throw 'The AD forest certificate OID prefix is missing.' }
        $oidValue = "$prefix.$(Get-Random -Minimum 10000000 -Maximum 99999999).$(Get-Random -Minimum 10000000 -Maximum 99999999)"
        $oid = New-ADObject -Server $dc -Path $oidRoot -Name $oidName -Type msPKI-Enterprise-Oid -PassThru `
            -OtherAttributes @{ description = $marker; displayName = $Name; flags = 1; 'msPKI-Cert-Template-OID' = $oidValue }
        $oid = Get-ADObject -Server $dc -Identity $oid -Properties 'msPKI-Cert-Template-OID'
    }
    $templateFields['msPKI-Cert-Template-OID'] = $oid.'msPKI-Cert-Template-OID'
    if ($templateFields['msPKI-Cert-Template-OID'] -notmatch '^\d+(\.\d+)+$') { throw 'Invalid certificate template OID.' }
    New-ADObject -Server $dc -Path $templates -Name $Name -Type pKICertificateTemplate -OtherAttributes $templateFields
}

$enroll = [guid]'0e10c968-78fb-11d2-90d4-00c04f79dc55'
$autoEnroll = [guid]'a05b8cc2-17bc-4802-a710-e7c15ab866a2'
$entry = [ADSI]"LDAP://$dc/$templateDn"
$acl = $entry.ObjectSecurity
$rules = @($acl.GetAccessRules($true, $true, [Security.Principal.SecurityIdentifier]))
$requested = @(foreach ($sid in $sids) { foreach ($right in @($enroll, $autoEnroll)) { "$sid/$right" } })
$configured = @($rules | Where-Object { $_.ObjectType -in $enroll, $autoEnroll })
if ($configured | Where-Object { $_.IsInherited -or $_.AccessControlType -ne 'Allow' }) {
    throw 'The certificate template has inherited or deny enrollment permissions. Review its ACL before publishing.'
}
$current = @($configured | ForEach-Object { "$($_.IdentityReference.Value)/$($_.ObjectType)" })
$hasRead = @($rules | Where-Object {
    $_.IdentityReference.Value -eq $readSid.Value -and $_.AccessControlType -eq 'Allow' -and
    ($_.ActiveDirectoryRights -band [DirectoryServices.ActiveDirectoryRights]::GenericRead) -eq [DirectoryServices.ActiveDirectoryRights]::GenericRead
}).Count -gt 0
if (-not $hasRead -or (($current | Sort-Object) -join ',') -cne (($requested | Sort-Object) -join ',')) {
    $Ansible.Changed = $true
    if ($PSCmdlet.ShouldProcess("$Domain / $Name", 'Set scoped certificate enrollment permissions')) {
        if (-not $hasRead) {
            $acl.AddAccessRule([DirectoryServices.ActiveDirectoryAccessRule]::new($readSid, 'GenericRead', 'Allow'))
        }
        foreach ($rule in $configured) { $acl.RemoveAccessRuleSpecific($rule) }
        foreach ($sid in $sids) {
            $principal = [Security.Principal.SecurityIdentifier]::new($sid)
            foreach ($right in @($enroll, $autoEnroll)) {
                $acl.AddAccessRule([DirectoryServices.ActiveDirectoryAccessRule]::new($principal, 'ExtendedRight', 'Allow', $right))
            }
        }
        $entry.ObjectSecurity = $acl
        $entry.CommitChanges()
    }
}
$Ansible.Result = @{ Template = $Name; EnrollmentPrincipals = $sids.Count }
