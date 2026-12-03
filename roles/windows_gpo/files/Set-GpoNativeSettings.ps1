# The caller selects an Ansible-owned GPO and makes its normal GPMC backup.
$gpoNativeExtensions = @{
    advanced_audit = '[{F3CCC681-B74C-4060-9F26-CD84525DCA2A}{0F3F3735-573D-9804-99E4-AB2A69BA5FD4}]'
    user_rights = '[{827D319E-6EAC-11D2-A4EA-00C04F79F83A}{803E14A0-B4FB-11D0-A0D0-00A0C90F574B}]'
    ps_wrapper = '[{7150F9BF-48AD-4DA4-A49C-29EF4A8369BA}{3BAE7E51-E3F4-41D0-853D-9BB9FD47605F}]'
}

function Read-GpoText($Path) {
    if (-not $Path) { return }
    try { [IO.File]::ReadAllText($Path) }
    catch [IO.FileNotFoundException] {}
    catch [IO.DirectoryNotFoundException] {}
}

function Update-GpoPrivilegeRights([string]$Text, $Rights) {
    if (-not $Text) {
        $Text = @('[Unicode]', 'Unicode=yes', '[Version]', 'signature="$CHICAGO$"', 'Revision=1') -join "`r`n"
    }
    $lines = [Collections.Generic.List[string]]::new()
    $lines.AddRange([string[]]($Text.TrimEnd("`r","`n") -split '\r?\n'))
    $changed = $false
    foreach ($right in $Rights) {
        $sections = @(for ($i=0; $i -lt $lines.Count; $i++) {
            if ($lines[$i] -match '^\s*\[Privilege Rights\]\s*$') { $i }
        })
        if ($sections.Count -gt 1) { throw 'Duplicate privilege-rights section.' }
        if (-not $sections.Count) { $lines.Add('[Privilege Rights]'); $sections = @($lines.Count-1) }
        $pos = $sections[0]+1
        $matchesRight = @(while ($pos -lt $lines.Count -and $lines[$pos] -notmatch '^\s*\[') {
            if ($lines[$pos] -match ('^\s*' + [regex]::Escape($right.name) + '\s*=')) { $pos }
            $pos++
        })
        if ($matchesRight.Count -gt 1) { throw 'Duplicate user right in the GPO.' }
        $sids = @($right.sids | ForEach-Object { '*' + $_ })
        if ($matchesRight.Count) {
            $index = $matchesRight[0]
            $current = ($lines[$index] -split '=', 2)[1].Trim()
            $beforeSids = ($current -split '\s*,\s*' | Where-Object {$_} | Sort-Object) -join ','
            if ($beforeSids -eq (($sids | Sort-Object) -join ',')) { continue }
            $lines[$index] = $right.name + ' = ' + ($sids -join ',')
        }
        else { $lines.Insert($pos, ($right.name + ' = ' + ($sids -join ','))) }
        $changed = $true
    }
    if (-not $changed) { return $Text }
    return ($lines -join "`r`n") + "`r`n"
}

function Update-GpoAdvancedAudit([string]$Text, $Rules) {
    $header = 'Machine Name,Policy Target,Subcategory,Subcategory GUID,Inclusion Setting,Exclusion Setting,Setting Value'
    $lines = [Collections.Generic.List[string]]::new()
    $lines.AddRange([string[]]($Text.TrimEnd("`r","`n") -split '\r?\n'))
    if (-not $Text) { $lines[0] = $header }
    if (($lines[0] -split ',').Count -ne 7) { throw 'Unexpected advanced audit CSV header.' }
    $labels = @('Not Specified', 'Success', 'Failure', 'Success and Failure', 'No Auditing')
    $changed = $false
    foreach ($rule in $Rules.PSObject.Properties) {
        $guid = '{' + $rule.Name + '}'
        $needle = '(?i)(?:^|,)["]?' + [regex]::Escape($guid) + '["]?(?:,|$)'
        $rows = @(for ($i=1; $i -lt $lines.Count; $i++) {
            if ($lines[$i] -match $needle -and
                    $lines[$i] -match '^(?:"")?,(?:"System"|System),') { $i }
        })
        if ($rows.Count -gt 1) { throw 'An audit GUID has multiple rows. Review the existing GPO.' }
        if ($rows.Count) {
            $index = $rows[0]
            $row = @($header, $lines[$index]) | ConvertFrom-Csv
            if ($row.'Machine Name' -or $row.'Policy Target' -ne 'System' -or $row.'Exclusion Setting') {
                throw 'The audit row is not a system-wide subcategory setting.'
            }
            if ($row.'Setting Value' -eq [string]$rule.Value) { continue }
            $row.'Inclusion Setting' = $labels[$rule.Value]
            $row.'Setting Value' = [string]$rule.Value
            $lines[$index] = ($row | ConvertTo-Csv -NoTypeInformation)[1]
        }
        else {
            # The GUID identifies the policy; the free-text subcategory label is optional.
            $next = $lines.Count
            for ($i=1; $i -lt $lines.Count; $i++) {
                if ($lines[$i] -notmatch '^(?:"")?,(?:"System"|System),[^,]*,["]?\{0cce[0-9a-f]{4}-69ae-11d9-bed3-505054503030\}') {
                    $next = $i; break
                }
            }
            $lines.Insert($next, (',System,,' + $guid + ',' + $labels[$rule.Value] + ',,' + $rule.Value))
        }
        $changed = $true
    }
    if (-not $changed) { return $Text }
    return ($lines -join "`r`n") + "`r`n"
}

