[CmdletBinding(SupportsShouldProcess)]
param(
    [Parameter(Mandatory)][string]$Source,
    [string]$Version = '',
    [bool]$Activate = $false
)
$ErrorActionPreference = 'Stop'
Import-Module ActiveDirectory
$domain = Get-ADDomain
$server = $domain.PDCEmulator
if (($server -split '\.')[0] -ne $env:COMPUTERNAME) {
    throw 'Select the current PDC emulator as the Central Store writer.'
}
if (-not $Version) {
    $metadata = Get-Content -LiteralPath (Join-Path $Source 'version.json') -Raw | ConvertFrom-Json
    $Version = $metadata.version
}
if ($Version -notmatch '^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,62}[a-zA-Z0-9]$') {
    throw 'Set a valid ADMX version or provide version.json with a valid version field.'
}
$policies = '\\{0}\SYSVOL\{1}\Policies' -f $server, $domain.DNSRoot
$active = Join-Path $policies 'PolicyDefinitions'
$candidate = Join-Path $policies ('PolicyDefinitions-' + $Version)
$Ansible.Changed = $false
$Ansible.Result = @{ version = $Version; candidate = $candidate }

function Assert-PlainDirectory([string]$Path) {
    $item = Get-Item -LiteralPath $Path -Force
    if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
        throw "Expected a normal directory: $Path"
    }
}

function Read-TemplateXml([string]$Path) {
    $settings = New-Object System.Xml.XmlReaderSettings
    $settings.DtdProcessing = [System.Xml.DtdProcessing]::Prohibit
    $settings.XmlResolver = $null
    $reader = [System.Xml.XmlReader]::Create($Path, $settings)
    try {
        $document = New-Object System.Xml.XmlDocument
        $document.XmlResolver = $null
        $document.Load($reader)
        return ,$document
    }
    finally { $reader.Dispose() }
}

function Get-Templates([string]$Path) {
    Assert-PlainDirectory $Path
    $files = @{}
    foreach ($item in Get-ChildItem -LiteralPath $Path -Force) {
        if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) {
            throw "Reparse point in template store: $($item.FullName)"
        }
        if ($item.PSIsContainer -and $item.Name -match '^[a-z]{2,3}(-[a-z0-9]{2,8})+$') {
            foreach ($resource in Get-ChildItem -LiteralPath $item.FullName -Filter '*.adml' -File -Force) {
                if ($resource.Attributes -band [IO.FileAttributes]::ReparsePoint) {
                    throw "Reparse point in template resources: $($resource.FullName)"
                }
                $files[(Join-Path $item.Name $resource.Name)] = $resource.FullName
            }
        }
        elseif (-not $item.PSIsContainer -and $item.Extension -eq '.admx') {
            $files[$item.Name] = $item.FullName
        }
    }
    return $files
}

function Get-TemplateHashes($Files) {
    $hashes = @{}
    foreach ($entry in $Files.GetEnumerator()) {
        $hashes[$entry.Key] = (Get-FileHash -LiteralPath $entry.Value -Algorithm SHA256).Hash
    }
    return $hashes
}

function Test-SameFiles($Expected, $Actual) {
    if ($Expected.Count -ne $Actual.Count) { return $false }
    foreach ($key in $Expected.Keys) {
        if ($Expected[$key] -ne $Actual[$key]) { return $false }
    }
    return $true
}

