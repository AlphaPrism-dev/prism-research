"""Check both sides of the ILCE-6400 Zoom NR release (E1300027).

Python shares the original E3600028 scalar interpreter with Unicorn. Only
two original kernel services are linked. The ARM windows end before a
diagnostic, a state notification or delivery of the resulting message.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import struct
from collections import Counter
from pathlib import Path

import unicorn as uc
from elftools.elf.elffile import ELFFile
from unicorn import arm_const as arm

from tools.research import vcdcodec_sa_zoom as dsp
from tools.research.avcam_linked_specs import AVCAM_SHA256, LIRO_KO_SHA256
from tools.research.vcdcodec_sa_zoom import check, pinned, word

KERNEL = 0x60108000
AV = 0x635C6000
LIMITS = 0x604D8CA0
DRIVER = 0x6438D314
TABLE = 0x83FE8180
SHARE = 0x9E978400
SLOTS = 0x643A3558
SETTINGS = 0x644D2748
ARENA, STACK, END = 0x61000000, 0x6100F000, 0x4F000000
REG = tuple(getattr(arm, f"UC_ARM_REG_R{i}") for i in range(13))
KERNEL_PIN = "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"
CONFIG_PIN = "5f9573148e6dc71d9ddf8f64de1311e6241a411eaba110288ae83f5cc02d50ca"
TABLE_PIN = "1a28d3ef91bc76c03f57bdf5b690bce00c110a95ebb6b5af0d2b9d40b0451a93"
SERVICES = {
    0x2E0: ("arch_phys_to_noncache", 0x6011F130),
    0x2E8: ("arch_va_to_phys", 0x6011F410),
}
REGISTRATION = {0x1C: 0xFE000000, 0x18: 0xFE2CB680, 0x24: 0x83FEA000}


def ensure_ready(dev: Path):
    """Authenticate unmodified ILCE-6400 2.00 inputs and the two LIRO relocations."""
    core = dev / "nflasha3_unpacked"
    lib = dev / "nflasha15_unpacked"
    sabin = lib / "sabin"
    try:
        av = pinned(core / "av-cam.bin", 16674456, AVCAM_SHA256)
        kernel = pinned(core / "vmlinux.bin", 4085888, KERNEL_PIN)
        liro = pinned(lib / "kmod/liro.ko", 65276, LIRO_KO_SHA256)
        config = pinned(dev.resolve().parents[1] / "0800_appli/setting/kemco.txt", None, CONFIG_PIN)
        images = dsp.ensure_ready(sabin)
        files = {pa: pinned(sabin / name, *dsp.PINS[name]) for pa, name in dsp.HD_FILES.items()}
    except FileNotFoundError as e:
        raise dsp.Mismatch(f"Missing {e.filename}. Run python -m tools.research.unpack_firmware "
                           "firmware/ILCE6400V200.exe and pass --dev PATH/TO/0700_part_image/dev") from e
    elf = ELFFile(io.BytesIO(liro))
    symbols = elf.get_section_by_name(".symtab")
    names = [(r["r_offset"], r["r_info_type"], symbols.get_symbol(r["r_info_sym"]).name)
             for r in elf.get_section_by_name(".rel.init.data").iter_relocations()
             if r["r_offset"] in SERVICES]
    check("LIRO R_ARM_ABS32", sorted(names), [(k, 2, v[0]) for k, v in SERVICES.items()])
    return av, kernel, config, images, files


def specs(config: bytes) -> list[bytes]:
    return [word[7:] for line in config.splitlines() if not line.startswith((b"kemco", b"*"))
            for word in line.split() if word.startswith(b"memrsv=") and word.endswith(b":uc")]


class Receiver:
    """Small linked windows of the original kernel and av-cam firmware."""

    def __init__(self, dev: Path, *, watched: bool):
        av, kernel, config, self.images, files = ensure_ready(dev)
        cpu = self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        self.watched = watched
        self.visits: Counter[int] = Counter()
        self.windows = 0
        self.writes = []
        self.reads = []

        def load(address, data, prot):
            low = address & ~4095
            size = (address - low + len(data) + 4095) & ~4095
            cpu.mem_map(low, size, prot)
            cpu.mem_write(address, data)

        load(KERNEL, kernel, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        load(AV, av, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        for pa, data in files.items():
            load(pa if pa >= 0xFE000000 else pa + 0x60000000, data, uc.UC_PROT_READ)
        # CONFIG :uc parser input, kernel BSS, caller stack and two device buffers.
        cpu.mem_map(0x604F7000, 4096, uc.UC_PROT_READ)
        cpu.mem_map(ARENA, 0x10000, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        cpu.mem_map(END, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
        for address in (SHARE, TABLE):
            cpu.mem_map(address & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)
        for address in (LIMITS, DRIVER):
            cpu.mem_protect(address & ~4095, 4096, uc.UC_PROT_READ | uc.UC_PROT_WRITE)

        # The table starts 0x24 bytes after the ORIL service header. There
        # are no return stubs. The two selected words hold real ARM PCs.
        check("ORIL services", self.get(AV + 0x14), AV + 0xB4)
        for offset, (_, pc) in SERVICES.items():
            slot = AV + 0xD8 + offset
            check("unrelocated slot", self.get(slot), 0)
            self.put(slot, pc)
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, END | 1)
        self.start = cpu.context_save()
        if watched:
            cpu.hook_add(uc.UC_HOOK_CODE, self._step)
            cpu.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, self._bus)
        self._limits(config)
        self.table = self._load_table()

    def _step(self, cpu, pc, width, arg):
        self.visits[pc] += 1

    def _bus(self, cpu, mode, address, width, value, arg):
        if not ARENA <= address < ARENA + 0x10000:
            pc = cpu.reg_read(arm.UC_ARM_REG_PC)
            if mode == uc.UC_MEM_WRITE:
                self.writes.append((pc, address, width, value))
            else:
                self.reads.append((pc, address, width))

    def put(self, address, value):
        self.cpu.mem_write(address, struct.pack("<I", value))

    def get(self, address):
        return word(self.cpu.mem_read(address, 4), 0)

    def reg(self, i):
        return self.cpu.reg_read(REG[i])

    def run(self, start, end=END, *, thumb=True, stack_args=None, **registers):
        cpu = self.cpu
        cpu.context_restore(self.start)
        cpu.ctl_flush_tb()
        cpu.mem_write(STACK - 1024, bytes([0xA5 if self.watched else 0x5A]) * 1280)
        if stack_args is not None:
            check("cursor stack arguments", len(stack_args), 16)
            cpu.mem_write(STACK + 4, stack_args)
        for name, value in registers.items():
            cpu.reg_write(REG[int(name.removeprefix("r"))], value)
        self.visits.clear()
        self.reads.clear()
        self.writes.clear()
        try:
            cpu.emu_start(start | int(thumb), end, count=4096, timeout=1_000_000)
        except uc.UcError as e:
            pc = cpu.reg_read(arm.UC_ARM_REG_PC)
            raise dsp.Mismatch(f"ARM window {start:#x} faulted at {pc:#x}: {e}") from e
        check(f"exit from {start:#x}", cpu.reg_read(arm.UC_ARM_REG_PC), end)
        self.windows += 1
        return self.reg(0)

    def _limits(self, config):
        # E2776. Decode each :uc token up to the diagnostic. Run the
        # original range importer independently with the decoded operands.
        tokens = specs(config)
        check("uncached reservations", len(tokens), 3)
        check("original limits", self.get(LIMITS), 0x40000000)
        for spec in tokens:
            self.cpu.mem_write(ARENA, spec + b"\0")
            self.run(0x60492D54, 0x60492E80, thumb=False, r0=ARENA)
            self.run(0x60495530, thumb=False, r0=self.reg(6), r1=self.reg(7), r2=self.reg(4))
        check("uncached limits", struct.unpack("<4I", self.cpu.mem_read(LIMITS, 16)),
              (0x14000000, 0x80000000, 0x74000000, 0xA0000000))
        check("share translation", self.run(0x635DD834, r0=dsp.SHARE_PA), SHARE)

    def _load_table(self):
        # Observed registration rows and two selected program IDs. The
        # original code resolves each ID, including the 0xef -> 0xd9 alias.
        self.put(0x643A5C1C, TABLE)
        self.cpu.mem_write(0x64497FB5, b"\x01")
        self.cpu.mem_write(SETTINGS + 0x31, b"\xef")
        self.cpu.mem_write(SETTINGS + 0x36, b"\xde")
        for index, address in REGISTRATION.items():
            self.put(SLOTS + 4 * (3 * 0x27 + index), address)
        self.run(0x63A7D1FE, 0x63A7D288, r5=self.get(0x63A7D410))
        check("mailbox B", self.reg(0), dsp.TABLE)
        if self.watched:
            check("loader dispatches", self.visits[0x63A71CC8], 2)
            check("header checks", self.visits[0x63A71BEC], 2)
            check("physical conversions", self.visits[0x6011F410], 3)
        table = bytes(self.cpu.mem_read(TABLE, 64))
        check("program table", hashlib.sha256(table).hexdigest(), TABLE_PIN)
        entry = self.run(0x63A71CC8, r0=3, r1=0xFB, r2=ARENA)
        check("startup status", self.get(ARENA), 0)
        check("startup mapping", self.run(0x6011F410, thumb=False, r0=entry), dsp.BOOT)
        return table

    def request(self, share: bytes, *, closing: bool):
        """Generate 2 from the selected ARM transition and return its entire share."""
        check("share length", len(share), 512)
        self.cpu.mem_write(SHARE, share)
        self.put(DRIVER + 0xFC, dsp.SHARE_PA)
        self.put(DRIVER + 0x24, 4 if closing else 3)
        self.put(DRIVER + 0x28, 3)
        self.put(DRIVER + 0x38, 2)
        transition = 0x639EEC2C
        self.run(0x639EEF50 if closing else 0x639EEC94, transition, r0=DRIVER)
        check("transition", (self.reg(0), self.reg(1)), (DRIVER, 4))
        check("pending write and mirror", (self.get(SHARE + 0x1F8), self.get(DRIVER + 0x104)), (2, 2))
        if self.watched:
            check("ARM writes", self.writes, [(0x63D661A4, SHARE + 0x1F8, 4, 2),
                                               (0x63D661A8, DRIVER + 0x104, 4, 2)])
        pending = bytes(self.cpu.mem_read(SHARE, 512))
        check("rest of share", pending[:0x1F8] + pending[0x1FC:], share[:0x1F8] + share[0x1FC:])
        # Independent dispatch at the observed state after the notification.
        self.put(DRIVER + 0x28, 4)
        self.run(0x639EEFB0, transition, r0=DRIVER)
        check("next phase", (self.reg(0), self.reg(1)), (DRIVER, 5 if closing else 2))
        return pending

    def cursor(self, share, pointer, *, arguments=None):
        """The two original ARM producer stores address the published bank."""
        check("share length", len(share), 512)
        self.cpu.mem_write(SHARE, share)
        if arguments is None:
            self.run(0x639EF248, 0x639EF252, r0=pointer, r6=SHARE)
            index, value = self.reg(3), self.reg(0)
        else:
            self.run(0x639EF27C, 0x639EF294, stack_args=arguments, r0=pointer, r5=DRIVER, r6=SHARE)
            index, value = self.reg(2), self.reg(3)
        check("producer selector", index, 0x78 + word(share, 0x1CC))
        check("producer index", index in (0x78, 0x79), True)
        result = bytes(self.cpu.mem_read(SHARE, 512))
        target = bytearray(share)
        struct.pack_into("<I", target, index * 4, value)
        check("producer-only delta", result == target, True)
        return result, index, value

    def direct(self, token: int):
        self.put(DRIVER + 0x30, token)
        self.run(0x639EEF00, 0x639EE654, r0=DRIVER)
        return bytes(self.cpu.mem_read(self.reg(1), 20))

    def receive(self, share: bytes, token: int, *, closing: bool):
        check("share length", len(share), 512)
        self.cpu.mem_write(SHARE, share)
        self.put(DRIVER + 0xFC, dsp.SHARE_PA)
        self.put(DRIVER + 0x28, 5 if closing else 2)
        self.put(DRIVER + 0x30, token)
        self.put(DRIVER + 0x38, 2)
        signal = word(share, 0x1F8)
        if closing:
            self.run(0x639EEFB0, 0x639EE654 if signal == 3 else END, r0=DRIVER)
        else:
            self.run(0x639EED6C, 0x639EEDBA if signal in (0, 3) else 0x639EEDB4, r0=DRIVER)
        if self.watched:
            reads = 1 if closing or signal in (0, 3) else 2
            check("kernel dispatch", self.visits[0x6011F130], reads + int(not closing))
            check("signal loads", self.reads.count((0x63D661BE, SHARE + 0x1F8, 4)), reads)
            check("no other writes", self.writes, [])
        if not closing:
            return "begin" if signal in (0, 3) else "diagnostic"
        if signal != 3:
            return "pending"
        packet = bytes(self.cpu.mem_read(self.reg(1), 20))
        check("close command", packet, struct.pack("<5I", 0x1394, 0x63D662A1, 0xB200 | token, 0, 0))
        return packet


def from_updater(receiver, reverse=False) -> dict:
    """Supply a constructed ring. The E3600028 programs exchange their own commands."""
    r = receiver
    queries = {}
    controls = (*range(256), 0x103, 0xFF03, 0x80000003, 0xFFFFFF03, 0xFFFFFFFF)
    base = dsp.fixture()
    cases = {}
    # Leave only the signal byte low in the comparison controls, then check
    # full-width counterexamples to a low-byte equality hypothesis.
    for signal in reversed(controls) if reverse else controls:
        state = base.change(0x1F8, signal).share
        closing = r.receive(state, 9, closing=True)
        queries[signal] = (isinstance(closing, bytes), r.receive(state, 9, closing=False))
    allowed = sorted(n for n, (passed, _) in queries.items() if passed)
    starts = sorted(n for n, (_, value) in queries.items() if value == "begin")
    check("close acceptance", allowed, [3])
    check("restart acceptance", starts, [0, 3])
    for closing in (False, True):
        before = base.change(0x1F8, 0).share
        pending = r.request(before, closing=closing)
        old = r.receive(pending, 9, closing=closing)
        controller, _, outcome = dsp.trial(r.images, dsp.Inputs(r.table, pending))
        after = controller.read_bytes(dsp.SHARE, 512)
        current = r.receive(after, 9, closing=closing)
        cases["close" if closing else "restart"] = {
            "before": old,
            "commands": outcome["commands"],
            "writes": outcome["share_stores"],
            "after": "send" if isinstance(current, bytes) else current,
        }
    packets = set()
    for token in reversed(range(256)) if reverse else range(256):
        packet = r.receive(base.change(0x1F8, 3).share, token, closing=True)
        packets.add(packet)
    check("close token sweep", len(packets), 256)
    return {
        "table": TABLE_PIN,
        "signals": len(controls),
        "close_accepts": allowed,
        "restart_accepts": starts,
        "packets": len(packets),
        "mode_28_fixture": cases,
        "windows": r.windows,
    }


def exercise(dev: Path, capture: Path | None, digest: str | None, *,
             positions=False, terminal_cycle=None) -> dict:
    if (capture is None) != (digest is None):
        raise dsp.Mismatch("Pass --capture and --capture-sha256 together")
    if terminal_cycle is not None and not (positions and capture is not None):
        raise dsp.Mismatch("--terminal-cycle requires --positions and both capture arguments")
    results = []
    for watched in (False, True):
        receiver = Receiver(dev, watched=watched)
        if positions:
            from tools.research import _avcam_sa_position as pos
            pos.inputs(receiver)
            result = {"positions": pos.controls(receiver)}
            if terminal_cycle is not None:
                result["terminal"] = pos.terminal(receiver, capture, digest, terminal_cycle)
            elif capture is not None:
                result["capture"] = pos.compare(receiver, capture, digest)
        else:
            result = from_updater(receiver, watched)
            if capture is not None:
                from tools.research._avcam_sa_trace import compare
                result["capture"] = compare(receiver, capture, digest)
        results.append(result)
    check("ARM observation control", results[0] == results[1], True)
    return results[0]


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    cli.add_argument("--dev", type=Path, default=dsp.SABIN.parents[1],
                     help="ILCE-6400 v2.00 0700_part_image/dev")
    cli.add_argument("--positions", action="store_true", help="replay AIP position queries and start operands")
    cli.add_argument("--terminal-cycle", type=int, choices=range(1, 6),
                     help="with --positions, compare a rejected interior pair in a Zoom NR manifest")
    cli.add_argument("--capture", type=Path, help="optional P55, P74 or Zoom NR capture.json")
    cli.add_argument("--capture-sha256", help="expected capture manifest digest")
    opts = cli.parse_args(argv)
    try:
        result = exercise(opts.dev, opts.capture, opts.capture_sha256,
                          positions=opts.positions, terminal_cycle=opts.terminal_cycle)
    except (OSError, KeyError, IndexError, ValueError, TypeError, struct.error, uc.UcError, dsp.zima.ZimaFault) as exc:
        cli.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
