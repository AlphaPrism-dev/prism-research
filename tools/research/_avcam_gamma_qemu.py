"""Authenticated E8146 observations and E2000007 TCG traces for ILCE-6400 gamma.

Python supplies data-only inputs to the existing Unicorn harness. Only the updater
supplies code, tables, literal pools and callback pointers.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from hashlib import sha256
import io
import json
from pathlib import Path

import unicorn as uc

from tools.research import avcam_gamma_replay as ec
from tools.research._avcam_gamma_vm import BSS, SP, TEXT, Machine, check
from tools.research.avcam_image import ORIL_BASE


SIZE = 24 << 20
PINS = {
    "preview60": "5b3c6a95a666b90777d38906b4fc075f76c168cc2be6ace9bf13474cfc948ae6",
    "rec60a": "98bf264b6a48e8031f6b972f5128dfe5c0592ab75acec42a149d664beeb4aad1",
    "rec60b": "ce177351b45b61325c622578900af45454139788ffa0aba36d85fb84cf079c3d",
}


@dataclass(frozen=True)
class TraceRun:
    size: int
    sha256: str
    jobs: int
    preview_end: int  # last completed publication before the movie key
    rec_a: int  # paused counter, possibly inside a job


TRACE_RUNS = (
    TraceRun(49961604, "e4cc8cda7427cc1a16e14a58213785898cb18fc2693610a8e68537d21693f3f4", 532, 330, 370),
    TraceRun(56966153, "23680681f0b098bbc5dbf56bd1adc70eece540eff7dbec70593f62ddaf027a7b", 577, 354, 402),
)


def read_trace(path: Path):
    """Only the two complete, memory-observed v7 runs. Never execute trace bytes."""
    if not path.is_file() or path.stat().st_size not in {r.size for r in TRACE_RUNS}:
        raise ValueError(f"Expected a complete E2000007 tcg.jsonl at {path}")
    raw = path.read_bytes()
    digest = sha256(raw).hexdigest()
    run = next((r for r in TRACE_RUNS if (r.size, r.sha256) == (len(raw), digest)), None)
    if run is None:
        raise ValueError("Unknown E2000007 TCG SHA-256")
    probes = defaultdict(list)
    writes = defaultdict(list)
    for index, line in enumerate(io.BytesIO(raw)):
        e = json.loads(line)
        if e["type"] == "mem":
            # The plugin defers its last access per vCPU. Preserve occurrence
            # order at each address, never infer a global order from these lines.
            if e["rw"] == "W":
                writes[int(e["va"], 16)].extend([(e["size"], int(e["val"], 16))] * e["repeat"])
        else:
            check("trace record", e["type"], "probe_hit")
            group = probes[int(e["va"], 16)]
            check("probe sequence", e["hit"], len(group) + 1)
            e["index"] = index
            group.append(e)
    return run, probes, writes


def observed_bytes(probe: dict, address: int, size: int) -> bytes:
    """Join only the requested adjacent RAM observations, preserving their order."""
    result = bytearray()
    for span in probe.get("deref", ()):
        if int(span["addr"], 16) != address + len(result):
            if result:
                break
            continue
        result.extend(bytes.fromhex(span["hex"]))
        if len(result) >= size:
            break
    check(f"observed bytes at {address:#x}", len(result), size)
    return bytes(result)


# The sequence tag and EC job counter change at different rates in E8146.
TAG, LAST, ENABLE, JOBS = 0x6449DF12, ec.CONTROL + 0x7F8, ec.CONTROL + 11, 0x6443E48A
COPY_JOBS = JOBS + 4
DIAG = ec.REPORT + 0x2080
ANCHORS, MIDDLE, RETAINED = ec.TONE + 0x3BE, ec.TONE + 0x40E, ec.TONE + 0x480
SLOT = ec.SNAPSHOT + 0x1070


class HistoryMachine(Machine):
    """The extra instruction and byte ranges are private to the E8146 replay."""

    text = TEXT + (
        # The changed-tag predicate and its consumer in the tone callback.
        (0x638A5B70, 0x638A5B78), (0x63B95ABA, 0x63B95AC4), (0x63B8C6E4, 0x63B8C6FA),
        (0x63B8BE0C, 0x63B8BE60), (0x63B8BE6E, 0x63B8BF00),
        (0x63B8BF50, 0x63B8BF7A), (0x63B8C072, 0x63B8C0A8),
        (0x63B9C210, 0x63B9C282), (0x63DBB482, 0x63DBB4A2),
        (0x63BB3E08, 0x63BB3E0E), (0x63DBDC3C, 0x63DBDCEE),
        # Active middle-curve path, including the ten-anchor temporal filter.
        (0x63BC3EAE, 0x63BC4010), (0x63BC1CB4, 0x63BC1DA4),
        (0x63BC2060, 0x63BC215C),
        (0x63BC2164, 0x63BC2390), (0x63BC23A0, 0x63BC23E2),
        (0x63BC26B8, 0x63BC26F0), (0x63BC29C8, 0x63BC2B20),
        (0x63BC4BF8, 0x63BC4C2E), (0x63BC4C4A, 0x63BC4C72),
        (0x63BC4C84, 0x63BC4CA2), (0x63BC4CD0, 0x63BC56A4),
        (0x63BC5BC2, 0x63BC5BC8), (0x63DBEC12, 0x63DBED42),
        (0x63DBED86, 0x63DBEDCA), (0x63DBEE76, 0x63DBF090),
        (0x63DBF3FA, 0x63DBF4FC),
        # PQD and both original setters, with a private destination in place of a device.
        (0x63BEA3F4, 0x63BEA432), (0x63BEA440, 0x63BEA450),
        (0x63BEA45E, 0x63BEA460), (0x63CC53E8, 0x63CC549E),
        (0x63CC4B16, 0x63CC4B1C), (0x63DBA0C8, 0x63DBA0D0),
    )
    bss = BSS + tuple(
        (a, a + 1) for a in (0x643ECA74, 0x64425DAA, 0x6442FEC6, 0x6448F9A6))

    def _memory(self, cpu, kind, addr, size, value, user):
        if self.name == "active tone filter" and kind == uc.UC_MEM_READ and SP <= addr < SP + 4096:
            raise ValueError(f"Unexpected caller stack input at {addr:#x}")
        super()._memory(cpu, kind, addr, size, value, user)


class TransitionMachine(HistoryMachine):
    """Preview division and the executed blocks of the 0x324 object's selector."""

    text = HistoryMachine.text + ((0x63DB832E, 0x63DB833E), (0x63DBD948, 0x63DBD960),
                                  (0x63DBD988, 0x63DBD98C))


