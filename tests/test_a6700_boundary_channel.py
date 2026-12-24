"""The power-on boundary control channel (a6700_timebase.CtlClient, a6700.arm_boundary_channel; emulators
hw/arm/a6700-tbctl.h) against a scripted machine end on a socket pair: the request letters, one stop per cont,
the QMP-shaped errors, EOF as QmpClosed, and the QMP fallback only for a binary without the property."""
import socket
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700
from tools.research.a6700_timebase import CtlClient, QmpClosed, TimebaseError


class _Qmp:
    """QmpClient stand-in: records commands; its socket state decides what an EOF of the channel raises."""

    def __init__(self, closed=False, refuse=None):
        self.closed, self.refuse, self.commands, self.events = closed, refuse, [], []

    def command(self, name, args=None, deadline=None, timeout_s=None):
        self.commands.append((name, args))
        if self.refuse:
            raise TimebaseError(self.refuse)
        return {}

    def _recv_some(self, timeout):
        if self.closed:
            raise QmpClosed("cp: QMP socket closed by the machine")
        return False

    def _pop_message(self):
        return None

    def pump(self):
        pass

    def take_events(self, name):
        return 0


class CtlClientTest(unittest.TestCase):
    def setUp(self):
        self.launcher, self.machine = socket.socketpair()
        self.qmp = _Qmp()
        self.client = CtlClient(self.launcher, self.qmp, "cp")

    def tearDown(self):
        self.launcher.close()
        self.machine.close()

    def machine_says(self, *lines):
        self.machine.sendall("".join(line + "\n" for line in lines).encode())

    def machine_got(self) -> str:
        return self.machine.recv(4096).decode()

    def test_the_carried_commands_use_their_letters_and_the_rest_goes_to_qmp(self):
        self.machine_says('R {"spi0":{"tx":1}}', "R ok", "R ok")
        self.assertEqual(self.client.command("qom-get", a6700.BOUNDARY_GET), '{"spi0":{"tx":1}}')
        self.assertEqual(self.client.command("qom-set", {"path": "/machine", "property": "spi0-apply",
                                                         "value": True}), {})
        self.assertEqual(self.client.command("qom-set", {"path": "/machine", "property": "timebase-quantum-ns",
                                                         "value": 1000}), {})
        self.assertEqual(self.machine_got(), "S\nA\nQ 1000\n")
        self.client.command("pmemsave", {"val": 0, "size": 4, "filename": "x"})
        self.assertEqual(self.qmp.commands, [("pmemsave", {"val": 0, "size": 4, "filename": "x"})])

    def test_one_stop_per_cont_and_the_cont_reply_is_dropped(self):
        self.client.send_requests([("cont", None)], expect_reply=False)
        self.assertEqual(self.machine_got(), "C\n")
        self.machine_says("R ok", "P 7 paused")
        self.client.pump()
        self.assertEqual(self.client.take_events("STOP"), 1)
        self.assertEqual(self.client.last_stop, (7, "paused"))
        self.assertEqual(a6700.stop_epoch(self.client), 7)
        self.assertIsNone(self.client.sio)              # a binary without the counts
        self.client.send_requests([("cont", None)], expect_reply=False)
        self.machine_says("R ok", "P 8 paused;sio=148/147")
        self.client.pump()
        self.assertEqual((self.client.last_stop, self.client.sio), ((8, "paused"), (148, 147)))
        self.machine_says("P 8 paused")                 # a second stop without a cont: fail-closed
        with self.assertRaises(TimebaseError):
            self.client.pump()

    def test_a_failed_fire_and_forget_cont_stops_at_once(self):
        self.client.send_requests([("cont", None)], expect_reply=False)
        self.machine_says("E Resetting the Virtual Machine is required")
        with self.assertRaises(TimebaseError):
            self.client.pump()

    def test_a_machine_error_is_a_timebase_error_in_the_qmp_shape(self):
        self.machine_says("E timebase-quantum-ns: refused while the VM runs (set it while paused)")
        with self.assertRaises(TimebaseError) as caught:
            self.client.command("qom-set", {"path": "/machine", "property": "timebase-quantum-ns", "value": 5})
        self.assertEqual(str(caught.exception),
                         "cp: QMP qom-set failed: {'class': 'GenericError', 'desc': 'timebase-quantum-ns: refused "
                         "while the VM runs (set it while paused)'}")

    def test_an_eof_of_an_exited_machine_raises_the_qmp_error(self):
        self.qmp.closed = True
        self.machine.close()
        with self.assertRaises(QmpClosed) as caught:
            self.client.pump()
        self.assertEqual(str(caught.exception), "cp: QMP socket closed by the machine")

    def test_state_reads_are_one_request(self):
        self.machine_says('R {"epoch":3,"vclock_ns":3000,"status":"paused"}')
        self.assertEqual(self.client.tb_state(), (3, 3000, "paused"))
        self.assertEqual(self.machine_got(), "T\n")


class ArmBoundaryChannelTest(unittest.TestCase):
    def test_qmp_mode_and_the_fallback_only_for_a_missing_property(self):
        qmp = {n: _Qmp() for n in a6700.MACHINES}
        clients, record, listener = a6700.arm_boundary_channel(qmp, Path("/nonexistent"), "qmp")
        self.assertEqual((record["mode"], listener), ("qmp", None))
        self.assertIs(clients["ap"], qmp["ap"])
        if not hasattr(socket, "AF_UNIX"):
            self.skipTest("the ctl channel needs AF_UNIX sockets; the a6700 runners run under WSL on Windows")
        with tempfile.TemporaryDirectory() as tmp:
            missing = "dw: QMP qom-set failed: {'class': 'GenericError', 'desc': \"Property " \
                      "'sony-a6700-darwin-machine.timebase-ctl' not found\"}"
            old = {n: _Qmp(refuse=missing) for n in a6700.MACHINES}
            clients, record, listener = a6700.arm_boundary_channel(old, Path(tmp), "ctl")
            self.assertEqual(record, {"mode": "qmp", "reason": "the binary has no timebase-ctl"})
            self.assertIsNone(listener)
        with tempfile.TemporaryDirectory() as tmp:
            bad = {n: _Qmp(refuse="dw: QMP qom-set failed: timebase-ctl: connect refused") for n in a6700.MACHINES}
            with self.assertRaises(TimebaseError):
                a6700.arm_boundary_channel(bad, Path(tmp), "ctl")


if __name__ == "__main__":
    unittest.main()
