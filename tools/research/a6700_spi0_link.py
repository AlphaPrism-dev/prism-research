"""Host side of the ILCE-6700 AP <-> CP SPI0 link (E6700003 draft, stream SPI).

Offline host tooling only: no camera, USB, SD or ``/dev/mem`` access.  It speaks the
``a6700-spi0`` link wire (``emulators/qemu-a6700/hw/misc/a6700-spi0.c``) as the **master** (AP)
end and connects to the CP machine's ``cp-spi0-link`` chardev (a UNIX socket the CP QEMU listens
on, ``-chardev socket,id=spi0,path=SOCK,server=on,wait=off``).  It never touches guest memory
and models no device; every word it receives was shifted out by the emulated CP's PL022 slave.

Labels: [O] observed, [I] inference, [A] assumption, [W] upstream A7IV lead
(DavidBuchanan314/ILCE-7M4-RE 38edb6da), [U] unknown.

Layers
------
* :class:`LinkMaster` - the wire: HELLO, XFER/XFER_RESP (words clocked with chip select held),
  LINE (REQ out, ACK in), SCU (the AP SCU CP_RESET +0xF1C / CP_BOOTMODE +0xF20 writes) and
  SYNC/SYNC_RESP (host flow control: wait until the CP guest drained its RX FIFO; a real master
  cannot see this, it replaces the master's settle delays whose guest-time length the host cannot
  know).
* :class:`CetusMonitor` - the Cetus mask-ROM SPI-monitor protocol as the a6700 AP speaks it:
  [O a6700] ``spicom.elf`` / ``ud_spicom_boot.elf`` of the 2.00 updater body (decode:
  ``ap_spi0_user.md`` in the stream notes, record E6700007): 16-bit mode-3 words [7:0] data, [15:8]
  tag, ready 0xC3 tags 0x10/0x11, ack 0x3A tag 0x2n, response tag 0x3n, 16-byte frames, status
  0x81 OK; STATUS 0x11 first in every session, HASH 0x12 (32-bit byte sum, 4 trailing response
  bytes), ENTRY 0x13, DOWNLOAD 0x21 {unit 2, len, addr, len/4} in 4096-byte chunks; the CP reset
  ``CP_RESET <- 0, CP_BOOTMODE <- 1, 1 ms, CP_RESET <- 1`` (no 50 ms wait, unlike upstream).
  [W] upstream ``payloads/fastboot/src/cetus.c`` adds UPLOAD 0x22 (memory read, not used by
  spicom) and narrower DOWNLOAD widths.  The CP enters the monitor only if its ROM reads BOOTMODE
  bit 2 (``cp-bootrom`` + ``cp-spi0-link``; the AP word's bit 0 -> CP strap bit 2 mapping is [I]).
  Settle delays (170 us in both) become SYNC waits.  Polls send 0x0000 ([I] the Linux PL022
  driver's NULL-tx word for spicom's ``read(2)``; upstream's payload sends 0x0000 as well).
* :class:`LoaderHandshake` - the a6700 ``loader_nor`` REQ/ACK message exchange ("SPI 1st"):
  CP side [O loader_nor 0xFE05A8F8 / 0xFE05AA30], master side [W A7IV AP loader 0xFE061694 /
  0xFE061814]; frames of 8 words, REQ active low.  It carries caller-supplied payload bytes only;
  no payload is ever made up here.  Command 1's 0xC0-byte layout is decoded from the a6700 AP
  loader [O a6700 boot0 0xFE050294 / 0xFE05BDCC, ``spi0_handshake.md`` section 10]: AP globals,
  a date word, 0x80 bytes of PMIC (Darwin) register data and two Backup bytes.  Several fields are
  runtime state of the AP ([U] for the a6700 body), so a real payload must come from a file the
  caller supplies (kept under ``artifacts/``, never committed).  :func:`check_spi1st_payload` only
  refuses what the AP never sends: the wrong length or non-zero bytes in the fields it always
  zeroes.

Usage (from the repository root)::

  python -m tools.research.a6700_spi0_link monitor SOCK [--boot] status
  python -m tools.research.a6700_spi0_link monitor SOCK read ADDR LEN [--width 4] [--out FILE]
  python -m tools.research.a6700_spi0_link monitor SOCK write ADDR FILE [--width 4]
  python -m tools.research.a6700_spi0_link monitor SOCK entry ADDR
  python -m tools.research.a6700_spi0_link monitor SOCK hash ADDR FILE
  python -m tools.research.a6700_spi0_link monitor SOCK spicom-boot NOR_LDR_IMG LOADER [--entry 0xFE049000]
      (the a6700 updater sequence [O nor_loader_writer.sh]: CP reset into the monitor, STATUS,
      DOWNLOAD NOR_LDR_IMG @ 0xFE040000, DOWNLOAD LOADER @ entry, ENTRY entry)
  python -m tools.research.a6700_spi0_link handshake SOCK --cmd {1,2} --payload FILE
  python -m tools.research.a6700_spi0_link listen SOCK [--seconds 10]

Every command prints a JSON receipt line (``{"tool": "a6700_spi0_link", ...}``).  Exit 0 ok,
1 protocol failure or timeout, 2 usage/connection error.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Callable, List, Optional, Sequence

__all__ = [
    "MAGIC", "VERSION", "ROLE_MASTER", "ROLE_SLAVE",
    "T_HELLO", "T_XFER", "T_XFER_RESP", "T_LINE", "T_SCU", "T_SYNC", "T_SYNC_RESP", "T_ERROR",
    "LINE_REQ", "LINE_ACK", "SCU_CP_RESET", "SCU_CP_BOOTMODE",
    "LinkError", "LinkTimeout", "Frame", "encode", "FrameDecoder",
    "LinkMaster", "CetusMonitor", "LoaderHandshake", "MonitorError", "words_from_bytes",
    "bytes_from_words", "SPI1ST_LEN", "SPI1ST_FIELDS", "SPI1ST_ZERO", "check_spi1st_payload",
    "main",
]

# ---------------------------------------------------------------- wire (a6700-spi0.h)

MAGIC = 0x53
VERSION = 1
ROLE_MASTER = 1
ROLE_SLAVE = 2
HEADER = 4
MAX_PAYLOAD = 1024

T_HELLO = 0x01
T_XFER = 0x10
T_XFER_RESP = 0x11
T_LINE = 0x20
T_SCU = 0x30
T_SYNC = 0x40
T_SYNC_RESP = 0x41
T_ERROR = 0x7F

LINE_REQ = 0
LINE_ACK = 1

SCU_CP_RESET = 0xF1C
SCU_CP_BOOTMODE = 0xF20


class LinkError(RuntimeError):
    """The peer refused, sent a malformed frame, or closed the link."""


class LinkTimeout(LinkError):
    """A bounded wait expired."""


@dataclasses.dataclass(frozen=True)
class Frame:
    type: int
    payload: bytes


def encode(ftype: int, payload: bytes = b"") -> bytes:
    if not 0 <= ftype <= 0xFF:
        raise ValueError("frame type out of range")
    if len(payload) > MAX_PAYLOAD:
        raise ValueError("payload longer than %d bytes" % MAX_PAYLOAD)
    return struct.pack("<BBH", MAGIC, ftype, len(payload)) + payload


class FrameDecoder:
    """Incremental decoder; fail-closed on a bad magic or length."""

    def __init__(self) -> None:
        self._buf = bytearray()

    def feed(self, data: bytes) -> List[Frame]:
        self._buf += data
        out: List[Frame] = []
        while len(self._buf) >= HEADER:
            magic, ftype, length = struct.unpack_from("<BBH", self._buf)
            if magic != MAGIC or length > MAX_PAYLOAD:
                raise LinkError("bad frame magic 0x%02x or length %d" % (magic, length))
            if len(self._buf) < HEADER + length:
                break
            out.append(Frame(ftype, bytes(self._buf[HEADER:HEADER + length])))
            del self._buf[:HEADER + length]
        return out


def words_from_bytes(data: bytes) -> List[int]:
    if len(data) % 2:
        raise ValueError("odd byte count")
    return list(struct.unpack("<%dH" % (len(data) // 2), data))


def bytes_from_words(words: Sequence[int]) -> bytes:
    return struct.pack("<%dH" % len(words), *[w & 0xFFFF for w in words])


# ---------------------------------------------------------------- link master

class LinkMaster:
    """The AP (master) end of the SPI0 link over a connected stream socket.

    ``sock`` is any object with ``sendall``/``recv``/``settimeout`` (a socket).  ``log`` receives
    one line per notable event.  The ACK level the CP drives is tracked in :attr:`ack`
    ([A] 1 = undriven/deasserted until the CP reports it).
    """

    def __init__(self, sock, log: Optional[Callable[[str], None]] = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.sock = sock
        self.log = log or (lambda _msg: None)
        self.clock = clock
        self.dec = FrameDecoder()
        self.pending: List[Frame] = []
        self.ack = 1
        self.req = 1
        self.xfers = 0
        self.words = 0
        self.greeted = False

    # -- transport
    def _send(self, ftype: int, payload: bytes = b"") -> None:
        self.sock.sendall(encode(ftype, payload))

    def _next(self, deadline: float) -> Frame:
        while not self.pending:
            left = deadline - self.clock()
            if left <= 0:
                raise LinkTimeout("no frame from the CP before the deadline")
            self.sock.settimeout(left)
            try:
                data = self.sock.recv(4096)
            except socket.timeout as exc:
                raise LinkTimeout("no frame from the CP before the deadline") from exc
            if not data:
                raise LinkError("the CP closed the link")
            self.pending.extend(self.dec.feed(data))
        return self.pending.pop(0)

    def _handle_async(self, fr: Frame) -> bool:
        """LINE and ERROR frames may arrive at any time; returns True if consumed."""
        if fr.type == T_LINE:
            if len(fr.payload) != 2 or fr.payload[0] != LINE_ACK or fr.payload[1] > 1:
                raise LinkError("LINE frame with a wrong id/level: %s" % fr.payload.hex())
            self.ack = fr.payload[1]
            self.log("ACK -> %d" % self.ack)
            return True
        if fr.type == T_ERROR:
            raise LinkError("CP ERROR: %s" % fr.payload.decode("ascii", "replace"))
        return False

    def wait_for(self, ftype: int, timeout: float) -> Frame:
        deadline = self.clock() + timeout
        while True:
            fr = self._next(deadline)
            if self._handle_async(fr):
                continue
            if fr.type != ftype:
                raise LinkError("expected frame 0x%02x, got 0x%02x" % (ftype, fr.type))
            return fr

    def poll(self, timeout: float) -> None:
        """Consume asynchronous frames (LINE) for up to ``timeout`` seconds."""
        deadline = self.clock() + timeout
        try:
            while True:
                fr = self._next(deadline)
                if not self._handle_async(fr):
                    raise LinkError("unexpected frame 0x%02x" % fr.type)
        except LinkTimeout:
            return

    # -- protocol
    def hello(self, timeout: float = 10.0) -> None:
        self._send(T_HELLO, bytes([VERSION, ROLE_MASTER, 0, 0]))
        fr = self.wait_for(T_HELLO, timeout)
        if len(fr.payload) != 4 or fr.payload[0] != VERSION or fr.payload[1] != ROLE_SLAVE:
            raise LinkError("CP HELLO has a wrong version/role: %s" % fr.payload.hex())
        self.greeted = True
        self.set_req(self.req)

    def xfer(self, words: Sequence[int], timeout: float = 10.0) -> List[int]:
        if not words or len(words) > MAX_PAYLOAD // 2:
            raise ValueError("1..%d words per transfer" % (MAX_PAYLOAD // 2))
        self._send(T_XFER, bytes_from_words(words))
        fr = self.wait_for(T_XFER_RESP, timeout)
        got = words_from_bytes(fr.payload)
        if len(got) != len(words):
            raise LinkError("XFER_RESP has %d words for %d sent" % (len(got), len(words)))
        self.xfers += 1
        self.words += len(words)
        return got

    def xfer_nowait(self, words: Sequence[int]) -> None:
        """Send an XFER whose response is collected later with :meth:`collect`."""
        self._send(T_XFER, bytes_from_words(words))

    def collect(self, nwords: int, timeout: float = 10.0) -> List[int]:
        got = words_from_bytes(self.wait_for(T_XFER_RESP, timeout).payload)
        if len(got) != nwords:
            raise LinkError("XFER_RESP has %d words for %d sent" % (len(got), nwords))
        return got

    def set_req(self, level: int) -> None:
        self.req = 1 if level else 0
        self._send(T_LINE, bytes([LINE_REQ, self.req]))

    def scu(self, offset: int, value: int) -> None:
        if offset not in (SCU_CP_RESET, SCU_CP_BOOTMODE):
            raise ValueError("only the AP SCU words +0xF1C and +0xF20 are carried")
        self._send(T_SCU, struct.pack("<II", offset, value & 0xFFFFFFFF))

    def sync(self, max_rx: int = 0, timeout: float = 10.0) -> dict:
        self._send(T_SYNC, bytes([max_rx & 0xFF, 0, 0, 0]))
        fr = self.wait_for(T_SYNC_RESP, timeout)
        if len(fr.payload) != 8:
            raise LinkError("SYNC_RESP length %d" % len(fr.payload))
        rx, tx, cr1, _rsv, ovr = struct.unpack("<BBBBI", fr.payload)
        return {"rx": rx, "tx": tx, "cr1": cr1, "overruns": ovr}

    def wait_ack(self, level: int, timeout: float) -> None:
        deadline = self.clock() + timeout
        while self.ack != level:
            fr = self._next(deadline)
            if not self._handle_async(fr):
                raise LinkError("unexpected frame 0x%02x while waiting for ACK" % fr.type)


# ---------------------------------------------------------------- Cetus ROM monitor [W cetus.c]

FRAME = 16
CETUS_OK = 0x81
RDY_DATA, RDY_TAG = 0xC3, 0x10
ACK_DATA, ACK_TAG = 0x3A, 0x20
RES_TAG = 0x30
CMD_STATUS, CMD_HASH, CMD_ENTRY, CMD_DOWNLOAD, CMD_UPLOAD = 0x11, 0x12, 0x13, 0x21, 0x22
SPICOM_CHUNK = 4096          # [O spicom.elf 0x401418]
NOR_LDR_BASE = 0xFE040000    # [O nor_loader_writer.sh]
LOADER_ENTRY = 0xFE049000    # [O pformat_config.txt load= of loader_nor.bin, used as ENTRY]


class MonitorError(LinkError):
    """The monitor exchange failed (``step`` names the upstream error class)."""

    def __init__(self, step: str, detail: str = "") -> None:
        super().__init__("%s%s" % (step, (": " + detail) if detail else ""))
        self.step = step


def _seq_next(seq: int) -> int:
    return (seq & 0xF0) | ((seq + 1) & 0x0F)


def _frame(op: int, unit: int = 0) -> bytearray:
    f = bytearray(FRAME)
    f[0] = op
    f[1] = unit
    return f


class CetusMonitor:
    """[W] Client of the Cetus mask-ROM SPI monitor, ported from upstream ``cetus.c``.

    ``word_timeout`` bounds each poll loop in host seconds (upstream: 50 ms of AP time; the
    emulated CP runs at an unrelated speed, so the default is generous).  ``settle`` = SYNC wait
    for the CP to drain its RX FIFO after each ready/ack word (upstream: 170 us delay).
    """

    def __init__(self, link: LinkMaster, word_timeout: float = 20.0, settle: bool = True) -> None:
        self.link = link
        self.word_timeout = word_timeout
        self.settle = settle
        self.ack_seq = ACK_TAG
        self.res_seq = RES_TAG
        self.polls = 0

    # -- reset into the monitor [O ud_spicom_boot.elf -c 0x400858..0x400864; W cetus_monitor_boot]
    def monitor_boot(self) -> None:
        self.link.scu(SCU_CP_RESET, 0)
        self.link.scu(SCU_CP_BOOTMODE, 1)
        time.sleep(0.001)   # usleep(1000); host time, the CP is held (paused) meanwhile
        self.link.scu(SCU_CP_RESET, 1)

    # -- word level
    def _word(self, tx: int) -> int:
        self.polls += 1
        return self.link.xfer([tx], timeout=self.word_timeout)[0]

    def _wait_word(self, data: int, tag: int) -> None:
        deadline = self.link.clock() + self.word_timeout
        while self.link.clock() <= deadline:
            w = self._word(0)
            if (w >> 8) == tag and (w & 0xFF) == data:
                return
        raise LinkTimeout("word data 0x%02x tag 0x%02x not seen" % (data, tag))

    def _settle(self) -> None:
        if self.settle:
            self.link.sync(0, timeout=self.word_timeout)

    def _recv_rdy(self) -> None:
        for k in range(2):
            self._wait_word(RDY_DATA, RDY_TAG + k)
        self.ack_seq = ACK_TAG
        self.res_seq = RES_TAG
        self._settle()

    def _recv_ack(self) -> None:
        self._wait_word(ACK_DATA, self.ack_seq)
        self.ack_seq = _seq_next(self.ack_seq)
        self._settle()

    def _send_frame(self, f: bytes) -> None:
        # eight words with chip select held: one XFER [W spi_send_frame]
        self.link.xfer(words_from_bytes(bytes(f)), timeout=self.word_timeout)

    def _recv_bytes(self, n: int) -> bytes:
        out = bytearray()
        deadline = self.link.clock() + self.word_timeout
        while len(out) < n:
            if self.link.clock() > deadline:
                raise LinkTimeout("response byte %d of %d not received" % (len(out), n))
            w = self._word(0)
            if (w >> 8) != self.res_seq:
                continue
            self.res_seq = _seq_next(self.res_seq)
            out.append(w & 0xFF)
            deadline = self.link.clock() + self.word_timeout
        return bytes(out)

    def _command(self, f: bytes) -> bytes:
        try:
            self._recv_rdy()
        except LinkTimeout as exc:
            raise MonitorError("RDY", str(exc)) from exc
        self._send_frame(f)
        try:
            self._recv_ack()
        except LinkTimeout as exc:
            raise MonitorError("ACK", str(exc)) from exc
        try:
            res = self._recv_bytes(FRAME)
        except LinkTimeout as exc:
            raise MonitorError("RES", str(exc)) from exc
        if res[0] != CETUS_OK:
            raise MonitorError("STATUS", "target status 0x%02x" % res[0])
        return res

    # -- commands
    def status(self) -> bytes:
        return self._command(bytes(_frame(CMD_STATUS)))

    @staticmethod
    def _unit(width: int) -> int:
        if width not in (1, 2, 4):
            raise ValueError("width is 1, 2 or 4")
        return {1: 0, 2: 1, 4: 2}[width]

    def read(self, addr: int, length: int, width: int = 4) -> bytes:
        unit = self._unit(width)
        if length <= 0 or length % width or addr % width:
            raise ValueError("addr/len must be aligned to the width")
        f = _frame(CMD_UPLOAD, unit)
        struct.pack_into("<III", f, 4, length, addr, length // width)
        res = self._command(bytes(f))
        got = struct.unpack_from("<I", res, 4)[0]
        if got != length:
            raise MonitorError("SHORT", "target announced %d bytes for %d" % (got, length))
        try:
            return self._recv_bytes(length)
        except LinkTimeout as exc:
            raise MonitorError("PAY", str(exc)) from exc

    def write(self, addr: int, data: bytes, width: int = 4) -> None:
        unit = self._unit(width)
        if not data or len(data) % width or addr % width:
            raise ValueError("addr/len must be aligned to the width")
        f = _frame(CMD_DOWNLOAD, unit)
        struct.pack_into("<III", f, 4, len(data), addr, len(data) // width)
        try:
            self._recv_rdy()
        except LinkTimeout as exc:
            raise MonitorError("RDY", str(exc)) from exc
        self._send_frame(bytes(f))
        try:
            self._recv_ack()
            for off in range(0, len(data), FRAME):
                chunk = data[off:off + FRAME].ljust(FRAME, b"\0")
                self._send_frame(chunk)
                self._recv_ack()
        except LinkTimeout as exc:
            raise MonitorError("ACK", str(exc)) from exc
        try:
            res = self._recv_bytes(FRAME)
        except LinkTimeout as exc:
            raise MonitorError("RES", str(exc)) from exc
        if res[0] != CETUS_OK:
            raise MonitorError("STATUS", "target status 0x%02x" % res[0])

    def hash(self, addr: int, size: int) -> int:
        """[O spicom 0x401060] HASH 0x12 {+8 addr, +12 size}: 16-byte response, then the 4-byte sum."""
        f = _frame(CMD_HASH)
        struct.pack_into("<II", f, 8, addr, size)
        self._command(bytes(f))
        try:
            return struct.unpack("<I", self._recv_bytes(4))[0]
        except LinkTimeout as exc:
            raise MonitorError("PAY", str(exc)) from exc

    def download(self, addr: int, data: bytes) -> int:
        """[O spicom 'd' 0x401418]: 4096-byte chunks, each zero-padded to a multiple of 4, DOWNLOAD
        unit 2.  Returns the number of chunks."""
        n = 0
        for off in range(0, len(data), SPICOM_CHUNK):
            chunk = data[off:off + SPICOM_CHUNK]
            chunk += b"\0" * (-len(chunk) % 4)
            self.write(addr + off, chunk, 4)
            n += 1
        return n

    def spicom_boot(self, nor_ldr: bytes, loader: bytes, entry: int = LOADER_ENTRY,
                    reset: bool = True) -> dict:
        """[O nor_loader_writer.sh load_cp_updater steps 2..5] the a6700 updater's CP boot."""
        if reset:
            self.monitor_boot()
        res = {"status": self.status().hex()}
        res["nor_ldr_chunks"] = self.download(NOR_LDR_BASE, nor_ldr)
        res["loader_chunks"] = self.download(entry, loader)
        res["entry"] = self.entry(entry).hex()
        return res

    def entry(self, addr: int) -> bytes:
        if addr & 3:
            raise ValueError("entry address must be word aligned")
        f = _frame(CMD_ENTRY)
        struct.pack_into("<I", f, 8, addr)
        return self._command(bytes(f))


