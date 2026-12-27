"""ILCE-6400 INIT report routing and channel-zero service binding.

Python glue for the original ARM, CXD and RTOS Unicorn runners. Each
unobserved bus crossing is a separate argument experiment. No scheduler
timing, readable UCP ports, lock result or channel occupancy is supplied.
"""

from __future__ import annotations

import argparse
import io
import json
import struct
from dataclasses import dataclass
from pathlib import Path

import unicorn as uc
from elftools.elf.elffile import ELFFile
from unicorn import arm_const as arm

from project_paths import PROJECT_ROOT
from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_avc_geometry as geo
from tools.research import vcdcodec_input_path as ip
from tools.research import vcdcodec_picture_opa as opa
from tools.research.avcam_linked_specs import LIRO_KO_SHA256
from tools.research.vcdcodec_input_path import Mismatch, check, word
from tools.research.vcdcodec_picture_opa import require

KERNEL_SHA = "12eeec829407595e28265f7d0db3b88c56f63a9f0fdd725c9c53c66a49643707"
# Independent four-CREATE device model receipts. The P62 traces themselves
# sample channel selection but do not probe the CREATE response register.
LOGS = {
    "m64-hd": ("create-response-hle1.log", "9282d809f81b33e54f60b8942d54c8187e96f8e3b227aa558b74ccb559a50348"),
    "m64-30": ("create-response-hle2.log", "1114808f5e466f23be89b9c677235cb69f265d6295ed588305e248a3f418800d"),
}
SERVICES = {0x2E0: ("arch_phys_to_noncache", 0x6011F130), 0x2E8: ("arch_va_to_phys", 0x6011F410)}
REG = tuple(arm.UC_ARM_REG_R0 + i for i in range(13))
BASE, OWNER, COMMON = 0xA1D80000, 0x643778E8, 0x64370B0C
DRIVER = OWNER + 12
STACK, PARAM, END = 0x61F0C000, 0x61F0D000, 0x4F000000


def pack(*values):
    return struct.pack(f"<{len(values)}I", *values)


def model_words(log, executable):
    lines = log.decode("ascii").splitlines()
    check("device model identity", (len(lines), lines[0]), (5, executable))
    words = []
    for i, line in enumerate(lines[1:], 1):
        index, issued, readback = line.split()
        check("separate CREATE readback", (int(index), int(issued, 16)), (i, int(readback, 16)))
        words.append(int(readback, 16))
    check("archived model sequence", words, [i << 16 for i in range(1, 5)])
    return words


@dataclass(frozen=True)
class Recording:
    clip: opa.Clip
    parameter: bytes
    context: bytes
    pools: list
    replies: list


def recording(root, name):
    folder = root / name
    pin = opa.PINS[name]
    clip = opa.load_clip(folder, pin)
    manifest = json.loads(opa.pinned(folder / "capture.json", pin))
    log, digest = LOGS[name]
    replies = model_words(opa.pinned(root / "status" / log, digest), manifest["qemu"])
    trace = opa.pinned(folder / "tcg.jsonl", manifest["logs"]["tcg.jsonl"])
    pools, parameter = [], None
    for line in trace.splitlines():
        row = json.loads(line)
        if row.get("id") == "initialize":
            check("pool probe", (int(row["va"], 16), row["hit"]), (0x639BB278, len(pools) + 1))
            pools.append(tuple(opa.reg(row, i) for i in (4, 6, 7, 8, 9, 10)))
        if row.get("id") == "param" and parameter is None:
            check("driver", opa.reg(row, 0), DRIVER)
            parameter = b"".join(bytes.fromhex(b["hex"]) for b in row["deref"][:5])
    require(parameter and len(parameter) == 524 and parameter[12:76] == clip.pictures[0].source,
            "first ARM parameter")
    check("four pool passes", len(pools), 4)
    sample = next(s for s in manifest["samples"] if s["tag"] == "c1record")
    context = opa.pinned(folder / "c1record-43778f4.bin", sample["hashes"]["0x43778f4"])
    return Recording(clip, parameter, context, pools, replies)


