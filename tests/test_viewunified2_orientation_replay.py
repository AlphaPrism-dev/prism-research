"""Tests for the E3700002 replay of the per-orientation AF getters of viewUnified2.so."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.research import viewunified2_orientation_replay as replay


class CommittedLedgerTests(unittest.TestCase):
    """Offline: these need no firmware."""

    def _copy(self, folder: str) -> Path:
        target = Path(folder)
        (target / "shards").mkdir()
        shutil.copy(replay.MAP_DIR / replay.LEDGER_NAME, target)
        shutil.copy(replay.MAP_DIR / "shards" / replay.SHARD_NAME, target / "shards")
        return target

    def test_ledger_pins_and_shard_agree(self) -> None:
        self.assertEqual(replay.check(), len(replay.GETTERS))
        self.assertEqual(len({g.va for g in replay.GETTERS}), len(replay.GETTERS))

    def test_decoys_never_pass_for_a_tested_value(self) -> None:
        for getter in replay.GETTERS:
            for variant, _value in replay.cases(getter):
                stored = replay.decoys(variant.param)
                self.assertNotIn(variant.param, stored)
                for param in (*getter.params, getter.phase_param):
                    self.assertTrue(param in stored or param in (0, variant.param))
                seen = {value & getter.mask for value in stored.values()}
                self.assertEqual(len(seen), len(stored))
                self.assertFalse(seen & {getter.default, *(v & getter.mask for v in replay.VALUES)})

    def test_both_gate_outcomes_and_every_index_are_covered(self) -> None:
        for getter in replay.GETTERS:
            covered = {variant.param for variant in replay.variants(getter)}
            self.assertEqual(covered, {p for p in (*getter.params, getter.phase_param) if p})

    def test_changed_ledger_row_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = self._copy(folder)
            ledger = json.loads((target / replay.LEDGER_NAME).read_text(encoding="ascii"))
            ledger["getters"][0]["params"] = ["0x1"]
            (target / replay.LEDGER_NAME).write_bytes(replay.render(ledger))
            with self.assertRaisesRegex(replay.ReplayError, "rows differ"):
                replay.check(target)

    def test_credit_without_a_ledger_row_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = self._copy(folder)
            path = target / "shards" / replay.SHARD_NAME
            shard = json.loads(path.read_text(encoding="utf-8"))
            other = next(e for e in shard["exports"] if replay.EVIDENCE not in e["evidence"])
            other["evidence"].append(replay.EVIDENCE)
            path.write_text(json.dumps(shard), encoding="utf-8")
            with self.assertRaisesRegex(replay.ReplayError, "shard credits"):
                replay.check(target)


class OriginalCodeReplayTests(unittest.TestCase):
    def test_replay_reproduces_the_committed_ledger(self) -> None:
        try:
            import unicorn  # noqa: F401
            from tools.research.viewunified2_e9902_promote import resolve_fw_dev_dir

            fw_dev_dir = resolve_fw_dev_dir()
        except (ImportError, FileNotFoundError) as error:
            self.skipTest(f"updater files or Unicorn not present: {error}")
        document = replay.render(replay.replay(fw_dev_dir))
        self.assertEqual(document, (replay.MAP_DIR / replay.LEDGER_NAME).read_bytes())


if __name__ == "__main__":
    unittest.main()
