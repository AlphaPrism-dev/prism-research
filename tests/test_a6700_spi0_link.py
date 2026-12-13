"""Host SPI0 link client (tools.research.a6700_spi0_link) against constructed slave fixtures.

The fixtures play the CP end at word level from the decoded contracts (ap_spi0_user.md section 6
for the ROM monitor, spi0_handshake.md section 5 for loader_nor); they are protocol fixtures for
the client, not twins of the C device.  Hermetic: socketpair, no QEMU, no firmware.
"""

from __future__ import annotations

import socket
import struct
import threading
import unittest

from tools.research import a6700_spi0_link as sl


class _FakeSlave(threading.Thread):
    """CP end of the link: HELLO, SCU log, SYNC (always drained), XFER with a word queue."""

    def __init__(self, sock: socket.socket, hello_role: int = sl.ROLE_SLAVE) -> None:
        super().__init__(daemon=True)
        self.sock = sock
        self.hello_role = hello_role
        self.dec = sl.FrameDecoder()
        self.queue: list[int] = []
        self.last = 0xFFFF
        self.scu: list[tuple[int, int]] = []
        self.lines: list[int] = []
        self.stop = False

    def send(self, ftype: int, payload: bytes = b"") -> None:
        self.sock.sendall(sl.encode(ftype, payload))

    def on_words(self, words: list[int]) -> None:   # hook: what the master clocked
        pass

    def on_line(self, level: int) -> None:          # hook: REQ level
        pass

    def shift(self, n: int) -> list[int]:
        out = []
        for _ in range(n):
            if self.queue:
                self.last = self.queue.pop(0)
            out.append(self.last)
        return out

    def run(self) -> None:
        try:
            while not self.stop:
                data = self.sock.recv(4096)
                if not data:
                    return
                for fr in self.dec.feed(data):
                    self.frame(fr)
        except OSError:
            return

    def frame(self, fr: sl.Frame) -> None:
        if fr.type == sl.T_HELLO:
            self.send(sl.T_HELLO, bytes([sl.VERSION, self.hello_role, 0, 0]))
        elif fr.type == sl.T_SCU:
            self.scu.append(struct.unpack("<II", fr.payload))
        elif fr.type == sl.T_SYNC:
            self.send(sl.T_SYNC_RESP, struct.pack("<BBBBI", 0, len(self.queue), 6, 0, 0))
        elif fr.type == sl.T_LINE:
            self.lines.append(fr.payload[1])
            self.on_line(fr.payload[1])
        elif fr.type == sl.T_XFER:
            words = sl.words_from_bytes(fr.payload)
            out = self.shift(len(words))
            self.send(sl.T_XFER_RESP, sl.bytes_from_words(out))
            self.on_words(words)


class _FakeMonitor(_FakeSlave):
    """Word-level ROM monitor per the a6700 spicom decode: ready/ack/response tags, 16-byte frames."""

    def __init__(self, sock: socket.socket) -> None:
        super().__init__(sock)
        self.mem: dict[int, int] = {}
        self.entry_addr = None
        self.arm()

    def arm(self) -> None:
        self.queue += [0xFFFF, 0x10C3, 0xFFFF, 0x11C3]
        self.ack_seq, self.res_seq = 0x20, 0x30
        self.state = ("cmd",)

    def ack(self) -> None:
        self.queue += [0xFFFF, (self.ack_seq << 8) | 0x3A]
        self.ack_seq = (self.ack_seq & 0xF0) | ((self.ack_seq + 1) & 0x0F)

    def res(self, data: bytes) -> None:
        for b in data:
            self.queue.append((self.res_seq << 8) | b)
            self.res_seq = (self.res_seq & 0xF0) | ((self.res_seq + 1) & 0x0F)

    def response(self, status: int = 0x81, count: int = 0) -> None:
        self.res(bytes([status, 0, 0, 0]) + struct.pack("<I", count) + bytes(8))

    def on_words(self, words: list[int]) -> None:
        if len(words) != 8:
            return
        f = sl.bytes_from_words(words)
        if self.state[0] == "data":
            _, addr, left = self.state
            for i in range(min(16, left)):
                self.mem[addr + i] = f[i]
            self.ack()
            addr, left = addr + 16, left - 16
            if left > 0:
                self.state = ("data", addr, left)
            else:
                self.response()
                self.arm()
            return
        op = f[0]
        length, addr, count = struct.unpack_from("<III", f, 4)
        self.ack()
        if op == 0x11:
            self.response()
            self.arm()
        elif op == 0x13:
            self.entry_addr = addr
            self.response()
            self.arm()
        elif op == 0x12:
            size = count
            self.response()
            self.res(struct.pack("<I", sum(self.mem.get(addr + i, 0) for i in range(size)) & 0xFFFFFFFF))
            self.arm()
        elif op == 0x22:
            self.response(count=length)
            self.res(bytes(self.mem.get(addr + i, 0) for i in range(length)))
            self.arm()
        elif op == 0x21:
            self.state = ("data", addr, length)
        else:
            self.response(status=0x82)
            self.arm()