def pinned_images(dev: Path):
    """Verify all four updater components before the first CPU window."""
    paths = (dev / "nflasha3_unpacked/av-cam.bin", dev / "nflasha15_unpacked/codec/vcd_firmware.bin",
             dev / "nflasha3_unpacked/vmlinux.bin", dev / "nflasha15_unpacked/kmod/liro.ko")
    for path in paths:
        if not path.is_file():
            raise Mismatch(f"Missing {path}. Run python -m tools.research.unpack_firmware "
                           "firmware/ILCE6400V200.exe and pass --dev PATH/TO/0700_part_image/dev")
    av, vcd = ip.ensure_ready(*paths[:2])
    kernel = ip._pinned(paths[2], 4_085_888, KERNEL_SHA)
    liro = ELFFile(io.BytesIO(ip._pinned(paths[3], 65_276, LIRO_KO_SHA256)))
    symbols = liro.get_section_by_name(".symtab")
    services = [(r["r_offset"], r["r_info_type"], symbols.get_symbol(r["r_info_sym"]).name)
                for r in liro.get_section_by_name(".rel.init.data").iter_relocations() if r["r_offset"] in SERVICES]
    check("LIRO service slots", sorted(services), [(k, 2, v[0]) for k, v in SERVICES.items()])
    return av, kernel, vcd


def ensure_ready(dev: Path, captures: Path):
    av, kernel, vcd = pinned_images(dev)
    for name, (log, _) in LOGS.items():
        path = captures / "status" / log
        if not path.is_file():
            raise Mismatch(f"Missing private {name} receipt {path}. Restore the archived inputs with "
                           'mkdir -p "$CAPTURES" && cp -R "$P62_ARCHIVE"/{status,m64-hd,m64-30} "$CAPTURES"/')
    return av, kernel, vcd, {name: recording(captures, name) for name in LOGS}


def start_input(clip, fill):
    """Reassemble the observed fields, varying the three unsampled padding bytes."""
    blocks = b"".join(clip.pool[j * 1024:j * 1024 + size] for j, size in enumerate((128, 448, 64, 768)))
    return clip.start[5:6] + clip.start[7:11] + bytes([fill]) * 3 + blocks


class ArmMailbox:
    """Pin the two LIRO services and run the original mailbox setup."""

    def __init__(self, av, kernel, clip, *, watched=True):
        self.clip = clip
        self.watched, self.writes = watched, []
        cpu = self.cpu = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_ARM)
        cpu.ctl_set_cpu_model(arm.UC_CPU_ARM_CORTEX_A9)
        rw, rx = uc.UC_PROT_READ | uc.UC_PROT_WRITE, uc.UC_PROT_READ | uc.UC_PROT_EXEC
        for address, raw in ((ip.AV_BASE, av), (0x60108000, kernel)):
            cpu.mem_map(address, ip.up(len(raw), 4096), rx)
            cpu.mem_write(address, raw)
        check("ORIL header", self.get(ip.AV_BASE + 20), ip.AV_BASE + 0xB4)
        for offset, (_, entry) in SERVICES.items():
            slot = ip.AV_BASE + 0xD8 + offset
            check("unbound service", self.get(slot), 0)
            cpu.mem_write(slot, pack(entry))
        # Same address-service inputs as E1300028 and logger state as E3600025.
        cpu.mem_write(0x604D8CA0, pack(0x14000000, 0x80000000, 0x74000000, 0xA0000000))
        cpu.mem_map(0x604F7000, 4096, uc.UC_PROT_READ)
        check("logger BSS", self.get(0x64386FAC), 0)
        cpu.mem_write(0x64386FAC, pack(1))
        cpu.mem_protect(0x64370000, 0x17000, rw)
        cpu.mem_protect(0x644D1000, 4096, rw)
        cpu.mem_map(STACK - 0xC000, 0x10000, rw)
        cpu.mem_map(END, 4096, rx)
        cpu.mem_map(BASE, 0xD000, rw)
        cpu.mem_map(0xA1E8E000, 0x101000, rw)
        cpu.mem_write(BASE + 192, self.clip.header)
        cpu.mem_map(0xF4000000, 4096, rw)
        for port in (0xF4004000, 0xF4005000):
            cpu.mem_map(port, 4096, uc.UC_PROT_WRITE)
        cpu.reg_write(arm.UC_ARM_REG_SP, STACK)
        cpu.reg_write(arm.UC_ARM_REG_LR, END | 1)
        self.initial = cpu.context_save()
        self.run(0x639D35EC, r0=self.clip.base, r1=BASE - opa.ALIAS, r2=0x68)
        check("mailbox base", self.get(0x644D1A3C), 0xF4004000)
        cpu.mem_protect(0xF4000000, 4096, uc.UC_PROT_READ)
        if watched:
            cpu.hook_add(uc.UC_HOOK_MEM_WRITE, self._record, begin=0xF4004000, end=0xF400402F)

    def _record(self, cpu, access, address, size, value, data):
        self.writes.append((cpu.reg_read(arm.UC_ARM_REG_PC), address, size, value & 0xFFFFFFFF))

    def get(self, address):
        return word(self.cpu.mem_read(address, 4))

    def read(self, address, length):
        return bytes(self.cpu.mem_read(address, length))

    def run(self, start, end=END, *, retained=False, **regs):
        cpu = self.cpu
        if not retained:
            cpu.context_restore(self.initial)
        for key, value in regs.items():
            cpu.reg_write(REG[int(key[1:])], value)
        cpu.ctl_flush_tb()
        cpu.emu_start(start | 1, end, count=160000)
        check(f"ARM {start:#x} boundary", cpu.reg_read(arm.UC_ARM_REG_PC), end)
        return cpu.reg_read(REG[0])


