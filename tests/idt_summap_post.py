"""E1600017. Two EC intervals in the E1300021 Python Unicorn and original LIRO harness.

Only imported by the opt-in test after checking the companion modules.
The camera, QEMU, filesystem services and storage are outside the replay.
"""

from __future__ import annotations

import json
import struct
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import lru_cache
from hashlib import file_digest, sha256
from io import BytesIO
from pathlib import Path

import unicorn as uc
from elftools.elf.elffile import ELFFile
from tools.research._avcam_ec_kernel import (
    AUX,
    DATA,
    FRAME,
    GOT,
    QUEUE_EC,
    QUEUE_MAIN,
    check,
    stock,
)

from tests import idt_summap_meter as grid
from tests import idt_summap_timing as model
from tests import test_idtdmm_sum_meter as meter
from tools.research import _avcam_ec_events as events
from tools.research import _avcam_ec_kernel as kernel
from tools.research import _avcam_ec_next_frame as nxt
from tools.research import _avcam_ec_ports as ports
from tools.research import _avcam_ec_startup as boot
from tools.research import _avcam_ec_startup_machine as startup

A, B = 0x643F09BC, 0x643F0A3C
DRIVE, RESULT, PACKETS = 0x643EF8D8, 0x643EFC30, 0x6448BC08
SEQUENCE, LATE = 0x6434CD00, 0x6434CD1C
EXTRA_SERVICES = {0x134: "get_tid", 0x138: "loc_cpu", 0x13C: "unl_cpu"}
DEV = Path(meter.arm.UPDATER) / "0700_part_image/dev"
STARTUP = Path(meter.STARTUP)
G2 = "e9ed03e6168cf2ee59eeda4223e6fbe48577decedfd0c57b508f783eb271dd2f"
# Prior independent register observations. Only collect value histograms at
# the selected sites, never a sequence of answers from the target frames.
TRACES = {
    19: "190da8b28485309baefeffca0f3ab1d61a6dd56477319eac59233bc091ab8096",
    21: "7903389e0bda2f96e3a8a5ef1174efabf2f6cdba7c5b01f75a4d6ebea6dc0a41",
}
READS = {
    0x6377927E: (0xF3030084, 0),
    0x63B2B720: (0xF30310A8, 0),
    0x63B2B722: (0xF30310AC, 0),
    0x63B39384: (0xF30317C0, 0xFE413E80),
    0x63B39388: (0xF30317C8, 0x016000F0),
    0x63B3938A: (0xF30317C8, 0x016000F0),
    0x63783ACE: (0xFC0A13D8, 0x20000),
    0x63AFA198: (0xF3015E00, 0),
    0x63CC79BC: (0xF3015E00, 0),
}
WRITES = {
    (0x63778E0A, 0xF303108C): (0x1679DD80, 0x1679DF00),
    (0x63778E0A, 0xF30310A4): (0x167A1B80, 0x167A1C80),
    (0x63778E0A, 0xF30310BC): (0x167A1E80, 0x167A1F00),
    (0x63B2CBBA, 0xF30317BC): (0x167A1E00,),
    (0x63B3A4AE, 0xF30317C8): (0x016000F0,),
    (0x63B334BC, 0xF30317D4): (0x1679AF28,),
    (0x63B334C6, 0xF30317D8): (0x1679AED8,),
    (0x63B2BDDC, 0xF30317E4): (0x1679F200,),
    (0x63B2BDE2, 0xF30317E8): (0x1679F230,),
    (0x63B2BDE8, 0xF30317EC): (0x1679F2B0,),
    (0x6378474A, 0xFC0A122C): (0,),
    (0x63783A12, 0xFC0A132C): (0,),
    (0x63786212, 0xFC0AD61C): (0,),
    (0x63783AC4, 0xFC0A13D0): (0x06720000,),
    (0x63AFA1A6, 0xF3015E00): (0,),
    (0x63CC79C2, 0xF3015E00): (0,),
    (0x63B3F1D8, 0xF30310F8): (0,),
}
LATCHES = {
    0x63779242: 0xF303000C,
    0x637792D2: 0xF3030220,
    0x63B2D1C2: 0xF30310C0,
    0x63B2D1C8: 0xF30310C4,
    0x63B3F1D4: 0xF30310F8,
    0x63783ABE: 0xFC0A13D0,
}


