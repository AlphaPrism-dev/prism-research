"""Tests for the E0885 object-buffer concrete replay and Capstone disassembly ledger."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.research import elf_leaf_specs as specs  # noqa: E402
from tools.research import elf_linked_specs as linked  # noqa: E402
from tools.research import libmpr_object_replay as obj  # noqa: E402

MAP_DIR = ROOT / "docs" / "libmpr-map"


class ObjectReplayLedgerTests(unittest.TestCase):
    def test_pinned_index_and_parts_and_sizes(self) -> None:
        counts = specs.object_replay_rows(MAP_DIR)
        self.assertEqual(dict(counts), {"M9R": 27141})
        index_doc, rows = obj.read_ledger(MAP_DIR)
        self.assertEqual(index_doc["evidence"], "E0885")
        self.assertEqual(index_doc["library"], "libmpr")
        self.assertEqual(len(rows), 27141)
        for part in index_doc["parts"]:
            size = (MAP_DIR / part["file"]).stat().st_size
            self.assertLess(size, 2 * 1024 * 1024)
            self.assertLess(size, 1_500_000)

    def test_ascending_vas_valid_states_and_disjointness(self) -> None:
        _index, rows = obj.read_ledger(MAP_DIR)
        vas = [int(r[0], 16) for r in rows]
        self.assertEqual(vas, sorted(vas))
        self.assertEqual(len(set(vas)), len(vas))

        for row in rows:
            self.assertIn(row[1], ("D", "L"))
            self.assertIn(row[4], ("T", "A"))
            self.assertEqual(len(row[8]), 4)
            if row[1] == "D":
                self.assertGreaterEqual(row[8].count("R"), obj.CLEAN_RUNS)
            else:
                self.assertLess(row[8].count("R"), obj.CLEAN_RUNS)

        va_set = set(vas)
        e2745 = {int(r["va"], 16) for r in specs.internal_rows_of(MAP_DIR)}
        e2751_idx = json.loads((MAP_DIR / specs.LINKED_INTERNAL_INDEX).read_text(encoding="utf-8"))
        e2751 = {
            int(json.loads(line)[0], 16)
            for p in e2751_idx["parts"]
            for line in (MAP_DIR / p["file"]).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        e2753 = {
            int(json.loads(line)[0], 16)
            for line in (MAP_DIR / specs.TAIL_WITNESS_LEDGER).read_text(encoding="utf-8").splitlines()
            if line.strip()
        }
        self.assertEqual(va_set & e2745, set())
        self.assertEqual(va_set & e2751, set())
        self.assertEqual(va_set & e2753, set())

    def test_check_internal_shards_agrees(self) -> None:
        index_doc, lines = linked.read_internal_ledger(MAP_DIR)
        linked.check_internal_shards(MAP_DIR, index_doc, lines)
        shard = json.loads((MAP_DIR / "shards" / "M9R_residue.json").read_text(encoding="utf-8"))
        self.assertEqual(shard["functions"]["unmapped"], 0)
        obj_idx, _ = obj.read_ledger(MAP_DIR)
        deep_idx_path = MAP_DIR / "linked-internal-deep-index.json"
        deep_promoted = 0
        if deep_idx_path.exists():
            deep_promoted = json.loads(deep_idx_path.read_text(encoding="utf-8")).get("promoted_from_located", 0)
        dag_idx_path = MAP_DIR / "linked-internal-dag-index.json"
        if dag_idx_path.exists():
            dag_doc = json.loads(dag_idx_path.read_text(encoding="utf-8"))
            deep_promoted += dag_doc.get("m9r_located_to_spec_ready", 0) + dag_doc.get("m9r_located_to_decompiled", 0)
        qemu_idx_path = MAP_DIR / "linked-internal-qemu-index.json"
        if qemu_idx_path.exists():
            qemu_doc = json.loads(qemu_idx_path.read_text(encoding="utf-8"))
            deep_promoted += qemu_doc.get("m9r_located_to_spec_ready", 0) + qemu_doc.get("m9r_located_to_decompiled", 0)
        vtable_idx_path = MAP_DIR / "linked-internal-vtable-index.json"
        if vtable_idx_path.exists():
            vt_doc = json.loads(vtable_idx_path.read_text(encoding="utf-8"))
            deep_promoted += vt_doc.get("m9r_located_to_spec_ready", 0) + vt_doc.get("m9r_located_to_decompiled", 0)
        self.assertEqual(
            shard["functions"]["located"],
            obj_idx["totals"]["LOCATED"] - deep_promoted,
        )

    def test_tampered_index_or_part_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_map = Path(tmp)
            shutil.copy(MAP_DIR / obj.INDEX_NAME, tmp_map / obj.INDEX_NAME)
            index_doc = json.loads((tmp_map / obj.INDEX_NAME).read_text(encoding="utf-8"))
            for part in index_doc["parts"]:
                shutil.copy(MAP_DIR / part["file"], tmp_map / part["file"])
            # Tamper part 1
            p1 = tmp_map / index_doc["parts"][0]["file"]
            p1.write_bytes(p1.read_bytes() + b"\n")
            with self.assertRaises(SystemExit):
                specs.object_replay_rows(tmp_map)
            # Tamper index
            (tmp_map / obj.INDEX_NAME).write_text(
                json.dumps({**index_doc, "rows": 0}) + "\n", encoding="utf-8"
            )
            with self.assertRaises(SystemExit):
                specs.object_replay_rows(tmp_map)


if __name__ == "__main__":
    unittest.main()
