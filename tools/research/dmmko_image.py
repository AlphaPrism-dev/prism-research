#!/usr/bin/env python3
"""Pure-Python ELF32 ARM ``ET_REL`` kernel module scanner for ``dmm.ko``."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import struct

try:
    from tools.research import libmpr_image as elf
except ImportError:  # pragma: no cover
    import libmpr_image as elf  # type: ignore

STT_OBJECT = 1
STT_FUNC = 2
SHN_UNDEF = 0
STB_GLOBAL = 1


@dataclass(frozen=True)
class KoFunction:
    name: str
    section: str
    offset: int
    size: int
    is_global: bool


@dataclass(frozen=True)
class KoObject:
    name: str
    kind: str  # "ksymtab-export" or "elf-object"
    section: str
    offset: int
    size: int


@dataclass(frozen=True)
class KoString:
    id: str
    section: str
    offset: int
    text: str


def _section_names_by_index(data: bytes) -> list[str]:
    e_shoff, = struct.unpack_from("<I", data, 32)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 46)
    shstr_off, = struct.unpack_from("<I", data, e_shoff + e_shstrndx * e_shentsize + 16)
    names: list[str] = []
    for i in range(e_shnum):
        sh_name, = struct.unpack_from("<I", data, e_shoff + i * e_shentsize)
        end = data.find(b"\x00", shstr_off + sh_name)
        names.append(data[shstr_off + sh_name:end].decode("ascii", "ignore"))
    return names


def inspect_ko(path: Path) -> tuple[str, int, list[KoFunction], list[KoObject], list[str], list[KoString]]:
    data = path.read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    secs = elf.parse_sections(data)
    sec_by_idx = _section_names_by_index(data)

    symtab = secs.get(".symtab")
    strtab = secs.get(".strtab")
    if not symtab or not strtab:
        raise ValueError(f"{path} is missing .symtab/.strtab")

    funcs: list[KoFunction] = []
    objects: list[KoObject] = []
    imports: list[str] = []
    seen_fn: set[str] = set()
    seen_obj: set[str] = set()
    seen_imp: set[str] = set()

    entsize = symtab.entsize or 16
    for off in range(symtab.offset, symtab.offset + symtab.size, entsize):
        st_name, st_value, st_size, st_info, _other, st_shndx = struct.unpack_from("<IIIBBH", data, off)
        if not st_name:
            continue
        end = data.find(b"\x00", strtab.offset + st_name)
        name = data[strtab.offset + st_name:end].decode("ascii", "ignore")
        if not name or name.startswith("$"):
            continue
        bind = st_info >> 4
        typ = st_info & 0xF
        if st_shndx == SHN_UNDEF:
            if name not in seen_imp:
                seen_imp.add(name)
                imports.append(name)
        elif typ == STT_FUNC:
            sec_name = sec_by_idx[st_shndx] if st_shndx < len(sec_by_idx) else f"shndx_{st_shndx}"
            if name not in seen_fn:
                seen_fn.add(name)
                funcs.append(KoFunction(name, sec_name, st_value, st_size, bind == STB_GLOBAL))
        elif typ == STT_OBJECT and st_size > 0:
            sec_name = sec_by_idx[st_shndx] if st_shndx < len(sec_by_idx) else f"shndx_{st_shndx}"
            key = f"obj:{name}"
            if key not in seen_obj:
                seen_obj.add(key)
                objects.append(KoObject(name, "elf-object", sec_name, st_value, st_size))

    ksym_str = secs.get("__ksymtab_strings")
    if ksym_str:
        blob = data[ksym_str.offset:ksym_str.offset + ksym_str.size]
        pos = 0
        for raw in blob.split(b"\x00"):
            if raw:
                name = raw.decode("ascii", "ignore")
                objects.append(KoObject(f"ksym:{name}", "ksymtab-export", "__ksymtab_strings", pos, len(raw)))
            pos += len(raw) + 1

    strings: list[KoString] = []
    for sec_name in (".rodata", ".rodata.str1.1"):
        sec = secs.get(sec_name)
        if not sec:
            continue
        blob = data[sec.offset:sec.offset + sec.size]
        pos = 0
        while pos < len(blob):
            nul = blob.find(b"\x00", pos)
            if nul < 0:
                nul = len(blob)
            raw = blob[pos:nul]
            if len(raw) >= 4:
                text = raw.decode("ascii", "ignore")
                if sum(1 for c in text if 32 <= ord(c) < 127) >= 4 and any(c.isalpha() for c in text):
                    strings.append(KoString(f"{sec_name}:0x{pos:04x}", sec_name, pos, text))
            pos = nul + 1

    funcs.sort(key=lambda f: (f.section, f.offset, f.name))
    objects.sort(key=lambda o: (o.kind, o.name))
    imports.sort()
    return sha, len(data), funcs, objects, imports, strings
