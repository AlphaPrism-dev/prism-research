# /// script
# dependencies = ["unicorn==2.1.4"]
# ///
"""Replay ZV-E10 2.03 Thumb routines offline. No USB or physical MMIO."""
import argparse
import csv
import hashlib
import subprocess
from tempfile import TemporaryDirectory
from itertools import product
from pathlib import Path
from struct import pack, pack_into
from random import Random
from stage1_windows import DEFAULTS, LOAD_ORDER, window_writes
from stage1_registers import PACK, RAW, RMW, READ, PAIR14
from stage1_registers import EXP_TABLE, coefficient_3400

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_HOOK_MEM_WRITE
from unicorn.arm_const import (
    UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP, UC_ARM_REG_R0,
    UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3,
)

BASE = 0x635C6000
DIGEST = "bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa"
CAM, MIF = 0xF3000000, 0xF3120000
OBJ, SP, STOP = 0x100000, 0x102000, 0x103000


def runner_traces():
    """Compile just the profile writer with a host-side recording w32."""
    source = Path(__file__).with_name("senser_bayer_runner.c").read_text(encoding="utf8")
    start = source.index("static const uint32_t s1t_profiles")
    end = source.index("static int s1_preview_count(", start)
    program = r"""
#include <stdint.h>
#include <stdio.h>
static void w32(uint32_t addr, uint32_t value) {
    printf("%x %x\n", addr, value);
}
""" + source[start:end] + r"""
int main(void) {
    for (unsigned i = 0; i < 10; ++i) {
        uint32_t levels[] = {0x1230000, 0x4560000, 0x7890000};
        if (i == 3) levels[1] |= 0x50;
        s1t_ordered(i, s1t_profiles[i], levels);
        puts("-");
    }
}
"""
    with TemporaryDirectory() as directory:
        exe = Path(directory) / "trace.exe"
        subprocess.run(["gcc", "-x", "c", "-", "-o", exe], text=True, input=program, check=True)
        output = subprocess.check_output([exe], text=True)
    return [[(int(a, 16), 4, int(v, 16)) for a, v in
             (line.split() for line in chunk.splitlines())] for chunk in output.split("-\n")[:-1]]


