[CmdletBinding(SupportsShouldProcess)]
param([string]$Base, [string]$Directories, [string]$Files, [string]$TaskName, [string]$TaskDescription)

$ErrorActionPreference = 'Stop'
$knownDirectories = ConvertFrom-Json -InputObject $Directories
$knownFiles = ConvertFrom-Json -InputObject $Files
# Windows PowerShell 5.1 returns each decoded JSON array as a single object.
foreach ($target in @($knownDirectories) + @($knownFiles)) {
    $path = $target
    while ($path -and $path.TrimEnd('\') -ne $Base.TrimEnd('\')) {
        $attributes = $null
        try {
            $attributes = [IO.File]::GetAttributes($path)
        }
        catch [IO.FileNotFoundException], [IO.DirectoryNotFoundException] {
            # Missing components are created only after every ancestor is checked.
        }
        if ($null -ne $attributes) {
            if ($attributes.HasFlag([IO.FileAttributes]::ReparsePoint)) {
                throw 'A profile destination contains a reparse point.'
            }
            if ($path -eq $target -and $attributes.HasFlag([IO.FileAttributes]::Directory) -ne ($target -in $knownDirectories)) {
                throw 'An existing object has the wrong type.'
            }
        }
        $path = [IO.Path]::GetDirectoryName($path)
    }
    if (-not $path) { throw 'A profile destination is outside the allowed directory.' }
}
if ($TaskName) {
    $task = Get-ScheduledTask -TaskPath '\Ansible\PrivateScripts\' -TaskName $TaskName -ErrorAction SilentlyContinue
    if ($task -and $task.Description -cne $TaskDescription) {
        throw 'The requested task name belongs to an unmanaged task.'
    }
}
$Ansible.Changed = $false