class Service(ArmMailbox):
    """Independent ARM constructor, resource, response and command windows."""

    def __init__(self, av, kernel, recording, *, watched=True):
        self.recording = recording
        super().__init__(av, kernel, recording.clip, watched=watched)

    def decode(self, value):
        # The response is a field-decoder argument. No device read or delay
        # service is emulated. The mailbox page has write permission only.
        self.writes.clear()
        self.run(0x639D37CC, 0x639D37D8, r0=0)
        returned = self.run(0x639D380E, END if value else 0x639D3810, retained=True, r6=value)
        if self.watched:
            check("response clear", self.writes, [(0x639D358C, 0xF4004020, 4, 0)] if value else [])
        if not value:
            return None
        check("response word", returned, value)
        self.run(0x639D26CA, 0x639D26D0, r0=returned)
        return self.cpu.reg_read(REG[4])

    def pools(self):
        # End before the global owner service, then enter its independent
        # local constructor with the caller's two guest object addresses.
        self.run(0x639BB67A, 0x63D5174C)
        owner, common = (self.cpu.reg_read(REG[r]) for r in (4, 9))
        check("service objects", (owner, common), (OWNER, COMMON))
        self.run(0x63D51764, 0x63D51840, r4=owner, r7=owner + 12, r9=common)
        check("two free drivers", self.read(owner + 0xB8F0, 20), pack(2, 0, 0, DRIVER, OWNER + 0x4DE0))
        check("two free resource tags", self.read(owner + 0xDB1C, 20), pack(2, 0, 0, 2, 3))
        check("quota", self.get(DRIVER + 0x4BBC), 24)
        alias = self.run(0x63C01D7C, r0=self.clip.base, r1=0x11, r2=3)
        check("uncached alias", alias, self.clip.base + opa.ALIAS)
        self.run(0x639BB1AC, 0x639BB36C, r4=common, r6=alias, r9=3, r10=0xFFFFFFFF)
        check("boot base", self.get(COMMON + 4), BASE)
        for i, registers in enumerate(self.recording.pools):
            pool = COMMON + 8 + i * 0x1014
            first = self.get(pool + 12)
            check("P62 initialization", registers,
                  (COMMON, first, i, self.get(COMMON + 20), pool, first + 0x80000))
            check("cold pool", self.read(pool, 12), pack(512, 0, 0))
            require(self.read(pool + 12, 4096) == b"".join(pack(first + j * 1024, 1024) for j in range(512)),
                    "noncontiguous OPA storage")

    def bind(self, channel):
        """Pass the separate selector result to the original service consumer."""
        self.pools()
        cpu, create = self.cpu, self.clip.create
        system = self.clip.slot(0) + opa.ALIAS
        cpu.mem_write(system, self.clip.init)
        cpu.mem_write(PARAM + 4, create[5:6])
        cpu.mem_write(PARAM + 16, create[8:24])
        self.run(0x639BB71A, 0x639BB87C, r4=OWNER, r6=PARAM, r10=PARAM + 48)
        self.run(0x639BE78C, 0x639BE7D4, r0=OWNER)
        check("resource request", (self.cpu.reg_read(REG[0]), self.cpu.reg_read(REG[5])), (0x36F, PARAM))
        sp = cpu.reg_read(arm.UC_ARM_REG_SP)
        # Three external bank pairs. The fourth comes from the original FIFO.
        for start, offset in ((24, 0xC0), (32, 0xA8), (40, 0xB4)):
            cpu.mem_write(sp + offset, create[start:start + 8] + bytes(4))
        self.run(0x639BE83C, 0x639BE856, retained=True)
        self.run(0x639BE8B2, 0x639D2650, retained=True)
        caller = cpu.context_save()
        self.run(0x639D2650, 0x639D2674, retained=True)
        self.run(0x639D2678, 0x639D26C4, retained=True)
        require(self.read(system, 64) == create, "CREATE vs capture")
        check("workspace consumed", self.read(COMMON + 0x4058, 12), pack(3, 0, 1))
        # No continuation through an unavailable lock, reply or OS call.
        cpu.context_restore(caller)
        self.run(0x639B2A1C, 0x639BEC04, retained=True, r0=channel)
        check("driver selected", cpu.reg_read(REG[6]), DRIVER)
        for tree in (0xD970, 0xD9F8, 0xDA80):
            check("service index", self.read(self.get(OWNER + tree) + 12, 1), bytes([channel]))
        check("driver index", self.get(DRIVER + 8), channel)
        check("driver workspace", self.read(DRIVER + 24, 8), create[48:56])
        check("resource tag", self.get(DRIVER + 0x4BC4), 2)
        check("driver pointers", tuple(self.get(DRIVER + k) for k in (12, 16, 20, 0x4BA4)),
              (COMMON + 0x4D5C + 0x814 * channel, OWNER + 0xB91C + 0x814 * channel,
               COMMON + 8 + 0x1014 * channel, COMMON + 0x408C + 0x334 * channel))
        if channel == self.clip.start[4]:
            for offset, length in ((0, 40), (44, 8), (56, 8), (0x4BA4, 4), (0x4BB4, 12), (0x4BC4, 4)):
                require(self.read(DRIVER + offset, length) == self.recording.context[offset:offset + length],
                        f"driver vs P62 at {offset:#x}")

    def commands(self, channel):
        self.writes.clear()
        self.bind(channel)
        pool = self.get(DRIVER + 20)
        first = self.get(pool + 12)
        slot = self.clip.slot(channel) + opa.ALIAS
        port = 0xF4004000 + 4 * channel
        packets = []
        # Original producers on either side of the OS lock, ending at
        # notification. No clock, completion, credit or release is inserted.
        for entry, locks, post, end, data in (
            (0x639B6F20, (0x639D2C7E, 0x639D2CA0), (0x639D2C82, 0x639D2CA4), 0x639D2D46,
             start_input(self.clip, 0x5A if self.watched else 0xA5)),
            (0x639B95F0, (0x639D2DEC, 0x639D2E0E), (0x639D2DF0, 0x639D2E12), 0x639D2F88,
             self.recording.parameter),
        ):
            self.cpu.mem_write(PARAM, data)
            lock = self.run(entry, locks[channel], r0=DRIVER, r1=PARAM)
            check("lock request", (lock, self.cpu.reg_read(REG[1])), (0x6805E7 + channel, 0xFFFFFFFF))
            self.run(post[channel], end, retained=True)
            check("doorbell", self.get(port), opa.DOOR)
            packets.append(self.read(slot, 64))
        if self.watched:
            system = (0x639D3746, 0xF4004000, 4, opa.DOOR)
            check("CREATE, START, PICTURE notifications", self.writes,
                  [system] + [(0x639D3754, port, 4, opa.DOOR) if channel else system] * 2)
        check("pool after START and PICTURE", self.read(pool, 12), pack(497, 0, 15))
        check("credits consumed", self.get(DRIVER + 0x4BC0), 2)
        start, pic = packets
        for i, size in enumerate((128, 448, 64, 768)):
            require(self.read(first + 1024 * i, size) == self.clip.pool[1024 * i:1024 * i + size], "START blocks")
        check("new first block", word(pic, 16), first + 4096 - opa.ALIAS)
        require(self.read(first + 4096, 64) == self.clip.pictures[0].source, "first P0")
        if channel == self.clip.start[4]:
            require(start == self.clip.start and pic == self.clip.pictures[0].packet, "recorded slots")
        return start, opa.Picture(pic, self.read(first + 4096, 64)), self.read(first, 4096)