# Additional numeric reads from the preview side of the parameter selector.
PREVIEW_CONFIG = ((0x35D, 1), (0x37A, 10), (0x389, 5), (0x392, 2),
                  (0x397, 3), (0x39C, 2), (0x401, 1))


# Sizes, not end addresses. Fields are numeric inputs to the admitted instructions.
# In particular, leave all pointers, packet destinations and report fields out.
SETTINGS = (
    (2, 2), (0x78, 4), (0xF4, 1), (0x13C, 12), (0x198, 8), (0x1BD, 1),
    (0x288, 4), (0x2C8, 12), (0x434, 1), (0x438, 4), (0x634, 5), (0x63B, 2),
    (0x648, 4), (0x83C, 4), (0xE94, 4), (0x28A7, 1), (0x39F2, 2), (0x3FC5, 2),
)
EC_FIELDS = (
    (ec.CONFIG + 0x3E6, 2), (ec.CONFIG + 0x3F4, 2), (ec.CONFIG + 0x42E, 1),
    (0x6442991E, 1), (0x64429E88, 1), (0x6442F7C0, 1), (0x6448F9A8, 1),
    (0x64490B59, 2), (0x6449AA46, 1), (0x6449AB06, 1), (0x6449AB79, 1),
    (0x6449AB7E, 1), (0x6449ABC5, 1), (0x6449E1B0, 1), (0x6449AB65, 1),
    (0x6449AB49, 1), (0x6442EC8B, 1), (SLOT + 0x7C8, 1),
)
GATE_FIELDS = (
    (0x6449AA57, 1), (ec.CONTROL + 0x203, 1), (ec.CONTROL + 0x238, 2),
    (ec.CONTROL + 0x30, 4), (ec.CONTROL + 0x2B0, 4),
    (ec.CONTROL + 0x7B2, 1), (ec.CONTROL + 0xBCB, 1), (ec.CONTROL + 0xC0C, 1),
    (ec.CONTROL + 0xD39, 1), (TAG + 1, 1), (0x6449DEF3, 1), (0x6449DF08, 1),
    (0x64425DAA, 1), (0x6448F9A6, 1), (0x643ECA74, 1), (0x6449ABDE, 1), (0x6442FEC6, 1),
)
# No ten- or 28-point arrays here. The two 8-word interiors are the retained
# state *before* the first update. Original code sets the endpoints on every call.
FILTER_FIELDS = (
    (ec.TONE, 12), (ec.TONE + 0x10, 2), (ec.TONE + 0x15, 1),
    (RETAINED + 4, 32), (RETAINED + 44, 32), (ec.TONE + 0x4E7, 4), (ec.TONE + 0x514, 1),
    (0x643E8A54, 2), (0x643E8C1C, 2), (0x643E8C3A, 2), (0x643ECA52, 1), (0x643ECA67, 1),
    (0x643F05C1, 1), (0x643F05C4, 4), (0x643F0932, 2), (0x643F0D10, 160), (0x643F0F28, 4),
    (0x64429EC2, 1), (0x6442F62A, 1), (0x6442F63D, 5), (0x6442F64A, 1), (0x6442F676, 1),
    (0x6442F67D, 1), (0x6442F67F, 1), (0x6442F6F2, 7), (0x6442F771, 1), (0x6442F7A2, 1),
    (0x6442FD48, 1), (0x6449DF78, 1),
) + tuple((0x643F0C6C + 4 * i, 2) for i in range(14)) + tuple(
    (ec.CONTROL + off, size) for off, size in (
        (0xD, 1), (0x10C, 2), (0x204, 1), (0x30C, 2), (0x40C, 1), (0x426, 1),
        (0x468, 4), (0x474, 4), (0x496, 2), (0x6E8, 4), (0x700, 6), (0x718, 6),
        (0x80C, 4), (0x823, 1), (0xB84, 4), (0xB8A, 1), (0xBC0, 4),
    )
) + tuple(
    (ec.CONFIG + off, size) for off, size in (
        (0x300, 1), (0x35C, 1), (0x362, 13), (0x384, 5), (0x390, 2), (0x394, 3),
        (0x39A, 2), (0x39E, 1), (0x3A0, 3), (0x3F3, 1),
    )
)