@lru_cache(maxsize=1)
def inputs():
    image = nxt.firmware(DEV)
    observed = Counter()
    sites = {*READS, 0x63783ABE}
    for run, digest in TRACES.items():
        path = STARTUP / f"producer{run}" / "tcg.jsonl"
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 64 << 20:
            raise ValueError(f"expected a bounded producer{run} register trace")
        with path.open("rb") as stream:
            check(file_digest(stream, "sha256").hexdigest(), digest, f"producer{run} trace")
            stream.seek(0)
            for raw in stream:
                row = json.loads(raw)
                if row["type"] == "mem" and int(row["pc"], 16) in sites and row["size"] == 4:
                    observed[int(row["pc"], 16), row["rw"], int(row["va"], 16), int(row["val"], 16)] += row[
                        "repeat"
                    ]
    for pc, (addr, value) in READS.items():
        values = {v for site, op, va, v in observed if (site, op, va) == (pc, "R", addr)}
        check(values, {value}, f"archived register at {pc:#x}")
    check(tuple(observed[0x63783ABE, "R", 0xFC0A13D0, v] for v in (0, 0x6720000)), (2, 106), "link history")
    for off, address in ((0x24, 0x63E0CFDC), (8, 0x63E079F8)):
        check(struct.unpack_from("<I", image, 0x6452CD10 + off - meter.BASE)[0], address, "mode script")
    for va, pair in ((0x63E0D034, (0xFC0AD004, 0)), (0x63E07B30, (0xFC0A13D8, 0x20000))):
        check(struct.unpack_from("<2I", image, va - meter.BASE), pair, "key 3 formatter program")
    # Only these 26 prior bytes may be live. They agree in all 20
    # E1600016 samples, including both banks and the independent C1 run.
    donors = set()
    for name in ("s2", "m1", "f1", "c1"):
        root = Path(meter.traces.RUNS) / name
        spec = json.loads(meter.pinned(root / "receipt.json", meter.PINS["runs"][name]["capture"]))
        check(len(spec["samples"]), 5, "retained IDT samples")
        for sample in spec["samples"]:
            old = meter.pinned(root / (sample["tag"] + "-buf.bin"), sample["pins"]["buf"])
            check(len(old), 0x9280, "IDT reservation sample")
            donors.add(
                tuple(
                    (0x76796000 + off, old[off : off + n])
                    for off, n in ((0x8126, 4), (0x81A6, 4), (0x9212, 18))
                )
            )
    check(len(donors), 1, "common DMM input bytes")
    # Extra slots used by registration and the second MAIN receive.
    path = DEV / stock.KMOD_RVA / "liro.ko"
    elf = ELFFile(BytesIO(stock.checked_input(path, kernel.LIRO_KO_SHA256)))
    relocations = elf.get_section_by_name(".rel.init.data")
    symbols = elf.get_section(relocations["sh_link"])
    found = {
        r["r_offset"]: symbols.get_symbol(r["r_info_sym"]).name
        for r in relocations.iter_relocations()
        if r["r_info_type"] == 2 and r["r_offset"] in EXTRA_SERVICES
    }
    check(found, EXTRA_SERVICES, "additional LIRO relocations")
    return image, next(iter(donors))


@lru_cache(maxsize=3)
def startup_cuts(number):
    root = STARTUP / f"boot{number:02}"
    pin, _, cuts = boot.logs.load(root, None)
    check(pin, meter.BOOTS[root.name][2], "boot identity")
    return root, cuts


@dataclass(frozen=True)
class Case:
    cut: boot.w.Cut
    targets: tuple
    late: tuple


@lru_cache(maxsize=4)
def source(run, role):
    image, _ = inputs()
    if isinstance(run, int):
        root, cuts = startup_cuts(run)
        sample, phase, command, _ = cuts[role]
        check((phase, command), ("hs", None), "late startup pause")
        cut = boot.w.snapshot(root, sample, role, phase, image, startup=True)
        targets, late = [], []
        for n in (cut.frame, cut.frame + 1):
            targets.append(cuts[f"l{n:03}"][3].next_frame)
            saved = f"l{n + 1:03}"
            if saved in cuts:
                sample, phase = cuts[saved][:2]
                late.append(boot.w.snapshot(root, sample, saved, phase, image, startup=True).data)
        return Case(cut, tuple(targets), tuple(late))

    root = Path(meter.G3).with_name(run)
    meta = json.loads(meter.pinned(root / "capture.json", {"g2": G2, "g3": meter.RECEIPT}[run]))
    check(meta["schema"], "A6ECF005", "grid profile")
    sample = next(s for s in meta["samples"] if s["role"] == role)
    log = meter.pinned(root / "tcg.jsonl", meta["trace"])
    offset = sample["trace_bytes"]
    phase, _ = boot.w.interval(log, offset)
    cut = boot.w.snapshot(root, sample, role, phase, image, startup=True)
    # The first full arm after the pause starts the first prediction target.
    spans = []
    for line in log[offset : offset + (1 << 20)].splitlines()[:-1]:
        event = json.loads(line)
        check(event["type"], "probe_hit", "grid trace event")
        name = event["id"]
        if name in boot.w.SITES:
            check(int(event["va"], 16), boot.w.SITES[name], name)
        if name == "arm":
            if len(spans) == 2:
                break
            spans.append([])
        if spans:
            spans[-1].append(event)
    else:
        raise ValueError("two complete successor intervals required")
    return Case(cut, tuple(boot.w.witness(rows, cut.frame + i) for i, rows in enumerate(spans, 1)), ())


