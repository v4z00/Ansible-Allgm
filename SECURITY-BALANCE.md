# Sicherheit mit Augenmaß

1. Funktionierende Automatik absichern und erhalten. Zeitpläne nutzen die kanonische Registry statt Erkennungsregeln für Befehlsnamen; der Controller prüft die erlaubte Betriebsart vor dem Einrichten und Ausführen.
2. Eigene Infrastruktur automatisiert über verifiziertes SSH (bereits bekannte Hostkeys) oder TLS beziehen. Pakete, Dateien und Zertifikate an die vertrauenswürdige Quelle binden.
3. Vertrauensmodell für Drittanbieter offen, wird gesondert entschieden.
4. Nur ohne geprüften Kanal eine einmalige Bestätigung verlangen. Bestätigtes Vertrauen für folgende Läufe wiederverwenden.
5. Bei falscher Signatur, Zertifikats-, Hash- oder Hostkey-Abweichung oder fremden Objekten nur die betroffene Rolle, das Profil oder den Host stoppen. Optionale Daten ableiten. Ausgeschaltete Features und nicht zuständige oder nicht konfigurierte Teile sind erwartete Skips. Konfigurierte, unerwartet übersprungene oder fehlgeschlagene Teile mit Grund als Fehler ausweisen. Unabhängige Aufgaben weiter ausführen; Exitstatus, Zusammenfassung und konfigurierte Benachrichtigungen müssen das Fehlerergebnis behalten.
6. Neue Pflichtangaben begründen; ableitbare Angaben als optional behandeln.
7. Eigenständige Neustartbefehle können `approval` als Standard und zusätzlich `automatic` als zulässigen Modus deklarieren. Nur ein explizit automatisch konfigurierter Job führt den Neustart-Handler aus; eine Erinnerung führt keinen Handler aus. Die betriebliche Freigabe für echte Neustarts gilt separat. Nach-Update-Neustarts werden dadurch nicht aktiviert. AllSigned und Hostkey-Prüfung bleiben verpflichtend.
8. Der Controller legt die verwalteten Komponenten an und verteilt sie.
9. Für neue Bezugswege den gemeinsamen Controller-Mechanismus verwenden. Keine parallelen Downloader oder Hostkey-Vertrauensregeln für einzelne Rollen.

## Controller-Quellen

`scripts/trusted_source.py` stellt SSH mit strikter Hostkey-Prüfung bereit,
liest Dateien, SHA-256-Werte und öffentliche Zertifikate über diesen Kanal
und berechnet SHA-256 für bereitgestellte Controller-Dateien. Der SSH-Port
kommt aus der OpenSSH-Konfiguration; unbekannte oder geänderte Schlüssel
werden nicht angenommen. Einen optionalen Pin gegen den ermittelten Wert
prüfen, bevor Daten bereitgestellt werden. Der private Controller-Cache
speichert geprüfte Kopien nach SHA-256; `sources.jsonl` protokolliert
Quelltyp, Artefakt, bekannte Version und Hash ohne Zugangsdaten oder Inhalte.
