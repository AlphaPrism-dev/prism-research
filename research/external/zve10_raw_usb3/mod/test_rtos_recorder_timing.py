"""Replay the actual stock BL sites with and without the RTOS RAM probes."""
from pathlib import Path
from struct import pack
from tempfile import TemporaryDirectory

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
from unicorn.arm_const import (
    UC_ARM_REG_APSR, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0,
    UC_ARM_REG_R1, UC_ARM_REG_SP,
)

from analyze_rtos_recorder_timing import decode, summarize
from build_rtos_recorder_timing import AVCAM_BASE, FIRMWARE, TRACE_SIZE, build


def main():
    code_va, buffer_va = 0x64700000, 0x64701000
    with TemporaryDirectory() as tmp:
        code, manifest = build(Path(tmp), code_va, buffer_va)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x63000000, 0x1800000)
    cpu.mem_write(AVCAM_BASE, FIRMWARE.read_bytes())
    cpu.mem_write(code_va, code)
    cpu.mem_map(0xf2403000, 0x1000)
    stack, packet = 0x63030000, 0x63040000
    cpu.mem_write(packet, pack('<4I', 0x10060004, 51, 0xf000, 9) + bytes(668))
    ticks = 0xfffffff0
    sem_count = 0
    send_result = 0
    calls = []

    def clock(value):
        cpu.mem_write(0xf240310c, pack('<I', value & 0xffffffff))

    def stub(uc, pc, size, _):
        nonlocal ticks
        a = uc.reg_read(UC_ARM_REG_R0)
        b = uc.reg_read(UC_ARM_REG_R1)
        rc = 0
        if pc == 0x635df5dc:
            assert a == 0x50239
            uc.mem_write(b, pack('<I', sem_count))
        elif pc == 0x635df5f8:
            assert (a, b) == (0x50239, 0xffffffff)
            ticks += 120_000
        elif pc == 0x63d8c09e:
            assert (a, b) == (packet, 684)
            assert bytes(uc.mem_read(a, 16)) == pack('<4I', 0x10060004, 51, 0xf000, 9)
            rc = send_result
            ticks += 240_000
        else:
            return
        calls.append(pc)
        clock(ticks)
        uc.reg_write(UC_ARM_REG_R0, rc)
        uc.reg_write(UC_ARM_REG_PC, uc.reg_read(UC_ARM_REG_LR))

    cpu.hook_add(UC_HOOK_CODE, stub)

    def run(site, a, b):
        clock(ticks)
        for i in range(13):
            cpu.reg_write(UC_ARM_REG_R0+i, 100+i)
        cpu.reg_write(UC_ARM_REG_R0, a)
        cpu.reg_write(UC_ARM_REG_R1, b)
        cpu.reg_write(UC_ARM_REG_SP, stack)
        cpu.reg_write(UC_ARM_REG_APSR, 0x90000000)
        cpu.emu_start(site | 1, site+4, count=1500)
        assert cpu.reg_read(UC_ARM_REG_PC) == site+4
        return [cpu.reg_read(reg) for reg in (*range(UC_ARM_REG_R0, UC_ARM_REG_R0+13),
                                             UC_ARM_REG_SP, UC_ARM_REG_LR, UC_ARM_REG_APSR)]

    gate, _, publish = (int(patch['address'], 16) for patch in manifest['patches'])
    stock = [run(gate, 0, 0), run(publish, packet, 684)]
    stock_calls = calls.copy()
    calls.clear()
    ticks = 0xfffffff0
    for patch in manifest['patches']:
        address = int(patch['address'], 16)
        assert bytes(cpu.mem_read(address, 4)).hex() == patch['stock']
        cpu.mem_write(address, bytes.fromhex(patch['trace']))
        cpu.ctl_remove_cache(address, address+4)
    traced = [run(gate, 0, 0), run(publish, packet, 684)]
    # The real gate leaves LR pointing into its last OSAL call. The wrapper
    # returns with LR pointing to the caller, where LR is not live.
    assert traced[0][:-2] == stock[0][:-2] and traced[0][-1] == stock[0][-1]
    assert traced[1] == stock[1]
    assert calls == stock_calls

    sem_count = 1
    send_result = 2
    run(gate, 0, 0)
    assert run(publish, packet, 684)[0] == 2
    records, full = decode(cpu.mem_read(buffer_va, TRACE_SIZE))
    durations, published, failures, incomplete = summarize(records)
    assert not full and failures == 1 and not incomplete
    assert durations == {1: [(60.0, 0)], 5: [(60.0, 0), (0.0, 0)]}
    assert published == [(359984, 51, 9)]

    for _ in range(1024):
        run(publish, packet, 684)
    records, full = decode(cpu.mem_read(buffer_va, TRACE_SIZE))
    assert full and len(records) == 1024
    assert cpu.mem_read(buffer_va+TRACE_SIZE, 16) == bytes(16)
    print('Stock and traced call state matched. Checked blocking/ready waits, publication success/error, time wrap and buffer cap.')


if __name__ == '__main__':
    main()
