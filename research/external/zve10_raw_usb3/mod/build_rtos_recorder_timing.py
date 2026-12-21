"""Build a ZV-E10 2.03 RTOS timing payload for externally reserved RAM."""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from build_zve10 import COMMON_THUMB, GCC, LD, root
from tools.research.pack_mod_v2 import extract_elf_text


AVCAM_BASE = 0x635c6000
FIRMWARE = root / '.local/dumps/av-cam.bin'
FIRMWARE_SHA = 'bc6cba98c1ce5ef9c7692b9701ed855c25958d285a646ef90dc3fdf398f5c4fa'
SITES = (
    (0x638db8e8, '01f078ff', 'trace_interval_check'),
    (0x638dd7fa, '01f5fdfe', 'trace_interval_wait'),
    (0x638fc146, '8ff0aaf7', 'trace_still_publish'),
)
TRACE_SIZE = 4 + 1024 * 16


def thumb_bl(site, destination):
    displacement = (destination & ~1) - (site + 4)
    if not destination & 1 or displacement & 1 or not -(1 << 24) <= displacement < (1 << 24):
        raise ValueError(f'Thumb BL out of range: {site:#x} to {destination:#x}')
    offset = displacement & 0x1ffffff
    s = offset >> 24
    j1 = 1 ^ s ^ ((offset >> 23) & 1)
    j2 = 1 ^ s ^ ((offset >> 22) & 1)
    return struct.pack('<HH', 0xf000 | s << 10 | ((offset >> 12) & 0x3ff),
                       0xd000 | j1 << 13 | j2 << 11 | ((offset >> 1) & 0x7ff))


def build(out, code_va, buffer_va):
    firmware = FIRMWARE.read_bytes()
    if hashlib.sha256(firmware).hexdigest() != FIRMWARE_SHA:
        raise ValueError('Unexpected av-cam.bin build')
    for start, size in ((code_va, 4096), (buffer_va, TRACE_SIZE)):
        if start % 4096 or not 0 < start <= (1 << 32) - size:
            raise ValueError('Supply page-aligned RTOS RAM virtual addresses')
        if start < AVCAM_BASE + len(firmware) and start + size > AVCAM_BASE:
            raise ValueError('The payload and trace buffer must be outside the av-cam image')
    if code_va < buffer_va + TRACE_SIZE and buffer_va < code_va + 4096:
        raise ValueError('Code and trace buffer overlap')

    out.mkdir(parents=True, exist_ok=True)
    obj = out / 'PcRawRtosTiming.o'
    elf = out / 'PcRawRtosTiming.elf'
    subprocess.run([GCC, *COMMON_THUMB, f'-DTRACE_BUFFER={buffer_va:#x}',
                    '-c', Path(__file__).with_name('rtos_recorder_timing.S'), '-o', obj], check=True)
    subprocess.run([LD, '--build-id=none', '-Ttext', hex(code_va),
                    '-e', 'trace_interval_wait', obj, '-o', elf], check=True)
    _, code, symbols = extract_elf_text(elf.read_bytes(), expected_code_addr=code_va)
    if len(code) > 4096:
        raise ValueError('Payload exceeds its code page')
    patches = []
    for address, expected, symbol in SITES:
        offset = address - AVCAM_BASE
        if firmware[offset:offset+4].hex() != expected:
            raise ValueError(f'Unexpected BL at {address:#x}')
        patches.append({'address': hex(address), 'stock': expected,
                        'trace': thumb_bl(address, symbols[symbol]).hex()})
    (out / 'PcRawRtosTiming.bin').write_bytes(code)
    manifest = {'firmware_sha256': FIRMWARE_SHA, 'code_va': hex(code_va),
                'code_sha256': hashlib.sha256(code).hexdigest(),
                'buffer_va': hex(buffer_va), 'buffer_bytes': TRACE_SIZE,
                'counter_hz': 2_000_000, 'patches': patches}
    (out / 'PcRawRtosTiming.json').write_text(json.dumps(manifest, indent=2) + '\n')
    return code, manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('code-va', 'buffer-va'):
        parser.add_argument(f'--{name}', type=lambda arg: int(arg, 0), required=True)
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    build(args.out, args.code_va, args.buffer_va)
