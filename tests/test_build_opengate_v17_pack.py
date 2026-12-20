"""Tests for tools/research/build_opengate_v17_pack.py with a constructed stock pack (no firmware, no camera).

Outputs go to a temporary directory under build/ (the builder refuses any other destination) and are removed.
"""
from __future__ import annotations

import hashlib
import io
import json
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT
from tools.research import build_opengate_v17_pack as b


def _sha(x: bytes) -> str:
    return hashlib.sha256(x).hexdigest()


def _tar(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    t = tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT)
    for n, d in members.items():
        ti = tarfile.TarInfo(n)
        ti.size, ti.mode, ti.mtime = len(d), 0o755 if n == "guard" else 0o644, 0
        t.addfile(ti, io.BytesIO(d))
    t.close()
    return buf.getvalue()


def _smod(tag: bytes) -> bytes:
    return b"SMOD" + (2).to_bytes(4, "little") + tag.ljust(56, b"\0")


class TestBuildOpengatePack(unittest.TestCase):
    def setUp(self):
        (PROJECT_ROOT / "build").mkdir(exist_ok=True)
        self.tmp = Path(tempfile.mkdtemp(dir=PROJECT_ROOT / "build", prefix="test_ogpack_"))
        self.stock = self.tmp / "stock"
        self.stock.mkdir()
        self.tar = _tar({"guard": b"G" * 100, "mlv2.req": b"R", "core.bin": b"C" * 10, "Cine422.mod": _smod(b"c")})
        self.lj = b"\x7fELF...launcher; set -- " + _sha(self.tar).encode() + b"; tail"
        (self.stock / "MLV2.TAR").write_bytes(self.tar)
        (self.stock / "libJit.so").write_bytes(self.lj)
        (self.stock / "manifest.json").write_text(json.dumps({
            "target": "ILCE-7M3", "firmware": "4.04", "version": "fixture",
            "files": {"MLV2.TAR": {"sha256": _sha(self.tar)}, "libJit.so": {"sha256": _sha(self.lj)}}}))
        self.mods = self.tmp / "mods"
        for rel in b.ADD.values():
            p = self.mods / rel
            p.parent.mkdir(parents=True)
            p.write_bytes(_smod(rel.encode()[:20]))
        self.out = self.tmp / "out"

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def test_build_appends_mods_and_swaps_pin(self):
        man = b.build(self.stock, self.mods, self.out)
        tar_out = (self.out / "MLV2_OPENGATE.TAR").read_bytes()
        lj_out = (self.out / "libJit_opengate.so").read_bytes()
        names = [m.name for m in tarfile.open(fileobj=io.BytesIO(tar_out)).getmembers()]
        self.assertEqual(names, ["guard", "mlv2.req", "core.bin", "Cine422.mod", "OpenGate7M3.mod",
                                 "LiveViewDesqueeze.mod"])
        self.assertEqual(len(lj_out), len(self.lj))
        self.assertEqual(lj_out, self.lj.replace(_sha(self.tar).encode(), _sha(tar_out).encode()))
        self.assertEqual(man["files"]["MLV2.TAR"]["sha256"], _sha(tar_out))
        self.assertEqual(man["stock_pack"]["MLV2.TAR"], _sha(self.tar))
        b.build(self.stock, self.mods, self.out)            # reproducible
        self.assertEqual((self.out / "MLV2_OPENGATE.TAR").read_bytes(), tar_out)
        self.assertEqual(man["version"], "opengate-v17-experimental")
        man20 = b.build(self.stock, self.mods, self.out, "opengate-v20-experimental")   # label only
        self.assertEqual(man20["version"], "opengate-v20-experimental")
        self.assertEqual((self.out / "MLV2_OPENGATE.TAR").read_bytes(), tar_out)
        self.assertEqual(json.loads((self.out / "manifest_opengate.json").read_text())["version"],
                         "opengate-v20-experimental")

    def test_refuses_inconsistent_stock(self):
        (self.stock / "libJit.so").write_bytes(self.lj.replace(b"set -- ", b"set -x "))
        with self.assertRaises(SystemExit):
            b.build(self.stock, self.mods, self.out)

    def test_refuses_hosttest_opengate(self):
        (self.mods / b.ADD["OpenGate7M3.mod"]).write_bytes(_smod(b"x") + b" og_test_build")
        with self.assertRaises(SystemExit):
            b.build(self.stock, self.mods, self.out)

    def test_refuses_output_outside_build(self):
        with self.assertRaises(SystemExit):
            b.build(self.stock, self.mods, Path(tempfile.gettempdir()) / "og_out")


if __name__ == "__main__":
    unittest.main()