if ($Source -notmatch '^(?:[a-z]:\\|\\\\[^\\]+\\[^\\]+\\)') {
    throw 'Set an absolute directory on the PDC or a UNC share.'
}
$mutex = New-Object Threading.Mutex($false, 'Global\AnsibleAllgmAdmxCentralStore')
$held = $false
try {
    try { $held = $mutex.WaitOne(30000) } catch [Threading.AbandonedMutexException] { $held = $true }
    if (-not $held) { throw 'Another Central Store operation is running.' }
    $sourceFiles = Get-Templates $Source
    if (-not $sourceFiles.ContainsKey('Windows.admx')) {
        throw 'Use an extracted Microsoft PolicyDefinitions tree that includes Windows.admx.'
    }
    $namespaces = @{}
    foreach ($entry in $sourceFiles.GetEnumerator()) {
        $xml = Read-TemplateXml $entry.Value
        if ($entry.Key.EndsWith('.admx', [StringComparison]::OrdinalIgnoreCase)) {
            $resource = Join-Path 'en-US' ([IO.Path]::ChangeExtension($entry.Key, 'adml'))
            $target = [string]$xml.policyDefinitions.policyNamespaces.target.namespace
            if (-not $target -or $namespaces.ContainsKey($target) -or -not $sourceFiles.ContainsKey($resource)) {
                throw "Missing en-US resources or missing/duplicate ADMX namespace: $($entry.Key)"
            }
            $namespaces[$target] = $entry.Key
        }
        elseif ($xml.DocumentElement.LocalName -ne 'policyDefinitionResources') {
            throw "Invalid ADML resources: $($entry.Key)"
        }
    }

    $expected = Get-TemplateHashes $sourceFiles
    $Ansible.Result.templates = $expected.Count
    $haveActive = Test-Path -LiteralPath $active
    $haveCandidate = Test-Path -LiteralPath $candidate
    if ($haveActive) {
        $current = Get-TemplateHashes (Get-Templates $active)
        if (Test-SameFiles $expected $current) {
            $Ansible.Result.action = 'already_active'
            return
        }
        $missing = @($current.Keys | Where-Object { -not $expected.ContainsKey($_) } | Sort-Object)
        $Ansible.Result.missing_from_source = $missing
        if ($Activate -and $missing.Count -gt 0) {
            throw 'The source omits active templates or languages. Add the retained files to the approved source before activation.'
        }
    }
    if ($haveCandidate -and -not (Test-SameFiles $expected (Get-TemplateHashes (Get-Templates $candidate)))) {
        throw 'A different candidate already uses this version. Set a new version.'
    }

    if ($Activate) {
        if (-not $haveCandidate) { throw 'Stage this version before activating it.' }
        $Ansible.Result.action = 'activate'
        $Ansible.Changed = $true
        if ($Ansible.CheckMode) { return }

        $previousName = 'PolicyDefinitions-previous-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ')
        $previous = Join-Path $policies $previousName
        if ($haveActive) {
            Rename-Item -LiteralPath $active -NewName $previousName
            $Ansible.Result.previous = $previous
        }
        try {
            Rename-Item -LiteralPath $candidate -NewName 'PolicyDefinitions'
        }
        catch {
            if ($haveActive -and -not (Test-Path -LiteralPath $active)) {
                Rename-Item -LiteralPath $previous -NewName 'PolicyDefinitions'
            }
            throw
        }
        return
    }

    if ($haveCandidate) {
        $Ansible.Result.action = 'already_staged'
        return
    }
    $Ansible.Result.action = 'stage'
    $Ansible.Changed = $true
    if ($Ansible.CheckMode) { return }

    $temp = Join-Path $policies ('.admx-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -Path $temp -ItemType Directory
    try {
        foreach ($key in $sourceFiles.Keys) {
            $target = Join-Path $temp $key
            $parent = Split-Path -Parent $target
            if (-not (Test-Path -LiteralPath $parent)) {
                $null = New-Item -Path $parent -ItemType Directory
            }
            Copy-Item -LiteralPath $sourceFiles[$key] -Destination $target
        }
        if (-not (Test-SameFiles $expected (Get-TemplateHashes (Get-Templates $temp)))) {
            throw 'The copied templates do not match the reviewed source.'
        }
        Rename-Item -LiteralPath $temp -NewName ('PolicyDefinitions-' + $Version)
    }
    finally {
        if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp -Recurse -Force }
    }
}
finally {
    if ($held) { $mutex.ReleaseMutex() }
    $mutex.Dispose()
}