def direct_sites(raw):
    """Bounded immediate search, not an exclusion of indirect device accesses."""
    sites = []
    for lo, hi in (cxd.IMG1_TEXT_RANGE, cxd.IMG2_TEXT_RANGE):
        for pc in range(lo, hi, 4):
            insn = word(raw, pc - cxd.IMAGE_BASE)
            if insn >> 26 in (9, 13, 35, 43) and insn & 0xFFFF == 0x2010:
                sites.append(pc)
    return sites


def unmapped_load(raw, pc, expected):
    """No hooks. The two plain instructions must fault on the expected port."""
    off = pc - cxd.IMAGE_BASE
    lui, lw = struct.unpack_from("<II", raw, off - 4)
    reg = (lw >> 21) & 31
    check("LUI/LW pair", (lui >> 26, (lui >> 16) & 31, lw >> 26), (15, reg, 35))
    cpu = uc.Uc(uc.UC_ARCH_MIPS, uc.UC_MODE_MIPS32 | uc.UC_MODE_LITTLE_ENDIAN)
    page = off & ~4095
    cpu.mem_map(page, 4096, uc.UC_PROT_READ | uc.UC_PROT_EXEC)
    cpu.mem_write(page, raw[page:page + 4096])
    try:
        cpu.emu_start(pc - 4, pc + 4)
    except uc.UcError as error:
        address = cpu.reg_read(uc.mips_const.UC_MIPS_REG_ZERO + reg) + ((lw & 65535) ^ 32768) - 32768
        check("hook-free boundary", (error.errno, cpu.reg_read(uc.mips_const.UC_MIPS_REG_PC), address),
              (uc.UC_ERR_READ_UNMAPPED, pc, expected))
    else:
        raise Mismatch("the control unexpectedly mapped the port")


