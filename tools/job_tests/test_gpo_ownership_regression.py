"""A5 regression: GPO ownership migration, stored-GUID binding and link neutrality.

The PowerShell cases run the real ``windows_gpo`` manager template (including
every file it embeds) and the real ``Set-WinRMHttpsGpo.ps1`` against mocked
ActiveDirectory, GroupPolicy and NetSecurity cmdlets. No domain, credentials or
network are used; SYSVOL paths are mapped into a temporary directory. The tests
only observe recorded cmdlet calls, the mocked GPO objects and the returned
result; they do not reimplement the ownership decision.

A5 contract under test (names live in the constants below):

* Controller receipts reach the writer as ``-Receipts`` JSON
  ``{"<dns domain>": {"<profile>": "<guid>"}}``; the writer returns new or
  confirmed receipts as rows ``{"domain", "profile", "guid"}``.
* Ownership is ``Marker + GUID``: description starts with
  ``[Ansible-Allgm-Owner:<scope>:<profile>]`` and the controller stores the GUID.
* Migration happens automatically only with the previous management evidence:
  ``windows_gpo``: configured name prefix plus the former profile marker
  ``[Ansible-Allgm:<profile>]``; WinRM: configured name plus the former
  receipt from earlier controller management. The generic old WinRM installer
  description is insufficient by itself.
* Without that evidence a GPO is never adopted or modified, including a
  same-named or prefixed one. A receipt for another domain or profile is no
  evidence.
* The stored GUID wins over the display name (rename-safe). A stored GUID that no
  longer exists is refused without creating a replacement.
* Own GPOs are updated whether linked or not. Links are never created, changed,
  removed or disabled. An unlinked GPO succeeds and is reported as a notice.
* A refusal is either an exception or an entry in ``result.failures`` for the
  profile; in both cases nothing may be written.

``test_a5_*`` cases describe A5 behaviour and were red against the code before
A5. ``test_guard_*`` cases protect behaviour that already held before A5.
"""

import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from jinja2 import Environment, StrictUndefined

ROOT = Path(__file__).resolve().parents[2]
PWSH = os.environ.get('PWSH') or shutil.which('pwsh')

_spec = importlib.util.spec_from_file_location('a5_gpo_plan', ROOT / 'roles/windows_gpo/filter_plugins/gpo_plan.py')
gpo_plan = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(gpo_plan)

DOMAIN = 'example.invalid'
PREFIX = 'Ansible: '
OWN = '11111111-1111-4111-8111-111111111111'
FOREIGN = '22222222-2222-4222-8222-222222222222'
MISSING = '33333333-3333-4333-8333-333333333333'
BOUND_PLAN = 'Migration bisher gebundener GPO'
BACKUP_TAG = '[Ansible-Allgm-Backup:'

# Contract names.
GPO_SCOPE = 'windows_gpo'
GPO_PROFILE = 'security'
WINRM_SCOPE = 'winrm_https_gpo'
WINRM_PROFILE = 'winrm-https'
WINRM_NAME = 'WinRM HTTPS'
WINRM_LEGACY_DESCRIPTION = 'Managed by Set-WinRMHttpsGpo.ps1.'
GPO_COMMENT = ' Managed policy settings; unrelated entries preserved.'
UNLINKED_NOTICE = 'unlinked'

LINK_COMMANDS = {'New-GPLink', 'Set-GPLink', 'Remove-GPLink', 'Set-GPInheritance'}
LINK_ATTRIBUTES = {'gplink', 'gpoptions'}
MUTATING_COMMANDS = {
    'New-GPO',
    'Remove-GPO',
    'Rename-GPO',
    'Backup-GPO',
    'Import-GPO',
    'Set-GPRegistryValue',
    'Set-ADObject',
    'New-NetFirewallRule',
    'Set-NetFirewallRule',
    'Save-NetGPO',
    'Write-Sysvol',
    'Remove-GpoBackupEntry',
} | LINK_COMMANDS


def owner_marker(scope, profile):
    return f'[Ansible-Allgm-Owner:{scope}:{profile}]'


def legacy_marker(profile):
    return f'[Ansible-Allgm:{profile}]'


def stored(guid, profile, domain=DOMAIN):
    """Controller receipt store content for one domain and profile."""
    return {domain: {profile: guid}}


def row(guid, profile, domain=DOMAIN):
    """Receipt row returned by a writer for the controller to save."""
    return {'domain': domain, 'profile': profile, 'guid': guid}