# ---------------------------------------------------------------- loader_nor handshake

SPI1ST_LEN = 0xC0
# Command 1 payload as the a6700 AP loader builds it [O a6700 boot0 0xFE050294]: memset 0xC0,
# 0x38 bytes from 0xFE05BDCC, +0x38 date word, 0x80 bytes from the buffer 0xFE053F3C returns,
# two Backup bytes.  (offset, size, source); semantics of the globals are [U].
SPI1ST_FIELDS = (
    (0x00, 4, "zero [O 0xFE05BDD4 str wzr]"),
    (0x04, 0x24, "AP globals 0xFE069D04..0xFE069D27 (writers 0xFE05BEC0/0xFE05C43C/0xFE05C7AC)"),
    (0x28, 4, "AP global 0xFE06CE48 (writers 0xFE05BEC0/0xFE05C240)"),
    (0x2C, 4, "AP global 0xFE06CE44 (writer 0xFE05C240)"),
    (0x30, 4, "0xFE05121C() = AP global 0xFE069D2C (writer 0xFE051BE8)"),
    (0x34, 4, "zero [O stack zeroed at 0xFE0502B8..0xFE0502C4, not written by 0xFE05BDCC]"),
    (0x38, 4, "0xFE054E24() date word (Backup 0x90000D / 0x2CF0014 and the RTC)"),
    (0x3C, 0x80, "PMIC (Darwin) register buffer 0xFE26C200 (0xFE053F3C)"),
    (0xBC, 1, "Backup 0x51003A byte"),
    (0xBD, 1, "Backup 0x510055 byte"),
    (0xBE, 2, "zero [O memset 0xFE0502AC]"),
)
SPI1ST_ZERO = tuple((o, n) for o, n, src in SPI1ST_FIELDS if src.startswith("zero"))


