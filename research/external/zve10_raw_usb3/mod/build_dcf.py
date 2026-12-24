"""Build the ZV-E10 2.03 local RAW destination for ModLoaderV2."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from build_zve10 import GCC, LD, COMMON_THUMB, check_disasm, check_no_abs_relocs, root
from mods.tools.pack_mod_v2 import read_layout

layout = root / "mods/mlv2/reference_layout_zve10.txt"
out = root / ".local/out/zve10-mods/raw_arw_usb3/dcf"
library = root / ".local/dumps/camera_2025/usr/usr/lib/libmpr.so"
# 0x480c18 branches directly to 0x480d72. Leave the entire result block intact.
site = 0x480D60
original = bytes.fromhex("2046069313463168fff702fa")
targets = {"DCF_ORIGINAL": 0x480171, "DCF_RESUME": 0x480D6D}
routes = [
    (0x48e7cc, "2de9f047adf5007d002508af", "dcf_seq"),
    (0x4a540c, "2de9f041a8b0064602af0c46", "dcf_alt"),
]
route_targets = {"SEQ_NEXT": 0x48e7d9, "ALT_NEXT": 0x4a5419, "RAW_FORMAT": 0x4804b9}


def package(probe=False):
    directory = out / "stock_probe" if probe else out
    data = library.read_bytes()
    if hashlib.sha256(data).hexdigest() != "68f426bf362783de9e548f5b84d3ba9093097b87de84ff4f94643994f5389a37":
        raise ValueError("Unexpected libmpr build")
    if data[site:site+len(original)] != original:
        raise ValueError("Unexpected WriteRawFileDirect call")
    base = read_layout(layout)["libmpr.so"][0]
    symbols = targets if probe else {**targets, **route_targets}
    extra = []
    if not probe:
        for addr, saved, entry in routes:
            if data[addr:addr+12].hex() != saved:
                raise ValueError(f"Unexpected recorder entry {addr:x}")
            extra += ["--hook", f"{base+addr:#x}:{saved}:{entry}"]
    directory.mkdir(parents=True, exist_ok=True)
    objects = []
    for source in ("transport.c", "still_sink.c", "dcf_usb.c", "dcf_usb.S"):
        obj = directory / (source + ".o")
        subprocess.run([GCC, *COMMON_THUMB, "-fpie", "-fvisibility=hidden", "-DARW_SINK_ONLY",
                        "-DRECORDER_USB_TRACE", "-DDCF_TRACE", "-DDCF_MIXED_BANKS",
                        *(["-DDCF_STOCK_PROBE"] if probe else []),
                        *[f"-D{name}={base+addr:#x}" for name, addr in symbols.items()],
                        "-c", Path(__file__).with_name(source), "-o", obj], check=True)
        check_no_abs_relocs(obj)
        objects.append(obj)
    elf = directory / "RawUSBOnly.elf"
    subprocess.run([LD, "--build-id=none", "-T", root/"mods/mlv2/mod_v2.ld",
                    *objects, "-o", elf], check=True)
    check_disasm(elf)
    mod = directory / "RawUSBOnly.mod"
    staging = mod.with_suffix(".staging")
    report = json.loads(subprocess.check_output([
        sys.executable, "-B", "-m", "mods.tools.pack_mod_v2", "--elf", elf,
        "--name", "RAW SD Probe" if probe else "RAW USB Only", "--on", "dcf_life", "--off", "dcf_life",
        "--hook", f"{base+site:#x}:{original.hex()}:dcf_write_raw",
        *extra,
        "--bss", "128", "--reloc-layout", layout, "--out", staging], cwd=root))
    if sorted(int(row["value"],16) for row in report["reloc_words"]) != sorted(base+x for x in symbols.values()):
        raise ValueError("Unexpected DCF relocations")
    staging.replace(mod)
    print(mod, report["sha256"])
    return mod


if __name__ == "__main__":
    package()
