"""Offline tests for the E3700003 orientation AF setter and reset contracts."""
from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
import unittest

from tools.research import viewunified2_orientation_requests as requests
from tools.research.viewunified2_orientation_replay import SHARD_NAME, ReplayError


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_pins_and_shard_agree(self) -> None:
        self.assertEqual(requests.check(), len(requests.EXPORTS))

    def test_changed_ledger_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)
            (target / "shards").mkdir()
            shutil.copy(requests.MAP_DIR / "shards" / SHARD_NAME, target / "shards")
            ledger = json.loads((requests.MAP_DIR / requests.LEDGER_NAME).read_bytes())
            ledger["exports"][0]["backup_writes"] = ["0x01070004"]
            (target / requests.LEDGER_NAME).write_bytes(requests.base.render(ledger))
            with self.assertRaises(ReplayError):
                requests.check(target)


class ExpectedContractTests(unittest.TestCase):
    def test_every_expected_write_differs_from_its_seed(self) -> None:
        for export in requests.EXPORTS:
            for case in export.cases():
                for value in case.writes.values():
                    self.assertNotEqual(value, bytes([requests.SEED]) * len(value))

    def test_rotated_panel_mirrors_the_column_unless_hdmi_is_active(self) -> None:
        reset = next(e for e in requests.EXPORTS if e.method == "25executeResetForHorizontalEv")
        columns = [case.requests[0][1][0x56E][0] for case in reset.cases()]
        self.assertEqual(columns, [320, 318, 317, 324, 315, 326])

    def test_zone_reset_sends_nothing_for_zones_it_keeps(self) -> None:
        sent = {next(iter(case.info.values())) and kind: len(case.requests)
                for kind, case in enumerate(requests.expect_zone_reset()) if kind < 12}
        self.assertEqual({kind for kind, count in sent.items() if count == 0}, {1, 2, 5})


if __name__ == "__main__":
    unittest.main()