function Update-GpoWrapperFile([string]$Text, $Wrapper, [string]$Domain, [string]$Server) {
    $relative = '\SYSVOL\' + $Domain + '\scripts\' + $Wrapper.source
    $source = '\\' + $Domain + $relative
    $pinnedSource = '\\' + $Server + $relative
    if ($Wrapper.PSObject.Properties['sha256']) {
        $algorithm = [Security.Cryptography.SHA256]::Create()
        try {
            $stream = [IO.File]::OpenRead($pinnedSource)
            try { $hash = [BitConverter]::ToString($algorithm.ComputeHash($stream)).Replace('-', '') }
            finally { $stream.Dispose() }
        }
        finally { $algorithm.Dispose() }
        if ($hash -ne $Wrapper.sha256) { throw 'The SYSVOL PS Wrapper does not match the approved SHA-256.' }
    }
    else {
        $signature = Get-AuthenticodeSignature -LiteralPath $pinnedSource
        if ($signature.Status -ne 'Valid') { throw 'The SYSVOL PS Wrapper must have a trusted Authenticode signature.' }
    }
    $xml = [Xml.XmlDocument]::new()
    $xml.XmlResolver = $null
    $xml.PreserveWhitespace = $true
    if ($Text -match '<!DOCTYPE') { throw 'Unexpected document type in Files.xml.' }
    if ($Text) { $xml.LoadXml($Text) }
    else { $xml.LoadXml('<Files clsid="{215B2E53-57CE-475C-80FE-9EEC14635851}"/>') }
    if ($xml.DocumentElement.Name -cne 'Files') { throw 'Unexpected Files.xml root.' }
    $selected = @($xml.SelectNodes('/Files/File') | Where-Object { $_.GetAttribute('uid') -eq $Wrapper.item_id })
    $conflicts = @($xml.SelectNodes('/Files/File') | Where-Object {
        $_.Properties -and $_.Properties.targetPath -eq $Wrapper.destination -and $_.GetAttribute('uid') -ne $Wrapper.item_id
    })
    if ($selected.Count -gt 1 -or $conflicts.Count) { throw 'Explicitly select the unique existing PS Wrapper item GUID.' }
    if ($selected.Count) {
        $node = $selected[0]
        if ($node.GetAttribute('disabled') -eq '1' -or -not $node.Properties -or
                $node.Properties.targetPath -ne $Wrapper.destination -or
                $node.Properties.action -notin @('R','U')) {
            throw 'The selected existing Files item does not match an enabled wrapper deployment.'
        }
        if ($node.Properties.fromPath -eq $source) { return $Text }
        $node.Properties.SetAttribute('fromPath', $source)
    }
    else {
        $node = $xml.CreateElement('File')
        $node.SetAttribute('clsid', '{50BE44C8-567A-4ED1-B1D0-9234FE1F38AF}')
        $node.SetAttribute('uid', $Wrapper.item_id)
        $node.SetAttribute('name', 'Deploy PS Wrapper')
        $node.SetAttribute('image', '2')
        $properties = $xml.CreateElement('Properties')
        $properties.SetAttribute('action', 'U')
        $properties.SetAttribute('fromPath', $source)
        $properties.SetAttribute('targetPath', $Wrapper.destination)
        $properties.SetAttribute('readOnly', '0')
        $properties.SetAttribute('archive', '1')
        $properties.SetAttribute('hidden', '0')
        $properties.SetAttribute('suppress', '0')
        $null = $node.AppendChild($properties)
        $null = $xml.DocumentElement.AppendChild($node)
    }
    return $xml.OuterXml
}

function Get-GpoNativePatch($Native, [string]$Root, [string]$Domain, [string]$Server) {
    $files = @{
        advanced_audit = @{Path='Machine\Microsoft\Windows NT\Audit\audit.csv'; Encoding=[Text.UTF8Encoding]::new($false)}
        user_rights = @{Path='Machine\Microsoft\Windows NT\SecEdit\GptTmpl.inf'; Encoding=[Text.Encoding]::Unicode}
        ps_wrapper = @{Path='Machine\Preferences\Files\Files.xml'; Encoding=[Text.UTF8Encoding]::new($false)}
    }
    foreach ($name in $Native.PSObject.Properties.Name) {
        $file = $files[$name]
        $before = if ($Root) { Read-GpoText (Join-Path $Root $file.Path) }
        $after = switch ($name) {
            advanced_audit { Update-GpoAdvancedAudit $before $Native.advanced_audit }
            user_rights { Update-GpoPrivilegeRights $before $Native.user_rights }
            ps_wrapper { Update-GpoWrapperFile $before $Native.ps_wrapper $Domain $Server }
        }
        $file.Before = $before
        $file.After = $after
        $file.Feature = $name
        $file.RegisterExtension = $true
        if ($name -eq 'ps_wrapper' -and $Native.ps_wrapper.PSObject.Properties['register_extension']) {
            $file.RegisterExtension = $Native.ps_wrapper.register_extension
        }
        $file
    }
}

