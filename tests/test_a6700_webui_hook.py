"""Hermetic tests for the per-run web UI hook (tools/research/a6700_webui_hook.py, E6700008).

No QEMU: constructed run directories under artifacts/tests/webui, files appended over time, the
real panel server (emulators/qemu-a6700/tools/a6700_panel.py --run) on port 0, SSE parsing.
The panel is found through project_paths (ALPHAPRISM_EMULATORS); an emulators checkout whose
panel predates --run is a skip, not a failure.
"""
from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path
from types import SimpleNamespace

from project_paths import PROJECT_ROOT
from tools.research import a6700_run
from tools.research import a6700_webui_hook as hook

FIXTURES = PROJECT_ROOT / "artifacts" / "tests" / "webui"


def _panel_has_run_mode() -> bool:
    try:
        return "--run" in hook.panel_script().read_text()
    except (OSError, FileNotFoundError):
        return False


def _sse(resp, want, limit=400):
    name, data, seen = None, [], []
    for _ in range(limit):
        line = resp.readline().decode().rstrip("\n")
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            data.append(line[6:])
        elif line == "" and name:
            seen.append((name, json.loads("".join(data))))
            if name == want:
                return seen
            name, data = None, []
    raise AssertionError(f"no {want!r} event in {[n for n, _ in seen]}")


class OptOutAndPathsTests(unittest.TestCase):
    def test_flag_and_env_turn_the_ui_off(self):
        self.assertIsNone(hook.disabled_reason(False, env={}))
        self.assertEqual(hook.disabled_reason(True, env={}), "--no-webui")
        self.assertIn("A6700_WEBUI", hook.disabled_reason(False, env={"A6700_WEBUI": "0"}))
        self.assertIsNone(hook.disabled_reason(False, env={"A6700_WEBUI": "1"}))

    def test_parent_marker_only_covers_runs_inside_the_cosim_dir(self):
        with tempfile.TemporaryDirectory() as d:
            env = {hook.PARENT_ENV: d}
            self.assertEqual(hook.parent_dir(Path(d) / "ap", env), Path(d))
            self.assertIsNone(hook.parent_dir(Path(d).parent / "elsewhere", env))
            self.assertIsNone(hook.parent_dir(Path(d) / "ap", {}))

    def test_key_socket_is_short_and_the_qemu_args_name_the_property(self):
        with tempfile.TemporaryDirectory() as d:
            deep = Path(d) / ("x" * 120)
            deep.mkdir()
            sock = hook.prepare_keys_socket(deep)
            self.assertLess(len(str(sock)), hook.SUN_PATH_MAX)
            suffix, chardev = hook.keys_qemu_args(sock)
            self.assertEqual(suffix, ",ap-keys-live=apk")
            self.assertEqual(chardev[0], "-chardev")
            self.assertIn(f"id=apk,path={sock},server=on,wait=off", chardev[1])
            shutil.rmtree(sock.parent, ignore_errors=True)

    def test_build_qemu_cmd_adds_the_live_key_chardev_only_when_asked(self):
        rd = Path("/r/run1")
        base = a6700_run.build_qemu_cmd(rd, rd / "emmc.qcow2", "adc-complete=on", False, False)
        self.assertFalse(any("ap-keys-live" in a or "id=apk" in a for a in base))
        cmd = a6700_run.build_qemu_cmd(rd, rd / "emmc.qcow2", "adc-complete=on", False, False,
                                       keys_live=Path("/r/run1/keys.sock"))
        self.assertTrue(cmd[cmd.index("-M") + 1].endswith(",ap-keys-live=apk"))
        self.assertIn(f"socket,id=apk,path={Path('/r/run1/keys.sock')},server=on,wait=off", cmd)  # host separators
        with self.assertRaises(ValueError):
            a6700_run.build_qemu_cmd(rd, rd / "emmc.qcow2", "ap-keys-live=x", False, False,
                                     keys_live=Path("/r/k.sock"))

    def test_runner_refuses_control_with_snapshots(self):
        err = io.StringIO()
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(err):
            a6700_run.main(["/nonexistent/run", "--webui-control", "--snapshot-on", "uart-stop"])
        self.assertIn("--webui-control blocks snapshots", err.getvalue())


@unittest.skipUnless(_panel_has_run_mode(), "emulators checkout without a6700_panel.py --run "
                     "(set ALPHAPRISM_EMULATORS to a checkout with E6700008)")