class Registers(startup.StartupPorts):
    """Additional CPU transfers only. No operation modifies device state outside this VM."""

    def install(self, vm):
        super().install(vm)
        for page in (0xFC0A1000, 0xFC0AD000, 0xF3030000):
            vm.mmio_map(page, 4096, self.read, page, self.write, page)

    def transfer(self, pc, address, size, value):
        if size == 4 and value is None and (pc, address) == (0x6378623A, 0xFC0AD004):
            value = 0  # key 3 program, checked above
        elif size == 4 and value is None and LATCHES.get(pc) == address:
            value = self.values[address]
        elif size == 4 and value is None and READS.get(pc, (None,))[0] == address:
            value = READS[pc][1]
            if address == 0xF30317C8:
                check(self.values.get(address), value, "CPU geometry readback")
        elif (
            size == 4
            and value is not None
            and (
                value in WRITES.get((pc, address), ())
                or (pc, address, value) == (0x63779248, 0xF303000C, self.values[0xF303000C] | 2)
            )
        ):
            self.events.append((pc, "W", address, size, value))
            self.values[address] = value
            return
        else:
            return super().transfer(pc, address, size, value)
        self.events.append((pc, "R", address, size, value))
        return value


def packet(g, i, command, payload):
    """External request at a dispatcher entry. The stock checker and setter must both execute."""
    row, fields = {
        0x401D: (0x64577518, ((0x13C, 4), (0x140, 4), (0x144, 4))),
        0x40AC: (0x64577D08, ((0x294, 1),)),
        0x4038: (0x64577708, ((0x260, 4), (0x264, 4), (0x268, 4))),
        0x4055: (0x64577848, ((0x210, 1), (0x214, 4), (0x20F, 1))),
    }[command]
    check(g.word(row), command, "command row")
    src = 0x62550000 + 32 * i
    g.vm.mem_write(src, struct.pack("<HHI", 5, command, 0) + bytes(payload))
    check(g.run(0x63BE0CD4, src, 0x20002, limit=5000)["r0"], 1, "dispatcher return")
    nxt.check_calls(g, {g.word(row + offset) - 1: 1 for offset in (4, 12)})
    check(tuple(g.word(kernel.SETTINGS + off, n) for off, n in fields), payload, "request fields")


