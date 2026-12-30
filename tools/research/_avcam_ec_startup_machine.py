"""Additional QEMU observations and bounded startup calls for the Python Unicorn harness."""
from __future__ import annotations

import unicorn as uc
from unicorn import arm_const as arm

from tools.research import _avcam_ec_events as e, _avcam_ec_next_frame as nxt
from tools.research._avcam_ec_kernel import DATA, FRAME, GOT, TIMER, VECTOR, check, stock
from tools.research._avcam_ec_next_machine import NextMachine, NextPorts
from tools.research._avcam_ec_startup_log import Delivery, REPLY_BANKS, SEQ, SYNC_BANKS

# These are page numbers in the restored data. The two reply buffers span
# three pages together. The AF parameter page opens only on an actual delivery.
PAGES = (
    0x64314, 0x64315, 0x64316, 0x64352, 0x6435A, 0x643AE, 0x643AF, 0x643B0, 0x643B1, 0x643B3,
    0x643B5, 0x643B6, 0x643CD, 0x643CE, 0x643D1, 0x64417, 0x6448A, 0x64499, 0x64539, 0x64565,
)
SYNC_BASE, SYNC_END = 0x7679AED8, 0x7679AFDC
FLAG17 = 0x64506978
SYNC_ACCESSES = "a2a31d0938138e5e0a976b19a94c5e5cc54fc6988debed1796aed4a068757851"
READ_ZERO = {
    0x63B30718: 0xF3031090, 0x63B3071C: 0xF3031094,
    0x63CC52A6: 0xF3015600, 0x63CC52B6: 0xF3015604,
}
WRITES = {
    (0x63B30732, 0xF30317FC): (0x10001,),
    (0x63B30C74, 0xF30317F8): (0, 4), (0x63B30C98, 0xF30317F4): (0, 4),
    (0x63B2DFC8, 0xF30317E0): (0x643B2C18,),
    **{(0x63CC52C6 + 12 * i, 0xF3015610 + 4 * i): allowed for i, allowed in enumerate((
        (1,), (0,), (0,), (0,), (0,), (32,), (312,), (0x6F, 0x9C), (0x507,), (0x1CB, 0x284),
    ))},
}


class StartupPorts(NextPorts):
    def transfer(self, pc, address, size, value):
        if size == 4 and value is None and READ_ZERO.get(pc) == address:
            self.events.append((pc, "R", address, size, 0))
            return 0
        if size == 4 and value in WRITES.get((pc, address), ()):
            self.events.append((pc, "W", address, size, value))
            return
        return super().transfer(pc, address, size, value)


def bank_pending(current, selector):
    check(current in REPLY_BANKS and selector in (0, 1), True, "image response banks")
    return current == REPLY_BANKS[selector]


def flag_pattern(original, paused):
    """Keep the original mask only when the entire definition and empty list agree."""
    check((len(original), len(paused)), (32, 32), "flag 17 record size")
    check(original[:16] + original[20:] == paused[:16] + paused[20:], True, "flag 17 definition or wait list")
    check(int.from_bytes(paused[:4], "little"), 17, "report flag ID")
    check(paused[20:28], (FLAG17 + 20).to_bytes(4, "little") * 2, "flag 17 list head")
    return paused[16:20]


