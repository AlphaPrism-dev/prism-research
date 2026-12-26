"""Offline tests for the settings file and sensor start contracts."""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any
import unittest

from tools.research import libobj_sensor_service_replay as sensors
from tools.research import libobj_widget_replay as first

ANSWER, SETTING = 0x100, 0x200


class Log:
    """Stands in for the recorder. ``answers``: what a called routine returns, 0 if not listed."""

    def __init__(self, setting: int = 0, **answers: int) -> None:
        self.answers, self.steps = answers, []
        self.memory = {sensors.GOT + sensors.NO_MARK: ANSWER, sensors.GOT + sensors.SETTING: SETTING}
        self.machine = SimpleNamespace(get=self.memory.__getitem__, put=self.memory.__setitem__,
                                       uc=SimpleNamespace(mem_read=lambda _at, _size: bytes((setting,))))

    def call(self, target: int | str, *args: Any) -> int:
        name = target if isinstance(target, str) else hex(target)
        self.steps.append(name)
        return self.answers.get(name, 0)

    def answer(self, _index: int) -> tuple[int]:
        return (sensors.HANDLE,)


class CommittedLedgerTests(unittest.TestCase):
    def test_ledger_rules_and_shards_agree(self) -> None:
        for batch in sensors.BATCHES:
            self.assertEqual(first.check(batch), len(batch.exports))


class FileTests(unittest.TestCase):
    def test_only_a_whole_file_counts(self) -> None:
        for count, wanted in ((sensors.FILE_BYTES, 1), (0x20, 0), (0xFFFFFFFF, 0)):
            log = Log(**{hex(sensors.READ): count})
            self.assertEqual(sensors.read_steps(0x5000)(log, 0), wanted)
            self.assertEqual(hex(sensors.REPORT) in log.steps, not wanted)

    def test_a_refused_write_is_reported_and_not_flushed(self) -> None:
        for count, wanted in ((sensors.FILE_BYTES, 1), (0xFFFFFFFF, 0)):
            log = Log(**{hex(sensors.WRITE): count})
            self.assertEqual(sensors.reset_steps()(log, 0), wanted)
            self.assertEqual([hex(step) in log.steps for step in (sensors.FLUSH, sensors.REPORT)], [bool(wanted), not wanted])
            self.assertEqual(log.steps[-1], hex(sensors.CLOSE))

    def test_the_file_in_memory(self) -> None:
        machine = SimpleNamespace(offsets={})
        self.assertEqual(sensors.SensorMachine.open_file(machine, sensors.READ_FLAGS), sensors.inputs.MISSING)
        self.assertEqual(sensors.SensorMachine.open_file(machine, sensors.WRITE_FLAGS), sensors.HANDLE)
        self.assertEqual(machine.offsets["file"], b"")
        machine.offsets["read_only"] = True
        self.assertEqual(sensors.SensorMachine.open_file(machine, sensors.WRITE_FLAGS), sensors.READ_ONLY)


class SensorTests(unittest.TestCase):
    def listens(self, setting: int, **answers: int) -> bool:
        log = Log(setting, **answers)
        sensors.sensor_steps()(log, 0)
        return "osal_reg_msg_queue_cb" in log.steps

    def test_transfers_need_the_backup_value_and_no_update(self) -> None:
        no_mark = {hex(sensors.STATUS_OF): 0xFFFFFFFF, "Backup_read": 1}
        self.assertEqual([self.listens(value, **no_mark) for value in (0, 1, 2, 3)], [False, True, True, False])
        self.assertFalse(self.listens(1, Backup_read=1))
        self.assertFalse(self.listens(1, **{**no_mark, "Backup_read": 0xFFFFFFFC}))
        self.assertFalse(self.listens(1, **no_mark, osal_reg_sync_msg_queue_cb=5))


if __name__ == "__main__":
    unittest.main()
