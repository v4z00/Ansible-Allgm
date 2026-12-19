# GPMC COM access to a backup directory. Deleting through IGPMBackup keeps the
# backup directory consistent with the file system.
function Get-GpoBackupCatalog([string]$BackupRoot) {
    $gpm = New-Object -ComObject GPMgmt.GPM
    $directory = $gpm.GetBackupDir($BackupRoot)
    # Empty search criteria return every backup in the directory.
    foreach ($backup in @($directory.SearchBackups($gpm.CreateSearchCriteria()))) {
        [pscustomobject]@{
            Id=$backup.ID; GpoId=$backup.GPOID; Timestamp=$backup.Timestamp; Comment=$backup.Comment; Handle=$backup
        }
    }
}

function Remove-GpoBackupEntry($Entry) {
    $Entry.Handle.Delete()
}
