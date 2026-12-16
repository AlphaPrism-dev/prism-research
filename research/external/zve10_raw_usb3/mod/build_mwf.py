"""Build a relocatable ARM observer for an in-process host linking libMWF."""
from pathlib import Path
import subprocess
from elftools.elf.elffile import ELFFile
from build_zve10 import GCC, LD, COMMON_THUMB, root, check_no_abs_relocs, check_disasm

here = Path(__file__).resolve().parent
mwf = root / ".local/dumps/camera_2025/usr/usr/lib/libMWF.so"

def symbols(path, section):
    with path.open("rb") as f:
        return {s.name: s.entry.st_shndx for s in ELFFile(f).get_section_by_name(section).iter_symbols() if s.name}

def build(out, smod=False, trace_usb=False):
    out.mkdir(parents=True, exist_ok=True)
    objs = []
    for src in (here/"mwf_pool.c", here/"still_sink.c", here/"transport.c",
                here.parent/"mlv2/registered_frame.c"):
        obj = out / (src.stem+".o")
        subprocess.run([GCC,*COMMON_THUMB,"-fpie","-DARW_SINK_ONLY","-fvisibility=hidden",
                        *(["-DMWF_SMOD"] if smod else []),
                        *(["-DRECORDER_USB_TRACE"] if trace_usb else []),"-c",src,"-o",obj],check=True)
        check_no_abs_relocs(obj)
        objs.append(obj)
    combined = out/"MwfRawWriter.o"
    subprocess.run([LD,"-r",*objs,"-o",combined],check=True)
    check_no_abs_relocs(combined)
    check_disasm(combined)
    imports = {k for k,v in symbols(combined,".symtab").items() if v=="SHN_UNDEF"}
    if smod:
        imports.remove("__smod_bss")
    if trace_usb:
        imports.remove("recorder_usb_trace")
    from hashlib import sha256
    if sha256(mwf.read_bytes()).hexdigest() != "d48f48a147e9acfd33422944cea53b431ff2a1d6937b598af8fa5bfe4a1cbee4":
        raise ValueError("Unexpected libMWF.so build")
    exports = {k for k,v in symbols(mwf,".dynsym").items() if v!="SHN_UNDEF"}
    if not imports or imports-exports:
        raise ValueError(sorted(imports-exports))
    print(len(imports),"MWF imports matched",combined)
    return combined, sorted(imports)

if __name__=="__main__":
    build(root/".local/out/zve10-mods/raw_arw_usb3/mwf")