# Shared mocks. Every call that could change AD, SYSVOL or links is recorded.
COMMON_MOCKS = r"""
$global:Calls = New-Object System.Collections.Generic.List[object]
function Record([string]$Command, $Guid, [hashtable]$Data = @{}) {
    $global:Calls.Add(@{command=$Command; guid=$(if ($Guid) { ([guid]$Guid).ToString() }); data=$Data})
}
function Find-Gpo($Guid) { $global:Objects | Where-Object { $_.Id -eq [guid]$Guid } }
function Import-Module { param($Name, $ErrorAction) }
function Get-ADDomain { param($Identity, $Current)
    [pscustomobject]@{
        DNSRoot=$global:Domain; PDCEmulator='dc.example.invalid'; DistinguishedName='DC=example,DC=invalid'
    }
}
function Get-GPO { param([switch]$All, $Guid, $Name, $Domain, $Server, $ErrorAction)
    if ($All) { return $global:Objects }
    $found = if ($PSBoundParameters.ContainsKey('Guid')) { Find-Gpo $Guid } else {
        $global:Objects | Where-Object DisplayName -eq $Name
    }
    if (-not $found) { throw ('GPO {0}{1} was not found in the {2} domain.' -f $Guid, $Name, $global:Domain) }
    $found
}
function New-GPO { param($Name, $Comment, $Domain, $Server, $ErrorAction)
    $object = [pscustomobject]@{Id=[guid]::NewGuid(); DisplayName=$Name; Description=$Comment}
    $global:Objects += @($object)
    $global:Values[$object.Id] = @{}
    $global:Linked[$object.Id] = $false
    $global:Extensions[$object.Id] = ''
    Record 'New-GPO' $object.Id @{name=$Name}
    $object
}
function Remove-GPO { param($Guid, $Name, $Domain, $Server, $ErrorAction, $Confirm) Record 'Remove-GPO' $Guid }
function Rename-GPO { param($Guid, $Name, $TargetName, $Domain, $Server, $ErrorAction) Record 'Rename-GPO' $Guid }
function Backup-GPO { param($Guid, $Name, $Path, $Comment, $Domain, $Server, $ErrorAction)
    Record 'Backup-GPO' $Guid @{comment=[string]$Comment}
    $global:BackupClock++
    $entry = [pscustomobject]@{
        Id=[guid]::NewGuid(); GpoId=[guid]$Guid; Comment=[string]$Comment
        Timestamp=([datetime]'2026-06-01').AddMinutes($global:BackupClock)
    }
    $global:Backups += @($entry)
    $entry
}
# Stand-in for the GPMC COM layer in Get-GpoBackupCatalog.ps1.
function Get-GpoBackupCatalog { param($BackupRoot) $global:Backups }
function Remove-GpoBackupEntry { param($Entry)
    Record 'Remove-GpoBackupEntry' $Entry.GpoId @{id=([guid]$Entry.Id).ToString()}
    $global:Backups = @($global:Backups | Where-Object { $_.Id -ne $Entry.Id })
}
function Import-GPO { param($BackupId, $Path, $TargetGuid, $Domain, $Server, $ErrorAction)
    Record 'Import-GPO' $TargetGuid
}
function New-GPLink { Record 'New-GPLink' $null; throw 'Link changes are forbidden.' }
function Set-GPLink { Record 'Set-GPLink' $null; throw 'Link changes are forbidden.' }
function Remove-GPLink { Record 'Remove-GPLink' $null; throw 'Link changes are forbidden.' }
function Set-GPInheritance { Record 'Set-GPInheritance' $null; throw 'Link changes are forbidden.' }
function Get-GPOReport { param($Guid, $Name, $ReportType, $Domain, $Server, $ErrorAction, $Path)
    $object = Find-Gpo $Guid
    if (-not $object) { throw 'Report for an unknown GPO.' }
    if ($ReportType -ne 'Xml') { return '<html><body>report</body></html>' }
    $links = if ($global:Linked[$object.Id]) {
        '<LinksTo><SOMName>Servers</SOMName><SOMPath>example.invalid/Servers</SOMPath>' +
            '<Enabled>true</Enabled><NoOverride>false</NoOverride></LinksTo>'
    } else { '' }
    '<?xml version="1.0" encoding="utf-16"?><GPO xmlns="http://www.microsoft.com/GroupPolicy/Settings">' +
        '<Name>' + [Security.SecurityElement]::Escape($object.DisplayName) + '</Name>' + $links + '</GPO>'
}
function Get-ADObject { param($Identity, $Server, $Properties, $SearchBase, $LDAPFilter, $ErrorAction)
    if ($LDAPFilter) { return @([pscustomobject]@{Name='Example CA'}) }
    $match = [regex]::Match([string]$Identity, '^CN=\{([0-9A-Fa-f-]{36})\},CN=Policies,CN=System,')
    if (-not $match.Success) { throw 'Unexpected AD object.' }
    $object = Find-Gpo $match.Groups[1].Value
    if (-not $object) { throw 'GPO container not found.' }
    [pscustomobject]@{
        description=[string]$object.Description
        gPCMachineExtensionNames=$global:Extensions[$object.Id]
        versionNumber=5
    }
}
function Set-ADObject { param($Identity, $Server, $Replace, $Add, $Remove, $Clear, $ErrorAction)
    $keys = @()
    foreach ($table in @($Replace, $Add, $Remove)) { if ($table) { $keys += @($table.Keys) } }
    if ($Clear) { $keys += @($Clear) }
    $match = [regex]::Match([string]$Identity, '^CN=\{([0-9A-Fa-f-]{36})\},CN=Policies,CN=System,')
    $guid = if ($match.Success) { $match.Groups[1].Value }
    Record 'Set-ADObject' $guid @{identity=[string]$Identity; attributes=($keys -join ',')}
    if ($guid -and $Replace) {
        if ($Replace.ContainsKey('description')) { (Find-Gpo $guid).Description = $Replace['description'] }
        if ($Replace.ContainsKey('gPCMachineExtensionNames')) {
            $global:Extensions[[guid]$guid] = $Replace['gPCMachineExtensionNames']
        }
    }
}
function Initialize-World($World) {
    $global:Domain = 'example.invalid'
    $global:Objects = @()
    $global:Values = @{}
    $global:Linked = @{}
    $global:Extensions = @{}
    $global:BackupClock = 0
    $global:Backups = @(foreach ($item in @($World.backups)) {
        if ($item) {
            [pscustomobject]@{
                Id=[guid]$item.id; GpoId=[guid]$item.gpo_id; Comment=[string]$item.comment
                Timestamp=([datetime]'2026-01-01').AddMinutes([int]$item.minute)
            }
        }
    })
    foreach ($item in $World.gpos) {
        $id = [guid]$item.id
        $global:Objects += @([pscustomobject]@{Id=$id; DisplayName=$item.name; Description=$item.description})
        $global:Linked[$id] = [bool]$item.linked
        $global:Extensions[$id] = ''
        $values = @{}
        if ($item.values) { foreach ($p in $item.values.PSObject.Properties) { $values[$p.Name] = $p.Value } }
        $global:Values[$id] = $values
    }
}
function Get-WorldState {
    @($global:Objects | ForEach-Object {
        @{
            id=$_.Id.ToString(); name=$_.DisplayName; description=[string]$_.Description
            linked=[bool]$global:Linked[$_.Id]; values=$global:Values[$_.Id]
        }
    })
}
function Get-BackupState {
    @($global:Backups | ForEach-Object {
        @{id=([guid]$_.Id).ToString(); gpo_id=([guid]$_.GpoId).ToString(); comment=[string]$_.Comment}
    })
}
"""

GPO_HARNESS = (
    r"""
param([string]$Manager, [string]$WorldPath, [string]$PlanPath, [string]$OutPath)
$ErrorActionPreference = 'Stop'
"""
    + COMMON_MOCKS
    + r"""
function Get-GpoRegistrySnapshot { param($Root, $StringNames)
    $id = [guid]([regex]::Match($Root, '\{([0-9A-Fa-f-]{36})\}$').Groups[1].Value)
    $copy = @{}
    foreach ($key in $global:Values[$id].Keys) { $copy[$key] = $global:Values[$id][$key] }
    $copy
}
function Set-GPRegistryValue { param($Guid, $Key, $ValueName, $Type, $Value, $Domain, $Server, $ErrorAction)
    Record 'Set-GPRegistryValue' $Guid @{name=$ValueName}
    $global:Values[[guid]$Guid][($Key + '\' + $ValueName).ToLowerInvariant()] = $Value
}
$world = Get-Content -Raw -LiteralPath $WorldPath | ConvertFrom-Json
Initialize-World $world
$runs = New-Object System.Collections.Generic.List[object]
foreach ($checkMode in @($world.check_modes)) {
    $global:Ansible = @{CheckMode=[bool]$checkMode; Changed=$false; Result=$null}
    $before = $global:Calls.Count
    $failure = $null
    $parameters = @{
        Plan=(Get-Content -Raw -LiteralPath $PlanPath); Domain=''; Server=''; BackupRoot=$world.backup_root
        Receipts=$world.receipts; PreviousReceipts=$world.previous_receipts; ShowDiff=$false
        BackupKeep=[int]$world.backup_keep
    }
    # A writer without receipt support must fail on behaviour, not on parameter binding.
    $known = (Get-Command $Manager).Parameters
    foreach ($name in @($parameters.Keys)) { if (-not $known.ContainsKey($name)) { $parameters.Remove($name) } }
    try { & $Manager @parameters }
    catch { $failure = $_.Exception.Message }
    $runs.Add(@{
        error=$failure; changed=[bool]$global:Ansible.Changed; result=$global:Ansible.Result; first_call=$before
    })
}
$state = @{
    runs=@($runs.ToArray()); calls=@($global:Calls.ToArray()); gpos=@(Get-WorldState); backups=@(Get-BackupState)
}
[IO.File]::WriteAllText($OutPath, ($state | ConvertTo-Json -Depth 30))
"""
)

