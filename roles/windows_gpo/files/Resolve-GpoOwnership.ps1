function Resolve-GpoOwnership {
    param(
        [array]$Existing,
        [string]$Name,
        [string]$Marker,
        [string]$LegacyMarker,
        [string]$Prefix,
        [string]$Receipt,
        [string]$PreviousReceipt,
        [string]$ExpectedId,
        [bool]$RequireExisting = $false
    )
    $sameName = @($Existing | Where-Object DisplayName -eq $Name)
    $marked = @($Existing | Where-Object { ([string]$_.Description).StartsWith($Marker, [StringComparison]::Ordinal) })
    if ($sameName.Count -gt 1 -or $marked.Count -gt 1) {
        return @{ error='Duplicate GPO name or ownership marker.' }
    }
    $gpo = $null
    if ($Receipt) {
        $byId = @($Existing | Where-Object Id -eq ([guid]$Receipt))
        if ($byId.Count -ne 1) {
            return @{ error='The controller receipt GUID is missing or ambiguous.' }
        }
        $gpo = $byId[0]
        if ($marked.Count -ne 1 -or $marked[0].Id -ne $gpo.Id) {
            return @{ error='The receipt GUID no longer carries the expected ownership marker.' }
        }
    }
    elseif ($marked.Count) {
        $gpo = $marked[0]
    }
    $migrate = $false
    $notice = ''
    if ($sameName.Count) {
        $candidate = $sameName[0]
        if ($gpo -and $candidate.Id -ne $gpo.Id) {
            $notice = 'Ignored a foreign GPO occupying the configured name.'
        }
        if (-not $gpo) {
            $description = [string]$candidate.Description
            $priorMarker = $LegacyMarker -and $description.StartsWith($LegacyMarker, [StringComparison]::Ordinal)
            $priorReceipt = $PreviousReceipt -and $candidate.Id -eq [guid]$PreviousReceipt
            if (-not $Prefix -or -not $candidate.DisplayName.StartsWith($Prefix, [StringComparison]::OrdinalIgnoreCase) -or
                $description.StartsWith('[Ansible-Allgm-Owner:', [StringComparison]::OrdinalIgnoreCase) -or
                ($description.StartsWith('[Ansible-Allgm:', [StringComparison]::OrdinalIgnoreCase) -and -not $priorMarker) -or
                -not ($priorMarker -or $priorReceipt)) {
                return @{ error='Foreign GPO: no matching previous management evidence for the prefixed name.' }
            }
            $gpo = $candidate
            $migrate = $true
        }
    }
    if ($PreviousReceipt -and -not $gpo) {
        return @{ error='The previous controller receipt GUID is missing from the configured name.' }
    }
    if ($ExpectedId -and (-not $gpo -or $gpo.Id -ne [guid]$ExpectedId)) {
        return @{ error='The owned GPO does not match the configured GUID.' }
    }
    if ($RequireExisting -and -not $gpo) {
        return @{ error='The required managed GPO is missing.' }
    }
    return @{ gpo=$gpo; migrate=$migrate; notice=$notice }
}

function Set-GpoOwnershipMarker($Gpo, [string]$Marker, [string]$DomainDn, [string]$Server) {
    $dn = 'CN=' + $Gpo.Id.ToString('B').ToUpperInvariant() + ',CN=Policies,CN=System,' + $DomainDn
    $description = $Marker + ' ' + [string]$Gpo.Description
    Set-ADObject -Identity $dn -Server $Server -Replace @{ description=$description } -ErrorAction Stop
    $current = Get-ADObject -Identity $dn -Server $Server -Properties description -ErrorAction Stop
    if ($current.description -cne $description) {
        throw 'GPO ownership marker readback did not match.'
    }
}
