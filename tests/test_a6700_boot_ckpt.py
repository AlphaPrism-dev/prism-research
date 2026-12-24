"""The decision of power-on between a stored boot and a real one (tools/research/a6700_boot_ckpt.py)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_boot_ckpt as bc

NS = 1_000_000
AT = bc.SAVE_NS // NS                    # the checkpoint time in ms
INPUTS = [{"name": "boot0", "sha256": "aa", "abs": "/x"}, {"name": "user", "sha256": "bb", "abs": "/y"}]


def parts(run="/r/one", binary="b1", machine="sony-a6700,x=on", inputs=INPUTS, script=()):
    argv = {"ap": ["/bin/qemu", "-M", machine, "-D", f"{run}/ap-unimp.log"]}
    return bc.key_parts(binary, argv, Path(run), inputs, list(script), "ctl")


class BootCheckpointTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = mock.patch.dict(os.environ, {"A6700_BOOT_CKPT_DIR": tmp.name})
        env.start()
        self.addCleanup(env.stop)

    def stored(self, p, ap_ns=bc.SAVE_NS + 200_000, age=0):
        path = self.root / bc.key_of(p)
        path.mkdir()
        (path / "meta.json").write_text(json.dumps({"ap_ns": ap_ns, "run": "r", "created": "t"}), encoding="utf-8")
        os.utime(path, (1_000_000 - age, 1_000_000 - age))
        return path

    def decide(self, p, script=(), mode="auto", budget_ns=2 * bc.SAVE_NS, blocker=None):
        return bc.BootCheckpoint(mode, p, list(script), budget_ns, blocker)

    def test_key_ignores_the_run_directory_and_nothing_else(self):
        key = bc.key_of(parts())
        self.assertEqual(key, bc.key_of(parts(run="/other/two")))
        other_input = [INPUTS[0], {**INPUTS[1], "sha256": "cc"}]
        for changed in (parts(binary="b2"), parts(machine="sony-a6700,x=off"), parts(inputs=other_input),
                        parts(script=[(100, "enter press")])):
            self.assertNotEqual(key, bc.key_of(changed))

    def test_key_leaves_out_the_log_only_plugin(self):
        argv = {"ap": ["/bin/qemu", "-M", "m", "-plugin", "/x/libwindow_trace.so,out=/y", "-S"]}
        plain = {"ap": ["/bin/qemu", "-M", "m", "-S"]}
        run = Path("/r/one")
        self.assertEqual(bc.key_parts("b", argv, run, INPUTS, [], "ctl"), bc.key_parts("b", plain, run, INPUTS, [], "ctl"))

    def test_key_covers_the_script_only_up_to_the_checkpoint(self):
        before, after = (AT - 1, "enter press"), (AT + 5000, "menu press")
        self.assertEqual(bc.key_of(parts(script=[before])), bc.key_of(parts(script=[before, after])))

    def test_resumes_only_with_a_fitting_key(self):
        self.stored(parts())
        self.assertTrue(self.decide(parts()).resume)
        other = self.decide(parts(binary="b2"))
        self.assertEqual((other.resume, other.save), (False, True))
        for real in (self.decide(parts(), mode="real"), self.decide(parts(), blocker="--sd-card"),
                     self.decide(parts(), budget_ns=bc.SAVE_NS - 1)):
            self.assertEqual((real.resume, real.save), (False, False))

    def test_an_event_between_checkpoint_time_and_stored_stop_boots_for_real(self):
        self.stored(parts(), ap_ns=bc.SAVE_NS + 3 * NS)
        self.assertFalse(self.decide(parts(), script=[(AT + 2, "menu press")]).resume)
        self.assertTrue(self.decide(parts(), script=[(AT + 4, "menu press")]).resume)

    def test_a_refused_checkpoint_is_removed_and_the_boot_is_real(self):
        path = self.stored(parts())
        boot = self.decide(parts())
        boot.refused("differs")
        self.assertFalse(path.exists())
        self.assertEqual((boot.resume, boot.save, boot.report()["mode"]), (False, True, "real"))

    def test_keys_from_outside_the_script_are_not_stored(self):
        boot = self.decide(parts())
        boot.store({}, self.root, {}, bc.SAVE_NS, mock.Mock(live_used=True, pending=[]))
        self.assertIsNone(boot.stored["key"])
        self.assertEqual(list(self.root.iterdir()), [])

    def test_prune_keeps_the_newest(self):
        paths = [self.stored(parts(binary=f"b{n}"), age=n) for n in range(bc.KEEP + 2)]
        self.decide(parts()).prune()
        self.assertEqual([p.exists() for p in paths], [True] * bc.KEEP + [False] * 2)


if __name__ == "__main__":
    unittest.main()
