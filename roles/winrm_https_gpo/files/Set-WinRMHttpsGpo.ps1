#Requires -Version 5.1
#Requires -RunAsAdministrator
#Requires -Modules ActiveDirectory, GroupPolicy, NetSecurity
# Reconciles an owned GPO without changing links.
# The worker is signed and verified before it is written to the domain scripts directory.
[CmdletBinding(SupportsShouldProcess, DefaultParameterSetName = 'Name')]
param(
    [ValidateNotNullOrEmpty()]
    [string]$Domain,
    [ValidatePattern('^[^\\]+$')]
    [string]$GpoName = 'WinRM HTTPS',
    [Parameter(Mandatory, ParameterSetName = 'Id')]
    [guid]$GpoId,
    [AllowEmptyString()]
    [ValidatePattern('^([A-Za-z0-9][A-Za-z0-9_-]*)?$')]
    [string]$CertificateTemplate = '',
    [ValidateNotNullOrEmpty()]
    [string[]]$RemoteAddress = @('Any'),
    [Parameter(Mandatory)][string]$WorkerBase64,
    [Parameter(Mandatory)][ValidatePattern('^[0-9A-Fa-f]{40}$')][string]$WorkerSigner,
    [bool]$ManagedCertificateTemplate = $false,
    [string]$Receipts = '{}',
    [string]$PreviousReceipts = '{}',
    [string]$LegacyPrefix = 'WinRM HTTPS',
    [string]$OwnershipHelper,
    [string]$BackupCatalogHelper,
    [string]$BackupRoot = '',
    [ValidateRange(1, 1000)][int]$BackupKeep = 10
)

$ErrorActionPreference = 'Stop'
if ($OwnershipHelper) {
    . ([scriptblock]::Create($OwnershipHelper))
} else {
    . "$PSScriptRoot/../../windows_gpo/files/Resolve-GpoOwnership.ps1"
}
if ($BackupCatalogHelper) {
    . ([scriptblock]::Create($BackupCatalogHelper))
} elseif (-not (Get-Command Get-GpoBackupCatalog -ErrorAction SilentlyContinue)) {
    . "$PSScriptRoot/../../windows_gpo/files/Get-GpoBackupCatalog.ps1"
}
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
$profile = 'winrm-https'
$marker = '[Ansible-Allgm-Owner:winrm_https_gpo:' + $profile + ']'
$managedDescription = $marker + ' Managed by Set-WinRMHttpsGpo.ps1.'
$linked = $false
$linkXPath = '/*[local-name()="GPO"]/*[local-name()="LinksTo"]'
$owned = ($Receipts | ConvertFrom-Json).$domainName
$previous = ($PreviousReceipts | ConvertFrom-Json).$domainName
$expected = if ($PSCmdlet.ParameterSetName -eq 'Id') { $GpoId.ToString() }
$existing = @(Get-GPO -All @gpTarget)
$ownership = Resolve-GpoOwnership -Existing $existing -Name $GpoName -Marker $marker `
    -Prefix $LegacyPrefix -Receipt $owned.$profile -PreviousReceipt $previous.$profile -ExpectedId $expected `
    -RequirePreviousBinding
if ($ownership.error) {
    if ($null -ne $ansibleContext) { $ansibleContext.Result = @{ownership_error=$ownership.error} }
    throw $ownership.error
}
$gpo = $ownership.gpo
if ($gpo) {
    $GpoName = $gpo.DisplayName
    if (@($existing | Where-Object DisplayName -eq $GpoName).Count -ne 1) {
        throw 'The owned WinRM HTTPS GPO display name is ambiguous on the selected DC.'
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
if (-not $cas -and $CertificateTemplate -and -not ($WhatIfPreference -and $ManagedCertificateTemplate)) {
    throw "Template '$CertificateTemplate' is not published by an Enterprise CA visible in AD."
} elseif (-not $cas -and -not $CertificateTemplate) {
    Write-Warning 'No Enterprise CA is visible in AD. Autoenrollment requires a CA and an eligible published template.'
}

function Get-WorkerSource([string]$Text) {
    return (($Text.TrimStart([char]0xfeff) -replace '(?ms)^# SIG # Begin signature block\r?\n.*?\r?\n# SIG # End signature block\s*\z', '') -replace '\r\n', "\n").TrimEnd()
}

$workerBytes = [Convert]::FromBase64String($WorkerBase64)
$workerSource = Get-WorkerSource ([Text.Encoding]::UTF8.GetString($workerBytes))
$sha = [Security.Cryptography.SHA256]::Create()
try { $workerVersion = ([BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($workerSource)))).Replace('-', '').Substring(0, 16) }
finally { $sha.Dispose() }

if (-not $WhatIfPreference) {
    $probePath = Join-Path ([IO.Path]::GetTempPath()) ("WinRM-" + [guid]::NewGuid().ToString('N') + '.ps1')
    try {
        [IO.File]::WriteAllBytes($probePath, $workerBytes)
        $signature = Get-AuthenticodeSignature -LiteralPath $probePath
        if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Thumbprint -ne $WorkerSigner) {
            throw 'The SYSVOL worker must be validly signed by the configured publisher.'
        }
    } finally { Remove-Item -LiteralPath $probePath -ErrorAction SilentlyContinue }
}


