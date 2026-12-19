# Windows GPO hardening / GPO-Basishardening

`bin/control windows-gpo --limit INVENTORY_HOST --check` reads the selected domain
and previews owned policy objects. Remove `--check` to apply the
reviewed settings. Configure exactly one `windows_gpo_management_host`, explicitly
set `windows_gpo_enabled: true` and supply `windows_gpo_profiles` in private host or
group variables. The example is `examples/windows/gpo.yml.example`. Install the
GroupPolicy and ActiveDirectory PowerShell modules on that host first. The role
uses the configured account via Windows runas to obtain a network logon; this
needs valid `ansible_user`/`ansible_password` and the required AD/GPO permissions.
Credentials are consumed by Ansible and never included in source or output.

The controller merges `windows_gpo_profiles` and `windows_gpo_baselines`;
duplicate IDs are errors. New GPOs get an ownership marker and a private
controller receipt in `~/.local/state/ansible-allgm/gpo/`. The receipt binds
domain, profile and GUID across renames. A foreign namesake is reported and
ignored. A missing GUID or removed marker on a recorded GPO fails the profile.
For a profile previously bound with `expected_gpo_id` and `require_existing`,
keep both values for the first run. `--check` previews the exact GUID and
migration; the first apply backs up that GPO before writing the ownership
marker and verifies the marker before returning its receipt. After migration,
both settings can be removed or left unchanged. If a GUID conflicts with an
existing receipt, the role reports both GUIDs and leaves the receipt unchanged.

A separate legacy path accepts a prefixed name only with the former
profile-specific marker or a verified previous controller record.
`adopt_existing`, a matching name and a generic old WinRM installer comment
never establish ownership. WinRM HTTPS also needs evidence of the previous
domain/profile/GUID binding; setting `winrm_gpo_id` today is not evidence that
the GPO was managed before. The separate `windows_gpo.legacy.json` and
`winrm_https_gpo.legacy.json` files can hold genuine previous records as
`{"domain.example":{"profile-id":"GUID"}}`; the WinRM profile ID is `winrm-https`.

Names default to `Ansible: Security`, `Ansible: Windows` or `Ansible: Tasks` as
selected by the operator. Prefix and topic names are variables. Group by purpose:
a task that escrows BitLocker keys belongs to Security, even though it uses Task
Scheduler. Use separate profiles only where target scopes/precedence differ.
No profile is automatically attached to an OU, domain or site. Links and policy
application remain manual in GPMC. Newly created objects are unlinked; an existing
object's links are preserved, so changing a linked object can affect its clients
on their next policy refresh.

For a baseline with explicit settings, start with the [Security example](../../examples/windows/security-baseline.yml.example).
Build ordinary signed SYSVOL tasks independently using the [GPO task framework](../configurations/gpo-tasks.md).

Use [windows-gpo-backup](windows-gpo-backup.md) to save existing domain
policies separately from a deployment.

Automatic backups use `windows_gpo_backup_root` or `winrm_gpo_backup_root`
on the management host (both default to `C:\ProgramData\AnsibleGpo\Backups`).
The roles create and protect missing directories when applying. The
`windows_gpo_backup_keep` and `winrm_gpo_backup_keep` settings each default
to `10` and accept `1`–`1000`. Only backups tagged by the same role/profile
for that GUID are rotated; older untagged and manual backups remain.

## WinRM HTTPS firewall

> **WIP** — The domain-client HTTPS pilot and certificate revocation checks in the SYSTEM context are pending. Der HTTPS-Clientpilot und die Sperrlistenprüfung im SYSTEM-Kontext stehen aus.

Set `windows_gpo_winrm_https_firewall` in private variables to manage one inbound
TCP 5986 allow rule in an owned GPO. Set `gpo_name` to its display name, optionally
set the stable `profile_id` to locate the GPO across renames, and set
`remote_addresses` to the controller's IPv4/IPv6 addresses or CIDR networks.
The rule applies to the Domain profile. An empty mapping leaves the rule
unmanaged. The role owns the rule named `Ansible-Allgm-WinRM-HTTPS-In`.
Ansible previews changes in check mode and backs up the GPO before saving
any changes. This option also requires the NetSecurity module.

The rule takes effect through existing links and policy refresh. Review existing
allow rules for overlapping source ranges. Windows can still allow traffic under
another rule. The management host needs working WinRM access, and each Windows
target needs an HTTPS listener with a trusted server certificate.
Manage the GPO during a window without concurrent edits in GPMC. The role
checks the backed-up GPO version before invoking the native firewall cmdlet
against the domain policy store.