class Pair(startup.Startup):
    """A fresh guest per input, with no mid-pair restore of CPU output or queue contents."""

    port_type = Registers

    def __init__(self, cut, *, observed, marker, fresh_flags, side_fill=None):
        image, old = inputs()
        super().__init__(DEV, image, cut)
        check(self.word(0x6434C8C8), self.tick + 500, "saved event-30 offset")
        self.trace = observed
        self.ports.values.update(
            {
                0xF303000C: 3,
                0xFC0A13D0: 0x06720000,
                0xF3030220: marker,
                0xF30310C0: marker,
                0xF30310C4: marker ^ 0xFFFFFFFF,
                0xF30310F8: marker,
            }
        )
        # Preserve only the saved pattern of a matching, empty original event
        # object. The inherited startup code does this separately for flag 17.
        for number, address in ((20, events.FLAG20), (26, events.FLAG26)):
            off = address - 16 - DATA
            saved = cut.data[off : off + 32]
            packaged = self.kernel.read(address - 16, 32)
            check(saved[:16] + saved[20:], packaged[:16] + packaged[20:], "event definition and list")
            check(struct.unpack_from("<I", saved)[0], number, "event ID")
            check(struct.unpack_from("<2I", saved, 20), (address + 4,) * 2, "empty flag wait list")
            if not fresh_flags:
                self.vm.mem_write(address, saved[16:20])
        for page in (
            0x641E8,
            0x641FF,
            0x64204,
            0x641F4,
            0x642FB,
            0x64540,
            0x64340,
            0x64341,
            0x641E3,
            0x6434D,
            0x6434E,
            0x6434F,
            0x6452E,
            0x6457C,
            0x64412,
            0x6443D,
            0x64408,
            0x643D4,
            0x643D5,
            0x643D6,
        ):
            self.vm.mem_protect(page << 12, 4096, stock.RW)
        if not self.early:
            self.vm.mem_protect(meter.STATS, 4096, stock.RW)
            self.vm.mem_write(startup.SYNC_BASE, cut.sync)
            self.hook(uc.UC_HOOK_MEM_WRITE, self._external, meter.STATS, meter.STATS + 4095)
        self.vm.mem_map(0x62550000, 4096, uc.UC_PROT_READ)
        self.vm.mem_map(0x62C10000, 0x8000, uc.UC_PROT_READ)
        self.vm.mem_map(0x7679B000, 0x21000, stock.RW)
        self.old = set()
        for start, data in old:
            self.vm.mem_write(start, data)
            self.old.update(range(start, start + len(data)))
        self.initialized = set()
        if side_fill is not None:
            # Independent control for the two 60-byte statistics inputs.
            # Their actual preimage in the paused VM was not captured.
            self.vm.mem_protect(0x6421F000, 4096, stock.RW)
            for start in (0x767A1E00, 0x767A1E80):
                self.vm.mem_write(start, bytes([side_fill]) * 60)
                self.initialized.update(range(start, start + 60))
        self.old_reads = set()
        self.hook(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._scratch, 0x7679B000, 0x767BBFFF)
        if observed:
            for pc in (
                0x63AB8098,
                0x63DB8AA8,
                0x63B78994,
                0x635DD416,
                0x635DD44E,
                0x638FAC84,
                0x638FB4E0,
                0x63B5AC9A,
                0x63B5B588,
                0x63B76E06,
                0x63DB5676,
                0x63B76280,
                0x63B77294,
                0x63DB8B88,
                0x63928B74,
                0x63B54F4C,
                0x63B5B5CE,
                0x63B59220,
                0x63B8BE42,
                0x63864824,
            ):
                self.hook(uc.UC_HOOK_CODE, self._observe, pc, pc)

    def _scratch(self, vm, op, address, size, _value, _data):
        # The shade map, metadata and command banks live in DMM unit 0x20600.
        span = range(address, address + size)
        if span.stop > 0x767BB800:
            self.failure = "past the IDT reservation"
        elif op == uc.UC_MEM_WRITE:
            self.initialized.update(span)
        elif not self.initialized.issuperset(span):
            if self.old.issuperset(set(span) - self.initialized):
                self.old_reads.update(set(span) - self.initialized)
            else:
                self.failure = f"uninitialized DMM read {address:#x}/{size}"
        if self.failure:
            vm.emu_stop()

    def max_instructions(self, entry, args, end):
        if (entry, args, end) == (nxt.RECEIVE, (nxt.QUEUE_JOB,), nxt.EXIT):
            return 1_100_000  # spatial closing exceeds the empty-ring job's bound
        return super().max_instructions(entry, args, end)

    def prepare_pair(self, cut, trial, commands, omit_prior=False):
        self.start()
        for off, name in EXTRA_SERVICES.items():
            target = self.kernel.symbols[name]
            check(self.kernel.executable(target), True, name)
            check(self.word(kernel.SERVICES + off), 0, "unbound lock slot")
            self.kernel.put(kernel.SERVICES + off, target)
        if self.early:
            if omit_prior:
                nxt.prepare_cut(self, cut.phase)
            else:
                nxt.high_speed(self, 2 - self.word(nxt.TICK_COUNT))
                nxt.post(self, 1)
                self.late()
        elif cut.phase == "hs":
            self.prepare(None)
        else:
            check(nxt.prepare_cut(self, cut.phase), (0, 0, 0), "settled MAIN pause")
        for i, (command, payload) in enumerate(commands):
            packet(self, i, command, payload)
        check(self.word(meter.RING), 0, "empty point ring")
        check(
            [self.word(meter.RING + 8 + 0x68 * i) for i in range(8)], [0xFFFFFFFF] * 8, "inactive entries"
        )
        if trial.records:
            # Use E1600015's caller layout and registration assertions. Route
            # its Thumb call through this guest's actual LIRO and clock services.
            check(len(trial.records), 1, "single point registration")
            fixture = meter.MeterReplay()
            fixture.cpu = self.vm
            fixture.call = lambda pc, *args, max_insns: self.run(pc - 1, *args, limit=max_insns)
            stamp = (self.word(meter.STATE + 0x7F8, 1) + 1) << 8
            fixture.register(0, trial.records[0], stamp)
            check(self.word(meter.RING), 1, "guest point publication")
            nxt.check_calls(self, {self.kernel.symbols[s]: 1 for s in ("loc_cpu", "unl_cpu")})

    def main(self, *callbacks):
        for callback in callbacks:
            nxt.receive(self, QUEUE_MAIN, callback)

    def phase(self, n):
        for count in (2 * n - 1, 2 * n):
            check(self.word(kernel.TIMER + 32), self.tick + 4170 * count, "scheduled HS tick")
            self.at(count * 4170, pending=2)
            self.run(0x637635BC)
            nxt.check_calls(self, {0x63925480: 1})
            check(self.word(nxt.TICK_COUNT), count, "phase index")
        self.at(8340 * n + 320)
        self.main(0x6392527C, 0x63926104, 0x63922A50)
        if n == 2:
            self.main(0x639244D4)
        self.main(0x63929CC4)

    def late(self, *, report=False):
        """Through IDT publication and release. Stop before the separate DMM allocation path."""
        self.phase(2)
        check(self.word(kernel.TIMER + 16), events.NORMAL, "slot zero rearm")
        deadline = self.word(kernel.TIMER + 4)
        check(deadline - self.tick, 17423, "late alarm deadline")
        self.at(deadline - self.tick, pending=1)
        self.run(0x637635BC)
        nxt.check_calls(self, {events.NORMAL - 1: 1, events.SEND: 1})
        nxt.receive(self, QUEUE_EC, 0x639258C4)
        self.sync_accesses.clear()
        self.copying = True
        try:
            self.run(nxt.RECEIVE, LATE, end=0x63923076, limit=200_000)
        finally:
            self.copying = False
        nxt.check_calls(
            self,
            {
                events.RECEIVE: 1,
                0x63922D40: 1,
                0x63B392B0: 1,
                0x63B306FC: 1,
                0x63B2EBA4: 1,
                0x63B2EE16: 1,
                0x63779248: 1,
                0x635DD770: 0,
            },
        )
        check(
            (len(self.sync_accesses), nxt.digest(self.sync_accesses)),
            (84, startup.SYNC_ACCESSES),
            "IDT synchronization accesses",
        )
        # E1300021's independent late windows, ending before other phase-3 work.
        self.ticks((5, 6))
        self.at(25300)
        self.segment(0x639263B2, 0x639263E6, {7: FRAME}, locals_size=0x200)
        self.segment(0x63926AAE, 0x63926ADA, {5: GOT, 6: 0x6442EC68})
        if report:
            nxt.check_calls(self, {0x6393900C: 1, 0x6393901A: 1})
        self.segment(0x63926ADA, 0x63926C78, {5: GOT})

    def arm_frame(self, *, final=False):
        if final:
            residual = self.word(AUX + 0xA0)
            check(self.word(0x643590B8), 0x6388EDB9, "registered callback")
            check(self.word(0x64315B98), 3, "callback state")
            payloads = []
            if self.trace:

                def argument(vm, pc, _width, _data):
                    payloads.append(self.word(vm.reg_read(nxt.arm.UC_ARM_REG_R0) + 16))

                self.hook(uc.UC_HOOK_CODE, argument, 0x6388EDB8, 0x6388EDB8)
        self.samples = self.shared_reads = 0
        self.frame += 1
        self.tick += 33367
        self.ports.values.update({ports.SYSV + 0x98: self.frame, ports.SYSV + 0x28: self.frame & 1})
        self.at(0)
        self.run(0x63924A38, self.tick)
        nxt.check_calls(self, {events.SEND: 5, 0x63925054: 1})
        if final:
            nxt.check_calls(
                self,
                {0x63924E0C: 1, 0x63924E20: 1, 0x6388EDB8: 1, 0x6388EDD2: 1, 0x6388EE5A: 0, 0x6388EE72: 0},
            )
            if self.trace:
                check(payloads, [residual], "event callback +16")
        self.at(200)
        self.main(0x6392527C, 0x63927134)
        nxt.check_calls(self, {0x63928AE8: 1, 0x63928B74: 1, 0x63928C62: 1, 0x63B8C8B6: 1})
        if self.trace:
            pending = self.word(AUX + 0x18)
            check([r[2] for r in self.calls[0x638FAC84] if r[4] == 0x63928B5B], [pending], "pending input")
            check(
                [r[1] for r in self.calls[0x638FB4E0] if r[4] == 0x63928B73], [pending], "pending selection"
            )
            check(self.visit(0x635DD416), [0xFFFFFC04], "unanswered MAIN transaction")
            check(self.visit(0x63928B74), [self.word(FRAME + 0xA50)], "pending count store")

    def frame_job(self):
        self.arm_frame()
        self.main(0x63926104, 0x63922A50, 0x63929CC4)
        self.at(400)
        self.run(nxt.RECEIVE, nxt.QUEUE_JOB, end=nxt.EXIT, limit=1_100_000)
        nxt.check_calls(
            self,
            {events.RECEIVE: 1, 0x63B8C7E4: 1, 0x63B8BE42: 1, 0x63B5B5CE: 1, 0x63B59220: 1, 0x63D3CECC: 1},
        )
        check((self.shared_reads, self.samples), (1, 1320 * self.kernel.hits[0x63BABE3C]), "external reads")

    def sequence(self):
        """One scheduled input at the registered event-30 callback."""
        check(
            self.kernel.words(0x641DCF90, 6), [5, 30, 1, 0x63D1010F, 0, 0x639242D9], "event 30 descriptor"
        )
        self.at(500)
        self.run(0x639242D8, self.tick + 500)
        nxt.check_calls(self, {events.SEND: 1})
        check(self.word(0x6434C8C8), self.tick + 500, "event-30 stamp")
        nxt.receive(self, SEQUENCE, 0x63923874)
        nxt.check_calls(self, {0x63923B0E: 1})
        check(self.word(events.FLAG26) & 0x100, 0x100, "sequence publication")

    def post(self):
        self.phase(1)
        check(
            self.kernel.words(kernel.TIMER, 7), events.alarm(self.tick, events.POST, 12000), "EC deadline"
        )
        self.at(12000, pending=1)
        self.run(0x637635BC)
        nxt.check_calls(self, {events.POST - 1: 1, events.SEND: 1})
        self.at(12120)
        index = self.word(0x6448BC06, 1)
        nxt.receive(self, QUEUE_EC, 0x63921AD4)
        nxt.check_calls(
            self,
            {
                0x63A59708: 1,
                0x63DB5676: 4,
                0x63B976E0: 1,
                0x63B9F1C0: 1,
                0x63B9F3D4: 1,
                0x63DB8B88: 1,
                0x63D10F20: 1,
                0x63864828: 1,
                0x6386482E: 1,
                0x63863DA6: 1,
            },
        )
        check(self.word(events.TAIL, 2), 0xFFFF, "ADC service value")
        if self.trace:
            check(self.visit(0x635DD416), [0], "original ADC service return")
            check(self.visit(0x635DD44E), [0xFFFFFC02] * 4, "four nonblocking receives")
        return index


