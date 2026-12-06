# Team and customer operations / Betrieb im Team und für Kunden

[English](#english) · [Deutsch](#deutsch)

## English

### Isolate each customer

Run a dedicated controller per customer. Give it its own inventory, host and
group variables, encrypted secrets, SSH or WinRM access, and local job database.
Keep the reusable roles and templates in Git. Keep customer-specific addresses,
credentials, configuration and backup contents in the customer's private
storage. Assign an operator and a deputy for each controller.

Choose notification channels for each customer after privacy approval. Record
the approved recipients, message content, provider and retention policy.
Protect recipient credentials on the corresponding controller. Confirm with
a representative test that reports reach the intended recipients.

### Rehearse recovery

Rehearse controller and SSS recovery every six months and after material
changes to backups, trust or the recovery procedure. Use an isolated
environment for the exercise.

1. Restore the controller's data and private configuration from its backup.
   Provision the trusted release policy independently and use the [signed
   installer](signed-releases.md) to reinstall the intended version.
2. Check inventory resolution, the job database and a read-only command
   against a test target. Verify that restoration does not enable scheduled
   changes or cause real notifications in the isolated environment.
3. Exercise the SSS recovery procedure separately with the documented quorum
   and a representative test secret on an offline system. Record whether the
   quorum, instructions and tools were sufficient. Keep shares and recovered
   credentials out of the report.
4. Record the date, owner, backup reference, expected and actual results,
   elapsed time, remediation owner, due date and next exercise.

| Date / owner | Component / backup reference | Expected / actual | Duration | Follow-up / due date | Next exercise |
| --- | --- | --- | --- | --- | --- |
| YYYY-MM-DD / role | Controller or SSS / reference | Expected result / pass or fail | hh:mm | Action / owner / date | YYYY-MM-DD |

### Protect releases

Protect `main` with a required pull request, successful CI status checks and
disabled force pushes. Use `staging` to test changes before promoting reviewed
commits. A wider rollout still needs staged deployment batches with explicit
approval and a central view of controller versions, health and pending updates.

## Deutsch

### Kunden voneinander trennen

Pro Kunde einen eigenen Controller mit separatem Inventar, eigenen Host- und
Gruppenvariablen, verschlüsselten Secrets, SSH- oder WinRM-Zugängen und einer
eigenen Job-Datenbank betreiben. Wiederverwendbare Rollen und Vorlagen liegen
in Git. Kundenspezifische Adressen, Zugangsdaten, Konfigurationen und
Sicherungsinhalte gehören in die private Ablage des jeweiligen Kunden. Pro
Controller einen zuständigen Betreiber und eine Vertretung benennen.

Benachrichtigungskanäle pro Kunde nach Datenschutzfreigabe auswählen.
Freigegebene Empfänger, Nachrichteninhalte, Anbieter und Aufbewahrung
dokumentieren. Zugangsdaten der Empfänger auf dem jeweiligen Controller
schützen. Mit einer repräsentativen Testnachricht den richtigen Empfängerkreis
bestätigen.

### Wiederherstellung üben

Controller- und SSS-Wiederherstellung halbjährlich und nach wesentlichen
Änderungen an Sicherungen, Vertrauensrichtlinien oder dem Wiederherstellungsverfahren
in einer isolierten Umgebung üben.

1. Daten und private Konfiguration des Controllers aus der Sicherung
   wiederherstellen. Die Vertrauensrichtlinie unabhängig bereitstellen und
   mit dem [signierten Installer](signed-releases.md#deutsch) die gewünschte
   Version installieren.
2. Inventarauflösung, Job-Datenbank und einen lesenden Befehl gegen ein
   Testziel prüfen. Sicherstellen, dass die Wiederherstellung in der
   Testumgebung keine geplanten Änderungen oder echten Nachrichten auslöst.
3. Das SSS-Verfahren separat mit dokumentiertem Quorum und einem
   repräsentativen Testgeheimnis offline durchspielen. Festhalten, ob Quorum,
   Anleitung und Werkzeuge ausgereicht haben. Anteile und wiederhergestellte
   Zugangsdaten bleiben außerhalb des Protokolls.
4. Datum, Verantwortung, Sicherungsreferenz, Soll- und Ist-Ergebnis, Dauer,
   nötige Maßnahmen mit Zuständigkeit und Frist sowie den nächsten Test
   dokumentieren.

| Datum / Verantwortung | Komponente / Sicherungsreferenz | Soll / Ist | Dauer | Maßnahme / Frist | Nächster Test |
| --- | --- | --- | --- | --- | --- |
| JJJJ-MM-TT / Rolle | Controller oder SSS / Referenz | Soll-Ergebnis / bestanden oder offen | hh:mm | Maßnahme / Zuständigkeit / Datum | JJJJ-MM-TT |

### Releases schützen

Für `main` einen Pull Request und erfolgreiche CI-Prüfungen voraussetzen
und Force-Pushes sperren. Änderungen in `staging` testen und geprüfte Commits
anschließend freigeben. Für eine größere Verbreitung fehlen noch ein
gestaffelter Rollout mit Freigabe je Gruppe und eine zentrale Übersicht über
Controller-Versionen, Zustand und ausstehende Updates.