def check_spi1st_payload(data: bytes) -> None:
    """Refuse a command-1 payload the a6700 AP loader cannot produce (length, always-zero fields)."""
    if len(data) != SPI1ST_LEN:
        raise ValueError("command 1 carries exactly 0xC0 payload bytes")
    for off, n in SPI1ST_ZERO:
        if any(data[off:off + n]):
            raise ValueError("command 1 payload: bytes +0x%02X..+0x%02X are always zero in the "
                             "a6700 AP's payload [O 0xFE050294]" % (off, off + n - 1))


class LoaderHandshake:
    """REQ/ACK message exchange of the a6700 ``loader_nor`` "SPI 1st" step.

    CP side [O loader_nor]: recv ``0xFE05A8F8`` (REQ low -> ACK low -> 8-word frames while REQ is
    low or RX is not empty -> ACK high), send ``0xFE05AA30`` (REQ low -> 8 words queued, ACK low ->
    TX empty -> ACK high -> REQ high -> RX drain).  Master order [W A7IV AP 0xFE061694/0xFE061814].
    Each CP wait is 3 s of CP time [O 0x2DC6C0 us].
    """

    def __init__(self, link: LinkMaster, timeout: float = 20.0) -> None:
        self.link = link
        self.timeout = timeout

    def send_message(self, data: bytes) -> None:
        """AP -> CP: ``data`` is padded with 0xFF to whole 16-byte frames [O CP pads with 0xFF too]."""
        if not data:
            raise ValueError("empty message")
        data = data + b"\xff" * (-len(data) % FRAME)
        link = self.link
        link.wait_ack(1, self.timeout)
        link.set_req(0)
        link.wait_ack(0, self.timeout)
        frames = [data[i:i + FRAME] for i in range(0, len(data), FRAME)]
        for i, fr in enumerate(frames):
            last = i == len(frames) - 1
            link.xfer_nowait(words_from_bytes(fr))
            if last:
                # REQ must be high before the CP checks it after this frame [O 0xFE05A9B4]
                link.set_req(1)
            link.collect(8, self.timeout)
            if not last:
                link.sync(0, timeout=self.timeout)  # the CP read the frame before the next one
        link.wait_ack(1, self.timeout)

    def recv_message(self, max_frames: int = 16) -> bytes:
        """CP -> AP: clock 8-word frames while the CP holds ACK low; returns the bytes it shifted out.

        After each frame the CP either queues its next 8-word chunk (ACK stays low) or, with its TX
        FIFO empty, raises ACK [O 0xFE05AB4C..0xFE05AB9C].  The host cannot see the CP's FIFO, so it
        waits (SYNC level report) until the next chunk is fully queued or ACK went high.
        """
        link = self.link
        link.wait_ack(1, self.timeout)
        link.set_req(0)
        link.wait_ack(0, self.timeout)
        out = bytearray()
        for _ in range(max_frames):
            out += bytes_from_words(link.xfer([0xFFFF] * 8, timeout=self.timeout))
            deadline = link.clock() + self.timeout
            while True:
                link.poll(0.01)
                if link.ack == 1:
                    link.set_req(1)
                    return bytes(out)
                if link.sync(8, timeout=self.timeout)["tx"] == 8:
                    break       # next chunk queued
                if link.clock() > deadline:
                    raise LinkTimeout("CP neither queued a chunk nor raised ACK")
        raise LinkError("CP kept ACK asserted for %d frames" % max_frames)

    def spi_comm_1st(self, cmd: int, payload: bytes) -> dict:
        """Command 1 (0xC0-byte configuration) or 2 (16-byte "ank mode" payload) [O 0xFE05A518].

        The header is ``cmd`` in byte 0 and zeros [O only byte 0 is checked]; the payload is the
        caller's (layout: :data:`SPI1ST_FIELDS`; the a6700 body's runtime fields are [U]).
        """
        if cmd == 1:
            check_spi1st_payload(payload)
        if cmd == 2 and len(payload) != FRAME:
            raise ValueError("command 2 carries exactly 16 payload bytes")
        if cmd not in (1, 2):
            raise ValueError("loader_nor accepts commands 1 and 2 only")
        self.send_message(bytes([cmd]) + bytes(FRAME - 1))
        self.send_message(payload)
        head = self.recv_message()
        body = self.recv_message()
        rid, length = struct.unpack_from("<H", head, 2)[0], struct.unpack_from("<H", head, 6)[0]
        return {"response_id": rid, "length": length, "data2": struct.unpack_from("<H", body, 2)[0],
                "header": head.hex(), "payload": body.hex()}


