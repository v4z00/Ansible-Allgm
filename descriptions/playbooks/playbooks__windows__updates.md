# Windows Update

Run `ansible-playbook playbooks/windows/updates.yml --limit INVENTORY_HOST`
to search the update source configured on the machine. The default search
covers critical updates, security updates and update rollups. Optional updates
are omitted. Set `windows_update_categories`, `windows_update_accept` or
`windows_update_reject` for a different selection. The existing Windows
Update policy is retained unless `windows_update_source` is set explicitly.

For a planned change, set `windows_update_state` to `downloaded` or
`installed` and `windows_update_apply: true`. Check mode searches.
Set `windows_update_reboot: true` for automatic reboot during installation.
Hosts are processed one at a time. The play checks domain controller services
and replication before and after package installation. Other hosts get a
WinRM connectivity check after installation.

[Ansible Windows Update module](https://docs.ansible.com/projects/ansible/latest/collections/ansible/windows/win_updates_module.html)