$created = $false
if (-not $gpo) {
    if ($null -ne $ansibleContext) { $ansibleContext.Changed = $true }
    if (-not $PSCmdlet.ShouldProcess("$domainName / $GpoName", 'Create unlinked GPO')) { return }
    $gpo = New-GPO -Name $GpoName @gpTarget -Comment $managedDescription
    if (-not ([string]$gpo.Description).StartsWith($marker, [StringComparison]::Ordinal)) {
        throw 'The new WinRM HTTPS GPO did not return its ownership marker.'
    }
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
    $workerFile = "Sync-WinRMHttpsListener-$workerVersion.ps1"
    $relativeWorker = "scripts\Sync-WinRMHttpsListener\$workerFile"
    $sourceScript = "\\$domainName\SYSVOL\$domainName\$relativeWorker"
    $localScript = "%SystemRoot%\System32\$scriptName"
    $workerPath = "\\$dc\SYSVOL\$domainName\$relativeWorker"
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
            <Arguments>-NoProfile -NonInteractive -ExecutionPolicy AllSigned -File &quot;$localScript&quot;</Arguments>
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

    $workerExists = Test-Path -LiteralPath $workerPath -PathType Leaf
    if ($workerExists) {
        $existingSignature = Get-AuthenticodeSignature -LiteralPath $workerPath
        if ((Get-WorkerSource ([IO.File]::ReadAllText($workerPath))) -cne $workerSource -or
            $existingSignature.Status -ne 'Valid' -or $existingSignature.SignerCertificate.Thumbprint -ne $WorkerSigner) {
            throw "The existing SYSVOL script '$workerFile' has different content or signing. Review it before deployment."
        }
    }
    $artifacts = @(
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
    $changed = $created -or $ownership.migrate -or -not $workerExists -or $firewallChanged -or $extensionsChanged -or
        $changedArtifacts.Count -gt 0 -or $autoenrollmentChanged -or $settingsChanged
    if ($null -ne $ansibleContext) { $ansibleContext.Changed = $changed }

    $backup = $null
    if ($changed) {
        if (-not $created -and -not $PSCmdlet.ShouldProcess("$domainName / $GpoName ($id)", 'Update owned GPO')) {
            # Preview only: report the planned migration without any write.
            return [pscustomobject]@{
                GPO = $GpoName
                ID = $gpo.Id.ToString()
                Domain = $domainName
                Linked = $linked
                Changed = $true
                Plan = $ownership.plan
                Notice = (@($ownership.notice; if (-not $linked) { 'GPO is unlinked.' }) | Where-Object { $_ }) -join ' '
            }
        }
        if (-not $created) {
            # Back up the existing GPO before the ownership marker or any setting changes.
            $backup = Backup-OwnedGpo $gpo $BackupRoot $gpTarget $BackupKeep ('winrm_https_gpo:' + $profile)
        }
        if ($ownership.migrate) {
            Set-GpoOwnershipMarker $gpo $marker $adDomain.DistinguishedName $dc
        }
        if (-not $workerExists) {
            $workerDirectory = Split-Path -Path $workerPath -Parent
            New-Item -Path $workerDirectory -ItemType Directory -Force | Out-Null
            $temporaryWorker = Join-Path $workerDirectory ('.' + [guid]::NewGuid().ToString('N') + '.tmp')
            try {
                [IO.File]::WriteAllBytes($temporaryWorker, $workerBytes)
                [IO.File]::Move($temporaryWorker, $workerPath)
            } finally { Remove-Item -LiteralPath $temporaryWorker -ErrorAction SilentlyContinue }
        }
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
        ID = $gpo.Id.ToString()
        Domain = $domainName
        Linked = $linked
        Notice = (@($ownership.notice; if (-not $linked) { 'GPO is unlinked.' }) | Where-Object { $_ }) -join ' '
        Receipts = @(@{domain=$domainName;profile=$profile;guid=$gpo.Id.ToString()})
        Plan = $ownership.plan
        BackupId = $(if ($backup) { $backup.id })
        BackupsPruned = $(if ($backup) { $backup.pruned } else { 0 })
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
