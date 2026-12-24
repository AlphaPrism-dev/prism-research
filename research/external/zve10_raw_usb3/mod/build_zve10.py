"""Build the ZV-E10 RAW export SMOD v2 plugin."""
import hashlib
import os
import re
from pathlib import Path
import subprocess
import sys
import argparse

root = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(root))
from tools.research.pack_mod_v2 import (
    FLAG_RELOC, extract_elf_text, pack_smod_v2, reloc_table, thumb_abs_template,
)
from tools.native_camera.mlv2.zve10_layout import LIBOBJ_SHA256

mlv2 = root / "tools/native_camera/mlv2"
libobj = Path(os.environ.get("ZVE10_LIBOBJ", root / ".local/dumps/camera_2025/usr/usr/lib/libObj.so"))
output = root / "artifacts/zve10-raw-usb3"
prefix = os.environ.get("CROSS_COMPILE", "arm-none-eabi-")
GCC, LD = prefix + "gcc", prefix + "ld"
COMMON_THUMB = [
    "-mthumb", "-mcpu=cortex-a5", "-mfloat-abi=softfp", "-mfpu=vfpv3-d16",
    "-Os", "-ffreestanding", "-fno-builtin", "-nostdlib", "-nostartfiles",
    "-fno-stack-protector", "-fomit-frame-pointer",
    "-Wall", "-Wextra", "-Werror", "-Wno-unused-parameter",
    "-DMLV2_TARGET_ZVE10=1", "-I", str(mlv2),
]

# Reference libObj mappings from the 2.03 runtime. SMOD relocates this
# range to the live base before checking or installing any hook.
REFERENCE = {"libObj.so": (0x06592000, 0x07a2b000)}


def check_no_abs_relocs(obj):
    relocations = subprocess.check_output([prefix + "readelf", "-rW", obj], text=True)
    if re.search(r"R_ARM_(ABS32|GOT|TARGET1|PLT32|JUMP_SLOT|GLOB_DAT)", relocations):
        raise ValueError(f"Non-PIC relocation in {obj}")


def check_disasm(elf, *, check_helpers=True):
    disasm = subprocess.check_output([prefix + "objdump", "-d", elf], text=True)
    if check_helpers and re.search(r"<(memcpy|memset|__aeabi_[a-z]*div[a-z]*)>", disasm):
        raise ValueError(f"Unexpected runtime helper in {elf}")
    if re.search(r"\t(vld[1-4]|vst[1-4]|vdup|vmov\.i|vorr|veor|vadd\.i)|[ \t,{]q[0-9]+|[ \t,{]d(1[6-9]|2[0-9]|3[01])\b", disasm):
        raise ValueError(f"NEON instruction in {elf}")

PHASE_HOOKS = (
    (0xa1dd44, "2de9f041c4b004460d4606af", "pc_dispatch_enter", "DISPATCH_RESUME"),
    (0xa1cc90, "2de9f04fadf5285d8fb01546", "pc_prewrite_enter", "PREWRITE_RESUME"),
    (0xa1aac8, "f0b59db005460e46084602af", "pc_transfer_cmp", "TRANSFER_CMP_RESUME"),
    (0xa1db14, "304607f5da7707f52057bd46", "pc_prewrite_leave", "PREWRITE_LEAVE_RESUME"),
)

def build_writer(out=None):
    """Link the local still writer without any PC Remote entry or camera patch."""
    out = Path(out) if out else output / "local"
    out.mkdir(parents=True, exist_ok=True)
    objects = []
    for name in ("still_sink", "transport"):
        obj = out / (name + ".o")
        subprocess.run([GCC, *COMMON_THUMB, "-DARW_SINK_ONLY", "-fpie",
                        "-fvisibility=hidden", "-c", Path(__file__).with_name(name+".c"),
                        "-o", obj], check=True)
        check_no_abs_relocs(obj)
        objects.append(obj)
    elf = out / "StillWriter.elf"
    subprocess.run([LD, "--build-id=none", "-T", mlv2/"mod_v2.ld",
                    *objects, "-o", elf], check=True)
    check_disasm(elf)
    return elf

