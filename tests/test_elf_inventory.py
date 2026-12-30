"""Verify publication and preservation of ELF inventories in an isolated project."""
import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
import struct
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


def fixture_elf_bytes():
    ident = b'\x7fELF' + bytes([1, 1, 1]) + bytes(9)
    header = struct.pack('<HHIIIIIHHHHHH', 3, 40, 1, 0x10000, 52, 0,
                         0x5000000, 52, 32, 1, 40, 0, 0)
    program = struct.pack('<IIIIIIII', 1, 0x1000, 0x10000, 0, 4, 0x2000, 5, 0x1000)
    return (ident + header + program).ljust(0x1000, b'\0') + b'ABCD'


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
        self.assertIn('no ELF files found', self.stderr.getvalue())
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


class ElfInventoryNoElfGuardTests(unittest.TestCase):
    """elf_inventory keeps existing reports when it finds no ELF input (F-275)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.tree = self.root / 'tree'
        self.tree.mkdir()
        self.inventory = self.root / 'artifacts' / 'inventory'
        self.inventory.mkdir(parents=True)
        self.sentinel = self.inventory / 'elf-inventory.json'
        self.sentinel.write_text('{"entries": [{"keep": true}]}', encoding='utf-8')
        self.patcher = mock.patch.object(elf_inventory, 'PROJECT_ROOT', self.root)
        self.patcher.start()
        self.addCleanup(self.patcher.stop)

    def run_main(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = elf_inventory.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_non_elf_tree_keeps_existing_reports(self):
        (self.tree / 'readme.txt').write_text('not an ELF', encoding='utf-8')
        code, _out, err = self.run_main(['--root', str(self.tree)])
        self.assertEqual(code, 2)
        self.assertIn('no ELF files found', err)
        self.assertEqual(self.sentinel.read_text(encoding='utf-8'), '{"entries": [{"keep": true}]}')
        self.assertFalse((self.inventory / 'elf-summary.json').exists())

    def test_missing_tree_keeps_existing_reports(self):
        code, _out, err = self.run_main(['--root', str(self.root / 'absent')])
        self.assertEqual(code, 2)
        self.assertIn('missing or empty', err)
        self.assertEqual(self.sentinel.read_text(encoding='utf-8'), '{"entries": [{"keep": true}]}')

    def test_elf_tree_writes_reports_to_report_dir(self):
        (self.tree / 'libfixture.so').write_bytes(fixture_elf_bytes())
        report_dir = self.root / 'artifacts' / 'custom_report'
        code, out, _err = self.run_main(['--root', str(self.tree), '--report-dir', str(report_dir)])
        self.assertEqual(code, 0)
        entries = json.loads((report_dir / 'elf-inventory.json').read_text(encoding='utf-8'))['entries']
        self.assertEqual([entry['path'] for entry in entries], ['tree/libfixture.so'])
        summary = json.loads((report_dir / 'elf-summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['elf_count'], 1)
        self.assertIn('"elf_count": 1', out)


if __name__ == '__main__':
    unittest.main()
