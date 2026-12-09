#Requires -Version 5.1
#Requires -RunAsAdministrator
#Requires -Modules ActiveDirectory, GroupPolicy, NetSecurity
<#
.SYNOPSIS
Creates or updates an unlinked WinRM HTTPS computer GPO.
.DESCRIPTION
Run in 64-bit Windows PowerShell with RSAT and rights to edit AD and SYSVOL.
The GPO enables computer autoenrollment and allows TCP 5986 in the Domain profile.
The scheduled task uses RemoteSigned for its own PowerShell process. Group
Policy takes precedence. If Group Policy requires AllSigned, sign the SYSVOL
client script before linking the GPO.
If unlinked after a pilot, remove the local HTTPS listener separately.
.PARAMETER Domain
Target AD DNS domain. Defaults to the domain of the computer running this script.
.PARAMETER GpoName
Display name for creation or update. Defaults to WinRM HTTPS.
.PARAMETER GpoId
Selects an existing GPO managed by this installer by GUID.
.PARAMETER CertificateTemplate
Optional AD CS template short name (CN, version 2 or later). By default the task
uses the eligible trusted certificate with the latest expiry. Certificates must
have a private key, Server Authentication, and the computer FQDN in the DNS SAN.
Autoenrollment uses published templates for which the computer has enrollment rights.
.PARAMETER RemoteAddress
Windows Firewall source addresses, e.g. IPs, CIDRs or LocalSubnet. Defaults to Any.
.EXAMPLE
.\Set-WinRMHttpsGpo.ps1 -GpoName 'WinRM HTTPS' -RemoteAddress LocalSubnet
.NOTES
Example Ansible task (ansible.windows 3.1+, one Windows host per domain):
    - name: Prepare the unlinked WinRM HTTPS GPO
      ansible.windows.win_powershell:
        path: Set-WinRMHttpsGpo.ps1
        parameters:
          Domain: "{{ winrm_gpo_domain }}"
          GpoName: "{{ winrm_gpo_name }}"
          RemoteAddress: "{{ winrm_gpo_remote_addresses | default(['Any']) }}"
      run_once: true
#>
[CmdletBinding(SupportsShouldProcess, DefaultParameterSetName = 'Name')]
param(
    [ValidateNotNullOrEmpty()]
    [string]$Domain,
    [Parameter(ParameterSetName = 'Name')]
    [ValidatePattern('^[^\\]+$')]
    [string]$GpoName = 'WinRM HTTPS',
    [Parameter(Mandatory, ParameterSetName = 'Id')]
    [guid]$GpoId,
    [AllowEmptyString()]
    [ValidatePattern('^([A-Za-z0-9][A-Za-z0-9_-]*)?$')]
    [string]$CertificateTemplate = '',
    [ValidateNotNullOrEmpty()]
    [string[]]$RemoteAddress = @('Any')
)

$ErrorActionPreference = 'Stop'
$ansibleContext = Get-Variable -Name Ansible -ValueOnly -ErrorAction SilentlyContinue
if ($null -ne $ansibleContext) {
    $ansibleContext.Changed = $false
}

function Get-ComparableAddress([string]$Address) {
    $ip, $mask = $Address.Trim() -split '/', 2
    $parsedIp = $null
    if (-not [ipaddress]::TryParse($ip, [ref]$parsedIp)) {
        return $Address.Trim().ToLowerInvariant()
    }
    if ($mask -match '^\d+\.\d+\.\d+\.\d+$') {
        $bits = [ipaddress]::Parse($mask).GetAddressBytes() | ForEach-Object { [Convert]::ToString($_, 2).PadLeft(8, '0') }
        $mask = (($bits -join '') -replace '0', '').Length
    }
    if ($null -ne $mask) {
        return "$parsedIp/$mask"
    }
    return $parsedIp.ToString()
}

$remoteAddresses = @($RemoteAddress.Trim() | Sort-Object -Unique)
if ($remoteAddresses -contains '' -or ($remoteAddresses -contains 'Any' -and $remoteAddresses.Count -ne 1)) {
    throw 'Specify Any by itself, or list one or more firewall source addresses.'
}

