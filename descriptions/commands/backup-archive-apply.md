# Alte Backup-Ordner archivieren / Archive legacy backups

After [previewing](backup-archive-preview.md), run
`bin/control backup-archive-apply` to move only `Confbackups/cron`,
`Confbackups/fstab` and `Confbackups/Scripte` to a new private batch under
`_old/`. The command checks the exact controller mount, does not overwrite
existing archives, and reports completed moves. Normal backup and retention
runs do not perform this operation.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "backup-archive-apply",
  "title": "Alte Backup-Ordner archivieren",
  "documented": true,
  "fields": [],
  "sources": [
    "bin/control.d/backup-archive-apply.json",
    "bin/control.d/backup-archive-apply.sh",
    "playbooks/backup/archive_legacy.yml"
  ],
  "source_hashes": {
    "bin/control.d/backup-archive-apply.json": "6138ac9a0741bfe5463358719310f21de89cd7f787b1e392aad7c28e5ee2fe33",
    "bin/control.d/backup-archive-apply.sh": "b36479a190c19a14ae330e7c0da854d72f04e1681875a8bd830697a4c0d0d112",
    "playbooks/backup/archive_legacy.yml": "445438c2196dbcc00ad9bdeb5c1bd2fca82102bdf90a58a99a4905383a364693"
  },
  "i18n": {
    "de": {
      "title": "Alte Backup-Ordner archivieren",
      "description": "Geprüfte historische Ordner ausdrücklich nach _old/ verschieben."
    },
    "en": {
      "title": "Archive legacy backup directories",
      "description": "Explicitly move the reviewed legacy directories under _old/."
    }
  }
}
```

</details>
