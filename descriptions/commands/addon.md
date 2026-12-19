# Add a signed controller add-on

Run `bin/control addon add NAME=HTTPS_URL` to preview the addition to the
installed controller. The existing channel and registered add-ons are
preserved. Add `--apply PLAN_SHA256` only after reviewing the plan.

The bootstrap uses the public publisher rule from the signed Allgm catalog
or the installed trust policy. For a new publisher, pass
`--publisher-key NAME=PATH_TO_PUBLIC_KEY` and confirm its fingerprint once.

<details>
<summary>Deutsch</summary>

# Signiertes Controller-Add-on hinzufügen

`bin/control addon add NAME=HTTPS_URL` zeigt die Vorschau für den bestehenden
Controller. Kanal und registrierte Add-ons bleiben erhalten. Nach Prüfung des
Plans mit `--apply PLAN_SHA256` übernehmen.

Für einen unbekannten Herausgeber den öffentlichen Schlüssel mit
`--publisher-key NAME=PFAD_ZUM_PUBLIC_KEY` angeben und dessen Fingerabdruck
einmal bestätigen.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "command",
  "ref": "addon",
  "title": "Signiertes Controller-Add-on hinzufügen",
  "documented": true,
  "fields": [
    {
      "id": "action",
      "label": "Aktion",
      "description": "Registriert ein Add-on über die signierte Release-Vorschau.",
      "type": "string",
      "choices": [
        "add"
      ],
      "default": "add",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "positional",
        "name": "action"
      }
    },
    {
      "id": "source",
      "label": "Add-on-Quelle",
      "description": "Modulname und HTTPS-Repository als NAME=HTTPS_URL.",
      "type": "string",
      "required": true,
      "sensitive": false,
      "binding": {
        "kind": "positional",
        "name": "source"
      }
    },
    {
      "id": "publisher",
      "label": "Öffentlicher Herausgeberschlüssel",
      "description": "Optionales NAME=PFAD für einen noch nicht vertrauten Herausgeber.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--publisher-key"
      }
    },
    {
      "id": "apply",
      "label": "Geprüfter Plan",
      "description": "SHA-256 aus der Vorschau zur ausdrücklichen Übernahme.",
      "type": "string",
      "required": false,
      "sensitive": false,
      "binding": {
        "kind": "option",
        "name": "--apply"
      }
    }
  ],
  "sources": [
    "bin/control.d/addon.json",
    "bin/control.d/addon.sh",
    "tools/release_bootstrap.py",
    "tools/release_policy.py"
  ],
  "source_hashes": {
    "bin/control.d/addon.json": "2c0cca3fc9cbc4d3a224cdba0b057f644461b07066eebd4ffb46d359cbb93468",
    "bin/control.d/addon.sh": "f83e4d0559045b09e61d9f1a7b8a9fd6b54e0dfa448fab1dc2f5ebe6c071e9d0",
    "tools/release_bootstrap.py": "8606a043b0b26eda15300b9f7e7f2ecaaedd0f084d59b5949434e2ec0bc94e23",
    "tools/release_policy.py": "dba3cbaedb15d9a62c1be8a90643f9147379cc678ad0a74b093715ea5c05015c"
  },
  "i18n": {
    "de": {
      "title": "Signiertes Controller-Add-on hinzufügen",
      "description": "`bin/control addon add NAME=HTTPS_URL` zeigt die Vorschau für den bestehenden\nController. Kanal und registrierte Add-ons bleiben erhalten. Nach Prüfung des\nPlans mit `--apply PLAN_SHA256` übernehmen.",
      "fields": {
        "action": {
          "label": "Aktion",
          "description": "Registriert ein Add-on über die signierte Release-Vorschau."
        },
        "source": {
          "label": "Add-on-Quelle",
          "description": "Modulname und HTTPS-Repository als NAME=HTTPS_URL."
        },
        "publisher": {
          "label": "Öffentlicher Herausgeberschlüssel",
          "description": "Optionales NAME=PFAD für einen noch nicht vertrauten Herausgeber."
        },
        "apply": {
          "label": "Geprüfter Plan",
          "description": "SHA-256 aus der Vorschau zur ausdrücklichen Übernahme."
        }
      }
    },
    "en": {
      "title": "Add a signed controller add-on",
      "description": "Run `bin/control addon add NAME=HTTPS_URL` to preview the addition to the\ninstalled controller. The existing channel and registered add-ons are\npreserved. Add `--apply PLAN_SHA256` only after reviewing the plan.",
      "fields": {
        "action": {
          "label": "Action",
          "description": "Preview registration of a signed add-on release."
        },
        "source": {
          "label": "Add-on source",
          "description": "Module name and HTTPS repository as NAME=HTTPS_URL."
        },
        "publisher": {
          "label": "Publisher public key",
          "description": "Optional NAME=PATH for an unknown publisher."
        },
        "apply": {
          "label": "Reviewed plan",
          "description": "SHA-256 from the preview to approve application."
        }
      }
    }
  }
}
```

</details>