def verify(blob, captures=None, check_runner=False):
    if hashlib.sha256(blob).hexdigest() != DIGEST:
        raise ValueError("Expected ZV-E10 2.03 av-cam.bin SHA-256 " + DIGEST)
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(BASE, (len(blob) + 4095) & ~4095)
    cpu.mem_write(BASE, blob)
    cpu.mem_map(OBJ, 0x4000)
    writes = []
    for block in (CAM, MIF):
        size = 0x16000 if block == CAM else 4096
        cpu.mem_map(block, size)
        cpu.hook_add(UC_HOOK_MEM_WRITE,
                     lambda uc, op, addr, size, val, data: writes.append((addr, size, val)),
                     begin=block, end=block + size - 1)

    def reset(block):
        cpu.mem_write(OBJ, bytes(0x200))
        cpu.mem_write(OBJ + 4, pack("<I", block))
        cpu.mem_write(block, bytes(4096))

    def run(pc, expected, args=(), obj=OBJ):
        writes.clear()
        cpu.reg_write(UC_ARM_REG_SP, SP)
        cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
        cpu.reg_write(UC_ARM_REG_R0, obj)
        if len(args) > 3:
            cpu.mem_write(SP, pack("<" + "I" * (len(args) - 3), *args[3:]))
        for reg, value in zip((UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3), args):
            cpu.reg_write(reg, value)
        cpu.emu_start(pc | 1, STOP, count=2048)
        if cpu.reg_read(UC_ARM_REG_PC) != STOP or cpu.reg_read(UC_ARM_REG_SP) != SP:
            raise RuntimeError(f"{pc:#x} failed to return cleanly")
        if expected is not None and writes != [(addr, 4, value) for addr, value in expected]:
            raise ValueError(f"{pc:#x}: got {writes}, expected {expected}")

    # Exercise each input bit, including overflow and holes in whole-word packers.
    prefix = 0x63D00000
    patterns = [0, 0xffffffff, 0xa55ac33c] + [1 << n for n in range(32)]
    for pc, (off, shifts) in {**PACK, **{k: (v, (0,)) for k, v in RAW.items()}}.items():
        for index in range(len(shifts)):
            for value in patterns:
                args = [0] * len(shifts)
                args[index] = value
                run(prefix + pc, [(CAM + off, (value << shifts[index]) & 0xffffffff)], args, CAM)
        mixed = [0x12345678 + i for i in range(len(shifts))]
        word = sum(v << s for v, s in zip(mixed, shifts)) & 0xffffffff
        run(prefix + pc, [(CAM + off, word)], mixed, CAM)

    for pc, (off, shift, width) in RMW.items():
        mask = ((1 << width) - 1) << shift
        for old in patterns[:3]:
            for value in patterns:
                cpu.mem_write(CAM + off, pack("<I", old))
                expected = (old & ~mask) | ((value << shift) & mask)
                run(prefix + pc, [(CAM + off, expected)], [value], CAM)

    for pc, (off, shift, width) in READ.items():
        for value in patterns:
            cpu.mem_write(CAM + off, pack("<I", value))
            run(prefix + pc, [], obj=CAM)
            if cpu.reg_read(UC_ARM_REG_R0) != (value >> shift) & ((1 << width) - 1):
                raise ValueError(f"read mismatch at {pc:#x} for {value:#x}")
    for pc, off in PAIR14.items():
        for value in patterns:
            cpu.mem_write(CAM + off, pack("<I", value))
            cpu.mem_write(OBJ, bytes([0xff]) * 8)
            run(prefix + pc, [], [OBJ, OBJ + 4], CAM)
            if cpu.mem_read(OBJ, 8) != pack("<II", value & 0x3fff, (value >> 16) & 0x3fff):
                raise ValueError(f"pair mismatch at {pc:#x} for {value:#x}")
    print(f"ISP0 leaves passed: {len(PACK)} pack, {len(RAW)} raw, {len(RMW)} RMW, "
          f"{len(READ)} scalar read, {len(PAIR14)} pair read")

    reset(CAM)
    run(0x63D0C78E, [(CAM + off, v) for off, v in DEFAULTS])
    rng = Random(0xc938)
    for case in range(1024):
        reset(CAM)
        state, cfg, sensor = bytearray(0x180), bytearray(0x660), bytearray(0x50)
        pack_into("<I", state, 4, CAM)
        for i, off in enumerate(LOAD_ORDER):
            value = {0x428: 0x00010002, 0x42c: 0x01f80489}.get(off)
            if value is None:
                value = rng.getrandbits(32) & 0xc000c000
                value |= (rng.randrange(32, 200) << 16) + rng.randrange(32, 400)
                if off in (0x434, 0x43c, 0x444, 0x44c, 0x45c):
                    value += (256 << 16) + 600
            pack_into("<I", cfg, 0x88 + 4*i, value)
        for off in (0x588, 0x590, 0x598, 0x608):
            pack_into("<I", cfg, off, rng.randrange(256))
        pack_into("<I", cfg, 0x640, case & 1)
        sensor[0x44], sensor[0x48] = (case >> 1) & 1, (case >> 9) & 1
        state[0x15c], state[0x15d] = (case >> 2) & 1, (case >> 3) & 1
        state[0x150] = (case >> 4) & 1
        pack_into("<iiII", state, 0xd4, rng.randint(-800, 800), rng.randint(-600, 600),
                  rng.randrange(2400), rng.randrange(1300))
        for off, bit in ((0x148, 5), (0x154, 6)):
            if case & (1 << bit):
                pack_into("<ii", state, off, rng.randint(-400, 400), rng.randint(-900, 900))
        for off in (0x160, 0x164):
            pack_into("<I", state, off, rng.choice([0, 1, 28, 500]))
        pack_into("<I", state, 0x16c, 0xff if case & 128 else 3)
        status = rng.choice([1, 0x10000, 0x80000000]) if case & 256 else 0
        cpu.mem_write(CAM + 0x410, pack("<I", status))
        cpu.mem_write(OBJ, bytes(state))
        cpu.mem_write(OBJ + 0x200, bytes(cfg))
        cpu.mem_write(OBJ + 0x900, bytes(sensor))
        expected = window_writes(state, cfg, sensor, status)
        run(0x63D0C938, [(CAM + off, v) for off, v in expected], (OBJ + 0x200, OBJ + 0x900))
        if any(cpu.mem_read(OBJ + 0x148, 9)) or any(cpu.mem_read(OBJ + 0x154, 8)):
            raise ValueError(f"case {case}: pending window request retained")
    print(f"CamHead defaults ({len(DEFAULTS)} writes) and 1024 window traces passed")

    reset(CAM)
    run(0x63D0C068, [(CAM + off, val) for off, val in
                     [(8, 64), (0, 64), (0x100, 0x1d5), (0x400, 1), (0x90, 0)]])
    # Skip OS lock/unlock in the emulator only. Restore both entry points.
    for addr in (0x635df208, 0x635df224):
        cpu.mem_write(addr, b"\x70\x47")  # bx lr
    for old, force, new in product(range(2), repeat=3):
        reset(CAM)
        cpu.mem_write(OBJ + 0x16a, bytes([old]))
        value = 0x7fbc if force else 0x68b4 | (old << 12)
        run(0x63d0c0b6, [(CAM + 0x1c0, value)], (force,))
        run(0x63d0c120, [] if force else [(CAM + 0x1c0, 0x68b4 | (new << 12))], (new,))
        if cpu.mem_read(OBJ + 0x169, 2) != bytes([1 - force, new]):
            raise ValueError("unexpected bypass state")
        run(0x63d0c0b6, [(CAM + 0x1c0, 0x68b4 | (new << 12))], (0,))
    for addr in (0x635df208, 0x635df224):
        cpu.mem_write(addr, blob[addr-BASE:addr-BASE+2])
        cpu.ctl_remove_cache(addr, addr + 2)
    print("CamHead initialization and 8 bypass transitions passed")

    # CamHead uses two disjoint uint16_t tables in the 3000 bank.
    for seed in (0, 1, 0x3ff, 0x400, 0x3fff, 0x4000, 0xffff):
        for pc, offsets in (
            (0x63d15876, (0x3000, 0x3004, 0x3008, 0x300c, 0x3020)),
            (0x63d158ba, (0x3010, 0x3014, 0x3018, 0x301c, 0x3024, 0x3028, 0x302c)),
        ):
            reset(CAM)
            values = [(seed + 0x125*i) & 0xffff for i in range(len(offsets))]
            cpu.mem_write(OBJ + 0x200, pack(f"<{len(values)}H", *values))
            run(pc, [(CAM + off, val) for off, val in zip(offsets, values)], (OBJ + 0x200,))
            if pc == 0x63d158ba:
                cpu.mem_write(OBJ + 0x200, bytes(14))
                run(0x63d15916, [], (OBJ + 0x200,))
                masked = [v & (0x3fff if i < 4 else 0x3ff) for i, v in enumerate(values)]
                if cpu.mem_read(OBJ + 0x200, 14) != pack("<7H", *masked):
                    raise ValueError("CamHead coefficient readback mismatch")
    print("CamHead coefficient table writes and masked readback passed")
    if cpu.mem_read(0x6462626c, 1024) != pack("<512H", *EXP_TABLE):
        raise ValueError("fractional power table mismatch")
    reset(CAM)
    for code in range(65536):
        value = coefficient_3400(code)
        flag = code & 1
        cpu.mem_write(CAM + 0x3418, pack("<I", 0xf2))
        expected = [(CAM + 0x3400 + i*4, value) for i in range(6)]
        expected.extend((CAM + 0x3418, v | flag) for v in (0xf2, 0xf0, 0xe0))
        run(0x63d15400, expected, (code, flag))
    print("All 65536 CamHead 3400 coefficient codes passed")

    # Full CamHead TPG method. These are zero-seed register images, not
    # prescriptions to overwrite fields that the method leaves untouched.
    print("mode 3300     3304     3308     330c     3310     3314     3318     331c     3320     3324     3328")
    images = {}
    traces = runner_traces() if check_runner else None
    for mode in [*range(11), 0xfd, 0xfe, 0xff]:
        reset(CAM)
        cpu.mem_write(CAM + 0x3300, bytes(44))
        run(0x63D0C15E, None, (mode, 0x123, 0x456, 0x789))
        if traces is not None and mode < 10 and traces[mode] != writes:
            raise ValueError(f"runner write order mismatch in mode {mode}")
        words = [int.from_bytes(cpu.mem_read(CAM + off, 4), "little")
                 for off in range(0x3300, 0x332c, 4)]
        if mode == 0xff:
            if writes != [(CAM + 0x3300, 4, 0)]:
                raise ValueError("unexpected disable sequence")
        elif words[5:8] != [0x01230000, 0x04560050 if mode == 3 else 0x04560000, 0x07890000]:
            raise ValueError(f"TPG level mismatch for mode {mode:#x}")
        print(f"{mode:02x}  ", " ".join(f"{word:08x}" for word in words))
        images[mode] = words

    if captures is not None:
        checked = set()
        with captures.open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                mode = int(row["profile"])
                expected = images[mode].copy()
                # The experiment deliberately replaces only the three low fields.
                for i, tag in enumerate((0x89a, 0xbcd, 0xef0), 5):
                    expected[i] = (expected[i] & ~0xfff) | tag
                for i, word in enumerate(expected):
                    key = f"reg{0x3300 + 4*i:04x}"
                    if int(row[key], 16) != word:
                        raise ValueError(f"{row['run']} {key}: {row[key]} != {word:08x}")
                checked.add(mode)
        if checked != set(range(10)):
            raise ValueError(f"expected profiles 0..9, got {sorted(checked)}")
        print("All ten active TPG register images matched tagged firmware profiles")

    # SetOut takes three channel bytes in r3 and two stack arguments.
    for source, alternate, w0, ch1, ch2 in product(range(2), repeat=5):
        reset(CAM)
        cpu.mem_write(CAM + 0x408, pack("<I", 0xA5))
        cpu.mem_write(SP, pack("<II", ch1, ch2))
        run(0x63D0BFE6, [
            (CAM + 0x40C, 1 + alternate if source else 3),
            (CAM + 0x408, 0xA4 if source else 0xA5),
            (CAM + 0x478, w0 | ch1 << 8 | ch2 << 16),
        ], (source, alternate, w0))
    print("32 SetOut cases passed: (40c,408[0]) = (1,0), (2,0), (3,1)")

    # Synthetic objects use the constructor's +16c=ff and MIF +90=0 fast path.
    # Run the actual paired flag setters called at 63d0a448 and 63d0a44e.
    for flag in (0, 1):
        value = 1 | flag << 8
        reset(MIF)
        if flag:
            run(0x63D0A380, [])
        run(0x63776850, [], (0, 0, 0))
        run(0x63776850, [(MIF + 0x410, value), (MIF + 0x310, value)], (0, 0, 1))
        reset(CAM)
        cpu.mem_write(OBJ + 0x16C, pack("<I", 0xFF))
        if flag:
            run(0x63D0A388, [])
        run(0x63D0BFC8, [(CAM + 0x410, value)])
        print(f"flag={flag}: MIF 410 then 310, CamHead 410 separately, value={value:#x}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("firmware", type=Path)
    parser.add_argument("--captures", type=Path, help="CSV from check_stage1_tpg.py")
    parser.add_argument("--check-runner", action="store_true", help="compare C profile writer with firmware using host GCC")
    args = parser.parse_args()
    verify(args.firmware.read_bytes(), args.captures, args.check_runner)