Die optionale Firewall-Regel setzt TCP 5986 im Domänenprofil für die
konfigurierten Controller-Adressen. Auf dem Verwaltungshost muss WinRM
bereits erreichbar sein. Andere Freigaben und der HTTPS-Listener werden
weiter in ihren jeweiligen Richtlinien verwaltet.

## Policy profiles

The typed catalog covers WinRM, SMB signing, firewall profile defaults, NTLMv2
and anonymous logon restrictions, Defender real-time protection, RDP with NLA,
PowerShell script policy and optional Update driver settings. LDAP signing, Windows
LAPS with AD backup and BitLocker AD escrow require domain profiles. Verify AD
schema, delegated permissions and recovery before selecting LAPS or escrow.
Test WinRM/RDP sources before enabling stricter firewall defaults. NTLM denial
requires configured Kerberos or certificate authentication.

A topic can optionally include `initial_backup.path` on the management host and
`initial_backup.id` for a reviewed GPMC backup. Use this for audit subcategories,
security templates and DC rights. The source is imported only when creating a new
unlinked target. A different backup requires a different target. Place reviewed
templates in private storage. After initial import, registry switches update
only the selected values. Domain account policy scope is still set in GPMC.

Missing or null switches leave a setting unmanaged. Explicit booleans change the
matching Windows setting, including inverted Disable values.

## TLS and additional security settings

Set `tls_protocols` per version and direction. For example, use
`tls_1_0: {server: false}` to disable TLS 1.0 for Schannel servers.
Only the specified client or server keys are changed. Use
`tls_cipher_suite_order` for an ordered list of supported suite names.
Test affected WinRM, RDP, LDAP and application clients on the target OS before
linking. Windows applies the configured cipher order after a restart.

Each run reports the matched GPO's GUID, the number of registry settings
checked and the native sections inspected. A matching policy requires no
write. Run `bin/control windows-gpo --limit HOST --check --diff` to see
registry values before and after the planned update and audit modes per
subcategory. The report includes resolved SIDs for assigned user rights.
Site-specific registry strings and wrapper paths remain private.
Use `--diff` without `--check` to apply and verify the configured values
after writing them.

On an Ansible-owned topic, add the following keys beside `settings` in
private inventory. The same `windows-gpo` run previews and applies them.

- `advanced_audit` maps Windows audit subcategory GUIDs to `success`,
  `failure`, `success_and_failure` or `none`. Use `force_advanced_audit`
  separately if the topic should override legacy category policy.
- `user_rights` maps a Windows right name to its complete list of SIDs or named
  groups. Well-known groups are derived; custom security groups are resolved on
  the selected DC. `null` leaves a right unmanaged.
  An empty list assigns no principal. Review service and remote logon
  assignments before applying. Omitted rights are preserved.
- `ps_wrapper` sets the executable source beneath the domain SYSVOL scripts
  directory and a local executable destination. Supply `item_id` to update
  the matching existing Files preference. During preview and apply, the
  management DC checks either Authenticode trust or an explicitly configured
  `sha256` for an approved artifact. Publish the artifact through the
  site's normal process and protect SYSVOL writes. Existing user tasks
  continue to call the locally deployed executable. On an existing item,
  explicitly set `register_extension: false` to preserve a separate
  deployment mechanism that already installs the wrapper.

Windows LAPS accepts a resolvable fully qualified `encryption_principal` or
`encryption_principal_sid`. AD schema, delegation and GPO linking remain separate.
Native settings preserve unrelated file entries and update computer
GPO revisions in AD and SYSVOL on the selected DC. Resolve revision
mismatches before running again. Avoid editing the same GPO in GPMC during
an apply.

Use `security_registry` for explicit DWORD or string values in the supported
Defender, BitLocker, device authentication, certificate auto-enrollment,
Windows Update, power, RDP, selected Windows components and browser policy families. For multiple values, list each key, name and value.
Use the dedicated controls for WinRM, NTLM and other access settings.

As an alternative to a stored backup, set `initial_source` on a new topic.
Supply the reviewed source GPO GUID and its computer and user revisions.
The source must have matching AD and SYSVOL versions on the selected DC.
Check mode resolves the source without taking a backup or creating a GPO.
Apply backs up the source in protected storage and imports its settings into
the newly created unlinked object. The first import includes the source
settings and preferences. Review any scheduled tasks and private dependencies.
Source links, permissions, WMI filters and policy precedence are assigned
separately in GPMC.

## Workgroup systems

> **WIP** — Native acceptance for workgroup systems is pending. Die native Abnahme für Workgroup-Systeme steht aus.

