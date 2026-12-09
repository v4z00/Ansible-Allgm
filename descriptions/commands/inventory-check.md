# Preview a static or dynamic inventory

Run `bin/control inventory-check` (alias `inv-check`). The preview validates the
configured sources and reports whether the generated inventory would change.
See [Inventory update](inventory.md) for Proxmox and Hyper-V (WIP) settings.

<details>
<summary>Deutsch</summary>

# Statisches oder dynamisches Inventory prüfen

Mit `bin/control inventory-check` oder `inv-check` die konfigurierten Quellen
prüfen und sehen, ob sich das generierte Inventory ändern würde.
[Inventory-Update](inventory.md) beschreibt Proxmox und Hyper-V (WIP).

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "inventory-check",
  "title": "Statisches oder dynamisches Inventory prüfen",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "bin/control.d/inventory-check.json",
    "bin/control.d/inventory-check.sh"
  ],
  "source_hashes": {
    "bin/control.d/inventory-check.json": "b3f421c0ed6746a040a8f078f19bd9a9009a603171ec11d4f96d01a3877acc4d",
    "bin/control.d/inventory-check.sh": "44d1d81bad4b4fede338786a46b81c0ff7ebbe1addc0dcb0dbfcf79b94b8e95e"
  },
  "i18n": {
    "de": {
      "title": "Statisches oder dynamisches Inventory prüfen",
      "description": "# Statisches oder dynamisches Inventory prüfen\n\nMit `bin/control inventory-check` oder `inv-check` die konfigurierten Quellen\nprüfen und sehen, ob sich das generierte Inventory ändern würde.\n[Inventory-Update](inventory.md) beschreibt Proxmox und Hyper-V (WIP).",
      "fields": {}
    },
    "en": {
      "title": "Preview a static or dynamic inventory",
      "description": "# Preview a static or dynamic inventory\n\nRun `bin/control inventory-check` (alias `inv-check`). The preview validates the\nconfigured sources and reports whether the generated inventory would change.\nSee [Inventory update](inventory.md) for Proxmox and Hyper-V (WIP) settings.",
      "fields": {}
    }
  }
}
```

</details>