class HookServerTests(unittest.TestCase):
    def setUp(self):
        FIXTURES.mkdir(parents=True, exist_ok=True)
        self.rd = Path(tempfile.mkdtemp(prefix="run-", dir=FIXTURES))
        self.addCleanup(shutil.rmtree, self.rd, True)
        self.out = open(self.rd.parent / (self.rd.name + ".out"), "w+")
        self.addCleanup(self.out.close)
        self.addCleanup(lambda: (self.rd.parent / (self.rd.name + ".out")).unlink(missing_ok=True))

    def _start(self, **kw):
        h = hook.start(self.rd, side="ap", command=["qemu", "-M", "sony-a6700,adc-complete=on"],
                       env={k: v for k, v in os.environ.items() if k not in (hook.ENV, hook.PARENT_ENV)},
                       out=self.out, **kw)
        self.addCleanup(hook.stop, h)
        return h

    def test_port0_webui_json_url_sse_and_stop(self):
        (self.rd / "uart0.log").write_text("[    0.000100] Booting Linux\n")
        h = self._start(args=SimpleNamespace(no_webui=False))
        self.assertIsNotNone(h.url, (self.rd / "webui.log").read_text() if (self.rd / "webui.log").exists() else "")
        info = json.loads((self.rd / "webui.json").read_text())
        self.assertEqual(info["pid"], h.proc.pid)
        self.assertNotEqual(info["port"], 0)
        self.assertEqual(info["url"], f"http://127.0.0.1:{info['port']}/")
        self.out.seek(0)
        self.assertIn(f"a6700-webui: {h.url}", self.out.read())
        run_info = json.loads((self.rd / hook.RUN_INFO_JSON).read_text())
        self.assertEqual(run_info["machine"], "sony-a6700,adc-complete=on")
        with urllib.request.urlopen(h.url + "status", timeout=10) as r:
            status = json.loads(r.read())
        self.assertEqual(status["mode"], "run")
        self.assertFalse(status["control"]["live"])
        with urllib.request.urlopen(h.url + "events", timeout=15) as resp:
            hello = _sse(resp, "hello")[-1][1]
            self.assertEqual(hello["channels"]["ap.uart"], ["[    0.000100] Booting Linux"])
            with open(self.rd / "uart0.log", "a") as fh:
                fh.write("[    0.250000] second line\n")
            lines = _sse(resp, "lines")[-1][1]
            self.assertEqual(lines["lines"], ["[    0.250000] second line"])
            (self.rd / "summary.json").write_text(json.dumps({"verdict": "budget"}))
            _sse(resp, "json")
            hook.stop(h)
            _sse(resp, "ended")
        self.assertIsNotNone(h.proc.poll())
        self.assertIn("stopped", json.loads((self.rd / "webui.json").read_text()))

    def test_opt_out_starts_nothing(self):
        h = hook.start(self.rd, side="ap", args=SimpleNamespace(no_webui=True), out=self.out)
        self.assertIsNone(h.proc)
        self.assertEqual(h.skipped, "--no-webui")
        self.assertFalse((self.rd / "webui.json").exists())
        h2 = hook.start(self.rd, side="ap", env={hook.ENV: "0"}, out=self.out)
        self.assertIsNone(h2.proc)

    def test_cosim_marks_children_and_records_the_key_socket(self):
        saved = os.environ.get(hook.PARENT_ENV)
        self.addCleanup(lambda: os.environ.__setitem__(hook.PARENT_ENV, saved) if saved
                        else os.environ.pop(hook.PARENT_ENV, None))
        h = hook.start(self.rd, side="cosim", out=self.out,
                       env={k: v for k, v in os.environ.items() if k not in (hook.ENV, hook.PARENT_ENV)})
        self.addCleanup(hook.stop, h)
        self.assertIsNotNone(h.url)
        self.assertEqual(os.environ[hook.PARENT_ENV], str(self.rd))
        child = hook.start(self.rd / "ap", side="ap", keys_socket=self.rd / "k.sock", out=self.out)
        self.assertIsNone(child.proc)
        self.assertIn("served by", child.skipped)
        self.assertEqual(json.loads((self.rd / "ap" / hook.KEYS_INFO_JSON).read_text())["socket"],
                         str(self.rd / "k.sock"))
        for _ in range(100):           # the parent's panel picks the socket up from ap/
            with urllib.request.urlopen(h.url + "status", timeout=10) as r:
                if json.loads(r.read())["control"]["live"]:
                    break
            time.sleep(0.1)
        else:
            self.fail("the co-sim panel did not pick up ap/webui.keys.json")


if __name__ == "__main__":
    unittest.main()