class Mbp(geo.Mbp):
    """IMG2 data queues and independent task entries with strict UCP reads."""

    def __init__(self, raw):
        super().__init__(raw)
        self.uc.mem_protect(0x52C000, 0x4000, uc.UC_PROT_READ)
        for pa, length in ((0x530000, 0x32000), (0x680000, 0x7000), (0x2000000, 4096)):
            self.uc.mem_protect(pa, length, self.rw)
        self.uc.mem_protect(0x75F000, 4096, uc.UC_PROT_READ)
        self.uc.mem_map(0x1E000000, 4096, uc.UC_PROT_WRITE)
        self.call(0x804E0424)
        self.call(0x8050D558)  # guest diagnostic ring freeze
        self.call(0x8050C5C0, end=0x8050C714, via=(0x8050C6A8, 0x8050C6F4))
        self.initialized = self.snapshot()

    def reg(self, i):
        return self.uc.reg_read(self.uc_gprs[i])

    def _hook_code(self, cpu, pc, size, data):
        if not self.path and self.stack is not None:
            cpu.reg_write(self.mc.UC_MIPS_REG_SP, self.stack)
        super()._hook_code(cpu, pc, size, data)

    def _exec_custom(self, insn):
        # A store has no result register. Give only this UCP write a destination
        # and discard it before the next instruction. Even a read immediately
        # following a write to the same port remains an unbound access.
        require(not self.state.ucp_regs, "readable UCP state")
        if not self.output or insn.mnemonic != "ucp_wr":
            return super()._exec_custom(insn)
        require(insn.imm in (1, 16, 17, 0x400), "unexpected UCP destination")
        self.state.ucp_regs[insn.imm] = self.reg(insn.rt)
        try:
            return super()._exec_custom(insn)
        finally:
            del self.state.ucp_regs[insn.imm]

    def read(self, address, length):
        return bytes(self.uc.mem_read(address & 0x1FFFFFFF, length))

    def snapshot(self):
        return tuple((p, self.read(p, 4096)) for p in sorted(self._dirty_pages)
                     if p not in (0x1FFF000, 0x2000000))

    def call(self, pc, *args, end=cxd.SENTINEL, stack=None, memory=None, extra=(),
             via=(), output=False, blocked=None):
        self.stack, self.output = stack, output
        self.end, self.remaining, self.path, self.exit_pc = end, 1, [], None
        inputs = (self.snapshot() if memory is None else memory) + extra
        done, _, state = self.run(pc, *args, max_steps=16000, ucp_strict=True, mem_writes=inputs)
        check("strict bus inputs", (state.exception, state.ucp_regs, state.ucp_reads, state.ucp_waits,
                                    state.ucp_fifo_ready_regs), (None, {}, [], [], frozenset()))
        if blocked:
            check("unavailable UCP", (self.path[-1], state.ucp_blocked_reg, done, self._stop_reason),
                  (*blocked, False, "UCP_BLOCKED"))
        else:
            check(f"IMG2 {pc:#x} boundary", (self.exit_pc, done, self._stop_reason), (end, end == cxd.SENTINEL, None))
        path = iter(self.path)
        for site in via:
            require(site in path, f"IMG2 missed {site:#x}")
        return state.ucp_writes

    def queue(self, queue, values):
        ctrl = 0x8053361C + 24 * (queue - 1)
        data = 0x80537B90 + 64 * (queue - 1)
        check(f"DTQ{queue}", self.read(ctrl + 8, 16), pack(data, data + 4 * len(values), 64, len(values)))
        check(f"DTQ{queue} words", self.read(data, 4 * len(values)), pack(*values))

    def dispatch(self, command, payload=b""):
        code, address = command
        check("pending command", (code, address, len(payload)),
              (0x100, 0x8075F240, 128) if payload else (0x81, 0, 0))
        self.call(0x804E0BE4, memory=self.initialized, end=0x804E0C38, via=(0x804E0C30,))
        self.call(0x804E1BA8, stack=self.reg(29), end=0x804E2C94, via=(0x804E2C80,))
        sp = self.reg(29)
        check("receiver frame", sp, 0x805334D8)
        # Separate decoder argument. The preceding run ends before reading
        # status. Only the two input words and their actual object are staged.
        extra = ((sp + 16, pack(*command)),) + (((address, payload),) if payload else ())
        self.call(0x804E1BC4, stack=sp, end=0x804E1C04, extra=extra, via=(0x8050B9C8,))
        self.call(0x804E0D48, end=0x804E0D5C)
        self.queue(1, [address] if payload else [])
        self.queue(5, [0x8200, address] if payload else [0x8205])
        return self.snapshot()

    def task(self, task, memory, **kwargs):
        record = self.read(0x8052FDF4 + 28 * (task - 1), 28)
        _, arg, entry, _, size, base, number = struct.unpack("<7I", record)
        check("MBP task number", number, task)
        return self.call(entry, arg, stack=base + size - 32, memory=memory, **kwargs)

    def pending(self):
        check("sender semaphore", word(self.read(0x805339C4, 4)), 0)
        check("unread MBP port", self.reg(9), 0xBE000000)
        return self.reg(16), self.reg(17)

    def startup(self):
        self.task(9, self.initialized, end=0x804E2DF0, via=(0x804E2DB8, 0x8050B528))
        return self.pending()

    def consume_init(self, command, payload):
        inputs = self.dispatch(command, payload)
        # The two consumers each start with the actual dispatcher output.
        for task, port in ((3, (0x804E6150, 17)), (4, (0x804E1AC8, 16))):
            self.task(task, inputs, blocked=port, via=(0x8050BB50,))
        writes = self.task(3, inputs, end=0x804E30C8, output=True, via=(0x804E5FF0, 0x804E613C))
        check("DTQ1 writes", writes, [(17, 0xFFF), (16, 0x10F), (1, 32)])
        check("DTQ1 argument", self.reg(16), command[1])
        self.call(0x804E1AD0, 12, output=True, blocked=(0x804E1AD0, 16))
        writes = self.task(4, inputs, end=0x804E2DF0, output=True,
                           via=(0x8050BB50, 0x8050BB50, 0x8050D8E4, 0x8050B708, 0x804E2DB8, 0x8050B528))
        check("DTQ5 writes", writes, [(16, 0)] * 9 + [(17, 0xFFF), (1, 32)]
              + [(16, v) for v in (16, 48, 112, 240, 0x8F0, 0x18F0, 0x19F0)] + [(0x400, 1)])
        self.queue(7, [0x8203])
        return self.pending()


