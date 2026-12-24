"""Tests for ``elf_entry_witness_located`` (E2757, E2758): located internal function rows.

``TrackedLedger`` checks the committed ledgers and shards (no firmware needed).
``Pins`` checks that a changed ledger is refused. ``WithDatabase`` needs an indexer build
(``LIBMPR_MAP_DB`` / ``LIBOBJ_MAP_DB``, as ``test_libmpr_tail_witnesses``): it takes the
counts back out of a copy of the map, applies again, and compares; with the updater tree
present it also re-runs each scan and compares the ledger byte for byte.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

try:
    from tools.research import elf_entry_witness_located as ew  # noqa: E402
    from tools.research import elf_leaf_specs as specs  # noqa: E402
    HAVE_TOOLS = True
except ImportError:  # pragma: no cover - capstone/unicorn missing
    HAVE_TOOLS = False

MAPS = {"libmpr": ROOT / "docs/libmpr-map", "libobj": ROOT / "docs/libobj-map"}
SHARD = {"libmpr": "M9R", "libobj": "O9R"}
EXPECTED = {
    "E2757": {
        "libmpr": {"located": 10906, "unmapped_before": 27141,
                   "by_witness": {"bl": 5774, "ptr": 4313, "tail": 474, "call": 345},
                   "kept": {"already-cited": 9631, "no-entry-witness": 6604}},
        "libobj": {"located": 17672, "unmapped_before": 41393,
                   "by_witness": {"bl": 6846, "ptr": 9133, "tail": 800, "call": 893},
                   "kept": {"already-cited": 12626, "no-entry-witness": 11095}},
    },
    "E2758": {
        "libmpr": {"located": 4597, "unmapped_before": 16235,
                   "by_witness": {"bl": 2541, "ptr": 1430, "tail": 326, "call": 300},
                   "kept": {"already-cited": 2138, "no-entry-witness": 9500}},
        "libobj": {"located": 5598, "unmapped_before": 23721,
                   "by_witness": {"bl": 2241, "ptr": 2220, "tail": 701, "call": 436},
                   "kept": {"already-cited": 3440, "no-entry-witness": 14683}},
    },
}
DATABASES = {"libmpr": os.environ.get("LIBMPR_MAP_DB"), "libobj": os.environ.get("LIBOBJ_MAP_DB")}


def read(library, record="E2757"):
    texts = (MAPS[library] / ew.ledger_name(record)).read_text(encoding="utf-8").splitlines()
    return json.loads(texts[0]), [json.loads(t) for t in texts[1:] if t.strip()]


def shard(library):
    name = "M9R_residue.json" if library == "libmpr" else "O9R_residue.json"
    return json.loads((MAPS[library] / "shards" / name).read_text(encoding="utf-8"))


def cases():
    for record, by_library in EXPECTED.items():
        for library, want in by_library.items():
            yield record, library, want


@unittest.skipUnless(HAVE_TOOLS, "research tool dependencies not installed")
class TrackedLedger(unittest.TestCase):
    def test_header_and_lines(self):
        for record, library, want in cases():
            with self.subTest(record=record, library=library):
                header, lines = read(library, record)
                self.assertEqual(dict(ew.check_lines(header, lines, record)),
                                 {SHARD[library]: want["located"]})
                self.assertEqual(header["by_witness"], want["by_witness"])
                self.assertEqual(header["kept_unmapped"], want["kept"])
                self.assertEqual(header["unmapped_before"], want["unmapped_before"])
                self.assertEqual(want["located"] + sum(want["kept"].values()), want["unmapped_before"])

    def test_e2758_starts_where_e2757_ends(self):
        for library in MAPS:
            with self.subTest(library=library):
                first = EXPECTED["E2757"][library]
                self.assertEqual(EXPECTED["E2758"][library]["unmapped_before"],
                                 first["unmapped_before"] - first["located"])
                header, _lines = read(library, "E2758")
                files = header["cited_text_files"]
                self.assertLess(files["naming_the_library"], files["tracked"])

    def test_pinned_and_counted(self):
        for library in MAPS:
            with self.subTest(library=library):
                for record in EXPECTED:
                    self.assertEqual(dict(specs.entry_witness_record_rows(MAPS[library], record)),
                                     {SHARD[library]: EXPECTED[record][library]["located"]})
                total = sum(EXPECTED[r][library]["located"] for r in EXPECTED)
                self.assertEqual(dict(specs.entry_witness_rows(MAPS[library])), {SHARD[library]: total})

    def test_no_row_is_graded_twice(self):
        for library in MAPS:
            with self.subTest(library=library):
                first = {line[0] for line in read(library, "E2757")[1]}
                second = {line[0] for line in read(library, "E2758")[1]}
                earlier = {record["va"] for record in specs.internal_rows_of(MAPS[library])}
                earlier |= {json.loads(t)[0] for t in (MAPS[library] / specs.TAIL_WITNESS_LEDGER)
                            .read_text(encoding="utf-8").splitlines() if t.strip()}
                self.assertFalse(first & second)
                self.assertFalse((first | second) & earlier)

    def test_function_block_moves_only_unmapped_to_located(self):
        """Against the base commit's counts: exactly the ledgers' rows move, nothing else."""
        base = {"libmpr": {"unmapped": 27141, "located": 148, "decompiled": 6647, "spec_ready": 912},
                "libobj": {"unmapped": 41393, "located": 354, "decompiled": 14515, "spec_ready": 2730}}
        for library in MAPS:
            with self.subTest(library=library):
                moved = sum(EXPECTED[r][library]["located"] for r in EXPECTED)
                block = shard(library)["functions"]
                b = base[library]
                if (not specs.object_replay_rows(MAPS[library])
                        and not (MAPS[library] / "linked-internal-wave5-index.json").is_file()):
                    self.assertEqual(block["unmapped"], b["unmapped"] - moved)
                    self.assertEqual(block["located"], b["located"] + moved)
                    self.assertEqual((block["decompiled"], block["spec_ready"]),
                                     (b["decompiled"], b["spec_ready"]))
                else:
                    total_b = b["unmapped"] + b["located"] + b["decompiled"] + b["spec_ready"]
                    total_g = block["unmapped"] + block["located"] + block["decompiled"] + block["spec_ready"]
                    self.assertEqual(total_g, total_b)
                    self.assertLessEqual(block["unmapped"], b["unmapped"] - moved)
                    self.assertGreaterEqual(
                        block["located"] + block["decompiled"] + block["spec_ready"],
                        b["located"] + moved + b["decompiled"] + b["spec_ready"],
                    )


@unittest.skipUnless(HAVE_TOOLS, "research tool dependencies not installed")
class Pins(unittest.TestCase):
    def test_changed_ledger_is_refused(self):
        for record in EXPECTED:
            with self.subTest(record=record), tempfile.TemporaryDirectory() as tmp:
                name = ew.ledger_name(record)
                text = (MAPS["libmpr"] / name).read_text(encoding="utf-8")
                (Path(tmp) / name).write_text(text.replace('"bl ', '"call ', 1),
                                              encoding="utf-8", newline="\n")
                with self.assertRaises(SystemExit):
                    specs.entry_witness_record_rows(Path(tmp), record)

    def test_structure_rules(self):
        header, lines = read("libmpr")
        with self.assertRaises(ValueError):
            ew.check_lines(header, [lines[1], lines[0]] + lines[2:])
        with self.assertRaises(ValueError):
            ew.check_lines(header, [[lines[0][0], "jmp 0x1", lines[0][2]]] + lines[1:])
        with self.assertRaises(ValueError):
            ew.check_lines(header, lines[:-1])
        with self.assertRaises(ValueError):
            ew.check_lines(header, lines, "E2758")      # an E2757 ledger is not an E2758 one


def _unapply(map_dir: Path, library: str, records) -> None:
    name = "M9R_residue.json" if library == "libmpr" else "O9R_residue.json"
    path = map_dir / "shards" / name
    data = json.loads(path.read_text(encoding="utf-8"))
    n = sum(EXPECTED[r][library]["located"] for r in records)
    data["functions"]["unmapped"] += n
    data["functions"]["located"] -= n
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")


@unittest.skipUnless(HAVE_TOOLS, "research tool dependencies not installed")
class WithDatabase(unittest.TestCase):
    def test_apply_round_trip(self):
        for library in MAPS:
            db = DATABASES[library]
            if not db:
                continue
            for undone in (("E2758",), ("E2757", "E2758")):
                with self.subTest(library=library, undone=undone), \
                        tempfile.TemporaryDirectory() as tmp:
                    dst = Path(tmp) / "map"
                    shutil.copytree(MAPS[library], dst)
                    _unapply(dst, library, undone)
                    with self.assertRaises(SystemExit):
                        ew.check(dst, Path(db), undone[-1])
                    for record in undone:
                        self.assertEqual(ew.apply(dst, Path(db), record),
                                         {SHARD[library]: EXPECTED[record][library]["located"]})
                        self.assertEqual(ew.apply(dst, Path(db), record), {SHARD[library]: 0})
                    for path in sorted((MAPS[library] / "shards").glob("*.json")):
                        self.assertEqual(
                            json.loads((dst / "shards" / path.name).read_text(encoding="utf-8")),
                            json.loads(path.read_text(encoding="utf-8")), path.name)

    @unittest.skipUnless(ew.DEV.is_dir() if HAVE_TOOLS else False, "needs the updater tree")
    def test_scan_reproduces_the_ledgers(self):
        for record, library, _want in cases():
            db = DATABASES[library]
            if not db:
                continue
            with self.subTest(record=record, library=library):
                header, _lines = read(library, record)
                result = ew.scan(library, ew.DEV, Path(db), header["base_revision"], 4, ROOT,
                                 record=record)
                self.assertEqual(ew.ledger_text(result),
                                 (MAPS[library] / ew.ledger_name(record)).read_text(
                                     encoding="utf-8").replace("\r\n", "\n"))


if __name__ == "__main__":
    unittest.main()
