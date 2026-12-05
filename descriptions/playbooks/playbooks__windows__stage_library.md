# Stage the shared Windows job library

Prepare the verified x64 SQLite artifact with `python3 scripts/download_windows_sqlite.py --apply`.
The downloader pins the official archive version and SHA3-256, extracts only sqlite3.exe,
and retains a different existing executable. Binaries/private settings stay outside Git.
Then run `ansible-playbook playbooks/windows/stage_library.yml --limit example-windows-host`.
Use a separate pilot code/state path for the first test.

`windows_script_root` defaults to C:\Scripte, `windows_state_root` to C:\ProgramData\ScriptJobs.
The role deploys the complete common PowerShell library, the shared SQL schema and mail
table, query helpers and declared SQLite runtime. Code/state directories grant SYSTEM
and built-in Administrators access by SID. Reparse points are refused. AllSigned requires the configured central signing pipeline; disabled signing cannot bypass it. Real Windows ACL/signing/MSI behavior still needs
an authenticated Windows pilot; portable PowerShell tests do not establish that behavior.

Local APIs record start/items/completion, export schema-1 cursor batches, prune completed
history after 90 days and provide read-only latest/Checkmk views. Process execution is
an explicit API for server jobs; it is not a replacement for an existing GPO background
wrapper. This playbook schedules no business task and deploys no private host scripts.
SYSVOL, GPO links/settings and ADMX deployment remain separate work.

<details>
<summary>Deutsch</summary>

# Gemeinsame Windows-Joblibrary bereitstellen

`python3 scripts/download_windows_sqlite.py --apply` bereitet die fest versionierte,
gegen die offizielle SHA3-Summe geprüfte x64-SQLite-Laufzeit vor. Nur sqlite3.exe wird
entnommen; eine abweichende vorhandene EXE bleibt erhalten. Die Binärdatei bleibt lokal.
Danach `ansible-playbook playbooks/windows/stage_library.yml --limit example-windows-host`
verwenden. Beim ersten Pilot getrennte Code-/Datenpfade wählen.

Die komplette Grundlibrary, ein gemeinsames SQL-Schema, die feste Mailtabelle und lokale
Abfragehelfer werden verteilt. Standardpfade sind C:\Scripte und C:\ProgramData\ScriptJobs;
`windows_script_root`, `windows_state_root`, `windows_job_database` und `windows_sqlite_exe`
bilden die feste Zuordnung. Private ACLs verwenden SYSTEM-/Administratoren-SIDs.
Reparsepunkte werden abgewiesen. AllSigned verlangt eine konfigurierte Signierstrecke.
Windows-ACLs, Signierung und MSI brauchen noch einen echten Windows-Pilot.

