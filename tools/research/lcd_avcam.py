"""Replay the two LCD request packets with the Python Unicorn harness from E0769/E0772."""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from struct import pack, unpack_from

import unicorn as uc
from unicorn import arm_const as arm

from tools.research.verify_avcam_setting_functions import BASE, LOGGER, SETTINGS, SHA, TABLE

POLICY = 0x63F8683E
DISPATCH, LOOKUP, POST, FLAG = 0x63BE0CD4, 0x63BDB174, 0x63BE06E0, 0x637B16C0
CONTROL, TASK, EVENT = 0x643334E8, 0x64408588, 0x6448703C
MESSAGE, STACK, RETURN = 0x10000000, 0x10001000, 0x10002000
TASK_ID = 0x131313


@dataclass(frozen=True)
class Setting:
    index: int
    handler: int
    checker: int
    flag: int
    target: int
    diagnostic: int
    label: int


RESOLUTION, RATE = 0x4033, 0x40E1
ROWS = {
    RESOLUTION: Setting(33, 0x63BDE580, 0x63BD70A4, 1, 0x64407CEC, 0x63F7DDA5, 0x63F85AE4),
    RATE: Setting(198, 0x63BDC3F0, 0x63BD9E04, 0, 0x64407CFC, 0x63F81B2F, 0x63F859B1),
}


def checked_packet(packet: bytes) -> tuple[int, Setting]:
    if len(packet) != 9 or packet[:2] != b'\x05\x00' or packet[8] > 1:
        raise ValueError('Expected a nine-byte panel request with a binary setting')
    command, = unpack_from('<H', packet, 2)
    if command not in ROWS:
        raise ValueError(f'Undeclared panel command {command:#x}')
    return command, ROWS[command]


