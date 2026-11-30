# Prepare Windows LAPS in Active Directory

> **WIP** — Domain-client acceptance for password rotation and allowed or denied retrieval is pending. Die Clientabnahme für Rotation und erlaubten oder abgewiesenen Abruf steht aus.

Run `ansible-playbook playbooks/windows/laps_ad.yml --limit windows_domain_controllers`
from the configured controller. The default run reads the schema, domain mode
and, when OUs are selected, their delegated extended rights.

Set the site variables below if Ansible should prepare the delegation.

~~~yaml
windows_laps_ad_organizational_units:
  - 'OU=Clients,DC=example,DC=org'
windows_laps_ad_reader_group: LAPS-Readers
windows_laps_ad_reader_group_ou: 'OU=Groups,DC=example,DC=org'
windows_laps_ad_reset_group: ''
~~~

Preview the delegation with a single writable DC, the site variables and
`-e '{"windows_laps_ad_apply_delegation":true}' --check`. After reviewing the
existing extended rights, apply with the same scope. The role adds computer
SELF permissions, grants the reader group access and optionally delegates
expiration resets to a separate existing group. Provide a group-creation OU
to permit creation of a missing reader group. Existing memberships and
unrelated grants are preserved.

If the forest lacks the Windows LAPS attributes, preview
`-e '{"windows_laps_ad_update_schema":true}' --check` on the schema master.
Apply the schema change separately using the intended schema administrator and
then recheck schema replication on the other DCs. Encrypted storage requires
a Windows Server 2016 or newer domain functional level.

Deploy an unlinked LAPS GPO topic using the [GPO example](../../examples/windows/gpo.yml.example).
Use the reported reader-group SID if the same group should decrypt passwords.
A custom local account must already exist when the policy applies. Without a
custom account, Windows LAPS selects the built-in administrator by RID.
Keep DSRM password management in a separate policy scoped to DCs when needed.
Set the selected OU links in GPMC, with a small client pilot first.

If GPMC uses a central store, install the shipped LAPS ADMX and its matching
language files there. Check policy application, rotation and authorized
retrieval on a pilot client. Keep password values out of reports. See
[Microsoft's Windows LAPS deployment guide](https://learn.microsoft.com/en-us/windows-server/identity/laps/laps-scenarios-windows-server-active-directory).