Die APIs erfassen Start, Einzelobjekte und Ende in SQLite, exportieren Cursorpakete und
halten abgeschlossene Läufe 90 Tage. Status- und Checkmk-Abfragen sind lesend. Ein
Prozessrunner ist ausdrücklich für Serverjobs vorgesehen und ersetzt keinen GPO-
Background-Wrapper. Dieses Playbook verteilt keine privaten Fachskripte und aktiviert
keine Fachaufgabe. SYSVOL, GPOs und ADMX bleiben getrennt.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "playbook",
  "ref": "playbooks/windows/stage_library.yml",
  "title": "Gemeinsame Windows-Joblibrary bereitstellen",
  "documented": true,
  "fields": [],
  "constraints": [],
  "sources": [
    "artifacts/script-library/windows/bin/job-status.ps1",
    "artifacts/script-library/windows/bin/script-jobs.ps1",
    "artifacts/script-library/windows/lib/ScriptLibrary.psm1",
    "artifacts/script-library/windows/lib/functions/Assert-JobPrivatePath.ps1",
    "artifacts/script-library/windows/lib/functions/Complete-ScriptJob.ps1",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobAsciiMail.ps1",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobSafeText.ps1",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobSqlLiteral.ps1",
    "artifacts/script-library/windows/lib/functions/Export-JobEvents.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobConfig.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobEventSql.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobLocalCheck.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobState.ps1",
    "artifacts/script-library/windows/lib/functions/Get-JobTimestamp.ps1",
    "artifacts/script-library/windows/lib/functions/Get-SecurityAlertChannels.ps1",
    "artifacts/script-library/windows/lib/functions/Invoke-JobSql.ps1",
    "artifacts/script-library/windows/lib/functions/Invoke-ScriptJob.ps1",
    "artifacts/script-library/windows/lib/functions/New-JobStore.ps1",
    "artifacts/script-library/windows/lib/functions/Open-JobStore.ps1",
    "artifacts/script-library/windows/lib/functions/Remove-JobHistory.ps1",
    "artifacts/script-library/windows/lib/functions/Save-SecurityAlert.ps1",
    "artifacts/script-library/windows/lib/functions/Send-JobNotification.ps1",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlert.ps1",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlertQueue.ps1",
    "artifacts/script-library/windows/lib/functions/Set-JobItem.ps1",
    "artifacts/script-library/windows/lib/functions/Start-ScriptJob.ps1",
    "playbooks/windows/stage_library.yml",
    "roles/windows_private_paths/defaults/main.yml",
    "roles/windows_private_paths/tasks/main.yml",
    "roles/windows_script_library/defaults/main.yml",
    "roles/windows_script_library/tasks/main.yml",
    "scripts/download_windows_sqlite.py"
  ],
  "source_hashes": {
    "artifacts/script-library/windows/bin/job-status.ps1": "079b16b49a9465be181c91d9d7dccf104dbffc06435420815297e31fdcf78203",
    "artifacts/script-library/windows/bin/script-jobs.ps1": "d135eccfe9cdd6f77b04dc013fae42a66b57fa74fa43a57490aa6477a92051f4",
    "artifacts/script-library/windows/lib/ScriptLibrary.psm1": "b6fac57b2fcbb59142b6f6e28d06ca4bf12fc6997ab0f4aa12a6f9f012a6c558",
    "artifacts/script-library/windows/lib/functions/Assert-JobPrivatePath.ps1": "d7e169bf3c1f3920259dbbcf28985e1e3b15bbe3b662653a0bf98a1d397670ba",
    "artifacts/script-library/windows/lib/functions/Complete-ScriptJob.ps1": "bc57772e978fd3e5087458a42ecb52e198b301a1be972e6186c1b43b7ee47061",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobAsciiMail.ps1": "bc02f170c1380984dd85abd57cd508bfbdf061f7c3a9d62d95de4082b292ebe8",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobSafeText.ps1": "88aae340f43382639b0da7c1d24578cd2556d259abdcd32122fb700abb294b1c",
    "artifacts/script-library/windows/lib/functions/ConvertTo-JobSqlLiteral.ps1": "e5af539dbf6faec3564f60b9dad418bf96f6287b09caa6aaf8bc2d576a863865",
    "artifacts/script-library/windows/lib/functions/Export-JobEvents.ps1": "e9755c57a7e2c3777dc148f06999e0d80c72d75f5623c5d12712d4b786263bf5",
    "artifacts/script-library/windows/lib/functions/Get-JobConfig.ps1": "237e026235e033c35c5b3bff7d665b02333628acacf93a63494b28b3c5b1ade7",
    "artifacts/script-library/windows/lib/functions/Get-JobEventSql.ps1": "6d9216447874dfc9017ee9439bd615eed6118275acaa02485701f26fb042a49e",
    "artifacts/script-library/windows/lib/functions/Get-JobLocalCheck.ps1": "57596b81a186589c17a85e517bd12bb4cb4052e01eb3a5fe7e89ca5853e64af1",
    "artifacts/script-library/windows/lib/functions/Get-JobState.ps1": "3571b2af49e1189d5635e835da9ab286ae70274c63abeb95990f47dd52ca4e52",
    "artifacts/script-library/windows/lib/functions/Get-JobTimestamp.ps1": "91eb07d1ef9a5158235856a499cf7b8aca9cba8200101e3d1728104aa8493aea",
    "artifacts/script-library/windows/lib/functions/Get-SecurityAlertChannels.ps1": "46ea6f8fac4632e9bb53b2213cab497f6e217aba805f738921db61a3fe298196",
    "artifacts/script-library/windows/lib/functions/Invoke-JobSql.ps1": "2c363399a3822e81336d4a80e959368ea215ece63b01b41c2805b492ffbb2ab5",
    "artifacts/script-library/windows/lib/functions/Invoke-ScriptJob.ps1": "8d617feff1e61e82201d3b4cb17073057372b1bf4c814ef527fde622042cc3e3",
    "artifacts/script-library/windows/lib/functions/New-JobStore.ps1": "a19dd4bf8b4b80a659a98057458be166fba9d3b585b25163cb7d0d5c2df47ce6",
    "artifacts/script-library/windows/lib/functions/Open-JobStore.ps1": "54a186aacfe4980408b336700e26d6018d2988cff70b98ebe08bd231a2695545",
    "artifacts/script-library/windows/lib/functions/Remove-JobHistory.ps1": "61f7b5c28f57bb1e1a9aa073f09c11d45dbff10129af061e98dac41ccc1a427b",
    "artifacts/script-library/windows/lib/functions/Save-SecurityAlert.ps1": "c270099d5597f021461a9685f93315b75788b750de8960b689b816824793178a",
    "artifacts/script-library/windows/lib/functions/Send-JobNotification.ps1": "63d275393672970c6d2bdec050ea0201474540b0e13e412566376a6ecf9e22a3",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlert.ps1": "eab2b302ec1e18d8e815680693e3a5763f3217d8e851ec414543f2528fe58814",
    "artifacts/script-library/windows/lib/functions/Send-SecurityAlertQueue.ps1": "7e519dac6485481f5b144568a073596446bfad6bf8a5fe167af78aa595372d26",
    "artifacts/script-library/windows/lib/functions/Set-JobItem.ps1": "c30018cf1a93cdbb21a8d9bad9ecb13a79c426b0fb346d03a4d40649590d42a5",
    "artifacts/script-library/windows/lib/functions/Start-ScriptJob.ps1": "fbedfb018f998f38f4453232f5b926d17fcb3752cb6452d571291b4f5cc644ab",
    "playbooks/windows/stage_library.yml": "1c95dca690bc7a5203140ba695c6c041301baa83764246f2b27bbf4e058238c3",
    "roles/windows_private_paths/defaults/main.yml": "837dd13bfcadd8e9aa90d307c16f693d50f98c30665bdf007cf28d653713a2a0",
    "roles/windows_private_paths/tasks/main.yml": "6fb463427f7eb79cde90f4d4ae6bcb9b6421fb17c1444d741f12e7bc164e0d1a",
    "roles/windows_script_library/defaults/main.yml": "498c646175a7f392295d6cb65a15b36c9326837c1cc5b837d360a90238d933f5",
    "roles/windows_script_library/tasks/main.yml": "cdda4f8b4e7d111e1bed1b38aad1d2a8895700b491ec70b79d0f1e0f77e889c5",
    "scripts/download_windows_sqlite.py": "c4eea7582ff0a09eddf7baa21cfaec1e66f7e54fdf2e2d1a900bc84b67753b95"
  },
  "i18n": {
    "en": {
      "title": "Stage the shared Windows job library",
      "description": "# Stage the shared Windows job library\n\nPrepare the verified x64 SQLite artifact with `python3 scripts/download_windows_sqlite.py --apply`.\nThe downloader pins the official archive version and SHA3-256, extracts only sqlite3.exe,\nand retains a different existing executable. Binaries/private settings stay outside Git.\nThen run `ansible-playbook playbooks/windows/stage_library.yml --limit example-windows-host`.\nUse a separate pilot code/state path for the first test.\n\n`windows_script_root` defaults to C:\\Scripte, `windows_state_root` to C:\\ProgramData\\ScriptJobs.\nThe role deploys the complete common PowerShell library, the shared SQL schema and mail\ntable, query helpers and declared SQLite runtime. Code/state directories grant SYSTEM\nand built-in Administrators access by SID. Reparse points are refused. AllSigned requires the configured central signing pipeline; disabled signing cannot bypass it. Real Windows ACL/signing/MSI behavior still needs\nan authenticated Windows pilot; portable PowerShell tests do not establish that behavior.\n\nLocal APIs record start/items/completion, export schema-1 cursor batches, prune completed\nhistory after 90 days and provide read-only latest/Checkmk views. Process execution is\nan explicit API for server jobs; it is not a replacement for an existing GPO background\nwrapper. This playbook schedules no business task and deploys no private host scripts.\nSYSVOL, GPO links/settings and ADMX deployment remain separate work.",
      "fields": {}
    },
    "de": {
      "title": "Gemeinsame Windows-Joblibrary bereitstellen",
      "description": "# Gemeinsame Windows-Joblibrary bereitstellen\n\n`python3 scripts/download_windows_sqlite.py --apply` bereitet die fest versionierte,\ngegen die offizielle SHA3-Summe geprüfte x64-SQLite-Laufzeit vor. Nur sqlite3.exe wird\nentnommen; eine abweichende vorhandene EXE bleibt erhalten. Die Binärdatei bleibt lokal.\nDanach `ansible-playbook playbooks/windows/stage_library.yml --limit example-windows-host`\nverwenden. Beim ersten Pilot getrennte Code-/Datenpfade wählen.\n\nDie komplette Grundlibrary, ein gemeinsames SQL-Schema, die feste Mailtabelle und lokale\nAbfragehelfer werden verteilt. Standardpfade sind C:\\Scripte und C:\\ProgramData\\ScriptJobs;\n`windows_script_root`, `windows_state_root`, `windows_job_database` und `windows_sqlite_exe`\nbilden die feste Zuordnung. Private ACLs verwenden SYSTEM-/Administratoren-SIDs.\nReparsepunkte werden abgewiesen. AllSigned verlangt eine konfigurierte Signierstrecke.\nWindows-ACLs, Signierung und MSI brauchen noch einen echten Windows-Pilot.\n\nDie APIs erfassen Start, Einzelobjekte und Ende in SQLite, exportieren Cursorpakete und\nhalten abgeschlossene Läufe 90 Tage. Status- und Checkmk-Abfragen sind lesend. Ein\nProzessrunner ist ausdrücklich für Serverjobs vorgesehen und ersetzt keinen GPO-\nBackground-Wrapper. Dieses Playbook verteilt keine privaten Fachskripte und aktiviert\nkeine Fachaufgabe. SYSVOL, GPOs und ADMX bleiben getrennt.",
      "fields": {}
    }
  }
}
```

</details>
