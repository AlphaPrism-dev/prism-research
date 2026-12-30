"""elf_inventory keeps existing reports when it finds no ELF input (F-275)."""
import contextlib
import io
import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.research import elf_inventory


def fixture_elf_bytes():
    ident = b'\x7fELF' + bytes([1, 1, 1]) + bytes(9)
    header = struct.pack('<HHIIIIIHHHHHH', 3, 40, 1, 0x10000, 52, 0,
                         0x5000000, 52, 32, 1, 40, 0, 0)
    program = struct.pack('<IIIIIIII', 1, 0x1000, 0x10000, 0, 4, 0x2000, 5, 0x1000)
    return (ident + header + program).ljust(0x1000, b'\0') + b'ABCD'


class ElfInventoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tree = self.root / 'tree'
        self.tree.mkdir()
        self.inventory = self.root / 'artifacts' / 'inventory'
        self.inventory.mkdir(parents=True)
        self.sentinel = self.inventory / 'elf-inventory.json'
        self.sentinel.write_text('{"entries": [{"keep": true}]}', encoding='utf-8')
        self.patcher = patch.object(elf_inventory, 'PROJECT_ROOT', self.root)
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

    def test_elf_tree_writes_reports(self):
        (self.tree / 'libfixture.so').write_bytes(fixture_elf_bytes())
        code, out, _err = self.run_main(['--root', str(self.tree)])
        self.assertEqual(code, 0)
        entries = json.loads(self.sentinel.read_text(encoding='utf-8'))['entries']
        self.assertEqual([entry['path'] for entry in entries], ['tree/libfixture.so'])
        summary = json.loads((self.inventory / 'elf-summary.json').read_text(encoding='utf-8'))
        self.assertEqual(summary['elf_count'], 1)
        self.assertIn('"elf_count": 1', out)


if __name__ == '__main__':
    unittest.main()
