"""E1600011: audit of the D2B units that E9654 promoted on a literal match alone.

E9654 (E1600002) promoted a D2B unit to SPEC_READY when two things held: the
original dmm.ko granted it, and the unit number occurred as an aligned 32-bit
word somewhere in the unpacked ILCE-6400 2.00 firmware. A D2B item's goal is
"the owner and allocation budget". The grant settles the budget. A word match
settles the owner only if it is code that asks DMM for that unit.

171 of the units E9654 promoted had no owner from any other record: 166 say
"owner unattributed statically", and 5 have a caller only on another body
(ILCE-7M3 or ZV-1). This test checks the audit's three findings for them:

* 162 of the numbers are below 0x10000. Each occurs as an aligned word in at
  least 20 distinct firmware files (Bluetooth, crypto, kernel modules, debug
  sections). A match on such a small number names no owner.
* 0x41716 and 0x55416 occur in libObj.so's .rel.plt as r_info words of
  R_ARM_JUMP_SLOT entries (symbol index << 8 | 22), not as unit numbers.
* In libObj.so, every load of 0x50b5f or 0x50d73 into r1 feeds the
  MWF::ParamStd_Template<unsigned int> constructor, i.e. a message parameter.

The audit restores each of the 171 units to the state it had before E9654
(read from the shard at the parent of commit 99c6b8b41). The dmm.ko grant is
kept in the note. Units E9654 promoted that had an owner from an older record
are left as they are.
"""
from __future__ import annotations

import json
import os
import struct
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tests import test_avcam_s2d_seven_binary_tags_and_contracts as s2d  # noqa: E402

D2B_PATH = ROOT / "docs" / "idtdmm-map" / "shards" / "D2B_dmm_opengate_budgets.json"
RECORD = "E1600011"


def _hexset(text: str) -> frozenset[int]:
    return frozenset(int(v, 16) for v in text.replace(",", " ").split())


# State of each audited unit in the shard before E9654 (99c6b8b41^).
WAS_LOCATED = _hexset("""
    0x115 0x126 0x127 0x13f 0x183 0x1af 0x1dd 0x1ee 0x1f2 0x1f3 0x1fd 0x203 0x240
    0x262 0x273 0x2a4 0x2ac 0x2c5 0x2c7 0x2d8 0x2d9 0x2e3 0x2e4 0x2e5 0x2e6 0x2e7
    0x2e8 0x2ef 0x2f0 0x32f 0x339 0x341 0x34b 0x351 0x359 0x35b 0x35c 0x35e 0x35f
    0x362 0x369 0x36a 0x36d 0x36e 0x372 0x373 0x375 0x376 0x378 0x383 0x385 0x387
    0x389 0x38b 0x38c 0x38e 0x390 0x3c9 0x3de 0x3ef 0x3f3 0x55416 0x91531 0x210b78
""")
WAS_DECOMPILED = _hexset("""
    0x156 0x17b 0x17e 0x192 0x1c2 0x1dc 0x1e7 0x1e8 0x1e9 0x1ea 0x1eb 0x1ec 0x1ed
    0x1ef 0x1f0 0x1f1 0x1f4 0x1f5 0x1f6 0x1f7 0x1f8 0x1f9 0x1fa 0x1fb 0x1fc 0x1fe
    0x1ff 0x202 0x206 0x207 0x252 0x258 0x25b 0x266 0x27e 0x285 0x288 0x289 0x297
    0x2ae 0x2b0 0x2b9 0x2c3 0x2d4 0x2d7 0x2df 0x2e0 0x2e9 0x2ea 0x2eb 0x2ec 0x2ed
    0x2ee 0x2f4 0x2f6 0x304 0x325 0x34f 0x350 0x358 0x35d 0x360 0x361 0x364 0x374
    0x377 0x379 0x37b 0x37c 0x380 0x381 0x382 0x384 0x388 0x38a 0x38f 0x391 0x392
    0x393 0x394 0x39e 0x39f 0x3a0 0x3a2 0x3ad 0x3ae 0x3b0 0x3b1 0x3b2 0x3b3 0x3b4
    0x3b5 0x3b6 0x3c5 0x3c8 0x3cc 0x3d2 0x3d7 0x3d8 0x3f4 0x3f5 0x41716 0x50b5f
    0x50d73 0x81228 0x8122c 0x91532
""")
AUDITED = WAS_LOCATED | WAS_DECOMPILED
# Audited units that a later record gave a real ILCE-6400 owner, with that record.
REOWNED = {0x285: "E1600012", 0x325: "E1600012", 0x3EF: "E1600012", 0x3F5: "E1600012",
           0x273: "E1600013", 0x2C5: "E1600013", 0x3DE: "E1600013", 0x206: "E1600013",
           0x1DC: "E1600013", 0x3A2: "E1600013",
           0x50B5F: "E1600014", 0x50D73: "E1600014", 0x210B78: "E1600014",
           0x384: "E1600015", 0x380: "E1600015", 0x38C: "E1600015", 0x387: "E1600015", 0x38A: "E1600015",
           0x369: "E1600015", 0x39F: "E1600015", 0x385: "E1600015", 0x381: "E1600015",
           0x36D: "E1600016", 0x36E: "E1600016", 0x372: "E1600016", 0x36A: "E1600016", 0x3F3: "E1600016",
           0x3F4: "E1600016", 0x3D8: "E1600016", 0x3D7: "E1600016",
           0x2D7: "E1600017", 0x2F0: "E1600017", 0x341: "E1600017",
           0x207: "E1600018", 0x2D8: "E1600018", 0x373: "E1600018", 0x37B: "E1600018", 0x37C: "E1600018",
           0x2C3: "E1600019", 0x27E: "E1600019", 0x252: "E1600019", 0x192: "E1600019", 0x304: "E1600019",
           0x3C8: "E1600019", 0x288: "E1600019", 0x3D2: "E1600019",
           0x1C2: "E1600020", 0x297: "E1600020", 0x2AC: "E1600020", 0x2AE: "E1600020", 0x91531: "E1600020",
           0x17B: "E1600020", 0x2EF: "E1600020", 0x1E7: "E1600020", 0x2F6: "E1600020",
           0x1E8: "E1600021", 0x1E9: "E1600021", 0x1EA: "E1600021", 0x1EB: "E1600021", 0x1EC: "E1600021",
           0x1ED: "E1600021", 0x1EE: "E1600021", 0x1EF: "E1600021", 0x1F0: "E1600021", 0x1F1: "E1600021",
           0x1F2: "E1600022", 0x1F3: "E1600022", 0x1F4: "E1600022", 0x1F5: "E1600022", 0x1F6: "E1600022",
           0x1F7: "E1600022", 0x1F8: "E1600022", 0x1F9: "E1600022", 0x1FA: "E1600022", 0x1FB: "E1600022",
           0x1FC: "E1600023", 0x1FD: "E1600023", 0x1FE: "E1600023", 0x1FF: "E1600023", 0x2E3: "E1600023",
           0x2E4: "E1600023", 0x2E5: "E1600023", 0x2E6: "E1600023", 0x2E7: "E1600023", 0x2E8: "E1600023",
           0x2E9: "E1600024", 0x2EA: "E1600024", 0x2EB: "E1600024", 0x2EC: "E1600024", 0x2ED: "E1600024",
           0x2EE: "E1600024",
           0x2D9: "E1600026", 0x126: "E1600026", 0x127: "E1600026",
           0x289: "E1600027", 0x1DD: "E1600027", 0x32F: "E1600027"}
