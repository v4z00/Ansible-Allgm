# Build standard Windows GPO tasks

> SYSTEM installation with SMB log delivery and background execution with an existing user wrapper have been verified in a domain pilot. Verify fresh wrapper installation in the target environment.

Copy a JSON or [YAML example](../../examples/windows/gpo-preferences.yml.example) to private configuration, set your AD DNS name and list the
signed PowerShell entry points under `\\<domain>\SYSVOL\<domain>\scripts`.
Use `tools/gpo_tasks.py` with Python 3.9 or newer. A task ID is stable within its
profile. Each generated task gets a predictable Ansible name and preference UID.
Choose computer scope for SYSTEM startup or calendar tasks and user scope for
interactive logon or calendar tasks. Both scopes support `{"type":"immediate"}`
for a GPP immediate task. The daily and weekly triggers use client local
time. User task names include the logged-on domain and user. Scripts inherit the
target's PowerShell execution policy. The `background`
option starts PowerShell hidden. A script can call a site-specific wrapper itself.

```bash
python3 tools/gpo_tasks.py /private/tasks.json
python3 tools/gpo_tasks.py /private/tasks.json --output /private/task-xml-v1
```

The first command previews the task names. The second writes `ScheduledTasks.xml`
for each configured scope in a new directory. Set `enabled: false` to publish a
disabled task in a later revision. Omitting a task or unlinking the GPO can leave
the existing task on clients. Use the native removal workflow for retirement.
Arguments and SYSVOL sources are readable to their target accounts. Keep secrets
in protected host configuration. For migrations with custom identities,
Item-Level Targeting or a private wrapper, a hash-pinned native task item can be
carried in the same schema with `native: {"file":"…/ScheduledTasks.xml","uid":"…","sha256":"…"}`
in place of the generated trigger and options. Pass the reviewed, private
`--native-root` and declare the relative SYSVOL PowerShell `script`.
The compiler preserves the source action, execution account and target filters.
Use a separate profile per source GPO to retain its boundaries.
Native task UIDs must be distinct within a generated policy.

## PS Wrapper and local administrator tiers

Use a computer startup task to run the approved signed wrapper installer from
SYSVOL. A user task with `wrapper.executable` runs the preinstalled local
wrapper in the interactive user's context. The compiler supplies
`-ScriptPath` and the selected SYSVOL entry point. Set optional wrapper-specific
`arguments` on the wrapper mapping. Manage the wrapper binary and its signed
installer as reviewed site artifacts and publish the PowerShell installer via
the existing SYSVOL script profile workflow.

Use `local_admins` with an `admin_group` and `computer_group` per tier.
Both values are domain-qualified AD security group names. The computer
membership filter scopes an additive update to the built-in Administrators
group selected by SID. Set `computer_group_sid` to pin the filter to an AD
group identity. Use `action: remove` for a deliberate membership retirement.
Link these policies only in the intended workstation or member-server scopes.
Removing a tier from YAML alone does not remove a membership that was already
applied. [Microsoft Local Users and Groups](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-gppref/4b6788a7-c106-4e55-9cfc-1a52bb786e86)

## Prepare an unlinked GPMC candidate

In GPMC create a dedicated unlinked seed GPO with one disabled scheduled task for
each selected scope. Name each placeholder `Ansible GPO Task Seed` and use the
current Task Scheduler action type instead of a legacy or immediate task. Keep
this GPO restricted to the placeholders. Back it up into an empty folder. If you also use `local_admins`, put a
single disabled computer Local Users and Groups item without members in that
seed. A local-admin-only seed may omit the task placeholders.

```bash
python3 tools/gpo_tasks.py /private/tasks.json \
  --seed /private/gpmc-task-seed --output /private/gpmc-task-candidate-v1
```

Only the copy's `ScheduledTasks.xml` files are generated. The GPMC metadata stays
with the copy. Transfer the candidate privately to the GPO management host, then
set `initial_backup.path` and `initial_backup.id` on a **new** topic in the
existing `windows_gpo` role. Use the backup ID from the build output. Preview on
the single designated writer before applying. Read the imported task definitions
back in GPMC and test the trigger on a pilot client. Set links manually after that
check. For revisions, use a new target topic with a distinct display name and keep
the old GPO for rollback. The framework keeps the same task IDs across revisions.

The compiler and the standard backup layout have offline tests. Confirm native
GPMC import of the generated backup and client registration in your pilot.
[Example](../../examples/windows/gpo-tasks.json.example) · [GPO role](../commands/windows-gpo.md) · [Microsoft Scheduled Tasks specification](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-gppref/d7e12f74-a7bc-4aea-9d30-dd7f7ff2b922)

## Deutsch

> SYSTEM-Installation mit SMB-Protokollablage und Hintergrundaufruf mit vorhandenem Benutzer-Wrapper wurden im Domänenpilot geprüft. Die Erstinstallation des Wrappers in der Zielumgebung prüfen.

Das Framework nimmt eine private YAML- oder JSON-Datei mit Domäne, signierten SYSVOL-Skripten,
Trigger und Ausführungskontext an. Ohne `--output` läuft eine Vorschau. Ein frisches
Zielverzeichnis erhält entweder XML-Dateien oder mit `--seed` die Kopie einer
vorbereiteten GPMC-Sicherung. Importiere den Kandidaten über `initial_backup` in
ein neues GPO-Objekt und prüfe ihn dort. Verknüpfungen und Pilotzuordnung setzt du
in GPMC. Sonderaufgaben, eigene Konten und Infrastrukturwerte pflegst du separat.