$adDomain = if ($Domain) { Get-ADDomain -Identity $Domain } else { Get-ADDomain -Current LocalComputer }
$domainName = $adDomain.DNSRoot
$dc = $adDomain.PDCEmulator
$gpTarget = @{ Domain = $domainName; Server = $dc }
$managedDescription = 'Managed by Set-WinRMHttpsGpo.ps1.'
$linked = $false
$linkXPath = '/*[local-name()="GPO"]/*[local-name()="LinksTo"]'
if ($PSCmdlet.ParameterSetName -eq 'Id') {
    $gpo = Get-GPO -Guid $GpoId @gpTarget
    $GpoName = $gpo.DisplayName
} else {
    $matchingGpos = @(Get-GPO -All @gpTarget | Where-Object DisplayName -eq $GpoName)
    if ($matchingGpos.Count -gt 1) {
        throw "Multiple GPOs have the name '$GpoName'. Specify -GpoId."
    }
    $gpo = $matchingGpos | Select-Object -First 1
}
if ($gpo) {
    if ($gpo.Description -ne $managedDescription) {
        throw "The GPO '$GpoName' was created outside this installer. Choose a new GPO name."
    }
    [xml]$report = Get-GPOReport -Guid $gpo.Id @gpTarget -ReportType Xml
    $linked = $null -ne $report.SelectSingleNode($linkXPath)
}

$caFilter = '(objectClass=pKIEnrollmentService)'
if ($CertificateTemplate) {
    $caFilter = "(&$caFilter(certificateTemplates=$CertificateTemplate))"
}
$configDn = (Get-ADRootDSE -Server $dc).configurationNamingContext
$cas = @(Get-ADObject -Server $dc -SearchBase "CN=Services,$configDn" -LDAPFilter $caFilter)
if (-not $cas -and $CertificateTemplate) {
    throw "Template '$CertificateTemplate' is not published by an Enterprise CA visible in AD."
} elseif (-not $cas) {
    Write-Warning 'No Enterprise CA is visible in AD. Autoenrollment requires a CA and an eligible published template.'
}

# This payload runs only on computers to which the GPO is subsequently linked.
$clientScript = @'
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
'@

$created = $false
if (-not $gpo) {
    if ($null -ne $ansibleContext) { $ansibleContext.Changed = $true }
    if (-not $PSCmdlet.ShouldProcess("$domainName / $GpoName", 'Create unlinked GPO')) { return }
    $gpo = New-GPO -Name $GpoName @gpTarget -Comment $managedDescription
    $created = $true
}