# Units whose only caller is on another body (E0886 "cross-body caller lead").
CROSS_BODY = frozenset({0x1EE, 0x1FD, 0x240, 0x2C7, 0x339})

MIN_FILES_SMALL = 20
R_ARM_JUMP_SLOT = 22
PARAM_CTOR = "_ZN3MWF17ParamStd_TemplateIjLNS_5Param4TypeE8EEC1Ej"


def _items() -> dict[int, dict]:
    d2b = json.loads(D2B_PATH.read_text(encoding="utf-8"))
    return {int(x["unit"], 16): x for x in d2b["items"]}


def _dev_root() -> Path | None:
    if not s2d.HAVE_RUNTIME:
        return None
    root = s2d._find_extracted_tar_root()
    if root is None:
        return None
    dev = Path(root) / "0700_part_image" / "dev"
    return dev if dev.is_dir() else None


def _firmware_files(dev: Path):
    for sub in ("nflasha3_unpacked", "nflasha15_unpacked/lib",
                "nflasha15_unpacked/bin", "nflasha15_unpacked/codec"):
        for dp, _, fns in os.walk(dev / sub):
            for fn in sorted(fns):
                p = Path(dp) / fn
                size = p.stat().st_size
                if 1024 <= size <= 30_000_000:
                    yield p


def _sections(b: bytes) -> dict[str, tuple[int, int, int]]:
    shoff, = struct.unpack_from("<I", b, 0x20)
    entsize, num, strndx = struct.unpack_from("<HHH", b, 0x2E)
    raw = [struct.unpack_from("<IIIIII", b, shoff + i * entsize) for i in range(num)]
    stroff = raw[strndx][4]
    out = {}
    for name, _type, _flags, addr, off, size in raw:
        end = b.index(b"\0", stroff + name)
        out[b[stroff + name:end].decode()] = (addr, off, size)
    return out