Use `playbooks/windows/hardening_local.yml --limit HOST --check` with
`windows_hardening_local_enabled: true` and `windows_hardening_local_profiles`.
The same compatible settings are written to the local registry in the live run.
Domain-joined targets and AD-only settings are rejected. Use the existing
bootstrap and firewall rules before enabling stricter inbound behavior. A local
receipt contains the changed settings and their previous values. Set
`windows_hardening_local_restore` to the receipt basename for a single host and
preview the restore first. A later external change to a selected setting stops the
restore for review. Local policy refresh can override these registry settings.

Unrelated values, manual settings and files remain. Before changing an owned
object, `Backup-GPO` creates a protected local recovery backup. No full import is
used for merging. A failure may leave a partially updated object; review the
backup and changed values before retry. A full restore would also replace manual
settings, so recovery is a separate deliberate operation. Concurrent MMC edits
cannot be locked by this role; schedule a common maintenance window.

Registry.pol comparison reads DWORDs and the string values selected for the
profile. Native GroupPolicy cmdlets perform updates and version bookkeeping.
Offline fixtures cover parsing, check mode and preservation of unmanaged content.

> **WIP** — Post-cutover checks for effective Defender, Windows Update and remote-access policy are pending on the intended targets.

Deutsch: Generische Bausteine bleiben in Allgm, Umgebungswerte privat. Pro Thema
eine GPO mit Schaltern, keine GPO pro Kleinstfunktion. Verknuepfungen ausschliesslich
in der GUI. Vorschau und Sicherung sind vorhanden.

Die erste Übernahme sichert bisher explizit gebundene GPOs vor der Migration;
`--check` zeigt die geplante Änderung ohne Sicherung oder Schreibzugriff.
Nach erfolgreicher Migration sind `expected_gpo_id` und `require_existing`
entbehrlich. Passende alte Angaben bleiben gültig. Für WinRM HTTPS genügt eine
neu gesetzte `winrm_gpo_id` ohne vorherigen Nachweis nicht. Fehlende Backup-Ordner
werden geschützt angelegt; je Rolle und GUID bleiben standardmäßig zehn
getaggte Backups erhalten (`windows_gpo_backup_keep` bzw. `winrm_gpo_backup_keep`,
1–1000). Alte ungetaggte Backups bleiben erhalten.

> **WIP** — Die Wirksamkeit von Defender-, Update- und Fernzugriffsrichtlinien nach der Umstellung steht auf den vorgesehenen Zielen noch zur Abnahme aus.

