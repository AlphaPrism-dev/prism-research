"""Plan AT: the power-on launcher's key socket (tools/research/a6700_keys.py), no QEMU.

Covers the request protocol, the route table and the refusal of unavailable keys, the hello, and the boundary
queue on fake machine clients and real unix sockets in a temporary directory.
"""

import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from tools.research import a6700, a6700_keys as k

# The key server listens on a unix socket; "/tmp" keeps its path below the sun_path limit (macOS).
needs_unix_sockets = unittest.skipUnless(hasattr(socket, "AF_UNIX"),
                                         "needs AF_UNIX sockets; the a6700 runners run under WSL on Windows")
SHORT_TMP = "/tmp" if os.name == "posix" else None


class FakeClient:
    def __init__(self):
        self.commands = []

    def command(self, name, args=None):
        self.commands.append((name, args))

    def icount(self):
        return 12345


class ProtocolTests(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(k.parse_request("enter press"), ("enter", "press", None))
        self.assertEqual(k.parse_request("play tap 100"), ("play", "tap", 100))
        self.assertEqual(k.parse_request("keys"), ("keys", "hello", None))
        for bad in ("enter", "enter hold", "enter tap 5", "enter tap 10001", "enter tap x", "a" * 121,
                    ("x" * 40) + " press"):
            with self.assertRaises(ValueError, msg=bad):
                k.parse_request(bad)

    def test_routes_and_refusal_of_unavailable_keys(self):
        self.assertEqual(k.route("enter"), ("ap", None))
        self.assertEqual(k.route("play"), ("darwin", None))
        self.assertEqual(k.route("shutter-full"), ("cp", None))
        key, action, hold = k.parse_request("power off")
        self.assertEqual(k.route(key), ("darwin", None))
        self.assertEqual([(e["pin"], e["level"]) for e in k.darwin_events(key, action, hold, 0, 0)], [("P2A", 1)])
        with self.assertRaises(ValueError):
            k.parse_request("power press")
        # the panel's ON/OFF ring: press sets the position, the release of the previous one moves nothing
        for line, levels in (("power-off press", [1]), ("power-on release", [])):
            key, action, hold = k.parse_request(line)
            self.assertEqual([e["level"] for e in k.darwin_events(key, action, hold, 0, 0)], levels, line)
        self.assertIn("unknown key", k.route("nonsense")[1])

    def test_hello_lists_every_non_ap_key_unavailable_with_a_reason(self):
        ap = {"keys": [{"name": "enter", "input": "adc0.0", "available": True}]}
        hello = k.build_hello(ap, 5, 6, 7)
        by = {e["name"]: e for e in hello["keys"]}
        self.assertTrue(by["enter"]["available"])
        self.assertFalse(by["up"]["available"])          # the AP's hello did not list it
        for name in ("trash", "c1"):
            self.assertFalse(by[name]["available"], name)
            self.assertTrue(by[name]["needs"], name)
        for name in ("touch", "wheel-cw", "dial-front"):
            self.assertTrue(by[name]["available"], name)
        self.assertTrue(by["play"]["available"])
        self.assertEqual((hello["guest_ns"], hello["icount"], hello["epoch"], hello["lead_ms"]), (5, 6, 7, 10))

    def test_darwin_events(self):
        press = k.darwin_events("play", "press", None, 12_345_678, 100)
        self.assertEqual([(e["action"], e["guest_ms"], e["pin"], e["level"]) for e in press],
                         [("press", 12, "P2B", 0)])
        tap = k.darwin_events("menu", "tap", 50, 12_345_678, 200)
        self.assertEqual([(e["seq"], e["action"], e["guest_ms"], e["level"]) for e in tap],
                         [(200, "press", 12, 0), (201, "release", 62, 1)])
        self.assertEqual(k.schedule_text(tap[1]), "62 menu release")


class CpControlTests(unittest.TestCase):
    def test_cp_events_and_states(self):
        tap = k.cp_events("movie", "tap", 50, 12_345_678, 7)
        self.assertEqual([(e["action"], e["guest_ms"], e["prop"], e["value"]) for e in tap],
                         [("press", 12, "cp-gpio-pin", "17.9=0"), ("release", 62, "cp-gpio-pin", "17.9=1")])
        self.assertEqual(k.cp_events("lever-photo", "press", None, 0, 1)[0]["value"], "0.11=0x200")
        self.assertEqual(k.CP_STATES["mode-dial-s"], ("cp-adc-port", "1.4=0x3ff/1.5=0x164"))
        self.assertEqual(k.CP_STATES["mode-dial-p"][1], "1.4=0x2d/1.5=0x3ff")
        self.assertEqual(k.CP_STATES["hinge-stowed"], ("cp-gpio-pin", "7.18=1/7.19=0/7.20=1/11.20=0"))
        self.assertEqual(k.CP_STATES["hinge-turned"][1], "7.18=0/7.19=1/7.20=0/11.20=1")
        with self.assertRaises(ValueError):
            k.cp_events("mode-dial-a", "release", None, 0, 1)

    def test_dials_turn_one_detent_per_step(self):
        key, action, turns = k.parse_request("wheel -2")
        self.assertEqual([(e["guest_ms"], e["value"]) for e in k.cp_events(key, action, turns, 1_000_000, 0)],
                         [(1, "wheel:-1"), (41, "wheel:-1")])
        tap = k.cp_events(*k.parse_request("dial-front-cw tap 100"), 0, 0)    # the panel's detent button
        self.assertEqual([(e["action"], e["value"]) for e in tap], [("press", "front:+1"), ("release", None)])
        for bad in ("wheel 0", "wheel 33", "wheel +-1", "dial-rear x"):
            with self.assertRaises(ValueError, msg=bad):
                k.parse_request(bad)

    def test_touch_in_panel_or_screen_coordinates(self):
        tap = k.cp_events(*k.parse_request("touch 719 100 tap 50"), 0, 0)
        self.assertEqual([(e["guest_ms"], e["value"]) for e in tap], [(0, "719,100,down"), (50, "719,100,up")])
        self.assertEqual(k.schedule_text(tap[0]), "0 touch press 639 100")    # what the web panel records
        move = k.cp_events(*k.parse_request("touch move 639 479"), 0, 0)
        self.assertEqual(move[0]["value"], "719,479,move")
        for bad in ("touch 720 0 tap", "touch press 640 0", "touch 1 1 press 50", "touch 1 1 hold", "touch 1 1"):
            with self.assertRaises(ValueError, msg=bad):
                k.parse_request(bad)

    @needs_unix_sockets
    def test_boundary_drives_the_cp_setter(self):
        with tempfile.TemporaryDirectory(dir=SHORT_TMP) as d:
            srv = k.KeyServer(Path(d))
            ap, dw, cp = FakeClient(), FakeClient(), FakeClient()
            pn = Panel(srv.path)
            try:
                srv.boundary(1, 0, ap, dw, cp)
                pn.read()
                pn.send("fn tap 20")
                srv.boundary(2, 10_500_000, ap, dw, cp)
                got = [pn.read() for _ in range(3)]
                self.assertEqual(got[2]["effect"], "cp cp-gpio-pin 17.12=0")
                self.assertEqual(cp.commands[-1][1]["value"], "17.12=0")
                self.assertEqual(dw.commands, [])
                srv.boundary(3, 31_000_000, ap, dw, cp)
                self.assertEqual(cp.commands[-1][1]["value"], "17.12=1")
            finally:
                pn.s.close()
                srv.close()

    @needs_unix_sockets
    def test_a_refused_delayed_event_reaches_its_requester(self):
        class Refusing(FakeClient):
            def command(self, name, args=None):
                if args["value"].endswith(",up"):
                    raise k.TimebaseError("no finger")
                return super().command(name, args)

        with tempfile.TemporaryDirectory(dir=SHORT_TMP) as d:
            srv = k.KeyServer(Path(d), [(0, "touch 1 1 tap 20")])
            ap, dw, cp = FakeClient(), FakeClient(), Refusing()
            pn = Panel(srv.path)
            try:
                srv.boundary(1, 0, ap, dw, cp)
                pn.read()
                pn.send("touch 2 2 tap 20")
                srv.boundary(2, 0, ap, dw, cp)
                for _ in range(4):                      # two scheduled, the script's and its own press
                    pn.read()
                srv.boundary(3, 31_000_000, ap, dw, cp)
                got = [pn.read()]
                self.assertEqual((got[0]["ap_keys_live"], got[0]["error"]), ("refused", "no finger"))
                logged = (Path(d) / k.SCRIPT_LOG).read_text(encoding="utf-8")
                self.assertEqual(logged.count('"refused"'), 1)
            finally:
                pn.s.close()
                srv.close()


class LauncherWiringTests(unittest.TestCase):
    def test_ap_argv_gets_the_key_chardev_only_with_the_option(self):
        paths = {"ap_bootrom": "/a", "cp_bootrom": "/b", "darwin_fw": "/c"}
        props = a6700.rom_props(paths)["ap"]
        plain = a6700.machine_argv("/q", "ap", Path("/r"), props)
        self.assertFalse(any("apk" in a for a in plain))
        argv = a6700.machine_argv("/q", "ap", Path("/r"), {**props, "ap-keys-live": "apk"})
        self.assertIn(f"socket,id=apk,path={Path('/r')}/apk.sock,server=on,wait=off", argv)


class Panel:
    """A panel stand-in: connects to keys.sock and reads JSON lines."""

    def __init__(self, path):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.connect(str(path))
        self.s.settimeout(2)
        self.buf = b""

    def send(self, text):
        self.s.sendall(text.encode() + b"\n")

    def read(self):
        while b"\n" not in self.buf:
            self.buf += self.s.recv(65536)
        line, self.buf = self.buf.split(b"\n", 1)
        return json.loads(line)


@needs_unix_sockets
class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=SHORT_TMP)
        self.run = Path(self.tmp.name)
        self.srv = k.KeyServer(self.run)
        self.ap, self.dw = FakeClient(), FakeClient()
        self.panel = Panel(self.srv.path)

    def tearDown(self):
        self.srv.close()
        self.panel.s.close()
        self.tmp.cleanup()

    def boundary(self, epoch, ns):
        self.srv.boundary(epoch, ns, self.ap, self.dw)

    def test_requests_wait_for_a_boundary_and_the_hello_comes_first(self):
        self.panel.send("play tap 20")
        self.assertEqual(self.dw.commands, [])           # nothing is read between boundaries
        self.boundary(3, 1_000_000)
        self.assertEqual(self.panel.read()["ap_keys_live"], "hello")
        self.boundary(4, 2_000_000)                      # the request is taken at the next boundary
        self.assertEqual(self.panel.read()["ap_keys_live"], "scheduled")
        self.assertEqual(self.dw.commands[-1][1]["value"], "P2B=0")

    def test_half_press_drives_the_darwin_pin_and_the_cp_pin(self):
        self.srv.script = [(0, "shutter-half press")]
        cp = FakeClient()
        self.srv.boundary(1, 0, self.ap, self.dw, cp)
        self.assertEqual([c[1]["value"] for c in self.dw.commands + cp.commands], ["P32=0", "17.13=0"])

    def test_script_runs_beside_a_connected_panel(self):
        with self.assertRaisesRegex(ValueError, "line 2"):
            k.parse_script("5 menu tap 20\n6 power press\n")
        self.srv.script = k.parse_script("# keys\n40 menu release\n10 fn tap 20  # later line first\n")
        other = Panel(self.srv.path)
        self.addCleanup(other.s.close)
        cp = FakeClient()
        for epoch, ns in ((1, 0), (2, 10_000_000), (3, 40_000_000)):
            self.srv.boundary(epoch, ns, self.ap, self.dw, cp)
        self.assertEqual([c[1]["value"] for c in cp.commands], ["17.12=0", "17.12=1"])
        self.assertEqual([c[1]["value"] for c in self.dw.commands], ["P30=1"])
        for client in (self.panel, other):     # every client sees the fired events, none the script's "scheduled"
            got = [client.read() for _ in range(4)]
            self.assertEqual([g["ap_keys_live"] for g in got], ["hello", "fired", "fired", "fired"])
        log = [json.loads(x)["ap_keys_live"] for x in (self.run / k.SCRIPT_LOG).read_text().splitlines()]
        self.assertEqual(log.count("fired"), 3)

    def test_unavailable_and_unknown_keys_are_refused_with_their_reason(self):
        self.boundary(1, 0)
        self.panel.read()
        for line, text in (("shutter-full press", "CP machine client"),
                           ("power press", "power off"), ("zzz press", "unknown key"),
                           ("enter tap 5", "hold"), ("enter press", "not connected")):
            self.panel.send(line)
            self.boundary(2, 0)
            answer = self.panel.read()
            self.assertEqual(answer["ap_keys_live"], "refused", line)
            self.assertIn(text, answer["error"], line)
        self.assertEqual(self.dw.commands, [])

    def test_darwin_tap_applies_press_now_and_release_at_the_first_boundary_after_the_hold(self):
        self.boundary(1, 0)
        self.panel.read()
        self.panel.send("menu tap 20")
        self.boundary(5, 10_500_000)
        got = [self.panel.read() for _ in range(3)]
        self.assertEqual([g["ap_keys_live"] for g in got], ["scheduled", "scheduled", "fired"])
        self.assertEqual(got[2]["schedule"], "10 menu press")
        self.assertEqual((got[2]["epoch"], got[2]["request_epoch"], got[2]["guest_ns"]), (5, 5, 10_500_000))
        self.assertEqual(got[2]["effect"], "darwin pin P30 = 0")
        self.assertEqual(self.dw.commands[-1][1]["value"], "P30=0")
        self.boundary(6, 29_999_999)                     # release due at 30 ms
        self.assertEqual(len(self.dw.commands), 1)
        self.boundary(7, 31_000_000)
        fired = self.panel.read()
        self.assertEqual((fired["schedule"], fired["epoch"], fired["request_epoch"]), ("30 menu release", 7, 5))
        self.assertEqual(self.dw.commands[-1][1]["value"], "P30=1")

    def test_ap_key_goes_to_the_ap_socket_and_its_answers_are_relayed_with_the_request_epoch(self):
        lst = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        lst.bind(str(self.srv.ap_path))
        lst.listen(1)
        seen = []

        def fake_ap():
            conn, _ = lst.accept()
            conn.sendall(b'{"ap_keys_live":"hello","version":1,"keys":[{"name":"enter","input":"adc0.0","available":true}]}\n')
            seen.append(conn.recv(200))
            conn.sendall(b'{"ap_keys_live":"scheduled","seq":1,"key":"enter","action":"press","guest_ms":40,"schedule":"40 enter press"}\n')
            self.addCleanup(conn.close)
        t = threading.Thread(target=fake_ap)
        t.start()
        self.boundary(1, 0)
        self.panel.read()                                # hello
        for n in range(200):                             # until the AP's hello has been read
            self.boundary(2 + n, 0)
            if self.srv.ap_hello:
                break
            time.sleep(0.01)
        hello = self.srv.hello()
        self.assertTrue({e["name"]: e for e in hello["keys"]}["enter"]["available"])
        self.panel.send("enter press")
        self.boundary(9, 30_000_000)
        t.join()
        answer = self.panel.read()
        while answer["ap_keys_live"] == "hello":         # the keys sent again once the AP's hello was known
            answer = self.panel.read()
        self.assertEqual(seen, [b"enter press\n"])
        self.assertEqual((answer["ap_keys_live"], answer["schedule"], answer["request_epoch"]),
                         ("scheduled", "40 enter press", 9))
        self.assertEqual(self.dw.commands, [])
        lst.close()


if __name__ == "__main__":
    unittest.main()