class TestE9654LiteralOwnerAudit(unittest.TestCase):
    def test_audited_set(self) -> None:
        self.assertEqual(len(WAS_LOCATED), 64)
        self.assertEqual(len(WAS_DECOMPILED), 107)
        self.assertFalse(WAS_LOCATED & WAS_DECOMPILED)
        self.assertLessEqual(CROSS_BODY, AUDITED)
        self.assertEqual(sum(1 for u in AUDITED if u < 0x10000), 162)

    def test_states_restored(self) -> None:
        items = _items()
        for u in AUDITED:
            x = items[u]
            want = "LOCATED" if u in WAS_LOCATED else "DECOMPILED"
            if u in REOWNED:
                self.assertEqual(x["state"], "SPEC_READY", hex(u))
                self.assertGreater(x["evidence"].index(REOWNED[u]), x["evidence"].index(RECORD), hex(u))
            else:
                self.assertEqual(x["state"], want, hex(u))
                self.assertEqual(x["evidence"][-1], RECORD, hex(u))
            self.assertIn("E9654", x["evidence"], hex(u))
            self.assertIn(f"{RECORD} audit:", x["note"], hex(u))
            self.assertIn(f"pre-E9654 state {want}", x["note"], hex(u))
            pre = x["note"].split(" E9654:")[0]
            if u in CROSS_BODY:
                self.assertTrue("cross-body" in pre or "E0883 consumer: ILCE-7M3" in pre, hex(u))
            else:
                self.assertIn("owner unattributed statically", pre, hex(u))

    def test_other_e9654_units_untouched(self) -> None:
        rest = [x for u, x in _items().items() if "E9654" in x["evidence"] and u not in AUDITED]
        self.assertEqual(len(rest), 63)
        for x in rest:
            self.assertEqual(x["state"], "SPEC_READY", x["unit"])
            self.assertNotIn(RECORD, x["evidence"], x["unit"])
            self.assertNotIn("owner unattributed statically", x["note"].split(" E9654:")[0], x["unit"])

    def test_summary(self) -> None:
        d2b = json.loads(D2B_PATH.read_text(encoding="utf-8"))
        counts = {"unmapped": 0, "located": 0, "decompiled": 0, "spec_ready": 0}
        for x in d2b["items"]:
            counts[x["state"].lower()] += 1
        for k, v in counts.items():
            self.assertEqual(d2b["summary"][k], v, k)

    @unittest.skipUnless(_dev_root() is not None, "unpacked ILCE-6400 2.00 firmware not present")
    def test_small_numbers_occur_widely(self) -> None:
        small = {u for u in AUDITED if u < 0x10000}
        files: dict[int, int] = {u: 0 for u in small}
        for p in _firmware_files(_dev_root()):
            b = p.read_bytes()
            n = len(b) // 4
            for u in small & set(struct.unpack(f"<{n}I", b[: n * 4])):
                files[u] += 1
        for u, n in files.items():
            self.assertGreaterEqual(n, MIN_FILES_SMALL, hex(u))

    @unittest.skipUnless(_dev_root() is not None, "unpacked ILCE-6400 2.00 firmware not present")
    def test_libobj_relocation_words(self) -> None:
        b = (_dev_root() / "nflasha15_unpacked" / "lib" / "libObj.so").read_bytes()
        _addr, off, size = _sections(b)[".rel.plt"]
        infos = {struct.unpack_from("<I", b, off + i + 4)[0] for i in range(0, size, 8)}
        for u in (0x41716, 0x55416):
            self.assertIn(u, infos, hex(u))
            self.assertEqual(u & 0xFF, R_ARM_JUMP_SLOT, hex(u))

    @unittest.skipUnless(_dev_root() is not None, "unpacked ILCE-6400 2.00 firmware not present")
    def test_libobj_loads_are_message_parameters(self) -> None:
        from tests import test_idtdmm_d2b_libdmmaccess_caller_grants as e2799

        info = e2799._info("libObj.so")
        raw, base = info["raw"], info["base"]
        lo, hi = info["text"]
        plt = {}
        for k, v in info["plt"].items():
            if isinstance(k, int):
                plt[k] = v
            else:
                plt[v] = k
        for value in (0x50B5F, 0x50D73):
            needle = struct.pack("<I", value)
            lits, o = set(), raw.find(needle)
            while o != -1:
                if o % 4 == 0 and lo <= o + base < hi:
                    lits.add(o + base)
                o = raw.find(needle, o + 1)
            r1_loads = 0
            for t in lits:
                for a in range(t - 1024, t, 2):
                    h, = struct.unpack_from("<H", raw, a - base)
                    if (h & 0xF800) != 0x4800 or ((a + 4) & ~3) + (h & 0xFF) * 4 != t:
                        continue
                    if (h >> 8) & 7 != 1:
                        continue
                    r1_loads += 1
                    h1, h2 = struct.unpack_from("<HH", raw, a + 2 - base)
                    self.assertEqual(h1 & 0xF800, 0xF000, hex(a))
                    self.assertEqual(h2 & 0xD001, 0xC000, hex(a))  # BLX imm
                    s = -1 if h1 & 0x400 else 0
                    j1, j2 = (h2 >> 13) & 1, (h2 >> 11) & 1
                    i1, i2 = 1 - (j1 ^ (s & 1)), 1 - (j2 ^ (s & 1))
                    imm = (s << 24) | (i1 << 23) | (i2 << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FE) << 1)
                    dest = ((a + 2 + 4) & ~3) + imm
                    self.assertEqual(plt.get(dest), PARAM_CTOR, f"{value:#x} load at {a:#x}")
            self.assertGreaterEqual(r1_loads, 2, hex(value))


if __name__ == "__main__":
    unittest.main()