# ---------------------------------------------------------------- CLI

def _connect(path: str, timeout: float) -> socket.socket:
    deadline = time.monotonic() + timeout
    last: Optional[Exception] = None
    while time.monotonic() < deadline:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            s.connect(path)
            return s
        except OSError as exc:
            last = exc
            s.close()
            time.sleep(0.2)
    raise LinkError("cannot connect to %s: %s" % (path, last))


def _receipt(**kw) -> None:
    kw = {"tool": "a6700_spi0_link", **kw}
    print(json.dumps(kw, sort_keys=True))


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("monitor", "handshake", "listen"):
        p = sub.add_parser(name)
        p.add_argument("socket", help="UNIX socket of the CP's cp-spi0-link chardev")
        p.add_argument("--connect-timeout", type=float, default=30.0)
        p.add_argument("--timeout", type=float, default=20.0, help="per-wait host seconds")
        if name == "monitor":
            p.add_argument("--boot", action="store_true",
                           help="first reset the CP into the monitor (SCU CP_RESET/CP_BOOTMODE)")
            p.add_argument("--no-settle", action="store_true")
            p.add_argument("op", choices=("status", "read", "write", "entry", "hash",
                                          "spicom-boot"))
            p.add_argument("--entry", default=hex(LOADER_ENTRY))
            p.add_argument("args", nargs="*")
            p.add_argument("--width", type=int, default=4)
            p.add_argument("--out")
        elif name == "handshake":
            p.add_argument("--cmd", type=int, choices=(1, 2), required=True)
            p.add_argument("--payload", required=True, help="payload file (no default: [U])")
        else:
            p.add_argument("--seconds", type=float, default=10.0)
    args = ap.parse_args(argv)
    try:
        sock = _connect(args.socket, args.connect_timeout)
    except LinkError as exc:
        _receipt(ok=False, error=str(exc))
        return 2
    events: List[str] = []
    link = LinkMaster(sock, log=events.append)
    try:
        link.hello(args.timeout)
        if args.cmd == "listen":
            link.poll(args.seconds)
            _receipt(ok=True, op="listen", events=events, ack=link.ack)
            return 0
        if args.cmd == "handshake":
            payload = Path(args.payload).read_bytes()
            res = LoaderHandshake(link, args.timeout).spi_comm_1st(args.cmd, payload)
            _receipt(ok=True, op="handshake", cmd=args.cmd, result=res, events=events)
            return 0
        mon = CetusMonitor(link, word_timeout=args.timeout, settle=not args.no_settle)
        if args.op == "spicom-boot":
            res = mon.spicom_boot(Path(args.args[0]).read_bytes(), Path(args.args[1]).read_bytes(),
                                  int(args.entry, 0), reset=args.boot)
            _receipt(ok=True, op="spicom-boot", result=res, polls=mon.polls, events=events)
            return 0
        if args.boot:
            mon.monitor_boot()
        if args.op != "status":
            mon.status()    # [O spicom main 0x40163c]: STATUS first in every session
        if args.op == "hash":
            addr = int(args.args[0], 0)
            data = Path(args.args[1]).read_bytes()
            remote = mon.hash(addr, len(data))
            local = sum(data) & 0xFFFFFFFF
            _receipt(ok=remote == local, op="hash", addr=addr, size=len(data), remote=remote,
                     local=local, events=events)
            return 0 if remote == local else 1
        if args.op == "status":
            res = mon.status()
            _receipt(ok=True, op="status", response=res.hex(), polls=mon.polls, events=events)
        elif args.op == "read":
            addr, length = int(args.args[0], 0), int(args.args[1], 0)
            data = mon.read(addr, length, args.width)
            if args.out:
                Path(args.out).write_bytes(data)
            _receipt(ok=True, op="read", addr=addr, length=length, polls=mon.polls,
                     data=data.hex() if len(data) <= 256 else None, out=args.out, events=events)
        elif args.op == "write":
            addr = int(args.args[0], 0)
            data = Path(args.args[1]).read_bytes()
            mon.write(addr, data, args.width)
            _receipt(ok=True, op="write", addr=addr, length=len(data), polls=mon.polls, events=events)
        else:
            addr = int(args.args[0], 0)
            res = mon.entry(addr)
            _receipt(ok=True, op="entry", addr=addr, response=res.hex(), events=events)
        return 0
    except (LinkError, ValueError, IndexError) as exc:
        _receipt(ok=False, error=str(exc), events=events, xfers=link.xfers)
        return 1
    finally:
        sock.close()


if __name__ == "__main__":
    sys.exit(main())