References: [New-GPO](https://learn.microsoft.com/en-us/powershell/module/grouppolicy/new-gpo),
[Set-GPRegistryValue](https://learn.microsoft.com/en-us/powershell/module/grouppolicy/set-gpregistryvalue),
[Schannel registry settings](https://learn.microsoft.com/en-us/windows-server/security/tls/tls-registry-settings),
[Cipher suite order](https://learn.microsoft.com/en-us/windows-server/security/tls/manage-tls),
[Import-GPO](https://learn.microsoft.com/en-us/powershell/module/grouppolicy/import-gpo),
[SMB signing](https://learn.microsoft.com/en-us/troubleshoot/windows-server/networking/overview-server-message-block-signing),
[WinRM policy](https://learn.microsoft.com/en-us/windows/client-management/mdm/policy-csp-remotemanagement),
[Windows Firewall policy stores](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/configure-with-command-line),
[NTLM modes](https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/security-policy-settings/network-security-restrict-ntlm-outgoing-ntlm-traffic-to-remote-servers).

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "windows-gpo",
  "title": "GPO-Basishardening verwalten",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Target",
      "description": "Inventory host or group.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
      },
      "completion": {
        "source": "inventory.targets"
      }
    },
    {
      "id": "check",
      "label": "Nur Vorschau",
      "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    },
    {
      "id": "diff",
      "label": "Report settings",
      "description": "Show the reviewed GPO values and differences.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--diff"
      }
    }
  ],
  "constraints": [],
  "sources": [
    "bin/control.d/windows-gpo.json",
    "bin/control.d/windows-gpo.sh",
    "playbooks/windows/gpo.yml",
    "playbooks/windows/hardening_local.yml",
    "roles/windows_gpo/defaults/main.yml",
    "roles/windows_gpo/files/Get-GpoBackupCatalog.ps1",
    "roles/windows_gpo/files/Get-GpoRegistrySnapshot.ps1",
    "roles/windows_gpo/files/Read-GpoPolicyString.ps1",
    "roles/windows_gpo/files/Read-GpoRegistryPolicy.ps1",
    "roles/windows_gpo/files/Set-GpoNativeSettings.ps1",
    "roles/windows_gpo/files/Set-LocalRegistryProfile.ps1",
    "roles/windows_gpo/filter_plugins/gpo_plan.py",
    "roles/windows_gpo/tasks/local.yml",
    "roles/windows_gpo/tasks/main.yml",
    "roles/windows_gpo/templates/manage-winrm-firewall.ps1.j2",
    "roles/windows_gpo/templates/manage.ps1.j2"
  ],
  "source_hashes": {
    "bin/control.d/windows-gpo.json": "cc86ecd7c202c714aed8f5d645fae211fdf0a0a7fc04c4d499dba218e82ab322",
    "bin/control.d/windows-gpo.sh": "91d9f56657c27f9160103a037d779d20df3cab70d32c91ccaf51bec550bf959d",
    "playbooks/windows/gpo.yml": "b72d10756e6c9d944703271216ebd199e66b2827be5d0c9f1ccdac4e667a1d8c",
    "playbooks/windows/hardening_local.yml": "dc69fbf10c7a61e2653b646c065a6f403d5ecf4c868b38cf7bfe6a5faa4ffb47",
    "roles/windows_gpo/defaults/main.yml": "e5bfca6292d4bb647a9384739bac4c09aeed62f2c2aa21bd6dae80f5516cf272",
    "roles/windows_gpo/files/Get-GpoRegistrySnapshot.ps1": "da9804d61fdf0017e566a9e79b4975e5121f5fb3841e266f946075ae47861272",
    "roles/windows_gpo/files/Read-GpoPolicyString.ps1": "040111e1c864b8b31385d10444fac4e38eb3d2eb0ce140c6376e37f6ebcb2905",
    "roles/windows_gpo/files/Read-GpoRegistryPolicy.ps1": "4fd2c01a11ff4933a7bf8fe05bc6f397199c1fd02d3725c7b371408a38c17d7b",
    "roles/windows_gpo/files/Set-GpoNativeSettings.ps1": "d051a041c5140779b493f8c7d5a3510ee31906d049bf462e726436b37a5d79a3",
    "roles/windows_gpo/files/Set-LocalRegistryProfile.ps1": "2609ef9bb17ea45aab847cafe0ade91a27ffe478e74bb290fc27e276c84a763e",
    "roles/windows_gpo/filter_plugins/gpo_plan.py": "c9098bfae8c104300a0ee32460139c3f059d9744e05331967de0cca096e05931",
    "roles/windows_gpo/tasks/local.yml": "fe449ed3df760f4a919fc047130549f19873a07948e8b5f01eca7f1e95bd8838",
    "roles/windows_gpo/tasks/main.yml": "ca4438d934d604dd09bf5859a1beee19a410ec2c86df816328eca6586b92abca",
    "roles/windows_gpo/templates/manage-winrm-firewall.ps1.j2": "9ac9183ef3b81807b8d12bc95edb0ce63353d3a07af4d25b7d6230719e29922b",
    "roles/windows_gpo/templates/manage.ps1.j2": "0249e5ae717cb298c25792e900f361c3addc9ebfbb97d3fd1221fd659bac35df",
    "roles/windows_gpo/files/Get-GpoBackupCatalog.ps1": "a3654ac746eafab941ce07447afc05f7401158be092781bb70c26b3083a6f16a"
  },
  "i18n": {
    "en": {
      "title": "Manage grouped GPO hardening",
      "description": "Preview and back up grouped Windows policies. Optionally manage a TCP 5986 firewall rule for explicit controller addresses in an existing GPO. Manage links in GPMC.",
      "fields": {
        "limit": {
          "label": "Management host",
          "description": "The configured inventory hostname."
        },
        "diff": {
          "label": "Report settings",
          "description": "Show the reviewed GPO values and differences."
        },
        "check": {
          "label": "Check mode",
          "description": "Request Ansible check mode. Coverage depends on the playbook."
        }
      }
    },
    "de": {
      "title": "GPO-Basishardening verwalten",
      "description": "Gruppenrichtlinien mit Vorschau und Sicherung verwalten. Optional eine TCP-5986-Regel für definierte Controller-Adressen in einer vorhandenen GPO pflegen. Verknüpfungen erfolgen in der GUI.",
      "fields": {
        "limit": {
          "label": "Verwaltungshost",
          "description": "Der konfigurierte Inventory-Hostname."
        },
        "diff": {
          "label": "Einstellungen anzeigen",
          "description": "Zeigt die geprüften GPO-Werte und Abweichungen."
        },
        "check": {
          "label": "Nur Vorschau",
          "description": "Ansible-Check-Mode anfordern. Den Umfang bestimmt das Playbook."
        }
      }
    }
  }
}
```

</details>
