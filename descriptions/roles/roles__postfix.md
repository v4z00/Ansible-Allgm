# Role postfix

Role: `roles/postfix`.

Task names as written in the role:

- Validate the Postfix configuration
- Install Postfix packages
- Deploy Postfix main.cf
- Determine the sender address for this host
- Deploy the sender canonical map
- Write SASL credentials
- Enable Postfix

The parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.

## Parameters

The listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.

Set `postfix_relay_host` and `postfix_relay_port` for the endpoint. Both
authenticated and IP-authorized relays use system trust by default, including
internal roots installed by CA distribution. For an override, set
`postfix_relay_ca_src` to an absolute controller path to a public PEM bundle;
A0 verifies and stages the exact file. `postfix_relay_tls_name` defaults to the
relay hostname. Set it if the certificate uses a different DNS name.
`tls_validate_certs.postfix_relay` inherits `tls_validate_certs_default`.
When true a STARTTLS probe verifies the name and chain before writing
`main.cf`; false still requires encryption. IP authorization uses
`postfix_relay_auth_enabled: false`.

## Sources and maintenance

- `roles/postfix/tasks/main.yml`
- `roles/postfix/tasks/configure.yml`
- `roles/postfix/tasks/verify_relay_tls.yml`

Maintain this description and its source hashes together when the code changes. The database stores a cache.

<details>
<summary>Deutsch</summary>

# Rolle postfix

Rolle: `roles/postfix`.

Im Bestand definierte Aufgaben:

- Validate the Postfix configuration
- Install Postfix packages
- Deploy Postfix main.cf
- Determine the sender address for this host
- Deploy the sender canonical map
- Write SASL credentials
- Enable Postfix

Die Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.


## Parameter und maschinenlesbarer Vertrag

Die Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind
als solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.
Vertrauliche Werte werden nicht dokumentiert.

Endpunkt mit `postfix_relay_host` und `postfix_relay_port` setzen. Relays mit
SMTP-Authentifizierung oder IP-Freigabe verwenden standardmäßig die System-CAs,
einschließlich verteilter Stamm-CAs. Ein absolutes `postfix_relay_ca_src`
überschreibt den Truststore mit einem öffentlichen PEM-Bundle; A0 stellt
die geprüfte Datei bereit. Bei abweichendem Zertifikatsnamen
`postfix_relay_tls_name` setzen. `tls_validate_certs.postfix_relay` erbt
`tls_validate_certs_default`: Bei `true` prüft ein STARTTLS-Handshake Name
und Kette vor der Postfix-Konfiguration; bei `false` bleibt TLS Pflicht.
Bei IP-Freigabe `postfix_relay_auth_enabled: false` setzen.

## Quellen und Pflege

- `roles/postfix/tasks/main.yml`
- `roles/postfix/tasks/configure.yml`
- `roles/postfix/tasks/verify_relay_tls.yml`

Diese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen
Beschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.

</details>

<details>
<summary>Catalog metadata (JSON)</summary>

```json
{
  "schema_version": 1,
  "kind": "role",
  "ref": "roles/postfix",
  "title": "Rolle postfix",
  "documented": false,
  "fields": [],
  "constraints": [],
  "sources": [
    "roles/postfix/tasks/main.yml",
    "roles/postfix/tasks/configure.yml",
    "roles/postfix/tasks/verify_relay_tls.yml"
  ],
  "source_hashes": {
    "roles/postfix/tasks/main.yml": "7964ac4f81cd0da4427e75d0d23af388bd46927a0042be6d641908ceba2cbd34",
    "roles/postfix/tasks/configure.yml": "fee4465632036f8a3aeb40196fc0dd8c4ecc69afb6cb4fc358ddf295d574e1ec",
    "roles/postfix/tasks/verify_relay_tls.yml": "ff28a077456690e88cc3dd9a9b6793e4f0e52698a9af7245129a5161e089b9bc"
  },
  "i18n": {
    "de": {
      "title": "Rolle postfix",
      "description": "# Rolle postfix\n\nRolle: `roles/postfix`.\n\nIm Bestand definierte Aufgaben:\n\n- Validate the Postfix configuration\n- Install Postfix packages\n- Deploy Postfix main.cf\n- Determine the sender address for this host\n- Deploy the sender canonical map\n- Write SASL credentials\n- Enable Postfix\n\nDie Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\nEndpunkt mit `postfix_relay_host` und `postfix_relay_port` setzen. Relays mit\nSMTP-Authentifizierung oder IP-Freigabe verwenden standardmäßig die System-CAs,\neinschließlich verteilter Stamm-CAs. Ein absolutes `postfix_relay_ca_src`\nüberschreibt den Truststore mit einem öffentlichen PEM-Bundle; A0 stellt\ndie geprüfte Datei bereit. Bei abweichendem Zertifikatsnamen\n`postfix_relay_tls_name` setzen. `tls_validate_certs.postfix_relay` erbt\n`tls_validate_certs_default`: Bei `true` prüft ein STARTTLS-Handshake Name\nund Kette vor der Postfix-Konfiguration; bei `false` bleibt TLS Pflicht.\nBei IP-Freigabe `postfix_relay_auth_enabled: false` setzen.\n\n## Quellen und Pflege\n\n- `roles/postfix/tasks/main.yml`\n- `roles/postfix/tasks/configure.yml`\n- `roles/postfix/tasks/verify_relay_tls.yml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {}
    },
    "en": {
      "title": "Role postfix",
      "description": "# Role postfix\n\nRole: `roles/postfix`.\n\nTask names as written in the role:\n\n- Validate the Postfix configuration\n- Install Postfix packages\n- Deploy Postfix main.cf\n- Determine the sender address for this host\n- Deploy the sender canonical map\n- Write SASL credentials\n- Enable Postfix\n\nThe parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\nSet `postfix_relay_host` and `postfix_relay_port` for the endpoint. Both\nauthenticated and IP-authorized relays use system trust by default, including\ninternal roots installed by CA distribution. For an override, set\n`postfix_relay_ca_src` to an absolute controller path to a public PEM bundle;\nA0 verifies and stages the exact file. `postfix_relay_tls_name` defaults to the\nrelay hostname. Set it if the certificate uses a different DNS name.\n`tls_validate_certs.postfix_relay` inherits `tls_validate_certs_default`.\nWhen true a STARTTLS probe verifies the name and chain before writing\n`main.cf`; false still requires encryption. IP authorization uses\n`postfix_relay_auth_enabled: false`.\n\n## Sources and maintenance\n\n- `roles/postfix/tasks/main.yml`\n- `roles/postfix/tasks/configure.yml`\n- `roles/postfix/tasks/verify_relay_tls.yml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {}
    }
  }
}
```

</details>