WINRM_HARNESS = (
    r"""
param([string]$Script, [string]$WorldPath, [string]$WorkRoot, [string]$OutPath)
$ErrorActionPreference = 'Stop'
"""
    + COMMON_MOCKS
    + r"""
# Map \\dc\SYSVOL\... into the temporary directory. Everything else keeps its path.
function Map([string]$Path) {
    $mapped = $Path -replace '^\\\\dc\.example\.invalid\\SYSVOL\\', ($global:WorkRoot + '/sysvol/')
    $mapped -replace '\\', '/'
}
function Join-Path { param($Path, $ChildPath) Map ($Path + '\' + $ChildPath) }
function Split-Path { param($Path, [switch]$Parent) [IO.Path]::GetDirectoryName((Map $Path)) }
function Test-Path { param($LiteralPath, $Path, $PathType)
    $raw = [string]$LiteralPath + [string]$Path
    $mapped = Map $raw
    if ($PathType -eq 'Leaf') { return [IO.File]::Exists($mapped) -or [IO.File]::Exists($raw) }
    [IO.File]::Exists($mapped) -or [IO.Directory]::Exists($mapped) -or [IO.File]::Exists($raw)
}
function New-Item { param($Path, $ItemType, [switch]$Force)
    $target = Map $Path
    if ($target -match '/Policies/\{([0-9A-Fa-f-]{36})\}') { Record 'Write-Sysvol' $Matches[1] @{path=$target} }
    $null = [IO.Directory]::CreateDirectory($target)
}
function Select-String { param($LiteralPath, $Pattern)
    [pscustomobject]@{Matches=@([pscustomobject]@{Groups=@($null, [pscustomobject]@{Value='5'})})}
}
function Get-AuthenticodeSignature { param($LiteralPath, $FilePath)
    [pscustomobject]@{Status='Valid'; SignerCertificate=[pscustomobject]@{Thumbprint=('A' * 40)}}
}
function Get-ADRootDSE { param($Server)
    [pscustomobject]@{configurationNamingContext='CN=Configuration,DC=example,DC=invalid'}
}
function Get-GPRegistryValue { param($Guid, $Name, $Key, $ValueName, $Domain, $Server, $ErrorAction)
    $values = $global:Values[[guid]$Guid]
    $key = ($Key + '\' + $ValueName).ToLowerInvariant()
    if ($values -and $values.ContainsKey($key)) { return [pscustomobject]@{Value=$values[$key]} }
    if ($ErrorAction -eq 'SilentlyContinue') { return $null }
    throw 'Registry value not found.'
}
function Set-GPRegistryValue { param($Guid, $Name, $Key, $ValueName, $Type, $Value, $Domain, $Server, $ErrorAction)
    Record 'Set-GPRegistryValue' $Guid @{name=$ValueName}
    $global:Values[[guid]$Guid][($Key + '\' + $ValueName).ToLowerInvariant()] = $Value
}
$global:Rules = @{}
function Open-NetGPO { param($PolicyStore, $DomainController)
    Record 'Open-NetGPO' $null @{store=$PolicyStore}
    $PolicyStore
}
function Get-NetFirewallRule { param($GPOSession, $PolicyStore)
    $store = if ($GPOSession) { $GPOSession } else { $PolicyStore }
    if ($global:Rules.ContainsKey($store)) { $global:Rules[$store] }
}
function Get-NetFirewallAddressFilter { param($GPOSession, $PolicyStore, $AssociatedNetFirewallRule)
    [pscustomobject]@{RemoteAddress=$AssociatedNetFirewallRule.RemoteAddress}
}
function Get-NetFirewallPortFilter { param($GPOSession, $PolicyStore, $AssociatedNetFirewallRule)
    [pscustomobject]@{LocalPort='5986'; Protocol='TCP'}
}
function New-NetFirewallRule { param($Name, $Profile, $Enabled, $Direction, $Action, $Protocol, $LocalPort,
        $RemoteAddress, $GPOSession, $PolicyStore, $DisplayName)
    Record 'New-NetFirewallRule' $null @{store=$GPOSession}
    $global:Rules[$GPOSession] = [pscustomobject]@{Name=$Name; Profile=$Profile; Enabled=$Enabled; Action=$Action;
        Direction=$Direction; DisplayName=$DisplayName; RemoteAddress=@($RemoteAddress)}
}
function Set-NetFirewallRule { param($Name, $Profile, $Enabled, $Direction, $Action, $Protocol, $LocalPort,
        $RemoteAddress, $GPOSession, $PolicyStore, $NewDisplayName)
    Record 'Set-NetFirewallRule' $null @{store=$(if ($GPOSession) { $GPOSession } else { $PolicyStore })}
}
function Save-NetGPO { param($GPOSession) Record 'Save-NetGPO' $null @{store=$GPOSession} }
$global:WorkRoot = $WorkRoot
$world = Get-Content -Raw -LiteralPath $WorldPath | ConvertFrom-Json
Initialize-World $world
$runs = New-Object System.Collections.Generic.List[object]
for ($index = 0; $index -lt [int]$world.runs; $index++) {
    $global:Ansible = @{Changed=$false}
    $parameters = @{}
    foreach ($p in $world.parameters.PSObject.Properties) { $parameters[$p.Name] = $p.Value }
    $parameters.RemoteAddress = @($world.parameters.RemoteAddress)
    if ($world.run_parameters -and $index -lt @($world.run_parameters).Count) {
        foreach ($p in @($world.run_parameters)[$index].PSObject.Properties) { $parameters[$p.Name] = $p.Value }
    }
    # A writer without receipt support must fail on behaviour, not on parameter binding.
    $known = (Get-Command $Script).Parameters
    foreach ($name in @($parameters.Keys)) { if (-not $known.ContainsKey($name)) { $parameters.Remove($name) } }
    $before = $global:Calls.Count
    $failure = $null
    $output = $null
    try { $output = @(& $Script @parameters) | Select-Object -Last 1 }
    catch { $failure = $_.Exception.Message }
    $runs.Add(@{error=$failure; changed=[bool]$global:Ansible.Changed; output=$output; first_call=$before})
}
$state = @{
    runs=@($runs.ToArray()); calls=@($global:Calls.ToArray()); gpos=@(Get-WorldState); backups=@(Get-BackupState)
}
[IO.File]::WriteAllText($OutPath, ($state | ConvertTo-Json -Depth 30))
"""
)


def gpo_object(gpo_id, name, description, linked=False, values=None):
    return {'id': gpo_id, 'name': name, 'description': description, 'linked': linked, 'values': values or {}}


def as_list(value):
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def backup_entry(backup_id, gpo_id, comment, minute):
    return {'id': backup_id, 'gpo_id': gpo_id, 'comment': comment, 'minute': minute}


def carry(state):
    """GPO objects after a run, as input for the next independent run."""
    return [
        gpo_object(item['id'], item['name'], item['description'], item['linked'], item.get('values') or {})
        for item in as_list(state['gpos'])
    ]


