# Read local job health with Checkmk

Run `ansible-playbook playbooks/scripts/checkmk_jobs.yml --limit example-host` after
choosing `script_jobs_checkmk_jobs`. Each entry explicitly names job, max_age_seconds
and max_runtime_seconds. Only selected jobs are monitored; no task is started or repaired.
Missing data is UNKNOWN, failed/overdue jobs are CRIT, warnings WARN. Raw summaries and
notification credentials are never included in the local-check output.

`script_jobs_checkmk_security_outbox: true` adds a pending-delivery service. Linux uses
a read-only Python SQLite connection; Windows uses the PowerShell library and SQLite
CLI. The Windows agent calls `script_jobs.cmd`, which invokes the managed
PowerShell entry point in the shared library. In a signing environment that entry
point is covered by the library's Authenticode receipt and keeps the host policy.
Verify live output in the agent's `dump` command in addition to testing the query.
The playbook preserves other local checks.
Set `script_jobs_checkmk_windows_deploy_library: false` to verify and reuse a
previously deployed Windows library. Opt into discovery with
`checkmk_windows_discover_new_services: true`, then activate the new services in
Checkmk. Where the agent uses a different name for the same listener, specify the
existing site ID in `checkmk_windows_registration_site_id`.

Windows agent rollout is separate: `checkmk-download --platform windows` downloads the
site MSI and selected Windows plugins; `checkmk_manage_windows_agents: true` in the
inventory generator config enrolls discovered Windows guests as managed agent hosts.
Keep that opt-in off until WinRM/credentials and an MSI pilot have been checked. The
agent role routes Windows to MSI/service tasks and Linux to the existing apt/systemd tasks.

<details>
<summary>Deutsch</summary>

# Lokale Jobzustände mit Checkmk prüfen

`playbooks/scripts/checkmk_jobs.yml --limit example-host` installiert lesende Checks.
`script_jobs_checkmk_jobs` enthält je Eintrag job, max_age_seconds und max_runtime_seconds.
Nur ausdrücklich ausgewählte Jobs werden überwacht. Fehlende Daten sind UNKNOWN,
fehlgeschlagene oder überfällige Läufe CRIT, Warnungen WARN. Keine Reparaturen oder
Fachjobs werden gestartet; Rohmeldungen und Zugangsdaten erscheinen nicht im Output.

`script_jobs_checkmk_security_outbox: true` überwacht offene Alarmzustellungen. Linux
liest SQLite über Python, Windows über die PowerShell-Library. Deren Signatur- und
Laufzeitvoraussetzungen gelten auch hier. Andere lokale Checks bleiben erhalten.
Eine separat bereitgestellte Windows-Library mit
`script_jobs_checkmk_windows_deploy_library: false` prüfen und weiterverwenden.
`checkmk_windows_discover_new_services: true` entdeckt neue Dienste zur Aktivierung
in Checkmk. Bei abweichendem Listener-Namen derselben Site deren bestehende ID in
`checkmk_windows_registration_site_id` setzen.