STATUS = 0xBF072010
PENDING = (0x100, 0x8075F240)


class Receiver(opa.Receiver):
    """Preserve the pending task-21 object and inspect two distinct IRQ payloads."""

    def initialize_contract(self):
        super().initialize_contract()
        self.uc.mem_map(0x1F072000, 4096, uc.UC_PROT_WRITE)

    def _hook_code(self, cpu, pc, size, data):
        if pc == 0x80108B94:
            self.controller = self.reg(4)
        if pc == 0x800DC78C:
            self.status_fields = self.reg(6) & 0xFFFF, self.reg(7) & 255
        if pc == 0x800DC834:
            error, channel = self.status_fields
            check("response encoding", self.reg(16), 0x80000000 | channel << 16 | error)
        if pc == 0x80007174 and not self.path:
            # Arguments to the decoder slice, never a status read result.
            for index, field in zip((3, 2), self.irq_words, strict=True):
                cpu.reg_write(self.uc_gprs[index], field)
        super()._hook_code(cpu, pc, size, data)

    def unmapped_control(self, pc, offset):
        super().unmapped_control(pc, offset)
        if pc == opa.MBP_POLL:
            self.pending_pages = self._ram()
            self.command = self.poll_entry[1][:2]
            handle = self.u32(self.controller + 16)
            check("pending INIT", (self.command, self.dereference(handle), self.u32(handle + 8)),
                  (PENDING, PENDING[1], 128))
            self.payload = self.read(self.command[1], 128)
            check("pool allocation", struct.unpack_from("<4I", self.payload, 36),
                  (0x96000000, 0x141D800, 0x9741D800, 0x27E2800))
            check("base-relative operand", word(self.payload, 12), self.base + 0x75FD00)

    def classify(self, pair, tag):
        self.call(0x80004B24, end=0x80004B78)
        self.call(0x80007128, end=0x80007154, stack=self.reg(29))
        check("IRQ frame", (self.reg(29), self.reg(2)), (0x802ED43C, ip.VBB))
        self.irq_words = pair
        self.call(0x80007174, end=0x800072A8, stack=self.reg(29),
                  via=(0x80007328 if tag == 0x242 else 0x800075E4, 0x8011CC2C, 0x800072A4),
                  expected_io=[(0x800072A4, STATUS, True, 4)])
        self.call(0x80004C88, end=0x80004C9C)
        check("guest IRQ exit", self.u32(0x802EC910), 0)

    def startup_notice(self, clip, pair):
        self.boot(clip, clip.base, clip.base)
        self.call(0x800F456C)
        self.call(0x800F3394)
        check("task 9 pending", pair, (0x10000, 0))
        self.classify(pair, 0x4C0)
        check("boot queue", (self.count(21), self.count(22)), (0, 1))
        self.run_task(22, (0x8010B5E0, 0x8011B9E4), end=0x8010B5B8)
        check("boot relay", self.u32(self.u32(ip.MSG_BASE + 3 * 64 + 12)), 0x001604C0)
        self.run_task(3, (0x800DF42C, 0x800E6FA0, 0x800E7298), end=0x800E72D4,
                      expected_io=[(0x800E72C4, 0xBF048004, True, 1)])

    def early_notice(self, pair):
        self.restore_pages(self.pending_pages)
        check("task 4 pending", pair, (0, 0))
        check("pending driver state", (self.u32(self.controller), self.count(21)), (0, 1))
        self.classify(pair, 0x242)
        self.message(21, 0x242, 0, 1)
        # Keep the first INIT in place. The independent handler cannot accept
        # this input until the original send completes its own state change.
        self.call(0x80109608, self.controller, self.head(21) + 0x104, end=ip.ASSERT, via=(0x80109640,))
        check("early callback", (self.reg(31), self.reg(6), self.count(21), self.count(3)),
              (0x80109650, 0xAA, 2, 0))
        check("manager still pending", (self.u32(self.manager), self.u32(self.manager + 24)), (1, 0x1C0001))
        self.probe_last_write(4)

    def alternate_command(self):
        self.restore_pages(self.pending_pages)
        self.call(0x800AD9CC, expected_io=[(0x800AD9E0, 0xBF072000, True, 0x81),
                                           (0x800AD9F0, 0xBF072004, True, 0),
                                           (0x800AD9F8, STATUS, True, 1)])
        pair = struct.unpack("<2I", self.read(0xBF072000, 8))
        self.probe_last_write(1)
        return pair

    def probe_last_write(self, value):
        # Deliberately retain only the last guest write in this RAM control.
        # Nothing returns a ready bit. The port is write-only elsewhere.
        check("guest port before probe", self.u32(STATUS), value)
        self.uc.mem_protect(0x1F072000, 4096, uc.UC_PROT_READ)
        try:
            self.call(0x8010B1E4, *self.command, end=ip.ASSERT,
                      expected_io=[(0x8010B204, STATUS, False, value)] * 256)
            check("unavailable command port", (self.reg(31), self.reg(6)), (0x8010B270, 0x32))
        finally:
            self.uc.mem_protect(0x1F072000, 4096, uc.UC_PROT_WRITE)

    def native_channel(self, cold, index, start, picture, blocks):
        for packet in (start, picture.packet):
            self.restore_pages(cold)
            self.put(self.local(word(start, 12)), blocks)
            self.stage_picture(picture)
            self.receive(packet)  # includes the subsequent manager error
        self.restore_pages(cold)
        self.put(self.local(word(start, 12)), blocks)
        check("CREATE primary", self.read_slot(self.clip.create, geo.OPEN), 0)
        check("existing CREATE byte", self.read(geo.OPEN + 4, 1), bytes([index]))
        check("CREATE pools", self.call(0x800E09CC, self.manager, geo.OPEN), 0)
        check("channel mapping", self.call(0x800E1C68, index), index)
        self.channel = self.manager + 36 + index * 0x688
        check("CREATE distribution", self.advance(geo.OPEN, index), 0)
        self.pump(0x8340, 32, 0x80042594)
        check("START primary", self.read_slot(start, ip.START), 0)
        check("START distribution", self.advance(ip.START, index), 0)
        check("PICTURE", self.picture(picture, self.clip.geometry, control=True), 0)
        rx = self.reg(18)
        check("resolved RX", (self.read(rx + 0x3D, 1), self.u32(rx + 16)), (bytes([index]), picture.image))
        check("independent windows", (self.u32(self.manager), self.read(self.manager + 0x6A8, 1)),
              (1, bytes(1)))
        return {"source": hex(self.u32(rx + 16)), "grid": struct.unpack("<HH", self.read(self.reg(6) + 4, 4))}


