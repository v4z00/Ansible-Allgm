"""Use the same validation for deployment and the Linux local check."""

from importlib.machinery import SourceFileLoader
import importlib.util
from pathlib import Path


class _ReadOnlyLoader(SourceFileLoader):
    def set_data(self, path, data, **kwargs):
        """Do not write a bytecode cache into the controller project."""


def _load(name):
    path = Path(__file__).resolve().parents[3] / 'scripts' / (name + '.py')
    spec = importlib.util.spec_from_file_location(name, path, loader=_ReadOnlyLoader(name, str(path)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate(entries):
    return _load('job_local_check').normalize(entries)


def health_scope(hostvars, hosts, max_age_seconds):
    return _load('health_checkmk').inventory_scope(hostvars, hosts, max_age_seconds)


class FilterModule:
    def filters(self):
        return {
            'script_jobs_checkmk_entries': validate,
            'script_jobs_checkmk_health_scope': health_scope,
        }
