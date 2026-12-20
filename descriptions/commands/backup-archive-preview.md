# Alte Backup-Ordner: Vorschau / Preview legacy backup archive

`bin/control backup-archive-preview` shows where the directories
`Confbackups/cron`, `Confbackups/fstab` and `Confbackups/Scripte` would move
under `_old/` on the configured backup mount. Nothing is moved or created.
Use [backup-archive-apply](backup-archive-apply.md) to carry out the reviewed
move explicitly.

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "backup-archive-preview",
  "title": "Alte Backup-Ordner prüfen",
  "documented": true,
  "fields": [],
  "sources": [
    "bin/control.d/backup-archive-preview.json",
    "bin/control.d/backup-archive-preview.sh",
    "playbooks/backup/archive_legacy.yml"
  ],
  "source_hashes": {
    "bin/control.d/backup-archive-preview.json": "df8f6df67848867a6626f9e1da9bb156cda09c754634e578233fc7d552885dec",
    "bin/control.d/backup-archive-preview.sh": "a5062170a3c5f6f61ba94a1eeb4ca6646ef7853e8b4b70627f4cf4be7098298b",
    "playbooks/backup/archive_legacy.yml": "83ac7c59156fad4cd8a34ff7f8bbe6923f85d27e520cc9c007b3db1ceae4eefa"
  },
  "i18n": {
    "de": {
      "title": "Alte Backup-Ordner prüfen",
      "description": "Geplante Verschiebung nach _old/ anzeigen, ohne zu schreiben."
    },
    "en": {
      "title": "Preview legacy backup archiving",
      "description": "Show planned moves under _old/ without writing."
    }
  }
}
```

</details>
