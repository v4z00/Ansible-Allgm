# ZFS-Eigenschaften abgleichen / Reconcile ZFS properties

Enable `features.zfs_optimize: true`, then set the properties explicitly
in the selected Linux host's inventory variables:

```yaml
zfs_property_settings:
  - {dataset: tank/data, property: compression, value: 'lz4'}
  - {dataset: tank/data, property: atime, value: 'off'}
```

Run `bin/control zfs-optimize --limit HOST --check`. After reviewing the
values, remove `--check` to set the differences. This needs the `zfs` utility
on the selected hosts. `compression`, `atime`, `relatime`, `recordsize`,
`xattr`, `acltype`, `logbias`, `primarycache`, `secondarycache`, `sync` and
`dedup` are supported. No property is inferred, and the playbook does not
reboot, mount or export pools.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "zfs-optimize",
  "title": "ZFS-Eigenschaften abgleichen",
  "documented": true,
  "fields": [
    {
      "id": "limit",
      "label": "Ziel",
      "description": "Linux-Host oder Inventargruppe.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--limit"
      }
    },
    {
      "id": "check",
      "label": "Vorschau",
      "description": "Nur Eigenschaften lesen.",
      "type": "boolean",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "flag",
        "name": "--check"
      }
    }
  ],
  "sources": [
    "bin/control.d/zfs-optimize.json",
    "bin/control.d/zfs-optimize.sh",
    "playbooks/storage/zfs/optimize.yml"
  ],
  "source_hashes": {
    "bin/control.d/zfs-optimize.json": "3afcabc441baba11d219d37a84ab51140412a8b50381cf9fde7834ba7db72c3f",
    "bin/control.d/zfs-optimize.sh": "bc7f8bf1fec1bd79fb598dc25e529b7c27b29815b95a207459acb0a7a908b7b0",
    "playbooks/storage/zfs/optimize.yml": "262cbc03d3c57f9284a327e47e8d33da33294ef880db88f59c14a1d289ab5f7a"
  },
  "i18n": {
    "de": {
      "title": "ZFS-Eigenschaften abgleichen",
      "description": "Nur ausdrücklich gesetzte Eigenschaften im Host-Inventar ändern. Standardmäßig deaktiviert.",
      "fields": {
        "limit": {
          "label": "Ziel",
          "description": "Linux-Host oder Inventargruppe."
        },
        "check": {
          "label": "Vorschau",
          "description": "Nur konfigurierte ZFS-Eigenschaften lesen und vergleichen."
        }
      }
    },
    "en": {
      "title": "Reconcile ZFS properties",
      "description": "Apply only explicitly configured host properties. Disabled by default.",
      "fields": {
        "limit": {
          "label": "Target",
          "description": "Linux host or inventory group."
        },
        "check": {
          "label": "Preview",
          "description": "Read and compare the configured properties without writing."
        }
      }
    }
  }
}
```

</details>