class Startup(NextMachine):
    port_type = StartupPorts

    def __init__(self, dev, image, cut):
        self.copying = False
        self.sync_accesses = []
        super().__init__(dev, image, cut)
        self.early = cut.phase == "callback"
        offset = FLAG17 - DATA
        pattern = flag_pattern(self.kernel.read(FLAG17, 32), cut.data[offset:offset + 32])
        self.vm.mem_write(FLAG17 + 16, pattern)
        for page in PAGES:
            self.vm.mem_protect(page << 12, 4096, stock.RW)
        if self.early:
            check(len(cut.sync), SYNC_END - SYNC_BASE, "two IDT records")
            page = SYNC_BASE & ~4095
            self.vm.mem_protect(page, 4096, stock.RW)
            self.vm.mem_write(SYNC_BASE, cut.sync)
            self.hook(uc.UC_HOOK_MEM_WRITE, self._external, page, page + 4095)

    def _edge(self, vm, op, address, size, value, data):
        # A separate byte below the GOT on its first page.
        pc = vm.reg_read(arm.UC_ARM_REG_PC)
        if (address, size) == (0x645A20C4, 1) and (pc, value) in (
                (0x63ACE384, 1), (0x63ACE38C, 0), (0x63ACE398, 0)):
            return
        super()._edge(vm, op, address, size, value, data)

    def _external(self, vm, op, address, size, value, data):
        pc = vm.reg_read(arm.UC_ARM_REG_PC)
        if self.copying and 0x63B306FC <= pc < 0x63B30D9C and SYNC_BASE <= address < address + size <= SYNC_END:
            self.sync_accesses.append((hex(pc), op, hex(address), size))
        elif op == uc.UC_MEM_WRITE:
            self.failure = f"Unsupported statistics write at {pc:#x}, {address:#x}/{size}"
            vm.emu_stop()
        else:
            super()._external(vm, op, address, size, value, data)

    def deliver(self, command: Delivery):
        """One external 0x402a input. The original dispatcher owns every setting store."""
        address = command.address
        page = address & ~4095
        check((page, address <= page + 4086, len(command.packet)), (0x6888E000, True, 10), "AF input")
        check((command.packet[:4], command.packet[5:]), (b"\x05\x00\x2a\x40", b"\x00\x00\x80\x00\x00"),
              "only the captured AF command is accepted")
        check((self.word(0x64408170), self.word(0x644080C4), self.word(0x6453964C)), (4, 4, 1), "AF state")
        self.vm.mem_map(page, 4096, uc.UC_PROT_READ)
        self.vm.mem_write(page, b"\xA7" * 4096)
        self.vm.mem_write(address, command.packet)
        self.vm.mem_protect(0x64408000, 4096, stock.RW)

        def packet(vm, _op, pos, size, _value, _data):
            if not address <= pos < pos + size <= address + 10:
                self.failure = f"Read past AF input at {vm.reg_read(arm.UC_ARM_REG_PC):#x}, {pos:#x}/{size}"
                vm.emu_stop()

        self.hook(uc.UC_HOOK_MEM_READ, packet, page, page + 4095)
        outcome = self.run(0x63BE0CD4, address, 0x20002)
        nxt.check_calls(self, {0x63BD7570: 1, 0x63BDF9A4: 1, 0x63D10184: 1,
                               0x63BDF9E0: 1, 0x638EA4CC: 0})
        check((outcome["r0"], self.word(0x64408588), self.word(0x64408170), self.word(0x644080C4),
               self.word(0x64408178), self.word(0x64407E4A, 1)), (1, 0x20002, 0, 0, 0, 0), "AF dispatch")

    def segment(self, pc, end, registers, *, locals_size=0):
        """Interior Thumb window with explicit live-in registers and a required exit."""
        self.ports.begin_window()
        inputs = {arm.UC_ARM_REG_R0 + i: v for i, v in registers.items()}
        if locals_size:
            inputs[arm.UC_ARM_REG_SP] = stock.SP - locals_size
        result = self.kernel.execute(pc | 1, registers=inputs, bracket=(end, "startup edge"),
                                     expected_stop="startup edge", budget=15000)
        if self.failure or self.ports.failure:
            raise ValueError(f"{pc:#x} {registers}: {self.failure or self.ports.failure}")
        if locals_size:
            check(self.vm.reg_read(arm.UC_ARM_REG_SP), stock.SP - locals_size, "report segment stack pointer")
        self.windows.append((pc, result["instructions"]))

    def ticks(self, pair):
        """Run the slot 1 prefixes through rearm, stopping before the next task sends."""
        for count in pair:
            delay = 4170 * count
            tick = (self.tick + delay) & 0xFFFFFFFF
            check((self.word(TIMER + 32), self.word(TIMER + 44)), (tick, 0x63925481), "phase stamp")
            self.at(delay)
            self.run(0x63925480, tick, end=0x63925598)
            check(self.word(nxt.TICK_COUNT), count, "slot 1 progression")
            nxt.check_calls(self, {e.SEND: 0})

    def sync_record(self):
        self.at(17500)
        self.copying = True
        try:
            self.run(0x63B306FC)
        finally:
            self.copying = False
        check((len(self.sync_accesses), nxt.digest(self.sync_accesses)), (84, SYNC_ACCESSES),
              "ordered statistics page accesses")
        nxt.check_calls(self, {0x63B30BD0: 1, 0x63B30C12: 1, 0x63B30C74: 1, 0x63B30C98: 1})
        index = self.word(0x643D02F0)
        check((index in (0, 1), self.word(0x643D088C)), (True, index), "sync result publication")
        status = self.word(SYNC_BANKS[index] + 0x50)
        check((self.word(0x7679AF20), self.word(0x7679AFA0)), (status, status), "sync status mirrors")

    def prepare(self, command, *, omit=None):
        if omit not in (None, "sync", "af", "report", "rotate", "slot4"):
            raise ValueError("Unrecognized startup omission")
        prior = (0, 0, 0)
        rotated = False
        check(self.word(nxt.TICK_COUNT), 0 if self.early else 6, "startup phase")
        check(self.word(TIMER + 16), e.POST if self.early else e.NORMAL, "startup timer")
        current = self.word(VECTOR + 0x40)
        if self.early and bank_pending(current, self.word(0x644997D9, 1)) and omit != "rotate":
            # Restart a pending publisher, leaving the following notification out.
            self.run(0x63ACE524, end=0x63ACE556, limit=200000)
            nxt.check_calls(self, {0x63ACE244: 1, 0x63ACE554: 1})
            check(bank_pending(current, self.word(0x644997D9, 1)), False, "reply buffer rotation")
            rotated = True
        if command is not None and omit != "af":
            self.deliver(command)
        if self.early:
            prior = (0, nxt.high_speed(self, 2), 1)
            nxt.post(self, 1)
            self.ticks((3, 4))
            self.at(17000)
            self.segment(0x63925B5C, 0x63925B84, {})
            self.segment(0x63925C7C, 0x63925CA2, {})
            self.segment(0x63925D34, 0x63925D46, {})
            if omit != "sync":
                self.sync_record()
            nxt.producer(self)
            self.ticks((5, 6))
        self.at(25300)
        check(self.word(FRAME + 0x3270, 1), 1, "late phase latch")
        pattern = self.word(FLAG17 + 16)
        self.segment(0x639263B2, 0x639263E6, {7: FRAME}, locals_size=0x200)
        nxt.check_calls(self, {0x635DCF88: 1, 0x639263D0: int(not (pattern & 2))})
        check(self.word(stock.SP - 0x200 + 0x98), pattern, "original flag 17 reference")
        # HS_Main's last-phase call gathers slot 4 before the report loop.
        if omit != "slot4":
            settings = self.word(GOT + 0x5CD8)
            check(settings, 0x6442EC68, "HS settings")
            self.segment(0x63926AAE, 0x63926ADA, {5: GOT, 6: settings})
            nxt.check_calls(self, {0x63D3FBA8: 1, 0x63921AB0: 1})
        cursor = self.word(SEQ + 20)
        if omit != "report":
            self.segment(0x63926ADA, 0x63926C78, {5: GOT})
            nxt.check_calls(self, {0x638E8444: 1, 0x63926B68: 1})
        return prior, dict(rotated=rotated, flag17=pattern, cursor=(cursor, self.word(SEQ + 20)),
                           slot2=self.word(SEQ + 0x1C, 2), slot3=self.word(SEQ + 0x38, 2),
                           slot4=self.word(SEQ + 0x3A, 2), af=self.word(0x64408170))