function Get-GpoNativeState([string]$Root, [string]$Dn, [string]$Server, $Patch) {
    $ad = Get-ADObject -Identity $Dn -Server $Server -Properties versionNumber,gPCMachineExtensionNames
    $current = [string]$ad.gPCMachineExtensionNames
    $pattern = '\[(?:\{[0-9a-fA-F-]{36}\}){2,}\]'
    $groups = @(foreach ($match in [regex]::Matches($current, $pattern)) { $match.Value })
    if (($groups -join '') -cne $current) { throw 'Unexpected GPO machine extension registration.' }
    $extensionsChanged = $false
    foreach ($file in $Patch) {
        if (-not $file.RegisterExtension) { continue }
        $pair = $gpoNativeExtensions[$file.Feature]
        $cse = $pair.Substring(0,39)
        $same = @($groups | Where-Object { $_.StartsWith($cse, [StringComparison]::OrdinalIgnoreCase) })
        if ($same.Count -gt 1) { throw 'Duplicate GPO machine extension registration.' }
        if (-not $same.Count) { $groups += $pair; $extensionsChanged = $true }
        elseif ($same[0].IndexOf($pair.Substring(39,38), [StringComparison]::OrdinalIgnoreCase) -lt 0) {
            $groups = @($groups | Where-Object { $_ -ne $same[0] })
            $groups += $same[0].TrimEnd(']') + $pair.Substring(39)
            $extensionsChanged = $true
        }
    }
    $gptPath = Join-Path $Root 'GPT.INI'
    $bytes = [IO.File]::ReadAllBytes($gptPath)
    # GPT.INI is ANSI (normally ASCII). Latin-1 round-trips the existing bytes.
    $encoding = [Text.Encoding]::GetEncoding(28591)
    $text = $encoding.GetString($bytes)
    $versionPattern = [regex]'(?im)^(\s*Version\s*=\s*)(\d+)([ \t]*)(?=\r?$)'
    $versionLine = $versionPattern.Matches($text)
    if ($versionLine.Count -ne 1 -or [long]$versionLine[0].Groups[2].Value -ne ([long]$ad.versionNumber -band 4294967295L)) {
        throw 'GPO versions in AD and SYSVOL differ. Resolve replication before deploying native settings.'
    }
    $version = [long]$versionLine[0].Groups[2].Value
    $next = ($version -band 4294901760L) -bor (($version + 1) -band 65535)
    $extensions = if ($extensionsChanged) { ($groups | Sort-Object) -join '' } else { $current }
    return @{
        GptPath=$gptPath; GptBytes=$bytes
        GptNext=$encoding.GetBytes($versionPattern.Replace($text, ('${1}' + $next + '${3}'), 1))
        Version=[BitConverter]::ToInt32([BitConverter]::GetBytes([uint32]$next), 0)
        Extensions=$extensions; ExtensionsChanged=($extensions -cne $current)
    }
}

function Write-GpoNativeFile([string]$Path, [byte[]]$Bytes) {
    $parent = Split-Path -Parent $Path
    $null = [IO.Directory]::CreateDirectory($parent)
    $temp = Join-Path $parent ('.ansible-' + [guid]::NewGuid())
    try {
        [IO.File]::WriteAllBytes($temp, $Bytes)
        if ([IO.File]::Exists($Path)) { [IO.File]::Replace($temp, $Path, [NullString]::Value) }
        else { [IO.File]::Move($temp, $Path) }
    }
    finally { [IO.File]::Delete($temp) }
}

function Set-GpoNativePatch($Patch, [string]$Root, [string]$Dn, [string]$Server) {
    $state = Get-GpoNativeState $Root $Dn $Server $Patch
    $saved = @{}
    try {
        foreach ($file in $Patch) {
            $path = Join-Path $Root $file.Path
            if ((Read-GpoText $path) -cne $file.Before) { throw 'GPO contents changed during the deployment.' }
            if ($file.Before -ceq $file.After) { continue }
            $saved[$path] = if ([IO.File]::Exists($path)) { [IO.File]::ReadAllBytes($path) }
            $bytes = $file.Encoding.GetPreamble() + $file.Encoding.GetBytes($file.After)
            Write-GpoNativeFile $path $bytes
        }
        $saved[$state.GptPath] = $state.GptBytes
        Write-GpoNativeFile $state.GptPath $state.GptNext
        $attributes = @{ versionNumber=$state.Version }
        if ($state.ExtensionsChanged) { $attributes.gPCMachineExtensionNames = $state.Extensions }
        Set-ADObject -Identity $Dn -Server $Server -Replace $attributes -ErrorAction Stop
    }
    catch {
        foreach ($path in $saved.Keys) {
            if ($null -eq $saved[$path]) { [IO.File]::Delete($path) }
            else { Write-GpoNativeFile $path $saved[$path] }
        }
        throw
    }
}
