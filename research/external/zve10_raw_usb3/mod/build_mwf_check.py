"""Build a no-hook Mod Manager action checking only MwfRawWriter's MWF imports."""
import json
import subprocess
import sys
from pathlib import Path
from build_mwf import (build, mwf, root, here, ELFFile, GCC, LD, COMMON_THUMB,
                       check_no_abs_relocs, check_disasm)
from mods.tools.pack_mod_v2 import read_layout, fnv1a_32

layout = root/"mods/mlv2/reference_layout_zve10.txt"
out = root/".local/out/zve10-mods/raw_arw_usb3/mwf-check"

def package():
    _, names = build(out/"client")
    base, _ = read_layout(layout)["libMWF.so"]
    with mwf.open("rb") as f:
        image = ELFFile(f)
        text = image.get_section_by_name(".text")
        entries = {s.name:s.entry.st_value for s in image.get_section_by_name(".dynsym").iter_symbols()
                   if s.name in names and s.entry.st_info.type=="STT_FUNC"}
        start, code = text.header.sh_addr, text.data()
    if len(names)!=19 or set(names)!=set(entries):
        raise ValueError("Unexpected MWF import set")
    ids = {"UINT":"IjLNS_5Param4TypeE8EE8GetValueEv","INT":"IiLNS_5Param4TypeE7EE8GetValueEv",
           "BYTES":"Struct7GetSizeEv","VALUE":"Struct8GetValueEv"}
    defines = ["#define MWF_COUNT 19"]
    for label, suffix in ids.items():
        idx, = [i for i,n in enumerate(names) if n.endswith(suffix)]
        defines.append(f"#define MWF_{label} {idx}")
    (out/"mwf_check_ids.h").write_text("\n".join(defines)+"\n")
    asm = [".syntax unified", ".thumb", ".text", ".balign 4",
           ".global mwf_check_table", ".hidden mwf_check_table", "mwf_check_table:"]
    for name in names:
        value = entries[name]
        offset = (value & ~1)-start
        if not (value&1 and 0<=offset<=len(code)-8):
            raise ValueError(name)
        asm.append(f".word {base+value:#x}, {fnv1a_32(code[offset:offset+8]):#x}")
    (out/"table.S").write_text("\n".join(asm)+"\n")
    objs = []
    for src in (here/"mwf_check.c",out/"table.S"):
        obj = out/(src.stem+".o")
        subprocess.run([GCC,*COMMON_THUMB,"-I",out,"-fpie","-fvisibility=hidden","-c",src,"-o",obj],check=True)
        check_no_abs_relocs(obj)
        objs.append(obj)
    elf = out/"MwfCheck.elf"
    subprocess.run([LD,"--build-id=none","-T",root/"mods/mlv2/mod_v2.ld",*objs,"-o",elf],check=True)
    check_disasm(elf)
    mod = out/"MwfCheck.mod"
    report = json.loads(subprocess.check_output([sys.executable,"-B","-m","mods.tools.pack_mod_v2",
        "--elf",elf,"--name","MWF Binding Check","--action","--on","mwf_check","--bss","20",
        "--reloc-layout",layout,"--no-reloc",hex(int.from_bytes(b"MWF ","little")),"--out",mod],cwd=root))
    bound = [int(x["value"],16) for x in report["reloc_words"]]
    if report["hooks"] or bound!=[base+entries[n] for n in names]:
        raise ValueError("Unexpected relocation report")
    report["imports"]=names
    (out/"MwfCheck.json").write_text(json.dumps(report,indent=2)+"\n")
    print(mod,report["size"],report["sha256"])
    return mod

if __name__=="__main__":
    package()
