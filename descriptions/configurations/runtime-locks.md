# Runtime dependency locks / Laufzeit-Lockdateien

## English

Setup accepts only the SHA-256 hashes in the verified controller source. Regular Python packages use wheels. Optional Kerberos support builds the locked `pykerberos` source with separately locked build tools and without pip build isolation. Debian supplies the Kerberos headers and compiler. Setup validates the exact collection list, versions and archive hashes before handing any archive to Galaxy.

To refresh, edit the applicable `.in` file or `requirements-extra.yml`, then run from the repository root with pip-tools installed.

```sh
pip-compile --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host -o requirements-controller.txt requirements-controller.in
pip-compile --generate-hashes --strip-extras --no-emit-index-url --no-emit-trusted-host -o templates/windows/requirements-kerberos.txt templates/windows/requirements-kerberos.in
pip-compile --generate-hashes --allow-unsafe --strip-extras --no-emit-index-url --no-emit-trusted-host -o templates/windows/requirements-kerberos-build.txt templates/windows/requirements-kerberos-build.in
python3 tools/collection_lock.py refresh
```

The collection refresh uses the Galaxy release metadata and checks the downloaded archive against it. Review package changes and verify installation for supported Python versions before committing. The pre-commit hook generates the controller manifest.

## Deutsch

Die Einrichtung akzeptiert ausschließlich die SHA-256-Werte aus dem verifizierten Controller-Quellstand. Reguläre Python-Pakete kommen als Wheels. Für Kerberos wird der festgeschriebene `pykerberos`-Quellcode mit separat festgeschriebenen Build-Werkzeugen und ohne pip-Build-Isolation gebaut. Debian liefert Kerberos-Header und Compiler. Vor dem Aufruf von Galaxy prüft die Einrichtung die vollständige Collection-Liste, jede exakte Version und jeden Archiv-Hash.

Zum Aktualisieren die betreffende `.in`-Datei oder `requirements-extra.yml` bearbeiten und im Repo-Stamm die obigen Befehle mit installiertem pip-tools ausführen. Die Collection-Aktualisierung prüft den Download gegen die Galaxy-Release-Metadaten. Paketänderungen prüfen und auf den unterstützten Python-Versionen testen. Der Pre-commit-Hook erzeugt das Controller-Manifest.
