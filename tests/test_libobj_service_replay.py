"""Offline tests for the caution, configuration and drop contracts."""
from __future__ import annotations

import unittest

from tools.research import libobj_service_replay as service
from tools.research import libobj_widget_replay as first


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in service.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


if __name__ == "__main__":
    unittest.main()
