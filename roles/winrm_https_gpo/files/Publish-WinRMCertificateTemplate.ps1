[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Domain,
    [Parameter(Mandatory)][ValidatePattern('^[A-Za-z0-9][A-Za-z0-9_-]*$')][string]$Name
)

$ErrorActionPreference = 'Stop'
$certutil = (Get-Command certutil.exe -CommandType Application).Source
if ((Get-Service -Name CertSvc).Status -ne 'Running') { throw 'The configured issuing CA service is not running.' }
$context = [DirectoryServices.ActiveDirectory.DirectoryContext]::new('Domain', $Domain)
$dc = [DirectoryServices.ActiveDirectory.Domain]::GetDomain($context).PdcRoleOwner.Name
$configuration = ([ADSI]"LDAP://$dc/RootDSE").configurationNamingContext[0]
$localDns = "$env:COMPUTERNAME.$([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().DomainName)"
if ($localDns -notmatch '^[A-Za-z0-9.-]+$') { throw 'Cannot identify the local CA by its DNS name.' }
$root = [ADSI]"LDAP://$dc/CN=Enrollment Services,CN=Public Key Services,CN=Services,$configuration"
$searcher = [DirectoryServices.DirectorySearcher]::new($root, "(&(objectClass=pKIEnrollmentService)(dNSHostName=$localDns))")
try {
    $results = $searcher.FindAll()
    try {
        if ($results.Count -ne 1) { throw 'Expected exactly one enterprise CA on the configured issuing host.' }
        $entry = $results[0].GetDirectoryEntry()
    } finally { $results.Dispose() }
} finally { $searcher.Dispose(); $root.Dispose() }

try {
    $config = "$localDns\$($entry.Properties['cn'].Value)"
    $before = @($entry.Properties['certificateTemplates'])
    $Ansible.Changed = $Name -notin $before
    if ($Ansible.Changed -and $PSCmdlet.ShouldProcess($config, "Publish certificate template '$Name'")) {
        $output = & $certutil -config $config -SetCATemplates "+$Name" 2>&1
        if ($LASTEXITCODE -ne 0) { throw "certutil could not publish '$Name': $($output -join ' ')" }
        $after = @()
        for ($i = 0; $i -lt 6; $i++) {
            $entry.RefreshCache(@('certificateTemplates'))
            $after = @($entry.Properties['certificateTemplates'])
            if ($Name -in $after) { break }
            Start-Sleep -Seconds 3
        }
        if ($Name -notin $after -or ($before | Where-Object { $_ -notin $after })) {
            throw 'The CA publication did not preserve the previous templates and add the requested template. Check AD replication.'
        }
    }
    $Ansible.Result = @{ Template = $Name; CAHost = $localDns }
} finally { $entry.Dispose() }
