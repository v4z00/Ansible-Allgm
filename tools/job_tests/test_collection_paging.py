"""Regression coverage for exact page boundaries and host-specific catch-up."""

from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import job_console  # noqa: E402 - Resolve checkout-local imports after setting up the module search path.
from job_store import Store  # noqa: E402


class CollectionPagingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.controller = Store(self.root / 'controller.sqlite3')
        self.addCleanup(self.controller.close)
        self.sources = {}

    def add_host(self, name, count):
        store = Store(self.root / (name + '.sqlite3'))
        self.addCleanup(store.close)
        self.sources[name] = store
        for _ in range(count):
            store.begin('fixture')

    def test_exact_page_and_lookahead_only_query_pending_host(self):
        self.add_host('exact', 100)
        self.add_host('backlogged', 101)
        visited = []

        def transport(project, limit, cursors, inventory, overrides, sample, page_hosts):
            hosts = list(self.sources) if page_hosts is None else page_hosts
            visited.append(list(hosts))
            return [
                {
                    'host': host,
                    'ok': True,
                    'data': self.sources[host].export(cursors.get(host, {}).get('last_id', 0), limit=101),
                }
                for host in hosts
            ]

        with patch.object(job_console, 'transport', transport):
            result = job_console.collect(self.controller, self.root, 'all')
        self.assertEqual(visited, [['exact', 'backlogged'], ['backlogged']])
        self.assertEqual([len(page['events']) for page in result], [100, 100, 1])
        self.assertEqual(self.controller.cursor('backlogged')['last_id'], 101)
        self.assertTrue(all(page['status'] == 'ok' for page in result))


if __name__ == '__main__':
    unittest.main()
