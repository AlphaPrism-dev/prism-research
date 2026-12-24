"""Process-tree helpers of a6700_gate_run work on Linux (/proc) and macOS (psutil)."""
from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import unittest

from tools.research import a6700_gate_run as gr


@unittest.skipUnless(gr._HAS_PROC or importlib.util.find_spec("psutil"), "needs /proc or the optional psutil package")
class ProcTreeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])

    def tearDown(self) -> None:
        if self.child.poll() is None:
            self.child.kill()
        self.child.wait()

    def test_track_and_kill(self) -> None:
        pid = self.child.pid
        stat = gr._proc_stat(pid)
        self.assertIsNotNone(stat)
        self.assertEqual(stat[1], os.getpid())
        self.assertIn(pid, gr._descendants(os.getpid()))
        tracked: dict = {}
        gr.track(tracked, pid)
        self.assertIn(pid, tracked)
        self.assertTrue(gr._alive(pid, tracked[pid]))
        killed, left = gr.kill_tracked(tracked, grace_s=5)
        self.assertIn(pid, killed)
        self.assertEqual(left, [])
        self.child.wait()

    def test_cmdline(self) -> None:
        self.assertTrue(gr._cmdline(os.getpid()))


if __name__ == "__main__":
    unittest.main()
