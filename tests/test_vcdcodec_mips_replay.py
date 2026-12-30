"""Tests for the E0887 MIPS32LE Unicorn replay ledger, anchor proofs, and shard agreement."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.research import vcdcodec_mips_replay as vr  # noqa: E402

MAP_DIR = ROOT / "docs" / "vcdcodec-map"


class MipsReplayLedgerTests(unittest.TestCase):
    def test_pinned_index_parts_and_sizes(self) -> None:
        index_doc, rows = vr.read_ledger(MAP_DIR)
        self.assertEqual(index_doc["evidence"], "E0887")
        self.assertEqual(index_doc["image_sha256"], vr.VCD_SHA256)
        self.assertGreater(len(rows), 3000)
        for part in index_doc["parts"]:
            size = (MAP_DIR / part["file"]).stat().st_size
            self.assertLess(size, 1_500_000)

    def test_ascending_vas_valid_states_and_shard_agreement(self) -> None:
        _index, rows = vr.read_ledger(MAP_DIR)
        vas = [int(r[0], 16) for r in rows]
        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(set(vas)), len(vas))
        for row in rows:
            self.assertIn(row[1], ("S", "D"))
            self.assertIn(row[4], ("DAG", "REPLAY"))
            self.assertGreaterEqual(len(row[5]), 2)
        vr.verify_shards_agree(MAP_DIR)

    def test_tampered_part_or_index_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_map = Path(tmp)
            shutil.copy(MAP_DIR / vr.INDEX_NAME, tmp_map / vr.INDEX_NAME)
            index_doc = json.loads((tmp_map / vr.INDEX_NAME).read_text(encoding="utf-8"))
            for part in index_doc["parts"]:
                shutil.copy(MAP_DIR / part["file"], tmp_map / part["file"])
            p1 = tmp_map / index_doc["parts"][0]["file"]
            p1.write_bytes(p1.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                vr.read_ledger(tmp_map)
            (tmp_map / vr.INDEX_NAME).write_text(
                json.dumps({**index_doc, "rows": 0}) + "\n", encoding="utf-8"
            )
            with self.assertRaises(SystemExit):
                vr.read_ledger(tmp_map)

    def test_crlf_checkout_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_map = Path(tmp)
            shutil.copy(MAP_DIR / vr.INDEX_NAME, tmp_map / vr.INDEX_NAME)
            index_doc = json.loads((tmp_map / vr.INDEX_NAME).read_text(encoding="utf-8"))
            for part in index_doc["parts"]:
                shutil.copy(MAP_DIR / part["file"], tmp_map / part["file"])
            p1 = tmp_map / index_doc["parts"][0]["file"]
            lf_bytes = p1.read_bytes()
            p1.write_bytes(lf_bytes.replace(b"\n", b"\r\n"))
            _idx, rows = vr.read_ledger(tmp_map)
            self.assertEqual(len(rows), index_doc["rows"])


@unittest.skipUnless(
    (os.environ.get("VCD_FIRMWARE_BIN") or vr.DEFAULT_VCD.is_file())
    and importlib.util.find_spec("unicorn") is not None,
    "vcd_firmware.bin not staged or unicorn unavailable",
)
class LiveUnicornMipsTests(unittest.TestCase):
    def test_anchors_and_spot_sample_match_unicorn(self) -> None:
        raw = Path(os.environ.get("VCD_FIRMWARE_BIN") or vr.DEFAULT_VCD).read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(), vr.VCD_SHA256)
        proofs = vr.prove_anchors_and_questions(raw)
        self.assertEqual(proofs["width_align"], {0: 32, 1: 32, 2: 32, 3: 64, 4: 2, 5: 2, 6: 2})
        self.assertEqual(proofs["start_param"]["3240x2160_s3240_fmt3"], "0x3008")
        self.assertEqual(proofs["start_param"]["3240x2160_s3264_fmt3"], "0x0")
        self.assertEqual(proofs["cmdnum_table_valid_entries"], 75)

        _index, rows = vr.read_ledger(MAP_DIR)
        uv = vr.UnicornMipsVerifier(raw)
        step = max(1, len(rows) // 25)
        for row in rows[::step][:25]:
            va = int(row[0], 16)
            for pi, want_v0_hex in zip(row[5], row[6]):
                ok, got_v0 = uv.run(va, *vr.PROFILES[pi])
                self.assertTrue(ok, f"{row[0]} profile {pi} failed in Unicorn")
                self.assertEqual(hex(got_v0), want_v0_hex, f"{row[0]} profile {pi} v0 mismatch")


if __name__ == "__main__":
    unittest.main()