# Union of the byte destinations of the two tone windows on the recording path.
FILTER_OUTPUTS = tuple((ec.TONE + off, ec.TONE + off + n) for off, n in (
    (0xC, 4), (0x12, 11), (0x1E, 7), (0x26, 29), (0x44, 0x1EF), (0x234, 0x125),
    (0x35A, 20), (0x370, 25), (0x38A, 13), (0x398, 18), (0x3AC, 17), (0x3BE, 0xC0),
    (0x480, 0x6D), (0x4EE, 0x29), (0x518, 9), (0x522, 7), (0x52A, 2), (0x572, 26),
    (0x590, 2), (0x594, 56),
)) + ((ec.REPORT + 0x121F, ec.REPORT + 0x1221), (ec.REPORT + 0x1BBE, ec.REPORT + 0x1BBF))


@dataclass(frozen=True)
class Capture:
    name: str
    data: bytes = field(repr=False)

    def __post_init__(self):
        if self.name not in PINS:
            raise ValueError("Unknown E8146 snapshot")
        if not isinstance(self.data, bytes):
            raise ValueError("Expected immutable E8146 bytes")
        check(self.name + " length", len(self.data), SIZE)
        check(self.name + " SHA-256", sha256(self.data).hexdigest(), PINS[self.name])

    def read(self, address: int, size: int) -> bytes:
        offset = address - ORIL_BASE
        if not 0 <= offset < offset + size <= len(self.data):
            raise ValueError(f"Outside the E8146 capture at {address:#x}")
        return self.data[offset:offset + size]

    def get(self, address: int, size: int = 1) -> int:
        return int.from_bytes(self.read(address, size), "little")

    def compare(self, vm: Machine, address: int, size: int):
        check(f"{self.name} at {address:#x}", vm.read(address, size), self.read(address, size))


def ensure_ready(image_path: Path, directory: Path, *, transition: bool = False) -> tuple[bytes, tuple[Capture, ...]]:
    """Use only the original, archived QMP dumps. A fresh run has different identities."""
    image = ec.ensure_ready(image_path)
    captures = []
    regions = TransitionMachine.text + ((0x64565088, 0x645650A0),) if transition else HistoryMachine.text
    for name in PINS:
        path = directory / (name + ".bin")
        if not path.is_file():
            raise FileNotFoundError(
                f"Missing E8146 capture at {path}. Restore the archived run60 directory "
                "and run python -m tools.research.avcam_gamma_history IMAGE RUN60")
        check(name + " file size", path.stat().st_size, SIZE)
        capture = Capture(name, path.read_bytes())
        # Compare these bytes in place. None is ever imported into the guest.
        for start, end in regions + (
            (0x64564E70, 0x64564FE8), (0x63E3C990, 0x63E40728),
            (0x63E75A7C, 0x63E75C24), (0x63F7B3EF, 0x63F7B453),
            (0x63F7B579, 0x63F7B57E), (0x64565138, 0x64565168),
        ):
            check(f"{name} updater identity at {start:#x}", capture.read(start, end - start),
                  image[start - ORIL_BASE:end - ORIL_BASE])
        captures.append(capture)
    return image, tuple(captures)