def _pair(fake_cls, **kw):
    a, b = socket.socketpair()
    fake = fake_cls(b, **kw)
    fake.start()
    link = sl.LinkMaster(a)
    return link, fake, a, b


class FrameCodecTest(unittest.TestCase):
    def test_roundtrip_and_split_input(self):
        blob = sl.encode(sl.T_XFER, sl.bytes_from_words([0x1234, 0xFFFF])) + sl.encode(sl.T_SYNC, b"\0" * 4)
        dec = sl.FrameDecoder()
        got = dec.feed(blob[:3]) + dec.feed(blob[3:9]) + dec.feed(blob[9:])
        self.assertEqual([f.type for f in got], [sl.T_XFER, sl.T_SYNC])
        self.assertEqual(sl.words_from_bytes(got[0].payload), [0x1234, 0xFFFF])

    def test_bad_magic_refused(self):
        with self.assertRaises(sl.LinkError):
            sl.FrameDecoder().feed(b"\x00\x10\x02\x00ab")

    def test_oversize_payload_refused(self):
        with self.assertRaises(ValueError):
            sl.encode(sl.T_XFER, bytes(sl.MAX_PAYLOAD + 2))


class LinkMasterTest(unittest.TestCase):
    def test_hello_wrong_role_refused(self):
        link, fake, a, b = _pair(_FakeSlave, hello_role=sl.ROLE_MASTER)
        try:
            with self.assertRaises(sl.LinkError):
                link.hello(timeout=5)
        finally:
            a.close()
            b.close()

    def test_scu_only_cp_words(self):
        link, fake, a, b = _pair(_FakeSlave)
        try:
            with self.assertRaises(ValueError):
                link.scu(0xF10, 1)
        finally:
            a.close()
            b.close()


class CetusMonitorTest(unittest.TestCase):
    def setUp(self):
        self.link, self.fake, self.a, self.b = _pair(_FakeMonitor)
        self.link.hello(timeout=5)
        self.mon = sl.CetusMonitor(self.link, word_timeout=5)

    def tearDown(self):
        self.a.close()
        self.b.close()

    def test_boot_sequence_and_status(self):
        self.mon.monitor_boot()
        self.assertEqual(self.mon.status()[0], 0x81)
        self.assertEqual(self.fake.scu, [(0xF1C, 0), (0xF20, 1), (0xF1C, 1)])

    def test_download_hash_upload_entry(self):
        data = bytes(range(1, 41))
        self.mon.write(0xFE020000, data, 4)
        self.assertEqual(bytes(self.fake.mem[0xFE020000 + i] for i in range(40)), data)
        self.assertEqual(self.mon.hash(0xFE020000, 40), sum(data))
        self.assertEqual(self.mon.read(0xFE020000, 8, 4), data[:8])
        self.mon.entry(0xFE020000)
        self.assertEqual(self.fake.entry_addr, 0xFE020000)

    def test_spicom_boot_chunks_and_pad(self):
        nor = bytes([7]) * (4096 + 6)          # two chunks, the second padded to 8 bytes
        ldr = bytes([9]) * 20
        res = self.mon.spicom_boot(nor, ldr)
        self.assertEqual(res["nor_ldr_chunks"], 2)
        self.assertEqual(self.fake.mem[sl.NOR_LDR_BASE + 4096 + 5], 7)
        self.assertEqual(self.fake.mem[sl.NOR_LDR_BASE + 4096 + 6], 0)   # zero pad to 4 [O spicom]
        self.assertEqual(self.fake.mem[sl.LOADER_ENTRY + 19], 9)
        self.assertEqual(self.fake.entry_addr, sl.LOADER_ENTRY)
        self.assertEqual(self.fake.scu, [(0xF1C, 0), (0xF20, 1), (0xF1C, 1)])

    def test_target_error_status(self):
        f = bytearray(16)
        f[0] = 0x55
        with self.assertRaises(sl.MonitorError) as cm:
            self.mon._command(bytes(f))
        self.assertEqual(cm.exception.step, "STATUS")


