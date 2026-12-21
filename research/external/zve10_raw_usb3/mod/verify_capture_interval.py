"""Exercise the 2.03 CaptureManager interval gate offline with modeled OSAL calls."""
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack

from unicorn import Uc, UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0
from unicorn.arm_const import UC_ARM_REG_R1, UC_ARM_REG_SP


def main():
    firmware = Path('.local/dumps/av-cam.bin').read_bytes()
    assert sha256(firmware).hexdigest() == (
        'bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa'
    )
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(0x63000000, 0x2000000)
    cpu.mem_write(0x635c6000, firmware)
    state = 0x63010000
    stack = 0x63030000
    stop = 0x63040000
    cpu.mem_write(0x6463fb30, pack('<I', state))
    calls = []
    semaphore_count = 0

    def osal(machine, pc, size, _):
        if pc not in (0x635df5dc, 0x635df5f8, 0x635df614):
            return
        sem = machine.reg_read(UC_ARM_REG_R0)
        arg = machine.reg_read(UC_ARM_REG_R1)
        assert sem == 0x50239
        if pc == 0x635df5dc:
            machine.mem_write(arg, pack('<I', semaphore_count))
        else:
            calls.append((pc, arg) if pc == 0x635df5f8 else (pc,))
        machine.reg_write(UC_ARM_REG_R0, 0)
        machine.reg_write(UC_ARM_REG_PC, machine.reg_read(UC_ARM_REG_LR))

    def run(address, r0=0, r1=0):
        for reg, val in ((UC_ARM_REG_SP, stack), (UC_ARM_REG_LR, stop + 1),
                         (UC_ARM_REG_R0, r0), (UC_ARM_REG_R1, r1)):
            cpu.reg_write(reg, val)
        cpu.emu_start(address | 1, stop, count=200)
        assert cpu.reg_read(UC_ARM_REG_PC) == stop
        return cpu.reg_read(UC_ARM_REG_R0)

    cpu.hook_add(UC_HOOK_CODE, osal)
    for mode in range(64):
        for count in (0, 1, 2, 11):
            enabled = mode in (5, 19, 26, 31, 32, 33) or (mode == 1 and count == 0)
            assert run(0x63d79aaa, mode, count) == enabled

    for interval in (91, 132, 200):
        run(0x638dd988, interval, 1)
        assert unpack('<II', cpu.mem_read(state + 12, 8)) == (1, interval)
        assert cpu.mem_read(state + 20, 1) == b'\x01'

    run(0x638dd7dc)
    assert calls.pop() == (0x635df5f8, 0xffffffff)
    semaphore_count = 1
    run(0x638dd7dc)
    assert not calls

    for flags, expected_signal in ((b'\x01\x00', False), (b'\x01\x01', True)):
        cpu.mem_write(state + 4, flags)
        cpu.mem_write(state + 8, pack('<II', 0, 2))
        run(0x638dd644)
        assert not calls
        run(0x638dd644)
        assert calls == ([(0x635df614,)] if expected_signal else [])
        calls.clear()

    print('Capture interval selector, configured period, semaphore wait, and release gate passed')


if __name__ == '__main__':
    main()