class OwnershipCase(unittest.TestCase):
    """Common assertions on recorded calls and mocked GPO objects."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.directory = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_pwsh(self, harness, arguments, world):
        (self.directory / 'world.json').write_text(json.dumps(world))
        script = self.directory / 'harness.ps1'
        script.write_text(harness)
        out = self.directory / 'out.json'
        result = subprocess.run(
            [PWSH, '-NoProfile', '-NonInteractive', '-File', str(script), *arguments, '-OutPath', str(out)],
            capture_output=True,
            text=True,
            timeout=120,
            cwd=self.directory,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = json.loads(out.read_text(encoding='utf-8-sig'))
        self.assert_no_link_changes(state)
        return state

    def calls(self, state, start=0, end=None):
        return as_list(state['calls'])[start:end]

    def gpo(self, state, gpo_id):
        return next(item for item in as_list(state['gpos']) if item['id'] == gpo_id)

    def writes(self, state, start=0):
        return {c['guid'] for c in self.calls(state, start) if c['command'] == 'Set-GPRegistryValue'}

    def assert_no_link_changes(self, state):
        for call in self.calls(state):
            self.assertNotIn(call['command'], LINK_COMMANDS, call)
            if call['command'] == 'Set-ADObject':
                attributes = {item.lower() for item in str(call['data'].get('attributes', '')).split(',') if item}
                self.assertFalse(attributes & LINK_ATTRIBUTES, call)

    def assert_untouched(self, state, gpo_id, description):
        self.assertEqual(self.gpo(state, gpo_id)['description'], description)
        touched = [c for c in self.calls(state) if c['command'] in MUTATING_COMMANDS and c.get('guid') == gpo_id]
        self.assertEqual(touched, [])

    def assert_no_mutation(self, state, start=0, end=None):
        self.assertEqual([c for c in self.calls(state, start, end) if c['command'] in MUTATING_COMMANDS], [])

    def assert_no_creation(self, state):
        self.assertEqual([c for c in self.calls(state) if c['command'] == 'New-GPO'], [])

    def assert_backup_first(self, state, gpo_id, owner, start=0):
        """The first write of a run is a tagged Backup-GPO of the existing GPO."""
        mutating = [c for c in self.calls(state, start) if c['command'] in MUTATING_COMMANDS]
        self.assertTrue(mutating)
        self.assertEqual((mutating[0]['command'], mutating[0]['guid']), ('Backup-GPO', gpo_id), mutating[:3])
        self.assertEqual(mutating[0]['data']['comment'], BACKUP_TAG + owner + ']')

    def backup_ids(self, state, gpo_id=None):
        return {b['id'] for b in as_list(state.get('backups')) if gpo_id is None or b['gpo_id'] == gpo_id}


@unittest.skipUnless(PWSH, 'PowerShell runtime required')
class WindowsGpoOwnership(OwnershipCase):
    """Real roles/windows_gpo/templates/manage.ps1.j2 with mocked AD/GPMC."""

    def setUp(self):
        super().setUp()
        role = ROOT / 'roles/windows_gpo'

        # Same rendering as tools/windows_tests/test_windows_gpo.py: only the SYSVOL snapshot
        # reader and the GPMC COM backup catalog are replaced by in-memory mocks.
        def lookup(kind, path, rstrip=False):
            stubbed = ('/Get-GpoRegistrySnapshot.ps1', '/Get-GpoBackupCatalog.ps1')
            return '' if path.endswith(stubbed) else Path(path).read_text()

        text = (role / 'templates/manage.ps1.j2').read_text()
        rendered = Environment(undefined=StrictUndefined).from_string(text).render(role_path=str(role), lookup=lookup)
        self.manager = self.directory / 'manage.ps1'
        self.manager.write_text(rendered)
        topic = {'id': GPO_PROFILE, 'name': 'Security', 'settings': {'winrm_basic': False}}
        self.profile = gpo_plan.plan([topic], PREFIX)['profiles'][0]
        value = self.profile['values'][0]
        self.setting = (value['key'] + '\\' + value['name']).lower()
        self.desired = value['value']
        self.name = self.profile['name']
        self.assertEqual(self.name, PREFIX + 'Security')
        self.owner = owner_marker(GPO_SCOPE, GPO_PROFILE) + GPO_COMMENT
        self.legacy = legacy_marker(GPO_PROFILE) + GPO_COMMENT

    def drift(self):
        return {self.setting: 1 - self.desired}

    def matching(self):
        return {self.setting: self.desired}

    def run_manager(
        self, gpos, receipts=None, check_modes=(False,), previous_receipts=None, profiles=None, backups=None, keep=10
    ):
        (self.directory / 'plan.json').write_text(json.dumps({'schema': 1, 'profiles': profiles or [self.profile]}))
        world = {
            'gpos': gpos,
            'check_modes': list(check_modes),
            'receipts': json.dumps(receipts or {}),
            'previous_receipts': json.dumps(previous_receipts or {}),
            'backup_root': str(self.directory / 'backups'),
            'backup_keep': keep,
            'backups': backups or [],
        }
        arguments = ['-Manager', str(self.manager), '-WorldPath', str(self.directory / 'world.json')]
        return self.run_pwsh(GPO_HARNESS, [*arguments, '-PlanPath', str(self.directory / 'plan.json')], world)

    def profile_row(self, run):
        self.assertIsNone(run['error'])
        self.assertEqual(as_list(run['result'].get('failures')), [])
        return as_list(run['result']['profiles'])[0]

    def assert_refused(self, run):
        failures = as_list((run['result'] or {}).get('failures'))
        refused = run['error'] is not None or any(f.get('profile') == GPO_PROFILE for f in failures)
        self.assertTrue(refused, run)

    # Guards: held before A5 and must stay green.

    def test_guard_prefixed_namesake_without_previous_marker_is_never_touched(self):
        for description in ('Manual policy', GPO_COMMENT.strip(), legacy_marker('other') + GPO_COMMENT):
            for check in (True, False):
                with self.subTest(description=description, check_mode=check):
                    gpos = [gpo_object(FOREIGN, self.name, description, linked=True, values=self.drift())]
                    state = self.run_manager(gpos, check_modes=(check,))
                    self.assert_refused(state['runs'][0])
                    self.assert_untouched(state, FOREIGN, description)
                    self.assert_no_creation(state)

    def test_guard_receipt_from_other_domain_or_profile_is_no_evidence(self):
        for receipts in (stored(FOREIGN, GPO_PROFILE, 'other.invalid'), stored(FOREIGN, 'other')):
            with self.subTest(receipts=receipts):
                gpos = [gpo_object(FOREIGN, self.name, 'Manual policy', values=self.drift())]
                state = self.run_manager(gpos, receipts)
                self.assert_refused(state['runs'][0])
                self.assert_untouched(state, FOREIGN, 'Manual policy')
                self.assert_no_creation(state)

    def test_guard_missing_receipt_guid_does_not_adopt_a_namesake(self):
        gpos = [gpo_object(FOREIGN, self.name, 'Manual policy', linked=True, values=self.drift())]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE))
        self.assert_refused(state['runs'][0])
        self.assert_untouched(state, FOREIGN, 'Manual policy')
        self.assert_no_creation(state)

    def test_guard_renamed_own_gpo_never_hands_over_to_a_new_namesake(self):
        gpos = [
            gpo_object(OWN, 'Security (Servers)', self.owner, linked=True, values=self.drift()),
            gpo_object(FOREIGN, self.name, 'Manual policy', linked=True, values=self.drift()),
        ]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE))
        result = self.profile_row(state['runs'][0])
        self.assertIn('foreign', result['notice'])
        self.assertEqual(self.writes(state), {OWN})
        self.assert_untouched(state, FOREIGN, 'Manual policy')
        self.assert_no_creation(state)

    def test_a5_unmarked_prefixed_gpo_requires_previous_controller_receipt(self):
        state = self.run_manager(
            [gpo_object(OWN, self.name, 'Manual policy', values=self.drift())],
            previous_receipts=stored(OWN, GPO_PROFILE),
        )
        run = state['runs'][0]
        self.assertEqual(self.profile_row(run)['status'], 'migrated')
        self.assertIn(row(OWN, GPO_PROFILE), as_list(run['result']['receipts']))

    def test_a5_foreign_profile_leaves_independent_profiles_runnable(self):
        second = {**self.profile, 'id': 'independent', 'name': 'Ansible: Unrelated'}
        state = self.run_manager(
            [gpo_object(FOREIGN, self.name, 'Manual policy')],
            profiles=[self.profile, second],
        )
        run = state['runs'][0]
        self.assert_refused(run)
        self.assertIn('independent', [item['profile'] for item in as_list(run['result']['receipts'])])
        self.assert_untouched(state, FOREIGN, 'Manual policy')

    # A5 behaviour: red before A5.

    def test_a5_prefixed_gpo_with_previous_marker_migrates_to_marker_and_guid(self):
        gpos = [gpo_object(OWN, self.name, self.legacy, linked=True, values=self.drift())]
        state = self.run_manager(gpos)
        run = state['runs'][0]
        result = self.profile_row(run)
        self.assertEqual(result['gpo_id'], OWN)
        self.assertEqual(result['status'], 'migrated')
        self.assertTrue(result['linked'])
        self.assertTrue(self.gpo(state, OWN)['description'].startswith(owner_marker(GPO_SCOPE, GPO_PROFILE)))
        self.assertEqual(self.writes(state), {OWN})
        self.assert_no_creation(state)
        self.assertIn(row(OWN, GPO_PROFILE), as_list(run['result']['receipts']))

    def test_a5_current_marker_recovers_a_missing_receipt_after_creation(self):
        state = self.run_manager([gpo_object(OWN, self.name, self.owner, values=self.matching())])
        run = state['runs'][0]
        self.assertEqual(self.profile_row(run)['gpo_id'], OWN)
        self.assertIn(row(OWN, GPO_PROFILE), as_list(run['result']['receipts']))
        self.assert_no_mutation(state)

    def test_a5_migration_preview_is_read_only(self):
        gpos = [gpo_object(OWN, self.name, self.legacy, linked=True, values=self.matching())]
        state = self.run_manager(gpos, check_modes=(True,))
        run = state['runs'][0]
        self.assertEqual(self.profile_row(run)['status'], 'migration_pending')
        self.assertTrue(run['changed'])
        self.assertEqual(self.gpo(state, OWN)['description'], self.legacy)
        self.assertNotIn(row(OWN, GPO_PROFILE), as_list(run['result']['receipts']))
        self.assert_no_mutation(state)

    def test_a5_receipt_for_unmarked_or_other_profile_gpo_is_refused(self):
        for description in (self.legacy, owner_marker(GPO_SCOPE, 'other') + GPO_COMMENT):
            with self.subTest(description=description):
                gpos = [gpo_object(OWN, 'Security', description, values=self.drift())]
                state = self.run_manager(gpos, stored(OWN, GPO_PROFILE))
                self.assert_refused(state['runs'][0])
                self.assert_untouched(state, OWN, description)
                self.assert_no_creation(state)

    def test_a5_missing_receipt_guid_never_creates_a_replacement(self):
        for check in (True, False):
            with self.subTest(check_mode=check):
                state = self.run_manager([], stored(OWN, GPO_PROFILE), check_modes=(check,))
                self.assert_refused(state['runs'][0])
                self.assert_no_mutation(state)

    def test_a5_renamed_own_gpo_is_resolved_by_stored_guid(self):
        gpos = [gpo_object(OWN, 'Security (Servers)', self.owner, linked=True, values=self.drift())]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE))
        self.assertEqual(self.profile_row(state['runs'][0])['gpo_id'], OWN)
        self.assertEqual(self.writes(state), {OWN})
        self.assertEqual(self.gpo(state, OWN)['name'], 'Security (Servers)')
        self.assert_no_creation(state)

    def test_a5_linked_own_gpo_is_updated_without_link_changes(self):
        gpos = [gpo_object(OWN, self.name, self.owner, linked=True, values=self.drift())]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE), check_modes=(True, False, False))
        preview, apply, repeat = state['runs']
        self.assertTrue(preview['changed'])
        self.assert_no_mutation(state, preview['first_call'], apply['first_call'])
        self.assertTrue(apply['changed'])
        self.assertEqual(self.profile_row(apply)['status'], 'updated')
        self.assertTrue(self.profile_row(apply)['linked'])
        self.assertEqual(self.writes(state), {OWN})
        self.assertFalse(repeat['changed'])
        self.assertEqual(self.profile_row(repeat)['status'], 'matching')
        self.assert_no_mutation(state, repeat['first_call'])

    def test_a5_unlinked_own_gpo_succeeds_with_notice(self):
        gpos = [gpo_object(OWN, self.name, self.owner, linked=False, values=self.matching())]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE))
        run = state['runs'][0]
        result = self.profile_row(run)
        self.assertFalse(run['changed'])
        self.assertEqual(result['status'], 'matching')
        self.assertIs(result['linked'], False)
        self.assertTrue(any(UNLINKED_NOTICE in line for line in as_list(run['result']['summary'])))
        self.assert_no_mutation(state)

    def test_a5_new_gpo_is_unlinked_and_returns_its_receipt(self):
        state = self.run_manager([])
        run = state['runs'][0]
        result = self.profile_row(run)
        created = [c['guid'] for c in self.calls(state) if c['command'] == 'New-GPO']
        self.assertEqual(len(created), 1)
        self.assertEqual(result['gpo_id'], created[0])
        self.assertTrue(self.gpo(state, created[0])['description'].startswith(owner_marker(GPO_SCOPE, GPO_PROFILE)))
        self.assertIs(result['linked'], False)
        self.assertTrue(any(UNLINKED_NOTICE in line for line in as_list(run['result']['summary'])))
        self.assertEqual(as_list(run['result']['receipts']), [row(created[0], GPO_PROFILE)])

    # Part 2: GPOs bound by require_existing + expected_gpo_id, without marker, receipt or prefix.

    def bound_profile(self, expected=OWN, bound=True):
        topic = {'id': GPO_PROFILE, 'name': 'Security', 'prefix': '', 'settings': {'winrm_basic': False}}
        if bound:
            topic.update(require_existing=True, expected_gpo_id=expected)
        return gpo_plan.plan([topic], PREFIX)['profiles'][0]

    def test_bound_gpo_without_prefix_migrates_once_then_uses_the_receipt(self):
        profile = self.bound_profile()
        self.assertEqual(profile['name'], 'Security')
        gpos = [gpo_object(OWN, 'Security', 'Manual policy', linked=True, values=self.drift())]
        state = self.run_manager(gpos, profiles=[profile], check_modes=(True, False))
        preview, apply = state['runs']

        # --check: exact plan text, nothing written.
        planned = self.profile_row(preview)
        self.assertEqual((planned['status'], planned['plan']), ('migration_pending', BOUND_PLAN))
        self.assertTrue(preview['changed'])
        self.assertTrue(any(BOUND_PLAN in line for line in as_list(preview['result']['summary'])))
        self.assertEqual([c.get('plan') for c in as_list(preview['result']['changes'])], [BOUND_PLAN])
        self.assertNotIn(row(OWN, GPO_PROFILE), as_list(preview['result']['receipts']))
        self.assert_no_mutation(state, preview['first_call'], apply['first_call'])

        # First apply: backup before marker before settings, then the receipt is returned.
        migrated = self.profile_row(apply)
        self.assertEqual((migrated['status'], migrated['plan'], migrated['gpo_id']), ('migrated', BOUND_PLAN, OWN))
        self.assertTrue(migrated['linked'])
        self.assert_backup_first(state, OWN, 'windows_gpo:' + GPO_PROFILE, apply['first_call'])
        commands = [c['command'] for c in self.calls(state, apply['first_call'])]
        self.assertLess(commands.index('Set-ADObject'), commands.index('Set-GPRegistryValue'))
        description = self.gpo(state, OWN)['description']
        self.assertEqual(description, owner_marker(GPO_SCOPE, GPO_PROFILE) + ' Manual policy')
        self.assertIn(row(OWN, GPO_PROFILE), as_list(apply['result']['receipts']))
        self.assertEqual(self.writes(state), {OWN})
        self.assert_no_creation(state)

        # Second run: the receipt decides, with or without the former binding.
        for variant in (profile, self.bound_profile(bound=False)):
            with self.subTest(bound='expected_gpo_id' in variant):
                again = self.run_manager(carry(state), stored(OWN, GPO_PROFILE), profiles=[variant])
                result = self.profile_row(again['runs'][0])
                self.assertEqual((result['status'], result['gpo_id']), ('matching', OWN))
                self.assertNotIn('plan', result)
                self.assertFalse(again['runs'][0]['changed'])
                self.assertIn(row(OWN, GPO_PROFILE), as_list(again['runs'][0]['result']['receipts']))
                self.assert_no_mutation(again)

    def test_bound_migration_never_touches_foreign_or_wrong_guid_objects(self):
        other_owner = owner_marker(GPO_SCOPE, 'other') + GPO_COMMENT
        other_legacy = legacy_marker('other') + GPO_COMMENT
        cases = {
            'missing GUID, foreign namesake': (MISSING, [gpo_object(FOREIGN, 'Security', 'Manual policy')]),
            'GUID owned by another profile': (FOREIGN, [gpo_object(FOREIGN, 'Security', other_owner)]),
            'GUID with another legacy marker': (FOREIGN, [gpo_object(FOREIGN, 'Security', other_legacy)]),
        }
        for label, (expected, gpos) in cases.items():
            for check in (True, False):
                with self.subTest(case=label, check_mode=check):
                    state = self.run_manager(gpos, profiles=[self.bound_profile(expected)], check_modes=(check,))
                    self.assert_refused(state['runs'][0])
                    self.assert_untouched(state, FOREIGN, gpos[0]['description'])
                    self.assert_no_creation(state)
                    self.assertEqual(self.backup_ids(state), set())

    def test_bound_guid_wins_over_a_foreign_namesake(self):
        gpos = [
            gpo_object(OWN, 'Security (Servers)', 'Reviewed policy', values=self.drift()),
            gpo_object(FOREIGN, 'Security', 'Manual policy', linked=True, values=self.drift()),
        ]
        state = self.run_manager(gpos, profiles=[self.bound_profile()])
        result = self.profile_row(state['runs'][0])
        self.assertEqual((result['gpo_id'], result['status']), (OWN, 'migrated'))
        self.assertIn('foreign', result['notice'])
        self.assert_untouched(state, FOREIGN, 'Manual policy')
        self.assertEqual(self.writes(state), {OWN})

    def test_receipt_conflicting_with_configured_guid_is_refused(self):
        gpos = [
            gpo_object(OWN, 'Security', self.owner, values=self.drift()),
            gpo_object(FOREIGN, 'Security (Other)', 'Manual policy', values=self.drift()),
        ]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE), profiles=[self.bound_profile(FOREIGN)])
        self.assert_refused(state['runs'][0])
        report = json.dumps(state['runs'][0]['result']['failures'])
        self.assertIn(OWN, report)
        self.assertIn(FOREIGN, report)
        self.assert_untouched(state, OWN, self.owner)
        self.assert_untouched(state, FOREIGN, 'Manual policy')

    def test_unbound_unprefixed_namesake_is_never_adopted(self):
        topic = {
            'id': GPO_PROFILE,
            'name': 'Security',
            'prefix': '',
            'require_existing': True,
            'settings': {'winrm_basic': False},
        }
        profile = gpo_plan.plan([topic], PREFIX)['profiles'][0]
        for description in ('Manual policy', self.legacy):
            with self.subTest(description=description):
                state = self.run_manager([gpo_object(FOREIGN, 'Security', description)], profiles=[profile])
                self.assert_refused(state['runs'][0])
                self.assert_untouched(state, FOREIGN, description)

    def test_backup_precedes_changes_and_keeps_only_tagged_backups_per_guid(self):
        tag = BACKUP_TAG + 'windows_gpo:' + GPO_PROFILE + ']'
        old = ['aaaaaaaa-0000-4000-8000-00000000000' + str(n) for n in range(1, 4)]
        manual = 'bbbbbbbb-0000-4000-8000-000000000001'
        weekly = 'bbbbbbbb-0000-4000-8000-000000000002'
        foreign = 'cccccccc-0000-4000-8000-000000000001'
        other_role = 'cccccccc-0000-4000-8000-000000000002'
        backups = [
            backup_entry(manual, OWN, 'Manual backup', 0),
            *(backup_entry(backup, OWN, tag, minute) for minute, backup in enumerate(old, 1)),
            backup_entry(weekly, OWN, 'Weekly Backup', 4),
            backup_entry(foreign, FOREIGN, BACKUP_TAG + 'windows_gpo:other]', 1),
            backup_entry(other_role, OWN, BACKUP_TAG + 'winrm_https_gpo:other]', 1),
        ]
        gpos = [
            gpo_object(OWN, self.name, self.owner, values=self.drift()),
            gpo_object(FOREIGN, 'Other', 'Manual policy'),
        ]
        state = self.run_manager(gpos, stored(OWN, GPO_PROFILE), (True, False), backups=backups, keep=2)
        preview, apply = state['runs']
        self.assert_no_mutation(state, preview['first_call'], apply['first_call'])
        self.assert_backup_first(state, OWN, 'windows_gpo:' + GPO_PROFILE, apply['first_call'])
        commands = [c['command'] for c in self.calls(state, apply['first_call'])]
        self.assertLess(
            max(i for i, c in enumerate(commands) if c == 'Remove-GpoBackupEntry'),
            commands.index('Set-GPRegistryValue'),
        )
        removed = {c['data']['id'] for c in self.calls(state) if c['command'] == 'Remove-GpoBackupEntry'}
        self.assertEqual(removed, set(old[:2]))
        remaining = self.backup_ids(state, OWN)
        self.assertTrue({manual, weekly, other_role, old[2]} <= remaining)
        self.assertEqual(len(remaining), 5)
        self.assertEqual(self.backup_ids(state, FOREIGN), {foreign})
        self.assertEqual([b['pruned'] for b in as_list(apply['result']['backups'])], [2])
        self.assert_untouched(state, FOREIGN, 'Manual policy')

    def test_backup_count_below_one_is_refused_before_any_access(self):
        state = self.run_manager(
            [gpo_object(OWN, self.name, self.owner, values=self.drift())], stored(OWN, GPO_PROFILE), keep=0
        )
        self.assertIsNotNone(state['runs'][0]['error'])
        self.assert_no_mutation(state)


@unittest.skipUnless(PWSH, 'PowerShell runtime required')
class WinRmHttpsGpoOwnership(OwnershipCase):
    """Real roles/winrm_https_gpo/files/Set-WinRMHttpsGpo.ps1 with mocked AD/GPMC/NetSecurity."""

    def setUp(self):
        super().setUp()
        source = (ROOT / 'roles/winrm_https_gpo/files/Set-WinRMHttpsGpo.ps1').read_text()
        # #Requires would demand Windows modules and elevation; the mocks replace both.
        self.script = self.directory / 'Set-WinRMHttpsGpo.ps1'
        self.script.write_text(re.sub(r'(?m)^#Requires .*$', '', source))
        self.work = self.directory / 'work'
        self.work.mkdir()
        self.owner = owner_marker(WINRM_SCOPE, WINRM_PROFILE) + ' ' + WINRM_LEGACY_DESCRIPTION

    def run_script(self, gpos, parameters=None, runs=1, backups=None, run_parameters=None):
        base = {
            'CertificateTemplate': 'WinRMHttps',
            'RemoteAddress': ['192.0.2.10'],
            'WorkerBase64': 'V3JpdGUtT3V0cHV0ICdleGFtcGxlJwo=',
            'WorkerSigner': 'A' * 40,
            'OwnershipHelper': (ROOT / 'roles/windows_gpo/files/Resolve-GpoOwnership.ps1').read_text(),
            'BackupCatalogHelper': '',
            'BackupRoot': 'C:\\ProgramData\\AnsibleGpo\\Backups',
        }
        world = {
            'gpos': gpos,
            'parameters': {**base, **(parameters or {})},
            'runs': runs,
            'backups': backups or [],
            'run_parameters': run_parameters or [],
        }
        arguments = ['-Script', str(self.script), '-WorldPath', str(self.directory / 'world.json')]
        return self.run_pwsh(WINRM_HARNESS, [*arguments, '-WorkRoot', str(self.work)], world)

    @staticmethod
    def receipts(guid, profile=WINRM_PROFILE, domain=DOMAIN):
        return {'Receipts': json.dumps(stored(guid, profile, domain))}

    def policy_dirs(self):
        root = self.work / 'sysvol' / DOMAIN / 'Policies'
        return {path.name.strip('{}').lower() for path in root.iterdir()} if root.exists() else set()

    def assert_success(self, run):
        self.assertIsNone(run['error'])
        return run['output']

    # Guards: held before A5 and must stay green.

    def test_guard_foreign_namesake_is_never_touched(self):
        for description in ('Manual policy', owner_marker(WINRM_SCOPE, 'other')):
            with self.subTest(description=description):
                state = self.run_script([gpo_object(FOREIGN, WINRM_NAME, description, linked=True)])
                self.assertIsNotNone(state['runs'][0]['error'])
                self.assert_untouched(state, FOREIGN, description)
                self.assert_no_creation(state)
                self.assertEqual(self.policy_dirs(), set())

    def test_guard_receipt_from_other_domain_or_profile_is_no_evidence(self):
        for receipts in (self.receipts(FOREIGN, domain='other.invalid'), self.receipts(FOREIGN, profile='other')):
            with self.subTest(receipts=receipts):
                state = self.run_script([gpo_object(FOREIGN, WINRM_NAME, 'Manual policy', linked=True)], receipts)
                self.assertIsNotNone(state['runs'][0]['error'])
                self.assert_untouched(state, FOREIGN, 'Manual policy')
                self.assert_no_creation(state)

    def test_guard_missing_stored_guid_never_creates_a_replacement(self):
        for parameters in ({'GpoId': OWN}, self.receipts(OWN)):
            with self.subTest(parameters=sorted(parameters)):
                state = self.run_script([gpo_object(FOREIGN, WINRM_NAME, 'Manual policy')], parameters)
                self.assertIsNotNone(state['runs'][0]['error'])
                self.assert_no_creation(state)
                self.assert_untouched(state, FOREIGN, 'Manual policy')

    def test_guard_renamed_own_gpo_never_hands_over_to_a_new_namesake(self):
        gpos = [
            gpo_object(OWN, 'WinRM HTTPS (Servers)', self.owner, linked=True),
            gpo_object(FOREIGN, WINRM_NAME, 'Manual policy', linked=True),
        ]
        state = self.run_script(gpos, self.receipts(OWN))
        output = self.assert_success(state['runs'][0])
        self.assertEqual(output['ID'], OWN)
        self.assertIn('foreign', output['Notice'])
        self.assert_untouched(state, FOREIGN, 'Manual policy')
        stores = {c['data'].get('store') for c in self.calls(state) if c['command'] != 'Open-NetGPO'}
        self.assertNotIn(DOMAIN + '\\' + WINRM_NAME, stores)
        self.assertEqual(self.policy_dirs(), {OWN})
        self.assert_no_creation(state)

    # A5 behaviour: red before A5.

    def test_a5_legacy_installer_gpo_migrates_to_marker_and_guid(self):
        state = self.run_script(
            [gpo_object(OWN, WINRM_NAME, WINRM_LEGACY_DESCRIPTION, linked=True)],
            {'PreviousReceipts': json.dumps(stored(OWN, WINRM_PROFILE))},
        )
        output = self.assert_success(state['runs'][0])
        self.assertEqual(output['ID'], OWN)
        self.assertTrue(output['Linked'])
        self.assertTrue(self.gpo(state, OWN)['description'].startswith(owner_marker(WINRM_SCOPE, WINRM_PROFILE)))
        self.assertIn(row(OWN, WINRM_PROFILE), as_list(output['Receipts']))
        self.assertEqual(self.writes(state), {OWN})
        self.assertEqual(self.policy_dirs(), {OWN})
        self.assert_no_creation(state)

    def test_a5_generic_legacy_installer_description_is_not_a_controller_receipt(self):
        state = self.run_script([gpo_object(OWN, WINRM_NAME, WINRM_LEGACY_DESCRIPTION)])
        self.assertIsNotNone(state['runs'][0]['error'])
        self.assert_untouched(state, OWN, WINRM_LEGACY_DESCRIPTION)
        self.assert_no_creation(state)

    def test_a5_receipt_for_unmarked_gpo_is_refused(self):
        gpos = [gpo_object(OWN, 'WinRM HTTPS (Servers)', 'Manual policy', linked=True)]
        state = self.run_script(gpos, self.receipts(OWN))
        self.assertIsNotNone(state['runs'][0]['error'])
        self.assert_untouched(state, OWN, 'Manual policy')
        self.assert_no_creation(state)

    def test_a5_renamed_own_gpo_is_resolved_by_stored_guid(self):
        state = self.run_script([gpo_object(OWN, 'WinRM HTTPS (Servers)', self.owner, linked=True)], self.receipts(OWN))
        output = self.assert_success(state['runs'][0])
        self.assertEqual(output['ID'], OWN)
        self.assertEqual(output['GPO'], 'WinRM HTTPS (Servers)')
        self.assertEqual(self.writes(state), {OWN})
        self.assertEqual(self.policy_dirs(), {OWN})
        self.assert_no_creation(state)

    def test_a5_linked_own_gpo_is_updated_without_link_changes(self):
        gpos = [gpo_object(OWN, WINRM_NAME, self.owner, linked=True)]
        state = self.run_script(gpos, self.receipts(OWN), runs=2)
        first, second = state['runs']
        self.assertTrue(self.assert_success(first)['Linked'])
        self.assertTrue(first['changed'])
        self.assertEqual(self.writes(state), {OWN})
        self.assert_success(second)
        self.assertFalse(second['changed'])
        self.assert_no_mutation(state, second['first_call'])

    def test_a5_unlinked_own_gpo_succeeds_with_notice(self):
        state = self.run_script([gpo_object(OWN, WINRM_NAME, self.owner, linked=False)], self.receipts(OWN))
        output = self.assert_success(state['runs'][0])
        self.assertIs(output['Linked'], False)
        self.assertIn(UNLINKED_NOTICE, str(output.get('Notice') or '').lower())
        self.assertIn(row(OWN, WINRM_PROFILE), as_list(output['Receipts']))
        self.assert_no_creation(state)

    # Part 2: a GPO with an attested previous binding, without a current marker or receipt.

    def test_bound_gpo_id_migrates_once_with_backup_then_uses_the_receipt(self):
        gpos = [gpo_object(OWN, 'Remote Management', 'Manual policy', linked=True)]
        state = self.run_script(
            gpos,
            parameters={'PreviousReceipts': json.dumps(stored(OWN, WINRM_PROFILE))},
            runs=3,
            run_parameters=[{'GpoId': OWN, 'WhatIf': True}, {'GpoId': OWN}, self.receipts(OWN)],
        )
        preview, apply, second = state['runs']
        planned = self.assert_success(preview)
        self.assertEqual((planned['Plan'], planned['ID'], planned['Changed']), (BOUND_PLAN, OWN, True))
        self.assert_no_mutation(state, preview['first_call'], apply['first_call'])

        output = self.assert_success(apply)
        self.assertEqual((output['Plan'], output['ID'], output['GPO']), (BOUND_PLAN, OWN, 'Remote Management'))
        self.assertTrue(output['BackupId'])
        self.assert_backup_first(state, OWN, 'winrm_https_gpo:' + WINRM_PROFILE, apply['first_call'])
        self.assertEqual(
            self.gpo(state, OWN)['description'], owner_marker(WINRM_SCOPE, WINRM_PROFILE) + ' Manual policy'
        )
        self.assertIn(row(OWN, WINRM_PROFILE), as_list(output['Receipts']))

        again = self.assert_success(second)
        self.assertFalse(second['changed'])
        self.assertFalse(again.get('Plan'))
        self.assert_no_mutation(state, second['first_call'])
        self.assertEqual(self.policy_dirs(), {OWN})
        self.assert_no_creation(state)

    def test_explicit_winrm_guid_without_a_previous_binding_is_refused(self):
        state = self.run_script([gpo_object(OWN, 'Remote Management', 'Manual policy')], {'GpoId': OWN})
        self.assertIn('no previous controller record', state['runs'][0]['error'])
        self.assert_untouched(state, OWN, 'Manual policy')
        self.assert_no_creation(state)

    def test_bound_gpo_id_with_another_owner_is_never_adopted(self):
        for description in (owner_marker(GPO_SCOPE, 'security'), legacy_marker('other') + ' Manual policy'):
            with self.subTest(description=description):
                state = self.run_script([gpo_object(FOREIGN, WINRM_NAME, description, linked=True)], {'GpoId': FOREIGN})
                self.assertIsNotNone(state['runs'][0]['error'])
                self.assert_untouched(state, FOREIGN, description)
                self.assert_no_creation(state)

    def test_existing_owned_gpo_is_backed_up_first_with_per_guid_retention(self):
        tag = BACKUP_TAG + 'winrm_https_gpo:' + WINRM_PROFILE + ']'
        old = ['aaaaaaaa-0000-4000-8000-00000000000' + str(n) for n in range(1, 4)]
        manual = 'bbbbbbbb-0000-4000-8000-000000000001'
        backups = [
            *(backup_entry(backup, OWN, tag, minute) for minute, backup in enumerate(old, 1)),
            backup_entry(manual, OWN, 'Manual backup', 9),
        ]
        state = self.run_script(
            [gpo_object(OWN, WINRM_NAME, self.owner, linked=True)],
            {**self.receipts(OWN), 'BackupKeep': 1},
            backups=backups,
        )
        output = self.assert_success(state['runs'][0])
        self.assertEqual(output['BackupsPruned'], 3)
        self.assert_backup_first(state, OWN, 'winrm_https_gpo:' + WINRM_PROFILE)
        self.assertEqual(self.backup_ids(state, OWN), {manual, output['BackupId']})

    def test_missing_backup_directory_blocks_changes_to_an_existing_gpo(self):
        state = self.run_script([gpo_object(OWN, WINRM_NAME, self.owner)], {**self.receipts(OWN), 'BackupRoot': ''})
        self.assertIsNotNone(state['runs'][0]['error'])
        self.assert_no_mutation(state)


class ControllerReceiptStorage(unittest.TestCase):
    def test_receipts_persist_without_replacing_proven_ownership(self):
        with tempfile.TemporaryDirectory() as home:
            helper = ROOT / 'scripts/gpo_receipts.py'
            env = dict(os.environ, HOME=home)

            def invoke(action, rows=None):
                return subprocess.run(
                    [sys.executable, str(helper), GPO_SCOPE, action],
                    env=env,
                    input=json.dumps(rows),
                    capture_output=True,
                    text=True,
                    timeout=10,
                    check=False,
                )

            self.assertEqual(json.loads(invoke('read').stdout), {'current': {}, 'previous': {}})
            self.assertEqual(invoke('save', [row(OWN, GPO_PROFILE)]).returncode, 0)
            self.assertEqual(json.loads(invoke('save', [row(OWN, GPO_PROFILE)]).stdout), False)
            conflict = invoke('save', [row(FOREIGN, GPO_PROFILE)])
            self.assertNotEqual(conflict.returncode, 0)
            self.assertIn(OWN, conflict.stderr)
            self.assertIn(FOREIGN, conflict.stderr)
            receipt = Path(home) / '.local/state/ansible-allgm/gpo/windows_gpo.json'
            receipt.with_suffix('.lock').unlink()
            self.assertEqual(json.loads(invoke('read').stdout)['current'], stored(OWN, GPO_PROFILE))
            self.assertFalse(receipt.with_suffix('.lock').exists())
            self.assertEqual(receipt.stat().st_mode & 0o777, 0o600)


class LinkNeutralSource(unittest.TestCase):
    """Static guard on the shipped role code; runs without PowerShell."""

    def test_guard_role_code_never_manages_gpo_links(self):
        pattern = re.compile(
            r'\b(?:New|Set|Remove)-GPLink\b|\bSet-GPInheritance\b|\bgPLink\b|\bgPOptions\b|win_gpo_link', re.IGNORECASE
        )
        roots = [ROOT / 'roles/windows_gpo', ROOT / 'roles/winrm_https_gpo']
        hits = [
            f'{path.relative_to(ROOT)}:{number}'
            for root in roots
            for path in sorted(root.rglob('*'))
            if path.is_file()
            for number, line in enumerate(path.read_text(errors='replace').splitlines(), 1)
            if pattern.search(line)
        ]
        self.assertEqual(hits, [])


if __name__ == '__main__':
    unittest.main()
