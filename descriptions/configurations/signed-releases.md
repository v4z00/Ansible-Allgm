# Signed controller releases

## Publish a release

Check the manifest against the approved commit. Use a dedicated Ed25519 signing key on the release workstation. GitHub access and release-signing credentials are kept separately. A release tag signs its commit and a JSON message with the project, module, channel and exact tag name.

```bash
git -c gpg.format=ssh -c user.signingKey=/secure/release-key \
  tag -s v1.1.0 -m '{"schema":"ansible-controller-release-v1","module":"Allgm","origin":"https://github.com/v4z00/ansible-allgm.git","channel":"stable","tag":"v1.1.0"}' APPROVED_COMMIT
```

For `staging/v1.1.0-test.1`, use the `staging` channel and its dedicated key. Keep `VERSION.txt` at `1.1.0` and increment the numeric test suffix for the next preview. Publish additional stable releases under new tags. The same contract applies to Homelab and each independent Git add-on.

## Provision controller trust

Use the independently authenticated provisioning channel to obtain the installer
bundle and the authorized fingerprints. The bundle includes
`tools/release_bootstrap.py`, `tools/release_trust.py`, `tools/release_policy.py`,
`tools/release-publishers/`, `scripts/controller_i18n.py` and `lib/i18n/`.
Compare the two public fingerprints and confirm once. A previously installed
controller policy is reused. Keep the provisioning copy root-owned and protected
against writes by other accounts.

For GitHub sources the checker reads the tag reference and its signed tag object metadata first. It verifies the tag ID and SSH signature locally against the policy, then requests the exact commit. Login checks stop after verifying the tag. A missing, invalid or revoked signature blocks the code download.

Install the independently authenticated policy and keys under `/etc/ansible-controller/release-trust/`. Example `policy.json` for Allgm:

```text
{
  "schema": 1,
  "generation": 1,
  "modules": {
    "Allgm": {
      "url": "https://github.com/v4z00/Ansible-Allgm.git",
      "stable": {"minimum": "v1.1.0", "allowed_signers": "allgm-stable", "revoked": "revoked"},
      "staging": {"minimum": "staging/v1.1.0-test.1", "allowed_signers": "allgm-staging", "revoked": "revoked"}
    }
  }
}
```

Each signer file contains an allowed principal, `namespaces="git"` and the public key. An initially empty `revoked` file may later contain public keys, one per line without principal, or an OpenSSH KRL. Increase `generation` when replacing the policy and key files. Use independently authenticated delivery for the rotation and allow the two verification keys during the overlap. For an incident, pause configured cron updates, deploy the revised policy and revoke the old key before resuming updates. Keep the highest installed releases and policy generation under `/var/lib/ansible-controller/releases/` outside the controller backup.

For rotation, `release_bootstrap.py --rotate-trust DIRECTORY` verifies a
`rotation.json` manifest with schema `ansible-controller-release-policy-v1`
and a `files` mapping from names to SHA-256. Include `policy.json` and every
referenced allowed-signers and revocation file. Both `stable.sig` and
`staging.sig` must be OpenSSH detached signatures over the exact manifest
bytes (`git` namespace) from their previously authorized channel keys.
The new generation must increase. No private key is deployed.

`bin/control addon add NAME=HTTPS_URL` previews an addition to the signed
installed controller. The bootstrap reuses the publisher trust from the
signed Allgm catalog or an installed rule. For an unknown publisher,
pass `--publisher-key NAME=PATH_TO_PUBLIC_KEY` and confirm the fingerprint
once for the selected channel. For private modules, use the protected external
token file. An optional `unsigned_preview_until` ISO date allows a transition
warning in preview; installation, apply and cron still require signatures.

For the optional Homelab add-on, use
`bin/control addon add Homelab-Addon=https://github.com/v4z00/Ansible-Homelab.git`
once the channel has a signed Allgm release containing this catalog entry and
a signed add-on release at or above `1.0.0`. No publisher-key file is needed
for this source. Allgm verifies the exact signed `Homelab` predecessor tag
listed in its catalog, against the existing Homelab policy in that channel.
The new tag must verify with the **same SSH fingerprint**, even when an
existing policy allows several keys. A mismatch leaves publisher trust
unchanged. Stable and Staging have separate predecessor tags and rules.
For offline installation, include the listed predecessor tag alongside the
new tag in the Homelab add-on bundle. The bundled Git namespace principal is
`ansible-controller-release`; the tag message must bind the module
`Homelab-Addon` and canonical origin `https://github.com/v4z00/ansible-homelab.git`.
An old `Homelab` tag cannot authenticate the add-on. Both module IDs use the
same remote tag namespace: if the newest tag in a channel binds the new ID,
an old profile client rejects it rather than falling back to an older tag.