def verify(av, kernel, v, m, recording):
    clip = recording.clip
    v.startup_notice(clip, m.startup())
    v.prepare(clip, cxd.IMAGE_BASE, 0x5A5A8000)
    control = v.payload
    cold = v.prepare(clip, clip.base, 0x5A5A8000)
    require(v.payload == opa.patch_word(control, 12, 0x8175FD00), "INIT object relocation")
    init_response = v.u32(ip.ACK)
    v.receive(clip.create)
    rejection = v.u32(ip.ACK)
    v.restore_pages(cold)
    # Independent negative input. Keep the same high fields as INIT while
    # obtaining a real low-half error from the PICTURE validator.
    pic = clip.pictures[0]
    v.stage_picture(pic)
    v.put(v.local(word(pic.packet, 16)), pic.image + 1)
    v.receive(pic.packet, 0x3901)
    misaligned = v.u32(ip.ACK + 4)
    v.restore_pages(cold)
    index = v.call(0x800DCBF0, v.manager, clip.create[5], via=(0x800DCDA0, 0x800DCDC0, 0x800DCE14))
    check("index and responses", (index, init_response, rejection, misaligned),
          (0, 0x80000000, 0x80FF2000, 0x80003901))
    model = Service(av, kernel, recording)
    check("response decoder", [model.decode(w) for w in (init_response, rejection, misaligned, 0)],
          [0, 255, 255, None])
    channels = [model.decode(w) for w in recording.replies]
    check("model channel fields", channels, [1, 2, 3, 4])
    check("P62 first channel", clip.start[4], channels[0])
    observed = model.commands(channels[0])
    require(observed == Service(av, kernel, recording, watched=False).commands(channels[0]),
            "model channel control")
    start, picture, blocks = Service(av, kernel, recording).commands(index)
    require((start, picture, blocks) == Service(av, kernel, recording, watched=False).commands(index),
            "native channel control")
    check("reused system slot", (start[11], start[28:]), (clip.create[11], clip.create[28:]))
    check("native OPA pair", (word(start, 12), word(picture.packet, 16)), (0x81E8EA00, 0x81E8FA00))
    check("native slots", (start[0], start[4], picture.packet[0], picture.packet[4]), (0, 0, 0, 0))
    v.early_notice(m.consume_init(v.command, v.payload))
    m.dispatch(v.alternate_command())
    report = v.native_channel(cold, index, start, picture, blocks)
    report.update({"native_index": index, "model_index": channels[0],
                   "native_p0": hex(word(picture.packet, 16)), "recorded_p0": hex(word(clip.pictures[0].packet, 16))})
    require(v.read(cxd.IMAGE_BASE, 0x19DD00) == v.raw[:0x19DD00], "IMG1 code and tables")
    lo, hi = cxd.IMG2_TEXT_RANGE
    require(m.read(lo, hi - lo) == m.raw[lo - cxd.IMAGE_BASE:hi - cxd.IMAGE_BASE], "IMG2 code")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dev", type=Path, default=ip.DEFAULT_DEV, help="stock ILCE-6400 v2.00 dev tree")
    parser.add_argument("--captures", type=Path, default=PROJECT_ROOT / "artifacts/analysis/vcdcodec-picture",
                        help="private archive with m64-hd, m64-30 and status")
    args = parser.parse_args()
    try:
        av, kernel, raw, recordings = ensure_ready(args.dev, args.captures)
        check("direct immediate sites", direct_sites(raw),
              [0x80007154, 0x800072A4, 0x800AD9E8, 0x8010B204, 0x8010B24C])
        for pc, port in ((0x804E2DF0, 0xBE000010), (0x804E30C8, 0xBE000050), (0x804E2C94, 0xBE000010),
                         (0x800E72D4, 0xBF048000), (0x80007154, STATUS)):
            unmapped_load(raw, pc, port)
        v, m = Receiver(raw), Mbp(raw)
        results = {name: verify(av, kernel, v, m, rec) for name, rec in recordings.items()}
    except (ValueError, KeyError, OSError, IndexError, struct.error, uc.UcError) as error:
        parser.error(str(error))
    print(json.dumps({"cases": results, "pending_command": [hex(i) for i in v.command],
                      "scope": "Independent ARM, IMG1 and IMG2 windows. No device completion."},
                     sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