class _FakeLoader(_FakeSlave):
    """loader_nor SPI 1st at word level: recv (REQ low -> ACK low, frames until REQ high) then send."""

    def __init__(self, sock: socket.socket) -> None:
        super().__init__(sock)
        self.rx_msgs: list[bytes] = []
        self.cur = bytearray()
        self.mode = "idle"
        self.to_send: list[bytes] = []

    def ack_line(self, level: int) -> None:
        self.send(sl.T_LINE, bytes([sl.LINE_ACK, level]))

    def on_line(self, level: int) -> None:
        if level == 0:
            if self.to_send:
                self.queue += sl.words_from_bytes(self.to_send.pop(0))
                self.mode = "send"
            else:
                self.mode = "recv"
                self.cur = bytearray()
            self.ack_line(0)
        elif self.mode == "recv":           # REQ high ends a receive (idle REQ high is ignored)
            self.mode = "idle"
            self.rx_msgs.append(bytes(self.cur))
            self.ack_line(1)
            if len(self.rx_msgs) == 2:      # header + payload received: queue the response
                self.to_send = [struct.pack("<HHHH", 0, 0x81, 0, 8) + bytes(8),
                                struct.pack("<HH", 0, 1) + bytes(12)]

    def on_words(self, words: list[int]) -> None:
        if self.mode == "recv":
            self.cur += sl.bytes_from_words(words)
        elif not self.queue:
            self.ack_line(1)                # TX FIFO empty -> ACK high


class LoaderHandshakeTest(unittest.TestCase):
    def test_cmd2_exchange(self):
        link, fake, a, b = _pair(_FakeLoader)
        try:
            link.hello(timeout=5)
            res = sl.LoaderHandshake(link, timeout=5).spi_comm_1st(2, bytes(range(16)))
            self.assertEqual(res["response_id"], 0x81)
            self.assertEqual(res["length"], 8)
            self.assertEqual(res["data2"], 1)
            self.assertEqual(fake.rx_msgs[0][0], 2)
            self.assertEqual(fake.rx_msgs[1], bytes(range(16)))
            self.assertEqual(link.req, 1)
        finally:
            a.close()
            b.close()

    def test_payload_sizes_enforced(self):
        hs = sl.LoaderHandshake(sl.LinkMaster(None), timeout=1)
        with self.assertRaises(ValueError):
            hs.spi_comm_1st(1, bytes(16))
        with self.assertRaises(ValueError):
            hs.spi_comm_1st(3, bytes(16))

    def test_spi1st_layout_covers_payload(self):
        covered = bytearray(sl.SPI1ST_LEN)
        for off, n, _src in sl.SPI1ST_FIELDS:
            for i in range(off, off + n):
                self.assertEqual(covered[i], 0, "field overlap at +0x%x" % i)
                covered[i] = 1
        self.assertTrue(all(covered))
        self.assertEqual(sl.SPI1ST_ZERO, ((0x00, 4), (0x34, 4), (0xBE, 2)))

    def test_spi1st_always_zero_fields_enforced(self):
        good = bytearray(range(1, 0xC1))
        for off, n in sl.SPI1ST_ZERO:
            good[off:off + n] = bytes(n)
        sl.check_spi1st_payload(bytes(good))
        for off, _n in sl.SPI1ST_ZERO:
            bad = bytearray(good)
            bad[off] = 1
            with self.assertRaises(ValueError):
                sl.check_spi1st_payload(bytes(bad))
        hs = sl.LoaderHandshake(sl.LinkMaster(None), timeout=1)
        bad = bytearray(good)
        bad[0xBF] = 0xFF
        with self.assertRaises(ValueError):
            hs.spi_comm_1st(1, bytes(bad))


if __name__ == "__main__":
    unittest.main()