class PanelDispatcher:
    """A fresh guest per packet. The sender and this local receiver have no shared memory."""

    def __init__(self, data: bytes):
        if len(data) != 16_674_456 or sha256(data).hexdigest() != SHA:
            raise ValueError('Expected the ILCE-6400 2.00 updater av-cam.bin')
        self.image = data
        for command, row in ROWS.items():
            entry = TABLE - BASE + 16 * row.index
            policy = POLICY - BASE + 6 * (command - 0x4000)
            if (unpack_from('<4I', data, entry) != (command, row.handler | 1, row.flag, row.checker | 1)
                    or unpack_from('<IBB', data, policy) != (command, 1, 0)):
                raise ValueError(f'Unexpected table or policy for {command:#x}')

    def run(self, packet: bytes, *, mismatch: bool = False) -> dict:
        command, row = checked_packet(packet)
        record = TABLE + row.index * 16
        policy = POLICY + (command - 0x4000) * 6
        executable = ((DISPATCH, DISPATCH + 0xFC), (LOOKUP, LOOKUP + 0x2C),
                      (POST, POST + 0x20), (FLAG, FLAG + 10), (SETTINGS, SETTINGS + 6),
                      (row.handler, row.handler + 0x2A), (row.checker, row.checker + 0x2A))
        literals = ((DISPATCH + 0xFC, DISPATCH + 0x124), (LOOKUP + 0x2C, LOOKUP + 0x34),
                    (POST + 0x20, POST + 0x30), (FLAG + 12, FLAG + 16),
                    (SETTINGS + 8, SETTINGS + 12), (row.handler + 0x2C, row.handler + 0x3C),
                    (row.checker + 0x2C, row.checker + 0x34), (policy, policy + 6),
                    (0x645A2630, 0x645A2634), (0x645A6BE0, 0x645A6BE4))
        reads = (*literals, (TABLE, TABLE + 285 * 16), (MESSAGE, MESSAGE + 9),
                 (CONTROL + 0x32, CONTROL + 0x33), (CONTROL + 0xE0, CONTROL + 0xE1),
                 (TASK, TASK + 4), (row.target, row.target + 4))
        vm = uc.Uc(uc.UC_ARCH_ARM, uc.UC_MODE_THUMB)
        read, write, execute = uc.UC_PROT_READ, uc.UC_PROT_WRITE, uc.UC_PROT_EXEC
        pages = {}

        def map_span(lo, hi, prot, *, source=False):
            for page in range(lo & ~4095, hi, 4096):
                if page in pages:
                    if pages[page] & prot != prot:
                        raise ValueError(f'Conflicting panel page permissions at {page:#x}')
                    continue
                pages[page] = prot
                vm.mem_map(page, 4096, prot)
                if source:
                    vm.mem_write(page, self.image[page - BASE:page - BASE + 4096])

        for lo, hi in executable:
            map_span(lo, hi, read | execute, source=True)
        for lo, hi in literals:
            map_span(lo, hi, read, source=True)
        map_span(TABLE, TABLE + 285 * 16, read | write, source=True)
        map_span(MESSAGE, MESSAGE + 9, read)
        for address in (STACK, CONTROL, TASK, EVENT, row.target):
            map_span(address, address + 1, read | write)
        vm.mem_write(MESSAGE, packet)
        vm.mem_write(CONTROL + 0xE0, b'\x01')
        vm.mem_write(record + 9, bytes([mismatch]))
        old = packet[8] | 0x100
        vm.mem_write(row.target, pack('<I', old))
        for reg, value in ((arm.UC_ARM_REG_R0, MESSAGE), (arm.UC_ARM_REG_R1, TASK_ID),
                           (arm.UC_ARM_REG_SP, STACK + 0x800), (arm.UC_ARM_REG_LR, RETURN | 1)):
            vm.reg_write(reg, value)

        writes = [(TASK, 4, TASK_ID)]
        calls = [row.checker]
        if not mismatch:
            calls += [row.handler, POST]
            writes += [(row.target, 4, packet[8]), (record + 9, 1, 0)]
            if not row.flag:
                calls.append(FLAG)
                writes.append((EVENT, 1, 1))
        seen, stores = [], []

        def registers():
            return [vm.reg_read(r) for r in (arm.UC_ARM_REG_R0, arm.UC_ARM_REG_R1,
                                             arm.UC_ARM_REG_R2, arm.UC_ARM_REG_R3)]

        def fail(reason):
            pc = vm.reg_read(arm.UC_ARM_REG_PC)
            raise ValueError(f'av-cam PC={pc:#x}, r0-r3={registers()}: {reason}')

        def instruction(_cpu, pc, width, _user):
            if not any(lo <= pc and pc + width <= hi for lo, hi in executable):
                fail('undeclared instruction')
            if pc in (row.checker, row.handler, POST, FLAG):
                seen.append(pc)
                if seen != calls[:len(seen)]:
                    fail('callback order')
                if pc == row.checker and registers()[:2] != [MESSAGE, int(mismatch)]:
                    fail('checker arguments')
                if pc == row.handler and registers()[0] != MESSAGE:
                    fail('setter argument')

        def access(_cpu, kind, address, size, value, _user):
            if STACK <= address and address + size <= STACK + 4096:
                return
            if kind == uc.UC_MEM_READ and any(lo <= address and address + size <= hi for lo, hi in reads):
                return
            if kind == uc.UC_MEM_WRITE:
                stores.append((address, size, value))
                if stores == writes[:len(stores)]:
                    return
            fail(f'undeclared memory operation {kind} at {address:#x}/{size}')

        vm.hook_add(uc.UC_HOOK_CODE, instruction)
        vm.hook_add(uc.UC_HOOK_MEM_READ | uc.UC_HOOK_MEM_WRITE, access)
        end = LOGGER if mismatch else RETURN
        try:
            vm.emu_start(DISPATCH | 1, end, count=3600)
        except uc.UcError as error:
            fail(str(error))
        if vm.reg_read(arm.UC_ARM_REG_PC) != end or seen != calls or stores != writes:
            fail('instruction limit or incomplete effects')
        if mismatch:
            if registers() != [row.diagnostic, row.label, old, packet[8]]:
                fail('mismatch diagnostic operands')
        elif registers()[0] != 1 or vm.reg_read(arm.UC_ARM_REG_SP) != STACK + 0x800:
            fail('dispatcher return')
        if (vm.mem_read(row.target, 4) != pack('<I', old if mismatch else packet[8])
                or vm.mem_read(MESSAGE, 9) != packet):
            fail('setting or message readback')
        return {'command': command, 'callbacks': seen, 'stores': stores, 'stop': end}