## Install and preview

```bash
sudo /usr/bin/python3 -I -B /usr/local/lib/ansible-controller/tools/release_bootstrap.py --profile Allgm --lang en
```

For an isolated pilot, add `--staging --target /path/to/test-controller`. The bootstrap uses signed staging tags and records the installed versions with their `s` prefix.

For an existing controller, pause configured update cron jobs, take a backup, then run the provisioned bootstrap with `--update`. Use its reviewed hash with `--update --apply PLAN_SHA256`. To supply signed releases offline, pass one `--bundle NAME=/path/release.bundle` per module. The bootstrap verifies those exact objects and runs the installer from a fresh checkout. After migration, use `bin/control update-check --remote` and `bin/control update-check --apply`. The interactive login notice shows these two commands when a signed update is available. Cron remains a separate operator choice.

### Rollback and automatic updates

The installer checks the minimum version and tag identity again while holding the controller lock. Each rollback blocks the withdrawn tag object for automatic updates, including after another rollback. An explicit apply clears only the selected release's block. Pause automatic updates before restoring an older controller that does not understand multiple blocks. Verify the release history before resuming them.

## Deutsch

Signiere den geprüften Commit mit `git tag -s`, `gpg.format=ssh` und einem eigenen Ed25519-Schlüssel. Die Tag-Nachricht enthält Quelle, Modul, Kanal und Tagname gemäß dem Beispiel. Stabile Tags verwenden `vX.Y.Z`. Staging benutzt einen getrennten Schlüssel und Tags wie `staging/vX.Y.Z-test.1`.

Stelle Bootstrap, öffentliche Schlüssel und Richtlinie unabhängig vom GitHub-Checkout bereit. Unter `/etc/ansible-controller/release-trust/` erhält jede Quelle ihre eigene Zuordnung aus Modul, Kanal, Schlüsseldatei und Mindestversion. GitHub liefert zuerst nur Tag-Referenz und Tag-Metadaten. Der Prüfer fordert die Update-Dateien erst an, wenn Tag-ID und SSH-Signatur gültig sind. Beim Login genügt die Prüfung der Metadaten. Bei Rotation beide Schlüssel kurzfristig zulassen und anschließend die Richtliniengeneration erhöhen. Verwende bei einem Widerruf die Sperrliste und verteile die überarbeitete Richtlinie, bevor vorhandene Cronjobs wieder Updates übernehmen.

Starte den bereitgestellten Bootstrap als root, für Homelab mit `--profile Homelab`. Ein Bestandscontroller verwendet zuerst `--update` und anschließend `--update --apply PLAN_SHA256` mit der geprüften Vorschau. Ein eigenes Add-on benötigt vorher seine lokale Vertrauensregel. Beim Login erscheinen verfügbare Updates kurz in Rot. `bin/control update-check --remote` zeigt die Vorschau, `bin/control update-check --apply` übernimmt. Ein Cronjob bleibt optional.

Der Installer prüft Mindestversion und Tag-Identität erneut unter der Controller-Sperre. Nach mehreren Rollbacks bleiben alle zurückgenommenen Tag-Objekte für automatische Updates gesperrt. Eine ausdrückliche Übernahme entsperrt nur das gewählte Release. Automatische Updates vor der Rückkehr zu älterem Code ohne Mehrfachsperren pausieren und die Historie vor dem Fortsetzen prüfen.

## Local development checkout / Lokaler Entwicklungs-Checkout

**English.** Normal installation requires provenance supplied by
`release_bootstrap.py`. For an isolated development controller, explicitly pass
`--unverified-local-checkout` to `bin/install-controller`. The receipt records the
unverified state and `bin/control update-check` displays it until a signed
migration succeeds. `--export-code` remains available for preparing offline release trees.

**Deutsch.** Die reguläre Installation benötigt den Nachweis von
`release_bootstrap.py`. Für einen separaten Entwicklungscontroller lässt
`bin/install-controller --unverified-local-checkout` einen lokalen Checkout zu.
Im Installationsnachweis steht der ungeprüfte Status. `bin/control update-check`
zeigt ihn bis zur erfolgreichen signierten Migration an. `--export-code` bleibt
für Offline-Releasebäume verfügbar.
