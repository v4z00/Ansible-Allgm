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

Use `postfix_relay_host` and `postfix_relay_port` for the endpoint. Both
authenticated and IP-authorized relays require TLS with certificate chain and
name verification. `postfix_relay_tls_name` defaults to the relay hostname;
set it explicitly when connecting through an address or alias that differs from
the relay certificate's DNS name. Authenticated relays use the system CA bundle
by default. For a private CA, set `postfix_relay_ca_src` to the absolute controller
path of its public PEM bundle. An IP-authorized relay requires this bundle and
`postfix_relay_auth_enabled: false`.

## Sources and maintenance

- `roles/postfix/tasks/main.yml`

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

Endpunkt mit `postfix_relay_host` und `postfix_relay_port` setzen. Mit und ohne
SMTP-Authentifizierung sind TLS, Zertifikatskette und Zertifikatsname zu prüfen.
`postfix_relay_tls_name` verwendet standardmäßig den Relay-Hostnamen. Wenn der
Endpunkt vom DNS-Namen im Zertifikat abweicht, den Namen ausdrücklich setzen.
Authentifizierte Relays verwenden standardmäßig die System-CAs. Bei privater
CA den absoluten Controller-Pfad zum öffentlichen PEM-Bundle in
`postfix_relay_ca_src` angeben. Bei IP-Freigabe sind dieses Bundle und
`postfix_relay_auth_enabled: false` erforderlich.

## Quellen und Pflege

- `roles/postfix/tasks/main.yml`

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
    "roles/postfix/tasks/main.yml"
  ],
  "source_hashes": {
    "roles/postfix/tasks/main.yml": "62fb0dd62b61e9f5163bcd2286c50afbfd580d87f6aaff13ebc99f9b26e41115"
  },
  "i18n": {
    "de": {
      "title": "Rolle postfix",
      "description": "# Rolle postfix\n\nRolle: `roles/postfix`.\n\nIm Bestand definierte Aufgaben:\n\n- Validate the Postfix configuration\n- Install Postfix packages\n- Deploy Postfix main.cf\n- Determine the sender address for this host\n- Deploy the sender canonical map\n- Write SASL credentials\n- Enable Postfix\n\nDie Parameterliste beschreibt vorhandene oeffentliche Defaults. Task-interne Fakten, Registerwerte und Hostsecrets werden nicht in Eingabeparameter umgedeutet.\n\n\n## Parameter und maschinenlesbarer Vertrag\n\nDie Angaben stammen aus den aufgefuehrten Quellen. Fehlende Erklaerungen sind\nals solche markiert. Defaults sind Hinweise und werden nicht automatisch gesetzt.\nVertrauliche Werte werden nicht dokumentiert.\n\nEndpunkt mit `postfix_relay_host` und `postfix_relay_port` setzen. Mit und ohne\nSMTP-Authentifizierung sind TLS, Zertifikatskette und Zertifikatsname zu prüfen.\n`postfix_relay_tls_name` verwendet standardmäßig den Relay-Hostnamen. Wenn der\nEndpunkt vom DNS-Namen im Zertifikat abweicht, den Namen ausdrücklich setzen.\nAuthentifizierte Relays verwenden standardmäßig die System-CAs. Bei privater\nCA den absoluten Controller-Pfad zum öffentlichen PEM-Bundle in\n`postfix_relay_ca_src` angeben. Bei IP-Freigabe sind dieses Bundle und\n`postfix_relay_auth_enabled: false` erforderlich.\n\n## Quellen und Pflege\n\n- `roles/postfix/tasks/main.yml`\n\nDiese Datei ist die Pflegequelle fuer Mensch und Add-on. Bei Codeaenderungen\nBeschreibung und Quellhashs gemeinsam pruefen. Die Datenbank ist nur Cache.",
      "fields": {}
    },
    "en": {
      "title": "Role postfix",
      "description": "# Role postfix\n\nRole: `roles/postfix`.\n\nTask names as written in the role:\n\n- Validate the Postfix configuration\n- Install Postfix packages\n- Deploy Postfix main.cf\n- Determine the sender address for this host\n- Deploy the sender canonical map\n- Write SASL credentials\n- Enable Postfix\n\nThe parameters list public role defaults. Internal facts, registered values and private host credentials are not form inputs.\n\n## Parameters\n\nThe listed sources define these parameters. Missing documentation is indicated. Defaults are informational. Credentials are omitted.\n\nUse `postfix_relay_host` and `postfix_relay_port` for the endpoint. Both\nauthenticated and IP-authorized relays require TLS with certificate chain and\nname verification. `postfix_relay_tls_name` defaults to the relay hostname;\nset it explicitly when connecting through an address or alias that differs from\nthe relay certificate's DNS name. Authenticated relays use the system CA bundle\nby default. For a private CA, set `postfix_relay_ca_src` to the absolute controller\npath of its public PEM bundle. An IP-authorized relay requires this bundle and\n`postfix_relay_auth_enabled: false`.\n\n## Sources and maintenance\n\n- `roles/postfix/tasks/main.yml`\n\nMaintain this description and its source hashes together when the code changes. The database stores a cache.",
      "fields": {}
    }
  }
}
```

</details>