Der Agentrollout ist getrennt: `checkmk-download --platform windows` lädt Site-MSI und
ausgewählte Windows-Plugins. `checkmk_manage_windows_agents: true` im Inventorygenerator
nimmt Windows in die verwaltete Agentgruppe auf. Erst nach geprüftem WinRM-/MSI-Pilot
aktivieren. Die Agentrolle trennt Windows-MSI/Service von Linux-apt/systemd.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "configuration",
  "ref": "playbooks/scripts/checkmk_jobs.yml",
  "title": "Lokale Jobzustände mit Checkmk prüfen",
  "documented": true,
  "fields": [],
  "constraints": [],
  "sources": [
    "playbooks/checkmk.yml",
    "playbooks/scripts/checkmk_jobs.yml",
    "roles/checkmk_agent/defaults/main.yml",
    "roles/checkmk_agent/tasks/linux.yml",
    "roles/checkmk_agent/tasks/main.yml",
    "roles/checkmk_agent/tasks/windows.yml",
    "roles/script_jobs_checkmk/defaults/main.yml",
    "roles/script_jobs_checkmk/filter_plugins/checks.py",
    "roles/script_jobs_checkmk/tasks/linux.yml",
    "roles/script_jobs_checkmk/tasks/main.yml",
    "roles/script_jobs_checkmk/tasks/windows.yml",
    "roles/script_jobs_checkmk/templates/script_jobs.ps1.j2",
    "roles/windows_script_library/tasks/checkmk_readiness.yml",
    "scripts/download_checkmk_artifacts.sh",
    "scripts/generate_inventory.py",
    "scripts/job_local_check.py"
  ],
  "source_hashes": {
    "playbooks/checkmk.yml": "de3ba3fbc4b5062e096841d927f18c9e7aba041582d249c43b5c8e81d8d9436e",
    "playbooks/scripts/checkmk_jobs.yml": "d90bc0f376cca1bf9131dbe09299007805f337bdcaae5c2784d2fe03eb8b562c",
    "roles/checkmk_agent/defaults/main.yml": "f5762b69023e7aa8c9fa0ef9dc4ef3188cd3d895667fb584bb3dd6063519e4e3",
    "roles/checkmk_agent/tasks/linux.yml": "8aa1d752862aa41512a2024dbe7ee15c90a6d0360708f5f97c839cc40353d4e8",
    "roles/checkmk_agent/tasks/main.yml": "de2fe6270bda944bea360070650949668ace1dc1aa4e5b67b58909d165ea1319",
    "roles/checkmk_agent/tasks/windows.yml": "4d33c487ae4938119ef191dc48d2d28e21a8b6fd871f65a37ad0f893857dc756",
    "roles/script_jobs_checkmk/defaults/main.yml": "6bf0bf89ded8a3b5c2445e28750d698a751d8eb09d7f4ecc3248b62d8fff003b",
    "roles/script_jobs_checkmk/filter_plugins/checks.py": "cf7777c13774bbbe3a3213c7eeeb895916095003f47f933b6597d7312b98cde8",
    "roles/script_jobs_checkmk/tasks/linux.yml": "1da9580d2d105a26bc8eacf7724794084f0a16dddf843f0fe9dcc7317aeb9d8d",
    "roles/script_jobs_checkmk/tasks/main.yml": "261b4e9fb6a40586b75d6e19cef3a26a7a2773b945cde5bff946b611a214b29a",
    "roles/script_jobs_checkmk/tasks/windows.yml": "30df2641066c90c8519941226d45faac92a76fdff40778f54bcae745af987f9d",
    "roles/script_jobs_checkmk/templates/script_jobs.ps1.j2": "607417cde68fc33d578bb5fbd929d5c95efb20b78cae4b918a669c75464adaad",
    "roles/windows_script_library/tasks/checkmk_readiness.yml": "5e0ae47ad69aef04711a6cb4949a6f767856a4bf7fea5c0525533cee65223343",
    "scripts/download_checkmk_artifacts.sh": "d8e84ccf2ca1f4a235e9081de370884d8e4bb624aa18914ac88014a3585da1c7",
    "scripts/generate_inventory.py": "966e481c19552984f83752320197e77a76d6f6e22401a7ebc8f7d586edfb568e",
    "scripts/job_local_check.py": "1e9f40f91816d17442ec2f1e6f261ddb820e46b9deeea65472dd69f2ab38fede"
  },
  "i18n": {
    "en": {
      "title": "Read local job health with Checkmk",
      "description": "# Read local job health with Checkmk\n\nRun `ansible-playbook playbooks/scripts/checkmk_jobs.yml --limit example-host` after\nchoosing `script_jobs_checkmk_jobs`. Each entry explicitly names job, max_age_seconds\nand max_runtime_seconds. Only selected jobs are monitored; no task is started or repaired.\nMissing data is UNKNOWN, failed/overdue jobs are CRIT, warnings WARN. Raw summaries and\nnotification credentials are never included in the local-check output.\n\n`script_jobs_checkmk_security_outbox: true` adds a pending-delivery service. Linux uses\na read-only Python SQLite connection; Windows uses the PowerShell library and SQLite\nCLI. The Windows agent calls `script_jobs.cmd`, which invokes the managed\nPowerShell entry point in the shared library. In a signing environment that entry\npoint is covered by the library's Authenticode receipt and keeps the host policy.\nVerify live output in the agent's `dump` command in addition to testing the query.\nThe playbook preserves other local checks.\nSet `script_jobs_checkmk_windows_deploy_library: false` to verify and reuse a\npreviously deployed Windows library. Opt into discovery with\n`checkmk_windows_discover_new_services: true`, then activate the new services in\nCheckmk. Where the agent uses a different name for the same listener, specify the\nexisting site ID in `checkmk_windows_registration_site_id`.\n\nWindows agent rollout is separate: `checkmk-download --platform windows` downloads the\nsite MSI and selected Windows plugins; `checkmk_manage_windows_agents: true` in the\ninventory generator config enrolls discovered Windows guests as managed agent hosts.\nKeep that opt-in off until WinRM/credentials and an MSI pilot have been checked. The\nagent role routes Windows to MSI/service tasks and Linux to the existing apt/systemd tasks.",
      "fields": {}
    },
    "de": {
      "title": "Lokale Jobzustände mit Checkmk prüfen",
      "description": "# Lokale Jobzustände mit Checkmk prüfen\n\n`playbooks/scripts/checkmk_jobs.yml --limit example-host` installiert lesende Checks.\n`script_jobs_checkmk_jobs` enthält je Eintrag job, max_age_seconds und max_runtime_seconds.\nNur ausdrücklich ausgewählte Jobs werden überwacht. Fehlende Daten sind UNKNOWN,\nfehlgeschlagene oder überfällige Läufe CRIT, Warnungen WARN. Keine Reparaturen oder\nFachjobs werden gestartet; Rohmeldungen und Zugangsdaten erscheinen nicht im Output.\n\n`script_jobs_checkmk_security_outbox: true` überwacht offene Alarmzustellungen. Linux\nliest SQLite über Python, Windows über die PowerShell-Library. Deren Signatur- und\nLaufzeitvoraussetzungen gelten auch hier. Andere lokale Checks bleiben erhalten.\nEine separat bereitgestellte Windows-Library mit\n`script_jobs_checkmk_windows_deploy_library: false` prüfen und weiterverwenden.\n`checkmk_windows_discover_new_services: true` entdeckt neue Dienste zur Aktivierung\nin Checkmk. Bei abweichendem Listener-Namen derselben Site deren bestehende ID in\n`checkmk_windows_registration_site_id` setzen.\n\nDer Agentrollout ist getrennt: `checkmk-download --platform windows` lädt Site-MSI und\nausgewählte Windows-Plugins. `checkmk_manage_windows_agents: true` im Inventorygenerator\nnimmt Windows in die verwaltete Agentgruppe auf. Erst nach geprüftem WinRM-/MSI-Pilot\naktivieren. Die Agentrolle trennt Windows-MSI/Service von Linux-apt/systemd.",
      "fields": {}
    }
  }
}
```

</details>
