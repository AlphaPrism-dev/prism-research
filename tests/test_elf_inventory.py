"""Verify publication of ELF inventories in an isolated project."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from project_paths import PROJECT_ROOT
from tools.research import elf_inventory
try:
    from tests.test_storage_trace import module_fixture
except ModuleNotFoundError as exc:
    if exc.name not in ('tests', 'tests.test_storage_trace'):
        raise
    from test_storage_trace import module_fixture


class InventoryTests(unittest.TestCase):
    def setUp(self):
        parent = PROJECT_ROOT / 'artifacts/tests'
        parent.mkdir(parents=True, exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=parent)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.tree = self.root / 'firmware/extracted_a6400'
        self.tree.mkdir(parents=True)
        self.inventory = self.root / 'artifacts/inventory/elf-inventory.json'
        self.summary = self.inventory.with_name('elf-summary.json')
        self.inventory.parent.mkdir(parents=True)
        for path in (self.inventory, self.summary):
            path.write_bytes(b'preserved')
        self.enterContext(mock.patch.object(elf_inventory, 'PROJECT_ROOT', self.root))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(contextlib.redirect_stderr(io.StringIO()))

    def test_pinned_inventory_uses_windows_order_and_crlf_on_all_hosts(self):
        paths = [self.tree / 'a.ko', self.tree / 'Z.ko']
        for path in paths:
            path.write_bytes(module_fixture())
        expected = json.dumps({'entries': [elf_inventory.inspect_elf(p) for p in paths],
                               'errors': []}, indent=2).replace('\n', '\r\n').encode()
        registry = self.root / 'docs/map/inventories.toml'
        registry.parent.mkdir(parents=True)
        registry.write_text('[[inventory]]\nid = "firmware.elf"\n'
                            f'source_sha256 = "{sha256(expected).hexdigest()}"\n')
        self.assertEqual(elf_inventory.main([]), 0)
        self.assertEqual(self.inventory.read_bytes(), expected)
        self.assertEqual(json.loads(self.summary.read_bytes())['elf_count'], 2)
        original_summary = self.summary.read_bytes()
        paths[1].unlink()
        self.assertEqual(elf_inventory.main(['--root', str(self.tree)]), 2)
        self.assertIn('--report-dir', self.stderr.getvalue())
        self.assertEqual(self.inventory.read_bytes(), expected)
        self.assertEqual(self.summary.read_bytes(), original_summary)

    def test_help_missing_empty_and_unparseable_trees_preserve_both_reports(self):
        with self.assertRaises(SystemExit) as help_exit:
            elf_inventory.main(['--help'])
        self.assertEqual(help_exit.exception.code, 0)
        self.assertEqual(elf_inventory.main(['--root', 'firmware/absent']), 2)
        self.assertEqual(elf_inventory.main([]), 2)
        (self.tree / 'note.txt').write_text('No ELF input')
        self.assertEqual(elf_inventory.main([]), 2)
        (self.tree / 'bad.ko').write_bytes(b'\x7fELF')
        self.assertEqual(elf_inventory.main([]), 2)
        self.assertIn('no ELF files parsed', self.stderr.getvalue())
        for path in (self.inventory, self.summary):
            self.assertEqual(path.read_bytes(), b'preserved')

    def test_report_directory_must_be_fresh_and_inside_artifacts(self):
        (self.tree / 'module.ko').write_bytes(module_fixture())
        for destination in ('firmware', 'artifacts/../outside', 'artifacts/inventory'):
            with self.subTest(destination=destination), self.assertRaises(SystemExit) as failed:
                elf_inventory.main(['--report-dir', destination])
            self.assertEqual(failed.exception.code, 2)
        self.assertFalse((self.root / 'outside').exists())
        self.assertEqual(self.inventory.read_bytes(), b'preserved')