@dataclass(frozen=True)
class Interval:
    frame: int
    pair: tuple
    slot: int
    gate: tuple
    counts: tuple
    inputs: tuple
    outputs: tuple
    codes: tuple
    selected: int
    packed: int
    index: int
    queries: tuple
    records: tuple = field(repr=False)


def job(g, manual, metering, first):
    """Check the completed job before the timer can post its counts."""
    w, read = g.word, g.kernel.read
    old = w(0x643F1730, 1)
    g.frame_job()
    incoming = w(nxt.TAG, 1)
    m, context = meter.METER, meter.STATE
    check((old != incoming, g.samples), (first, grid.N * first), "update then equal-tag hold")
    check((w(FRAME + 0x294, 1), w(context + 0x498, 1)), (manual, manual), "manual byte")
    check((w(FRAME + 0x260), w(context + 0x3DC)), (metering, metering), "meter mode")
    nxt.check_calls(
        g,
        {
            0x63B5AC96: 1,
            0x63B5ACB2: 1,
            0x63B5A714: 1,
            0x63B5A456: 2 * first,
            0x63B64D8E: int(first),
            0x63B65B02: int(first and metering),
            0x63B5B584: 1,
            0x63B8BE50: int(not first),
            0x63DB8290: int(first and manual),
            0x63DB8316: int(first and not manual),
        },
    )
    if first:
        check(w(m + 0x22C, 1), 2 if manual else 0, "table branch")
        if manual:
            nxt.check_calls(g, {0x63B93A52: 1, 0x63B5FF2A: 1, 0x63DB8294: 1, 0x63DB8298: 1})
    ab = read(A, 32), read(B, 32)
    codes = tuple(w(p + off, 2) for p in (A, B) for off in (4, 12))
    check((w(0x643F0938, 2), w(0x645909CC, 2)), codes[:2], "accepted history")
    q = tuple(w(m + off, 2) for off in (0x13E, 0x142, 0x144))
    if g.trace:
        check([args[2:4] for args in g.calls[0x63B8BE42]], [(old, incoming)], "tag operands")
        lo, hi = w(kernel.SOURCE + 0x72, 2), w(kernel.SOURCE + 0x74, 2)
        primary, last = (min(hi, max(lo, n)) for n in (q[0], q[2]))
        check(g.visit(0x63B54F4C), [primary, q[2], primary, q[1], last], "query order")
        check(
            [r[2] for r in g.calls[0x63B54F4C]],
            [0x6443F07C, 0x6443F676, 0x6443F772, 0x6443F86E, 0x6443F57A],
            "five table addresses",
        )
        for pc, code in ((0x63B5AC9A, codes[0]), (0x63B5B588, codes[1])):
            check([args[1] & 65535 for args in g.calls[pc]], [code], "accepted entry")
        for pc, record in zip((0x63B5B5CE, 0x63B59220), ab, strict=True):
            check(g.calls[pc][0][:4] == struct.unpack_from("<4I", record), True, "writer and readback")
    return (old, incoming), ab, codes, q


