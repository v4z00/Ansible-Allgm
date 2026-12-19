$GpoBoundMigrationPlan = 'Migration bisher gebundener GPO'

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
        [bool]$RequireExisting = $false,
        [switch]$RequirePreviousBinding
    )
    $sameName = @($Existing | Where-Object DisplayName -eq $Name)
    $marked = @($Existing | Where-Object { ([string]$_.Description).StartsWith($Marker, [StringComparison]::Ordinal) })
    if ($marked.Count -gt 1) {
        return @{ error='Duplicate GPO ownership marker.' }
    }
    $gpo = $null
    $migrate = $false
    $reason = ''
    if ($Receipt) {
        # A stored receipt has precedence over names and the configured GUID binding.
        $byId = @($Existing | Where-Object Id -eq ([guid]$Receipt))
        if ($byId.Count -ne 1) {
            return @{ error="The controller receipt GUID $Receipt is missing or ambiguous." }
        }
        $gpo = $byId[0]
        if ($marked.Count -ne 1 -or $marked[0].Id -ne $gpo.Id) {
            $actual = ($marked | ForEach-Object { $_.Id }) -join ', '
            return @{ error="Receipt GUID $Receipt does not carry the ownership marker. Marker GUID: $actual." }
        }
        if ($ExpectedId -and $gpo.Id -ne [guid]$ExpectedId) {
            return @{ error="The configured GPO GUID $ExpectedId differs from the stored controller receipt GUID $Receipt." }
        }
    }
    elseif ($marked.Count) {
        $gpo = $marked[0]
    }
    elseif ($ExpectedId) {
        # A GUID bound in the existing settings is one-time evidence for exactly this object.
        if ($PreviousReceipt -and [guid]$PreviousReceipt -ne [guid]$ExpectedId) {
            return @{ error="The configured GPO GUID $ExpectedId differs from the previous receipt GUID $PreviousReceipt." }
        }
        if ($RequirePreviousBinding -and -not $PreviousReceipt) {
            return @{ error="GPO GUID $ExpectedId has no previous controller record of a WinRM HTTPS GUID binding." }
        }
        $byId = @($Existing | Where-Object Id -eq ([guid]$ExpectedId))
        if ($byId.Count -ne 1) {
            return @{ error='The configured GPO GUID is missing; no replacement is created.' }
        }
        $description = [string]$byId[0].Description
        if ($description.StartsWith('[Ansible-Allgm-Owner:', [StringComparison]::OrdinalIgnoreCase) -or
            ($description.StartsWith('[Ansible-Allgm:', [StringComparison]::OrdinalIgnoreCase) -and
             -not ($LegacyMarker -and $description.StartsWith($LegacyMarker, [StringComparison]::Ordinal)))) {
            return @{ error='The configured GPO GUID carries another ownership marker.' }
        }
        $gpo = $byId[0]
        $migrate = $true
        $reason = 'bound'
    }
    $notice = ''
    if ($gpo) {
        if (@($sameName | Where-Object { $_.Id -ne $gpo.Id }).Count) {
            $notice = 'Ignored a foreign GPO occupying the configured name.'
        }
    }
    elseif ($sameName.Count -gt 1) {
        return @{ error='Duplicate GPO name.' }
    }
    elseif ($sameName.Count) {
        $candidate = $sameName[0]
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
        $reason = 'legacy'
    }
    if ($PreviousReceipt -and -not $gpo) {
        return @{ error='The previous controller receipt GUID is missing from the configured name.' }
    }
    if ($ExpectedId -and (-not $gpo -or $gpo.Id -ne [guid]$ExpectedId)) {
        return @{ error="The owned GPO GUID $($gpo.Id) does not match the configured GUID $ExpectedId." }
    }
    if ($RequireExisting -and -not $gpo) {
        return @{ error='The required managed GPO is missing.' }
    }
    $plan = if ($reason -eq 'bound') { $GpoBoundMigrationPlan } else { '' }
    return @{ gpo=$gpo; migrate=$migrate; reason=$reason; plan=$plan; notice=$notice }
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

# Backs up an existing GPO before a change and keeps the newest tagged backups per GUID.
# Untagged backups (manual, other tools, or older runs) are never selected for removal.
function Backup-OwnedGpo {
    param($Gpo, [string]$BackupRoot, [hashtable]$Context, [int]$Keep, [string]$Owner)
    if (-not $BackupRoot) { throw 'A GPO backup directory is required before changing an existing GPO.' }
    if ($Keep -lt 1) { throw 'Keep at least one GPO backup per GUID.' }
    $tag = '[Ansible-Allgm-Backup:' + $Owner + ']'
    $backup = Backup-GPO -Guid $Gpo.Id -Path $BackupRoot -Comment $tag @Context
    if (-not $backup -or -not $backup.Id) { throw 'The GPO backup did not return a recovery ID.' }
    $own = @(Get-GpoBackupCatalog $BackupRoot | Where-Object {
        [guid]$_.GpoId -eq $Gpo.Id -and ([string]$_.Comment) -ceq $tag
    } | Sort-Object Timestamp -Descending)
    if (-not @($own | Where-Object { [guid]$_.Id -eq $backup.Id }).Count) {
        throw 'The new GPO backup is not listed in the backup directory.'
    }
    $expired = @($own | Where-Object { [guid]$_.Id -ne $backup.Id } | Select-Object -Skip ($Keep - 1))
    foreach ($entry in $expired) { Remove-GpoBackupEntry $entry }
    return @{ id=$backup.Id.ToString(); pruned=$expired.Count }
}
