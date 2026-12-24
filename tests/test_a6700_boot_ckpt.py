"""The decision of power-on between a stored boot and a real one (tools/research/a6700_boot_ckpt.py)."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_boot_ckpt as bc

NS = 1_000_000
AT = bc.SAVE_NS // NS                    # the checkpoint time in ms
INPUTS = [{"name": "boot0", "sha256": "aa", "abs": "/x"}, {"name": "user", "sha256": "bb", "abs": "/y"}]
EMMC = {"emmc.qcow2": (Path("/b.vmdk"), "vmdk")}


def parts(run="/r/one", binary="b1", machine="sony-a6700,x=on", inputs=INPUTS, script=(), storage=None):
    argv = {"ap": ["/bin/qemu", "-M", machine, "-D", f"{Path(run)}/ap-unimp.log"]}  # spelled as machine_argv does
    return bc.key_parts(binary, argv, Path(run), inputs, list(script), "ctl", storage)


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
        (path / "meta.json").write_text(json.dumps({"ap_ns": ap_ns, "run": "r", "created": "t",
                                                    "files": ["ap", "emmc.qcow2"]}), encoding="utf-8")
        for name in ("ap", "emmc.qcow2"):
            (path / name).write_bytes(b"x")
        os.utime(path, (1_000_000 - age, 1_000_000 - age))
        return path

    def decide(self, p, script=(), mode="auto", budget_ns=2 * bc.SAVE_NS, blocker=None, observed=False):
        return bc.BootCheckpoint(mode, p, list(script), budget_ns, blocker, observed)

    def test_key_has_the_content_of_a_file_an_option_names(self):
        rom = self.root / "patched.bin"
        machine = f"sony-a6700,x=on,cp-bootrom={rom}"
        rom.write_bytes(b"one")
        key = bc.key_of(parts(machine=machine))
        self.assertEqual(key, bc.key_of(parts(machine=machine)))
        rom.write_bytes(b"two")                      # edited in place, the argv is the same
        self.assertNotEqual(key, bc.key_of(parts(machine=machine)))

    def test_an_observed_boot_stores_nothing_even_after_a_refusal(self):
        self.assertFalse(self.decide(parts(), observed=True).save)
        self.stored(parts())
        boot = self.decide(parts(), observed=True)
        self.assertTrue(boot.resume)
        self.assertTrue(boot.describe().startswith("the trace starts at guest time 6.000 s; --boot real"))
        boot.refused("differs")
        self.assertEqual((boot.resume, boot.save), (False, False))

    def test_place_marks_the_checkpoint_as_used_before_it_copies(self):
        path = self.stored(parts())
        run = self.root / "run"
        run.mkdir()
        times = []
        with mock.patch.object(bc, "clone", lambda src, dst: times.append(path.stat().st_mtime)), \
                mock.patch.object(bc.subprocess, "run") as rebase:
            self.decide(parts()).place(run, EMMC)
        self.assertEqual(len(times), 1)
        self.assertGreater(times[0], 1_000_000)
        self.assertEqual(rebase.call_args.args[0][:2], ["qemu-img", "rebase"])

    @unittest.skipUnless(shutil.which("qemu-img"), "needs qemu-img")
    def test_a_resumed_card_run_writes_neither_the_checkpoint_nor_the_card_image(self):
        card = self.root / "card.img"
        card.write_bytes(bytes(1 << 20))
        path = self.stored(parts())
        boot = self.decide(parts())
        (path / "sd.qcow2").unlink(missing_ok=True)
        subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-b", "/gone.img", "-F", "raw", "-u",
                        str(path / "sd.qcow2"), "1M"], check=True)
        stored = (path / "sd.qcow2").read_bytes()
        boot.meta["files"] = ["sd.qcow2"]
        run = self.root / "run"
        run.mkdir()
        boot.place(run, {"sd.qcow2": (card, "raw")})
        self.assertIn(card, bc.storage_files(run / "sd.qcow2"))
        subprocess.run(["qemu-io", "-c", "write -P 7 0 64k", str(run / "sd.qcow2")], check=True, capture_output=True)
        self.assertEqual((path / "sd.qcow2").read_bytes(), stored)
        self.assertEqual(card.read_bytes(), bytes(1 << 20))

    def test_an_incomplete_or_vanished_checkpoint_is_a_refusal(self):
        run = self.root / "run"
        run.mkdir()
        path = self.stored(parts())
        boot = self.decide(parts())
        (path / "emmc.qcow2").unlink()
        with self.assertRaisesRegex(bc.CheckpointRefused, "emmc.qcow2"):
            boot.place(run, EMMC)
        boot.refused("files are missing")
        self.assertFalse(path.exists())
        with self.assertRaises(bc.CheckpointRefused):
            boot.place(run, EMMC)

    def test_a_failed_copy_or_rebase_is_a_refusal(self):
        run = self.root / "run"
        run.mkdir()
        self.stored(parts())
        failed = bc.subprocess.CalledProcessError(1, "qemu-img")
        with mock.patch.object(bc, "clone"), mock.patch.object(bc.subprocess, "run", side_effect=failed), \
                self.assertRaises(bc.CheckpointRefused):
            self.decide(parts()).place(run, EMMC)

    def test_an_interrupted_removal_leaves_no_checkpoint_behind(self):
        path = self.stored(parts())
        with mock.patch.object(bc.shutil, "rmtree"):         # killed right after the rename
            self.decide(parts()).refused("differs")
        self.assertFalse(path.exists())
        self.assertFalse(self.decide(parts()).resume)

    def test_prune_clears_what_killed_runs_left(self):
        dead = [self.root / f".tmp-{'a' * 20}-11", self.root / f".del-{'b' * 20}-11"]
        live = self.root / f".tmp-{'a' * 20}-12"
        for path in (*dead, live):
            path.mkdir()
        with mock.patch.object(bc, "pid_alive", lambda pid: pid == 12):
            self.decide(parts()).prune()
        self.assertEqual([p.exists() for p in (*dead, live)], [False, False, True])

    def test_key_ignores_the_run_directory_and_nothing_else(self):
        key = bc.key_of(parts())
        self.assertEqual(key, bc.key_of(parts(run="/other/two")))
        other_input = [INPUTS[0], {**INPUTS[1], "sha256": "cc"}]
        for changed in (parts(binary="b2"), parts(machine="sony-a6700,x=off"), parts(inputs=other_input),
                        parts(script=[(100, "enter press")]), parts(storage={"sd_card": "dd"}),
                        parts(storage={"from": ["dd"]})):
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
