# Refresh dynamic inventory

Run `bin/control inventory` (alias `inv-update`) to refresh the configured
sources. Use `bin/control inventory-check` or `bin/control inventory --check`
for the preview. Proxmox keeps its existing `inventory_mode: proxmox` setting.

## Hyper-V (WIP)

List the Hyper-V hosts already in `inventory/10_static.yml` and
`all_windows_systems` in the private `inventory_config.yml`. The existing
WinRM account and verified HTTPS connection are used by default. An optional
`account` refers to an entry with `user` and `password` under
`hyperv_inventory_accounts` in private `group_vars/all/secrets.yml`.

```yaml
hyperv_sources:
  hv01: {}
  hv02:
    account: hyperv_reader
```

Each host reads its own `C:\ansible\hyperv-inventory.ini`. To keep one mapping
for migrating guests, set `hyperv_mapping_host` to the inventory name of the
static Windows host that serves the mapping. The mapping is read over its
existing WinRM connection. Use a section for each VM GUID and comma-separated
inventory group names.

```ini
[b1c460ee-4bc4-4ea6-9e41-9efa685df13e]
name = guest01
dns = guest01.example.invalid
groups = all_windows_systems, windows_servers
```

The inventory read uses `Get-VM` and reads the INI. Each mapped guest goes in
`hyperv_guests` and the explicitly assigned groups. Unmapped guests appear in
the report. Static host values win over INI values. Duplicate identities and
failed source reads stop publication. The generator validates the inventory,
backs up existing files, and writes `inventory/25_hyperv.yml` and
`x/reports/inventory_report.yml`. `hyperv_sources: {}` clears the generated
Hyper-V inventory on the next apply. Live Hyper-V acceptance is pending.

<details>
<summary>Deutsch</summary>

# Dynamische Inventory-Quellen aktualisieren

Mit `bin/control inventory` oder `inv-update` die konfigurierten Quellen
aktualisieren. `bin/control inventory-check` und `bin/control inventory --check`
zeigen die Vorschau. Proxmox verwendet weiterhin `inventory_mode: proxmox`.

## Hyper-V (WIP)

`hyperv_sources` nennt statische Windows-Inventarhosts aus
`inventory/10_static.yml` und `all_windows_systems`. Standardmäßig wird der
vorhandene WinRM-Zugang mit HTTPS-Zertifikatsprüfung verwendet. `account`
verweist optional auf `user` und `password` unter `hyperv_inventory_accounts`
in der privaten `group_vars/all/secrets.yml`.

Die Datei `C:\ansible\hyperv-inventory.ini` auf den Hosts enthält je VM-GUID
`name`, `dns` und die durch Komma getrennten `groups`. `hyperv_mapping_host`
wählt bei Bedarf einen statischen Windows-Host mit gemeinsamer INI. Die
Ansible-Gruppen stammen aus der Zuordnung, ergänzt um `hyperv_guests`.

`Get-VM` und der Dateizugriff lesen den Standortbestand. Fehler und Dubletten
stoppen die Veröffentlichung. Nicht zugeordnete Gäste stehen im Bericht.
Statische Hostwerte haben Vorrang. Die Dateien werden validiert und vor dem
Ersetzen gesichert. `hyperv_sources: {}` leert beim nächsten Update den
Hyper-V-Bestand in `inventory/25_hyperv.yml`. Hyper-V-Live-Abnahme offen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "inventory",
  "title": "Dynamische Inventory-Quellen aktualisieren",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "bin/control.d/inventory.json",
    "bin/control.d/inventory.sh"
  ],
  "source_hashes": {
    "bin/control.d/inventory.json": "82923afe9290143ea01a2d7f23c7516bc9e96c2f70e1c754ae78ca55a9070bb4",
    "bin/control.d/inventory.sh": "bc6a7e095f3c2a5cb164a82a1655d8c352ee26e703cf7854445305fa462756c4"
  },
  "i18n": {
    "de": {
      "title": "Dynamische Inventory-Quellen aktualisieren",
      "description": "# Dynamische Inventory-Quellen aktualisieren\n\nMit `bin/control inventory` oder `inv-update` die konfigurierten Quellen\naktualisieren. `bin/control inventory-check` und `bin/control inventory --check`\nzeigen die Vorschau. Proxmox verwendet weiterhin `inventory_mode: proxmox`.\n\n## Hyper-V (WIP)\n\n`hyperv_sources` nennt statische Windows-Inventarhosts aus\n`inventory/10_static.yml` und `all_windows_systems`. Standardmäßig wird der\nvorhandene WinRM-Zugang mit HTTPS-Zertifikatsprüfung verwendet. `account`\nverweist optional auf `user` und `password` unter `hyperv_inventory_accounts`\nin der privaten `group_vars/all/secrets.yml`.\n\nDie Datei `C:\\ansible\\hyperv-inventory.ini` auf den Hosts enthält je VM-GUID\n`name`, `dns` und die durch Komma getrennten `groups`. `hyperv_mapping_host`\nwählt bei Bedarf einen statischen Windows-Host mit gemeinsamer INI. Die\nAnsible-Gruppen stammen aus der Zuordnung, ergänzt um `hyperv_guests`.\n\n`Get-VM` und der Dateizugriff lesen den Standortbestand. Fehler und Dubletten\nstoppen die Veröffentlichung. Nicht zugeordnete Gäste stehen im Bericht.\nStatische Hostwerte haben Vorrang. Die Dateien werden validiert und vor dem\nErsetzen gesichert. `hyperv_sources: {}` leert beim nächsten Update den\nHyper-V-Bestand in `inventory/25_hyperv.yml`. Hyper-V-Live-Abnahme offen.",
      "fields": {}
    },
    "en": {
      "title": "Refresh dynamic inventory",
      "description": "# Refresh dynamic inventory\n\nRun `bin/control inventory` (alias `inv-update`) to refresh the configured\nsources. Use `bin/control inventory-check` or `bin/control inventory --check`\nfor the preview. Proxmox keeps its existing `inventory_mode: proxmox` setting.\n\n## Hyper-V (WIP)\n\nList the Hyper-V hosts already in `inventory/10_static.yml` and\n`all_windows_systems` in the private `inventory_config.yml`. The existing\nWinRM account and verified HTTPS connection are used by default. An optional\n`account` refers to an entry with `user` and `password` under\n`hyperv_inventory_accounts` in private `group_vars/all/secrets.yml`.\n\n```yaml\nhyperv_sources:\n  hv01: {}\n  hv02:\n    account: hyperv_reader\n```\n\nEach host reads its own `C:\\ansible\\hyperv-inventory.ini`. To keep one mapping\nfor migrating guests, set `hyperv_mapping_host` to the inventory name of the\nstatic Windows host that serves the mapping. The mapping is read over its\nexisting WinRM connection. Use a section for each VM GUID and comma-separated\ninventory group names.\n\n```ini\n[b1c460ee-4bc4-4ea6-9e41-9efa685df13e]\nname = guest01\ndns = guest01.example.invalid\ngroups = all_windows_systems, windows_servers\n```\n\nThe inventory read uses `Get-VM` and reads the INI. Each mapped guest goes in\n`hyperv_guests` and the explicitly assigned groups. Unmapped guests appear in\nthe report. Static host values win over INI values. Duplicate identities and\nfailed source reads stop publication. The generator validates the inventory,\nbacks up existing files, and writes `inventory/25_hyperv.yml` and\n`x/reports/inventory_report.yml`. `hyperv_sources: {}` clears the generated\nHyper-V inventory on the next apply. Live Hyper-V acceptance is pending.",
      "fields": {}
    }
  }
}
```

</details>
