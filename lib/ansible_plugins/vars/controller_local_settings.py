# Allgm controller: host_group_vars plus private additive local settings.
from __future__ import annotations

DOCUMENTATION = """
    name: controller_local_settings
    short_description: Load group_vars/host_vars and add private controller settings
    requirements:
        - Enabled instead of host_group_vars by the Allgm controller environment
    description:
        - Loads group_vars and host_vars exactly like ansible.builtin.host_group_vars.
        - Without the optional private file .local/controller-settings.yml the result is
          exactly that of host_group_vars.
        - With the file, missing feature switches and listed settings are added to the
          group all, and to every group_vars, host_vars or playbook group_vars level
          that defines the same feature map or listed mapping. Existing entries are
          never replaced; every overlap stops the run with the key name only.
        - Per-host additions extend host_backup_paths or set host_backup_kinds for
          the named inventory host.
    options:
      stage:
        ini:
          - key: stage
            section: vars_host_group_vars
        env:
          - name: ANSIBLE_VARS_PLUGIN_STAGE
      _valid_extensions:
        default: [".yml", ".yaml", ".json"]
        description:
          - Check all of these extensions when looking for variable files.
        env:
          - name: ANSIBLE_YAML_FILENAME_EXT
        ini:
          - key: yaml_valid_extensions
            section: defaults
        type: list
        elements: string
    extends_documentation_fragment:
      - vars_plugin_staging
"""

import importlib.util  # noqa: E402 - Ansible plugins document options before imports.
import os  # noqa: E402 - Ansible plugins document options before imports.
from pathlib import Path  # noqa: E402 - Ansible plugins document options before imports.

from ansible.errors import AnsibleError  # noqa: E402 - Ansible plugins document options before imports.
from ansible.inventory.group import InventoryObjectType  # noqa: E402 - Ansible plugins document options before imports.
from ansible.inventory.helpers import sort_groups  # noqa: E402 - Ansible plugins document options before imports.
from ansible.plugins.vars.host_group_vars import VarsModule as HostGroupVars  # noqa: E402 - Ansible plugins document options before imports.
from ansible.utils.vars import combine_vars  # noqa: E402 - Ansible plugins document options before imports.

ROOT = Path(__file__).resolve().parents[3]
_MODULE = None


def _settings_module():
    """Load the shared validator privately, without changing sys.path."""
    global _MODULE  # noqa: PLW0603
    if _MODULE is None:
        spec = importlib.util.spec_from_file_location(
            '_allgm_controller_local_settings', ROOT / 'scripts/controller_local_settings.py'
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _MODULE = module
    return _MODULE


class VarsModule(HostGroupVars):
    REQUIRES_ENABLED = True
    is_stateless = True

    def _local(self):
        module = _settings_module()
        try:
            return module, module.load(ROOT)
        except module.LocalSettingsError as error:
            raise AnsibleError(str(error)) from None

    def get_vars(self, loader, path, entities, cache=True):
        if not isinstance(entities, list):
            entities = [entities]
        module, local = self._local()
        if local is None:
            # Without the private file this is exactly host_group_vars.
            return super().get_vars(loader, path, entities, cache=cache)
        own_inventory = os.path.realpath(path) in {str(ROOT), str(ROOT / 'inventory')}
        data = {}
        for entity in entities:
            found = super().get_vars(loader, path, [entity], cache=cache)
            try:
                found = combine_vars(found, self._supplement(module, local, loader, path, entity, found, own_inventory))
            except module.LocalSettingsError as error:
                kind = 'host' if entity.base_type is InventoryObjectType.HOST else 'group'
                raise AnsibleError(f'{error} [{kind} {entity.name}]') from None
            data = combine_vars(data, found)
        return data

    def _level(self, module, local, entity, found, own_inventory):
        """Supplemented values for one entity at its own precedence level."""
        is_host = entity.base_type is InventoryObjectType.HOST
        if not is_host and entity.name == 'all' and own_inventory:
            # Inventory-file vars of all rank below group_vars/all; both form the base.
            return module.contributions(combine_vars(dict(entity.get_vars()), found), local)
        level = dict(found)
        if own_inventory and is_host:
            # Inventory-file host vars rank directly below host_vars files at the same level.
            inventory = {key: value for key, value in entity.get_vars().items() if key not in found}
            level = {**inventory, **found}
        elif own_inventory and entity.name != 'all':
            conflicts = module.inventory_group_conflicts(local, entity.get_vars())
            if conflicts:
                raise module.LocalSettingsError(
                    'Im Inventar dieser Gruppe definiert; Ergänzung wäre nicht eindeutig.', ', '.join(conflicts)
                )
        if not own_inventory:
            keys = module.host_keys(local) & set(level)
            if keys:
                raise module.LocalSettingsError('Playbook-Variablen würden die Ergänzung verdecken.', ', '.join(keys))
        return module.level_contributions(level, local)

    def _supplement(self, module, local, loader, path, entity, found, own_inventory):
        result = self._level(module, local, entity, found, own_inventory)
        if entity.base_type is not InventoryObjectType.HOST or not own_inventory:
            return result
        if entity.name not in local['hosts']:
            return result
        own = self._level_values(entity, found) | result
        inherited = self._inherited(module, local, loader, path, entity)
        return result | module.host_contributions(entity.name, own, inherited, local)

    @staticmethod
    def _level_values(entity, found):
        inventory = dict(entity.get_vars())
        return {**inventory, **found}

    def _inherited(self, module, local, loader, path, host):
        """Effective group values for this host in Ansible's precedence order."""
        groups = sort_groups(host.get_groups())
        keys = module.host_keys(local)
        values = {}
        for group in groups:
            for key in keys & set(group.get_vars()):
                values[key] = group.get_vars()[key]
        for group in groups:
            found = super().get_vars(loader, path, [group])
            found = combine_vars(found, self._level(module, local, group, found, True))
            for key in keys & set(found):
                values[key] = found[key]
        return values