$id = $gpo.Id.ToString('B').ToUpperInvariant()
try {
    $scriptName = 'Sync-WinRMHttpsListener.ps1'
    $taskName = 'WinRM HTTPS Certificate'
    $ruleName = 'WinRM-HTTPS-In'
    $statePath = 'HKLM:\SOFTWARE\WinRMHttpsGpo'
    $gpoDn = "CN=$id,CN=Policies,CN=System,$($adDomain.DistinguishedName)"
    $gpoPath = "\\$dc\SYSVOL\$domainName\Policies\$id"
    $machinePath = Join-Path $gpoPath 'Machine'
    $sourceScript = "\\$domainName\SYSVOL\$domainName\Policies\$id\Machine\Scripts\$scriptName"
    $localScript = "%SystemRoot%\System32\$scriptName"
    $workerPath = Join-Path $machinePath "Scripts\$scriptName"
    $filesPath = Join-Path $machinePath 'Preferences\Files\Files.xml'
    $tasksPath = Join-Path $machinePath 'Preferences\ScheduledTasks\ScheduledTasks.xml'

    $fileId = [guid]::NewGuid().ToString('B').ToUpperInvariant()
    $taskId = [guid]::NewGuid().ToString('B').ToUpperInvariant()
    $fileChanged = $taskChanged = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $start = (Get-Date).Date.AddHours(3).ToString('s')
    $existingFilesXml = if (Test-Path -LiteralPath $filesPath) { [IO.File]::ReadAllText($filesPath) }
    $existingTasksXml = if (Test-Path -LiteralPath $tasksPath) { [IO.File]::ReadAllText($tasksPath) }
    if ($existingFilesXml) {
        $file = ([xml]$existingFilesXml).Files.File
        if (@($file).Count -ne 1 -or $file.name -ne $scriptName) {
            throw 'Unexpected entries in the GPO Files preferences.'
        }
        $fileId = $file.uid
        $fileChanged = $file.changed
    }
    if ($existingTasksXml) {
        $task = ([xml]$existingTasksXml).ScheduledTasks.TaskV2
        if (@($task).Count -ne 1 -or $task.name -ne $taskName) {
            throw 'Unexpected entries in the GPO Scheduled Tasks preferences.'
        }
        $taskId = $task.uid
        $taskChanged = $task.changed
        $start = $task.Properties.Task.Triggers.CalendarTrigger.StartBoundary
    }
    $filesXml = @"
<?xml version="1.0" encoding="utf-8"?>
<Files clsid="{215B2E53-57CE-475c-80FE-9EEC14635851}">
  <File clsid="{50BE44C8-567A-4ed1-B1D0-9234FE1F38AF}" name="$scriptName" status="$scriptName"
        image="1" changed="$fileChanged" uid="$fileId" userContext="0" removePolicy="1">
    <Properties action="R" fromPath="$sourceScript" targetPath="$localScript" archive="1" hidden="0" suppress="0" />
  </File>
</Files>
"@
    $tasksXml = @"
<?xml version="1.0" encoding="utf-8"?>
<ScheduledTasks clsid="{CC63F200-7309-4ba0-B154-A71CD118DBCC}">
  <TaskV2 clsid="{D8896631-B747-47a7-84A6-C155337F3BC8}" name="$taskName" image="1"
          changed="$taskChanged" uid="$taskId" userContext="0" removePolicy="1">
    <Properties action="R" name="$taskName" runAs="NT AUTHORITY\SYSTEM" logonType="Service Account">
      <Task version="1.2">
        <RegistrationInfo><Description>Binds the current server certificate to WinRM HTTPS.</Description></RegistrationInfo>
        <Principals>
          <Principal id="Author"><UserId>S-1-5-18</UserId><RunLevel>HighestAvailable</RunLevel></Principal>
        </Principals>
        <Settings>
          <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
          <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
          <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
          <StartWhenAvailable>true</StartWhenAvailable>
          <ExecutionTimeLimit>PT5M</ExecutionTimeLimit>
          <RestartOnFailure><Interval>PT10M</Interval><Count>3</Count></RestartOnFailure>
        </Settings>
        <Triggers>
          <!-- The GPMC HTML renderer only recognizes a fixed set of duration values. -->
          <BootTrigger><Enabled>true</Enabled><Delay>PT1M</Delay></BootTrigger>
          <CalendarTrigger>
            <StartBoundary>$start</StartBoundary><Enabled>true</Enabled>
            <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
          </CalendarTrigger>
        </Triggers>
        <Actions Context="Author">
          <Exec>
            <Command>%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe</Command>
            <Arguments>-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File &quot;$localScript&quot;</Arguments>
          </Exec>
        </Actions>
      </Task>
    </Properties>
  </TaskV2>
</ScheduledTasks>
"@


    $filesExtension = '[{7150F9BF-48AD-4DA4-A49C-29EF4A8369BA}{3BAE7E51-E3F4-41D0-853D-9BB9FD47605F}]'
    $tasksExtension = '[{AADCED64-746C-4633-A97C-D61349046527}{CAB54552-DEEA-4691-817E-ED4A4D1AFC72}]'
    $adGpo = Get-ADObject -Identity $gpoDn -Server $dc -Properties gPCMachineExtensionNames
    $registered = $adGpo.gPCMachineExtensionNames
    $extensionList = @($registered -split '(?<=\])(?=\[)' | Where-Object { $_ })
    $extensionList = ($extensionList + $filesExtension + $tasksExtension | Sort-Object -Unique) -join ''
    $extensionsChanged = $registered -ne $extensionList

    $existingWorker = if (Test-Path -LiteralPath $workerPath) { [IO.File]::ReadAllText($workerPath) }
    # Keep an existing Authenticode signature when the underlying script is unchanged.
    $existingPayload = ($existingWorker -replace '(?ms)^# SIG # Begin signature block\r?\n.*?\r?\n# SIG # End signature block\s*\z', '') -replace '\r\n', "\n"
    $artifacts = @(
        @{ Path = $workerPath; Content = $clientScript; Existing = $existingPayload }
        @{ Path = $filesPath; Content = $filesXml; Existing = $existingFilesXml }
        @{ Path = $tasksPath; Content = $tasksXml; Existing = $existingTasksXml }
    )
    $changedArtifacts = @($artifacts | Where-Object {
        ($_.Content -replace '\r\n', "\n").TrimEnd() -cne (([string]$_.Existing -replace '\r\n', "\n").TrimEnd())
    })

    $autoenrollment = 'HKLM\SOFTWARE\Policies\Microsoft\Cryptography\AutoEnrollment'
    $policyKey = 'HKLM\SOFTWARE\Policies\WinRMHttpsGpo'
    $registryTarget = @{ Guid = $gpo.Id; Domain = $domainName; Server = $dc }
    $existingAutoenrollment = Get-GPRegistryValue @registryTarget -Key $autoenrollment -ValueName AEPolicy -ErrorAction SilentlyContinue
    $existingSettings = Get-GPRegistryValue @registryTarget -Key $policyKey -ValueName Settings -ErrorAction SilentlyContinue
    $settings = [ordered]@{
        Domain = $domainName
        CertificateTemplate = $CertificateTemplate
        ListenerStatePath = $statePath
    } | ConvertTo-Json -Compress

    $policyStore = "$domainName\$GpoName"
    $firewall = Open-NetGPO -PolicyStore $policyStore -DomainController $dc
    $readTarget = if ((Get-Command Get-NetFirewallRule).Parameters.ContainsKey('GPOSession')) {
        @{ GPOSession = $firewall }
    } else {
        @{ PolicyStore = $policyStore }
    }
    $rule = Get-NetFirewallRule @readTarget | Where-Object Name -eq $ruleName
    $displayName = 'WinRM HTTPS'
    $ruleParameters = @{
        Name = $ruleName
        Profile = 'Domain'
        Enabled = 'True'
        Direction = 'Inbound'
        Action = 'Allow'
        Protocol = 'TCP'
        LocalPort = 5986
        RemoteAddress = $remoteAddresses
    }
    $firewallChanged = -not $rule
    if ($rule) {
        $addressFilter = Get-NetFirewallAddressFilter @readTarget -AssociatedNetFirewallRule $rule
        $portFilter = Get-NetFirewallPortFilter @readTarget -AssociatedNetFirewallRule $rule
        $actualAddresses = @($addressFilter.RemoteAddress | ForEach-Object { Get-ComparableAddress $_ } | Sort-Object -Unique)
        $desiredAddresses = @($remoteAddresses | ForEach-Object { Get-ComparableAddress $_ } | Sort-Object -Unique)
        $firewallChanged = ($actualAddresses -join ',') -ne ($desiredAddresses -join ',') -or
            ($portFilter.LocalPort -join ',') -ne '5986' -or $portFilter.Protocol -notin 'TCP', '6' -or
            $rule.Profile -ne 'Domain' -or $rule.Enabled -ne 'True' -or $rule.Action -ne 'Allow' -or
            $rule.Direction -ne 'Inbound' -or $rule.DisplayName -ne $displayName
    }

    $autoenrollmentChanged = $existingAutoenrollment.Value -ne 7
    $settingsChanged = $existingSettings.Value -cne $settings
    $changed = $created -or $firewallChanged -or $extensionsChanged -or
        $changedArtifacts.Count -gt 0 -or $autoenrollmentChanged -or $settingsChanged
    if ($null -ne $ansibleContext) { $ansibleContext.Changed = $changed }

    if ($changed) {
        if (-not $created) {
            [xml]$currentReport = Get-GPOReport -Guid $gpo.Id @gpTarget -ReportType Xml
            if ($linked -or $currentReport.SelectSingleNode($linkXPath)) {
                throw "The linked GPO '$GpoName' differs from the requested WinRM settings. Stage the change in an unlinked GPO."
            }
        }
        if (-not $created -and -not $PSCmdlet.ShouldProcess("$domainName / $GpoName ($id)", 'Update unlinked GPO')) { return }
        if ($firewallChanged) {
            if (-not $rule) {
                New-NetFirewallRule @ruleParameters -GPOSession $firewall -DisplayName $displayName | Out-Null
                Save-NetGPO -GPOSession $firewall
            } elseif ((Get-Command Set-NetFirewallRule).Parameters.ContainsKey('GPOSession')) {
                Set-NetFirewallRule @ruleParameters -GPOSession $firewall -NewDisplayName $displayName | Out-Null
                Save-NetGPO -GPOSession $firewall
            } else {
                # Some NetSecurity versions only support PolicyStore for edits.
                $firewallKey = 'HKLM\SOFTWARE\Policies\Microsoft\WindowsFirewall\FirewallRules'
                $previousRule = Get-GPRegistryValue @registryTarget -Key $firewallKey -ValueName $ruleName -ErrorAction SilentlyContinue
                Set-NetFirewallRule @ruleParameters -PolicyStore $policyStore -NewDisplayName $displayName | Out-Null
                $savedRule = Get-GPRegistryValue @registryTarget -Key $firewallKey -ValueName $ruleName
                if ($savedRule.Value -eq $previousRule.Value) {
                    throw 'The updated firewall rule is not visible on the PDC. Retry after AD and SYSVOL replication.'
                }
            }
        }

        $utf8 = New-Object System.Text.UTF8Encoding($false)
        foreach ($artifact in $changedArtifacts) {
            $folder = Split-Path -Path $artifact.Path -Parent
            New-Item -Path $folder -ItemType Directory -Force | Out-Null
            [IO.File]::WriteAllText($artifact.Path, $artifact.Content, $utf8)
        }
        if ($extensionsChanged) {
            # Save-NetGPO can add its own registry extension. Keep the current list.
            $adGpo = Get-ADObject -Identity $gpoDn -Server $dc -Properties gPCMachineExtensionNames
            $registered = @($adGpo.gPCMachineExtensionNames -split '(?<=\])(?=\[)' | Where-Object { $_ })
            $extensionList = ($registered + $filesExtension + $tasksExtension | Sort-Object -Unique) -join ''
            Set-ADObject -Identity $gpoDn -Server $dc -Replace @{ gPCMachineExtensionNames = $extensionList }
        }
        if ($autoenrollmentChanged) {
            Set-GPRegistryValue @registryTarget -Key $autoenrollment -ValueName AEPolicy -Type DWord -Value 7 | Out-Null
        }
        if ($settingsChanged -or $changedArtifacts.Count -gt 0 -or $extensionsChanged) {
            # The registry cmdlet also advances the versions after writing GPP files.
            Set-GPRegistryValue @registryTarget -Key $policyKey -ValueName Settings -Type String -Value $settings | Out-Null
        }
    }

    $adGpo = Get-ADObject -Identity $gpoDn -Server $dc -Properties gPCMachineExtensionNames, versionNumber
    $gptVersion = Select-String -LiteralPath (Join-Path $gpoPath 'GPT.INI') -Pattern '^Version=(\d+)\s*$'
    if (-not $gptVersion -or -not ([string]$adGpo.gPCMachineExtensionNames).Contains($filesExtension) -or
        -not ([string]$adGpo.gPCMachineExtensionNames).Contains($tasksExtension) -or
        $adGpo.versionNumber -ne [int]$gptVersion.Matches[0].Groups[1].Value) {
        throw 'GPO extensions or versions in AD and SYSVOL do not match.'
    }
    $setting = Get-GPRegistryValue @registryTarget -Key $autoenrollment -ValueName AEPolicy
    if ($setting.Value -ne 7) { throw 'Computer certificate autoenrollment did not read back as enabled.' }
    $setting = Get-GPRegistryValue @registryTarget -Key $policyKey -ValueName Settings
    if ($setting.Value -cne $settings) { throw 'The client configuration did not read back as expected.' }
    [xml]$report = Get-GPOReport -Guid $gpo.Id @gpTarget -ReportType Xml
    $linked = $null -ne $report.SelectSingleNode($linkXPath)
    try {
        Get-GPOReport -Guid $gpo.Id @gpTarget -ReportType Html -ErrorAction Stop | Out-Null
    } catch {
        throw "The HTML report for '$GpoName' could not be generated on domain controller '$dc'. $($_.Exception.Message)"
    }
    [pscustomobject]@{
        GPO = $GpoName
        ID = $gpo.Id
        Domain = $domainName
        Linked = $linked
        HtmlReportVerified = $true
        Changed = $changed
        CertificateTemplate = $CertificateTemplate
        EnterpriseCA = @($cas | ForEach-Object Name)
        Task = $taskName
        ClientScript = $sourceScript
        RemoteAddress = $remoteAddresses
    }
} catch {
    Write-Warning "Check the contents of '$GpoName' ($id) in GPMC before linking it."
    throw
}