def build(*, pc_remote_only=True, timing=False, recorder_timing=False, libobj_path=libobj, out=output):
    if recorder_timing:
        pc_remote_only = timing = True
    lib = libobj_path.read_bytes()
    if hashlib.sha256(lib).hexdigest() != LIBOBJ_SHA256:
        raise ValueError("Unexpected ZV-E10 libObj build")
    libobj_base = REFERENCE["libObj.so"][0]
    target = libobj_base + 0xa1865c
    original = lib[0xa1865c:0xa18668]
    out.mkdir(parents=True, exist_ok=True)
    stem, name = "RawARWUSB3", "RAW USB3 Transport"
    if recorder_timing:
        stem, name = "PcRawRecorderTiming", "PC RAW Recorder Timing"
    elif timing:
        stem, name = "PcRawTiming", "PC RAW Timing"
    elif pc_remote_only:
        stem, name = "PcRawTraceV2", "PC RAW Trace v2"
    obj, elf, mod = (out / (stem + "." + ext) for ext in ("o", "elf", "mod"))
    subprocess.run([GCC,*COMMON_THUMB,"-fpie","-fvisibility=hidden",
                    *(["-DPC_REMOTE_ONLY", "-DRECORDER_USB_TRACE", "-DDCF_MIXED_BANKS"] if pc_remote_only else []),
                    *(["-DPC_REMOTE_TIMING"] if timing else []),
                    *(["-DPC_REMOTE_PHASES"] if recorder_timing else []),
                    "-c",
                    Path(__file__).with_name("transport.c"),"-o",obj],check=True)
    check_no_abs_relocs(obj)
    objects = [obj]
    sites = [(target, original, "arw_delivery")]
    resumes = {}
    if recorder_timing:
        for offset, expected, entry, resume in PHASE_HOOKS:
            length = len(bytes.fromhex(expected))
            if lib[offset:offset+length].hex() != expected:
                raise ValueError(f"Unexpected firmware instructions at libObj+{offset:#x}")
            sites.append((libobj_base+offset, bytes.fromhex(expected), entry))
            resumes[resume] = libobj_base + offset + length + 1
        phases = out / (stem + "Phases.o")
        subprocess.run([GCC, *COMMON_THUMB, "-fpie",
                        *(f"-D{key}={value:#x}" for key, value in resumes.items()),
                        "-c", Path(__file__).with_name("pc_remote_phases.S"), "-o", phases],
                       check=True)
        check_no_abs_relocs(phases)
        objects.append(phases)
    subprocess.run([LD,"--build-id=none","-T",mlv2/"mod_v2.ld",
                    *objects,"-o",elf],check=True)
    check_disasm(elf,check_helpers=False)
    staged = mod.with_suffix(".staging")
    linked = elf.read_bytes()
    _, code, symbols = extract_elf_text(linked, expected_code_addr=0)
    hooks = [(address, original, *thumb_abs_template(address, symbols[entry], len(original)))
             for address, original, entry in sites]
    trailer, relocations, _ = reloc_table(code, linked, REFERENCE, [site[0] for site in sites])
    if sorted(int(word["value"], 16) for word in relocations) != sorted(resumes.values()):
        raise ValueError("Unexpected recorder timing relocation table")
    life = symbols["arw_life"]
    staged.write_bytes(pack_smod_v2(name, code, life, life, 65552, hooks, FLAG_RELOC) + trailer)
    staged.replace(mod)
    return mod

if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pc-remote-timing", action="store_true", help="Package PC Remote RAW with per-frame timings")
    mode.add_argument("--pc-remote-recorder-timing", action="store_true",
                      help="Package PC Remote RAW with recorder phase timings")
    mode.add_argument("--pc-remote-only", action="store_true", help="Package the PC Remote RAW handoff")
    mode.add_argument("--local-writer", action="store_true",
                        help="Build standalone ARM writer ELF only (no installable mod)")
    parser.add_argument("--libobj", type=Path, default=libobj, help="Extracted ZV-E10 2.03 libObj.so")
    parser.add_argument("--out", type=Path, default=output)
    args = parser.parse_args()
    print(build_writer(args.out / "local") if args.local_writer else build(
        timing=args.pc_remote_timing, recorder_timing=args.pc_remote_recorder_timing,
        libobj_path=args.libobj, out=args.out))