def verify_meter(g, trial, settings, queries):
    m, w = meter.METER, g.word
    base = w(m + 0x132, 2)
    if settings.get(0x40AC) == (1,):
        check((w(m + 0x134, 2), w(kernel.SOURCE + 0x12C, 2)), (base, base), "manual reference")
    bias = struct.unpack("b", bytes([settings.get(0x4055, (0,))[0]]))[0]
    check(int.from_bytes(g.kernel.read(FRAME + 0x210, 1), "little", signed=True), bias, "signed bias")
    signed = -85 * bias
    check((w(meter.STATE + 0x30C, 2), w(m + 0x236, 2)), (signed & 65535,) * 2, "step one at both stores")
    check(
        [w(m + t, 2) for t in (0x232, 0x234, 0x23E, 0x242, 0x244, 0x248, 0x24A)], [0] * 7, "other offsets"
    )
    nxt.check_calls(g, {0x63B93320: 1, 0x63B9332E: 1, 0x63B6263E: 1})
    enabled = bool(trial.records) and not settings.get(0x4038, (0,))[0]
    if enabled:
        check(grid.mask(trial.records[0]), set(range(91, 100)), "selected cells")
        lookup = g.kernel.read(0x63F7AB7B, 256)
        values = [grid.log_code((max(5, x) >> 1) * 113, lookup) for x in trial.samples]
        total = sum(values[91:100])
        mean = total // 9
        check(
            (w(m + 0x3C4, 2), w(m + 0x3C6, 2), w(m + 0x3D8, 2)),
            (mean, (sum(values) - total) // (grid.N - 9), 69),
            "spatial means and weight",
        )
        ref = grid.log_code(0x2880, lookup) + base - w(m + 0x38, 2) - signed
        terms = model.adjustment(mean, ref)
    else:
        terms = (0, 0, 0, 0)
    nxt.check_calls(g, {0x63B6550A: grid.N * enabled, 0x63B64B4C: int(enabled)})
    actual = tuple(
        int.from_bytes(g.kernel.read(m + t, 2), "little", signed=True) for t in (0x3D4, 0x3A2, 0x3A4, 0x3A8)
    )
    check(actual, terms, "signed meter adjustment")
    check((queries[0], queries[2]), (w(m + 0x134, 2) - terms[2], base - terms[3]), "two adjusted queries")


def post(g, codes, gate, counts):
    w = g.word
    old, alt = w(0x643EBC70, 2), w(0x643EC010, 2)
    index = g.post()
    fine = codes[0]
    selected = fine if gate[0] == 0 else old
    # The CPU stages the immediate record even when it uses the held lane.
    check(
        tuple(w(a, 2) for a in (0x643EC28C, 0x643EC2F8, 0x643EBA00, 0x643EBB60, 0x643EE8D4)),
        (fine,) * 5,
        "immediate lane",
    )
    check(
        tuple(w(a, 2) for a in (0x643EBBB0, 0x643EBC00, 0x643EBC58, 0x643EBC5C, 0x643EBC70)),
        (selected,) * 5,
        "gated lane",
    )
    check((gate[1], w(0x643ED9A6, 1), w(0x643EB84D, 1)), (int(gate[0] == 0),) * 3, "countdown decision")
    table = g.kernel.read(0x64590384, 1024)
    current, duration = (model.elapsed(x, table) for x in (fine, selected))
    check((w(0x643EE8D0), w(AUX + 0xC0)), (current, current), "immediate exponent")
    check((w(0x643EBEA0), w(AUX + 0xB8)), (duration,) * 2, "gated exponent")
    secondary = codes[2] if gate[0] == 0 else alt
    check((w(0x643EBF90, 2), w(AUX + 0xBC)), (secondary, model.elapsed(secondary, table)), "alternate lane")
    check(w(AUX + 0xA0), model.PERIOD * counts[0] - duration, "remaining interval")
    descriptor = 0x643EB884
    fields = ((0, 4), (4, 4), (8, 4), (0x10, 2), (0x14, 2), (0x16, 1), (0x24, 4), (0x28, 1))
    for base in (descriptor, DRIVE):
        check(
            tuple(w(base + off, n) for off, n in fields),
            (0x1C94, model.PITCH, 0x144, model.LAST, model.FLOOR, 1, model.PERIOD, 0),
            "timing descriptor",
        )
    check(
        (w(DRIVE + 0x9C), w(DRIVE + 0xA0), w(DRIVE + 0xC0), w(DRIVE + 0xBE, 1), w(DRIVE + 0xF8, 1)),
        (counts[0], 0, 2, 0, 0),
        "drive inputs",
    )
    timing = model.timing(duration, counts[0])
    check(
        (w(0x643EBEB0), w(0x643EBEC0), w(DRIVE + 0x154), w(DRIVE + 0x134)),
        (timing.whole, timing.line) * 2,
        "periods and lines",
    )
    check((w(RESULT + 0x2C), w(RESULT + 0x32, 2)), (timing.line, timing.phase), "formatter operands")
    check(index in range(5), True, "21-byte record index")
    address = PACKETS + 21 * index
    check(tuple(w(a, 2) for a in (0x642FD83C, address + 1, 0x642FDE82)), (timing.packed,) * 3, "byte pair")
    check(w(0x64355A34), counts[1], "pending count mirror")
    if g.trace:
        check([x[:3] for x in g.calls[0x63DB5676]], [(codes[i], 0, 0) for i in (0, 2, 3, 1)], "conversions")
        check(
            [r[:3] for r in g.calls[0x63AB8098] if r[0] == 0x643EC2F4],
            [(0x643EC2F4, 0x643EC288, 32)],
            "main record staging",
        )
        check(g.calls[0x63B76E06][0][:3], (0x643EB9FC, 0x643EC2F4, 32), "record copy")
        check(g.calls[0x63B76280][0], (gate[1], 0x643EBB5C, 0x643EBC6C, 0x643EBBAC, 0x63B77D17), "choice")
        check(
            [r[:4] for r in g.calls[0x63B77294] if r[2] == 0x643EBEB0],
            [(duration, descriptor, 0x643EBEB0, 0x643EBEC0)],
            "first lane conversion",
        )
        check(g.visit(0x63B78994), [selected] * 4, "four gated exponents")
        check([r[3] >> 8 & 65535 for r in g.calls[0x63DB8AA8]], [timing.raw], "pre-limit value")
        check(g.visit(0x63DB8B88), [timing.packed], "setter argument")
        check([r[3] for r in g.calls[0x63864824]], [address], "indexed record base")
    return selected, timing.packed, index


@dataclass(frozen=True)
class Receipt:
    frames: tuple[Interval, Interval]
    successor: tuple | None
    windows: tuple = field(repr=False)
    ports: str
    ram: str


def run(
    case,
    trial,
    commands=(),
    *,
    observed=False,
    marker=0x13572468,
    side_fill=None,
    fresh_flags=False,
    omit_prior=False,
    late_commands=(),
    baseline=False,
    third=False,
):
    """A two-frame prediction with a separate comparison against later unmodified captures."""
    if baseline:
        check((trial.records, commands, late_commands), ((), (), ()), "archive control")
        check(meter.CELLS.pack(*trial.samples) == case.cut.grid, True, "unaltered plane")
    cut = replace(case.cut, grid=meter.CELLS.pack(*trial.samples))
    settings = dict(commands)
    manual, metering = settings.get(0x40AC, (0,))[0], settings.get(0x4038, (0,))[0]
    g = Pair(cut, observed=observed, marker=marker, side_fill=side_fill, fresh_flags=fresh_flags)
    frames = []
    try:
        g.prepare_pair(cut, trial, commands, omit_prior)
        for i in range(2):
            used = nxt.auxiliary(g)
            pair, ab, codes, queries = job(g, manual, metering, i == 0)
            if i == 0:
                verify_meter(g, trial, settings, queries)
            counts = tuple(g.word(FRAME + off) for off in nxt.OUTPUTS)
            gate = g.word(FRAME + 0xEC0), g.word(FRAME + 0xECD, 1), g.word(FRAME + 0xED8)
            check(gate[0], 1 - i, "held then current")
            if i == 0 or third:
                g.sequence()
            selected, packed, index = post(g, codes, gate, counts)
            outputs = nxt.auxiliary(g)
            c, p, a, b = map(model.count, codes)
            check(outputs, (c, 0, a, p, 0, b), "published EC counts")
            check(tuple(g.word(FRAME + off) for off in nxt.OUTPUTS), counts, "no retroactive count change")
            item = Interval(
                g.frame,
                pair,
                g.word(nxt.SLOT, 1),
                gate,
                counts,
                used,
                outputs,
                codes,
                selected,
                packed,
                index,
                queries,
                ab,
            )
            if baseline:
                compare(g, item, case, i)
            frames.append(item)
            if i == 0:
                g.late()
                for j, (command, payload) in enumerate(late_commands, len(commands)):
                    packet(g, j, command, payload)
                metering = dict(late_commands).get(0x4038, (metering,))[0]
        successor = None
        if third:
            gated = g.word(AUX + 0xB8)
            g.late(report=True)
            check((g.word(0x6435B4FC), g.word(0x64316108)), (gated, gated), "late report")
            g.arm_frame(final=True)
            check(nxt.auxiliary(g), frames[1].outputs, "second inter-frame handoff")
            successor = tuple(g.word(FRAME + off) for off in nxt.OUTPUTS)
        check(frames[1].inputs, frames[0].outputs, "inter-frame handoff")
        check(frames[1].counts[1], model.rounded(frames[0].outputs[3]), "next pending count")
        check(len(g.old_reads) in (18, 22, 26), True, "bounded prior metadata")
        check(g.word(stock.STACK + 4), 0, "balanced preemption depth")
        check(
            g.kernel.read(GOT, 4096 - (GOT & 4095))
            == inputs()[0][GOT - meter.BASE : (GOT | 4095) + 1 - meter.BASE],
            True,
            "intact GOT",
        )
        return Receipt(
            tuple(frames),
            successor,
            tuple(g.windows),
            nxt.digest(g.ports.all_events()),
            sha256(g.kernel.read(DATA, GOT - DATA)).hexdigest(),
        )
    finally:
        g.close()


def compare(g, item, case, i):
    truth = case.targets[i]
    for key in ("pair", "gate", "slot", "counts", "inputs", "outputs"):
        check(getattr(item, key), getattr(truth, key), key)
    check(item.records == truth.records, True, "two 32-byte records")
    check(bool(g.samples), bool(truth.samples), "archived grid path")
    if i < len(case.late):
        saved = case.late[i]
        for addr, size in (
            (A, 32),
            (B, 32),
            (AUX + 0xA0, 36),
            (0x643EBEA0, 16),
            (0x643EBEC0, 16),
            (RESULT + 0x2C, 8),
            (0x642FD83C, 2),
            (0x642FDE82, 2),
            (PACKETS - 2, 1),
            (PACKETS + item.index * 21, 21),
        ):
            check(
                g.kernel.read(addr, size) == saved[addr - DATA : addr - DATA + size],
                True,
                f"late QMP {addr:#x}",
            )
