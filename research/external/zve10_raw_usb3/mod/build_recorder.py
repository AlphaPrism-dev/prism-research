"""Build the ZV-E10 2.03 ModLoaderV2 recorder observer."""
import argparse
from hashlib import sha256
import json
import subprocess
import sys

from build_mwf import build, check_disasm, check_no_abs_relocs, COMMON_THUMB, ELFFile, GCC, LD, here, mwf, root
from mods.tools.pack_mod_v2 import fnv1a_32, read_layout

SITE = 0xA1DDF0
ORIGINAL = bytes.fromhex("0646002840f05081ba68b2f5804f")
# The loader needs twelve bytes. Include the entire next 32-bit CMP so the
# trampoline never resumes in a split instruction.
ORIGINAL = ORIGINAL[:14]
OBJ_SHA = "bc0deb2f0e94218752e42ce6f5a3576d7456971eb63fbde705ffbd9b3a7fdeea"
layout = root/"mods/mlv2/reference_layout_zve10.txt"
out = root/".local/out/zve10-mods/raw_arw_usb3/recorder"

def bindings(names, obj, bases):
    with mwf.open("rb") as f:
        elf=ELFFile(f)
        text=elf.get_section_by_name(".text")
        program=text.data()
        base=bases["libMWF.so"][0]
        values={s.name:s.entry.st_value for s in elf.get_section_by_name(".dynsym").iter_symbols()
                if s.name in names and s.entry.st_info.type=="STT_FUNC"}
        for name in names:
            value=values[name]
            start=(value&~1)-text.header.sh_addr
            if not value&1 or not 0<=start<=len(program)-8:
                raise ValueError(name)
            yield name,base+value,program[start:start+8]
    for name,offset in (("recorder_pthread_create",0x10C7C8),("recorder_pthread_detach",0x10A1B4)):
        yield name,bases["libObj.so"][0]+offset,obj[offset:offset+8]

USB_HOOKS = (
    (0xA19C6C, bytes.fromhex("002e40f0d38007f52c51d5f89400"), "recorder_usb_before_write"),
    (0xA19EA8, bytes.fromhex("01280ad907f52c5107f52853"), "recorder_usb_retire"),
)
USB_RESUMES = {
    "USB_WRITE_STOCK": 0xA19C7B,
    "USB_WRITE_CLEANUP": 0xA19E19,
    "USB_RETIRE_DEFERRED": 0xA19EB5,
    "USB_RETIRE_IMMEDIATE": 0xA19EC3,
}

def package(usb_only=False):
    output_dir = out.with_name("usb-only") if usb_only else out
    package_name = "RawUSBOnly" if usb_only else "RawRecorderUSB3"
    hooks = USB_HOOKS if usb_only else ((SITE, ORIGINAL, "recorder_after_register"),)
    resumes = USB_RESUMES if usb_only else {
        "RECORDER_SUCCESS": SITE+len(ORIGINAL)+1, "RECORDER_ERROR": 0xA1E099,
    }
    source = "recorder_usb_hook.S" if usb_only else "recorder_hook.S"
    combined,names=build(output_dir, smod=True, trace_usb=usb_only)
    obj=mwf.with_name("libObj.so").read_bytes()
    if sha256(obj).hexdigest()!=OBJ_SHA or any(obj[site:site+len(code)] != code for site,code,_ in hooks):
        raise ValueError("Unexpected libObj recorder code")
    bases=read_layout(layout)
    base=bases["libObj.so"][0]
    entries=list(bindings(names,obj,bases))
    (output_dir/"recorder_build.h").write_text(f"#define RECORDER_IMPORT_COUNT {len(entries)}\n")
    asm=[".syntax unified",".thumb",".text",".balign 4",
         ".global recorder_imports",".hidden recorder_imports","recorder_imports:"]
    for name,target,head in entries:
        asm+=[".balign 4",f".global {name}",f".hidden {name}",".thumb_func",f"{name}:",
              "ldr.w pc, [pc]",f".word {target:#x}, {fnv1a_32(head):#x}"]
    (output_dir/"imports.S").write_text("\n".join(asm)+"\n")
    objects=[combined]
    for src in (here/"recorder_observer.c",here/source,output_dir/"imports.S"):
        dest=output_dir/(src.stem+".o")
        subprocess.run([GCC,*COMMON_THUMB,"-fpie","-fvisibility=hidden","-I",output_dir,
                        *(["-DRECORDER_USB_ONLY"] if usb_only else []),
                        *[f"-D{key}={base+addr:#x}" for key,addr in resumes.items()],
                        "-c",src,"-o",dest],check=True)
        check_no_abs_relocs(dest)
        objects.append(dest)
    elf=output_dir/(package_name+".elf")
    subprocess.run([LD,"--build-id=none","-T",root/"mods/mlv2/mod_v2.ld",*objects,"-o",elf],check=True)
    check_disasm(elf)
    mod=output_dir/(package_name+".mod")
    temp=output_dir/(package_name+".staging")
    report=json.loads(subprocess.check_output([sys.executable,"-B","-m","mods.tools.pack_mod_v2",
        "--elf",elf,"--name","RAW USB Only" if usb_only else "RAW Recorder USB3","--on","recorder_life","--off","recorder_life",
        "--bss","512",
        *[arg for site,code,symbol in hooks for arg in ("--hook",f"{base+site:#x}:{code.hex()}:{symbol}")],
        "--reloc-layout",layout,"--out",temp],cwd=root))
    got=sorted(int(row["value"],16) for row in report["reloc_words"])
    expect=sorted([target for _,target,_ in entries]+[base+addr for addr in resumes.values()])
    if report["hooks"]!=len(hooks) or got!=expect:
        raise ValueError(f"Unexpected relocations {got!r} vs {expect!r}")
    temp.replace(mod)
    report["file"]=str(mod)
    (output_dir/(package_name+".json")).write_text(json.dumps(report,indent=2)+"\n")
    print(mod,report["sha256"])
    return mod

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usb-only", action="store_true")
    package(parser.parse_args().usb_only)
