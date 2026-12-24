#!/usr/bin/env python3
"""Name table for #uxcscn scene IDs: class hash, property ID and layout ID -> C++ names.

Python: it reads the ARM ELF with pyelftools/capstone and reuses the Python-only
``tools.research.arm_plt`` PLT resolver, like the other ``uxcscn``/``libobj`` readers.

The table is read from the firmware's own registration code, not guessed:

* **Classes.** Every widget/animation class is registered as
  ``WidgetClassInfo(class_hash)`` (or ``AnimationClassInfo``) followed by
  ``set*ConverterFactoryMethod(factory)``. The factory allocates a converter and
  stores its vtable; the vtable's typeinfo names the converter class
  (``21ACT_IconIrisConverter`` -> ``ACT_IconIris``).
* **Properties.** Converter vtable slot 4 registers one ``ux::wgtlay::Value``
  subclass per property (``TSingleValue<WGT_DispLevel>``, ``TPairValue<float,float>``
  ...); the property ID is either the ``r1`` literal of that call or a literal
  inside the value constructor.
* **Layouts.** Each ``LG_<group>::Layout<NAME>`` class returns constants from its
  vtable: slot 2 = layout-group ID, slot 3 = layout ID, slot 9 = scene ID
  (``0x02xxxxxx``; resource ``0x7e000000 | (scene & 0xffffff)``).

Inputs and setup: an unpacked firmware ``lib/`` directory (``viewUnified2.so`` and
``libObj.so``), for example ``nflasha15_unpacked/lib`` from
``python -m tools.research.uxcscn_indexer`` inputs. Static only; nothing is executed.

Usage::

    python -m tools.research.uxc_class_names --lib-dir <nflasha15_unpacked/lib> \\
        --out artifacts/analysis/uxcscn-names/names.json
"""
from __future__ import annotations

import argparse
import json
import re
import struct
from pathlib import Path
from typing import Any

from capstone import CS_ARCH_ARM, CS_MODE_THUMB, Cs
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

from tools.research.arm_plt import resolve_arm_plt

R_ARM_RELATIVE = 23
_LIT = re.compile(r"(r\d+), \[pc, #(0x[0-9a-f]+|\d+)\]$")
_ADDPC = re.compile(r"(r\d+), pc$")
_LDRRR = re.compile(r"(r\d+), \[(r\d+), (r\d+)\]$")


class Image:
    """One ARM shared object: bytes, relocations, PLT names and a Thumb disassembler."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.data = path.read_bytes()
        with path.open("rb") as fh:
            elf = ELFFile(fh)
            self.segs = [(s["p_vaddr"], s["p_offset"], s["p_filesz"])
                         for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
            self.rel: dict[int, tuple] = {}
            for sec in elf.iter_sections():
                if not isinstance(sec, RelocationSection):
                    continue
                symtab = elf.get_section(sec["sh_link"])
                for r in sec.iter_relocations():
                    off = r["r_offset"]
                    if r["r_info_type"] == R_ARM_RELATIVE:
                        self.rel[off] = ("R", self.word(off))
                    elif r["r_info_sym"]:
                        s = symtab.get_symbol(r["r_info_sym"])
                        self.rel[off] = ("S", s.name, s["st_value"])
            plt = resolve_arm_plt(elf)
            text = elf.get_section_by_name(".text")
            self.text = (text["sh_addr"], text["sh_size"])
        self.plt = {a: v["name"] for a, v in plt.items()}
        self.inv: dict[int, list[int]] = {}
        for off, r in self.rel.items():
            if r[0] == "R":
                self.inv.setdefault(r[1], []).append(off)
        self.md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
        self.md.skipdata = True

    def v2o(self, va: int) -> int | None:
        for vaddr, off, size in self.segs:
            if vaddr <= va < vaddr + size:
                return va - vaddr + off
        return None

    def word(self, va: int) -> int | None:
        o = self.v2o(va)
        return struct.unpack_from("<I", self.data, o)[0] if o is not None else None

    def cstr(self, va: int) -> str | None:
        o = self.v2o(va)
        if o is None:
            return None
        return self.data[o:self.data.index(b"\0", o)].decode("latin1")

    def target(self, va: int) -> int | None:
        r = self.rel.get(va)
        if not r:
            return None
        return r[1] if r[0] == "R" else (r[2] or None)

    def typeinfo_name(self, ti: int) -> str | None:
        r = self.rel.get(ti)
        if r and r[0] == "S" and "class_type_info" in r[1]:
            n = self.rel.get(ti + 4)
            if n and n[0] == "R":
                return self.cstr(n[1])
        return None

    def vtable_of(self, name: str) -> int | None:
        """Address point of the primary vtable whose typeinfo names ``name``."""
        o = self.data.find(b"\0" + name.encode() + b"\0")
        if o < 0:
            return None
        sva = o + 1  # string offsets equal VAs in the first load segment
        for tloc in self.inv.get(sva, []):
            for vloc in self.inv.get(tloc - 4, []):
                return vloc + 4
        return None

    def insns(self, va: int, limit: int, stop_at_return: bool = True):
        o = self.v2o(va & ~1)
        if o is None:
            return
        for ins in self.md.disasm(self.data[o:o + limit], va & ~1):
            yield ins
            if stop_at_return and ins.mnemonic in ("pop", "pop.w") and "pc" in ins.op_str:
                return

    def literal(self, ins) -> tuple[str, int] | None:
        m = _LIT.match(ins.op_str)
        if ins.mnemonic in ("ldr", "ldr.w") and m:
            return m.group(1), self.word(((ins.address + 4) & ~3) + int(m.group(2), 0))
        return None

    def plt_near(self, pred) -> set[int]:
        out: set[int] = set()
        for a, n in self.plt.items():
            if pred(n):
                out |= {a - 4, a, a + 4}
        return out


def _call_target(ins) -> int | None:
    if ins.mnemonic in ("bl", "blx") and ins.op_str.startswith("#"):
        return int(ins.op_str[1:], 16)
    return None


def vtable_names(img: Image, fn: int, depth: int = 0, seen: set[int] | None = None) -> list[str]:
    """Typeinfo names of vtables a constructor/factory stores (follows local calls)."""
    seen = set() if seen is None else seen
    if fn in seen or depth > 2:
        return []
    seen.add(fn)
    found: list[str] = []
    regs: dict[str, int] = {}
    for ins in img.insns(fn, 200):
        lit = img.literal(ins)
        if lit:
            regs[lit[0]] = lit[1]
        m = _ADDPC.match(ins.op_str)
        if ins.mnemonic == "add" and m and m.group(1) in regs:
            regs[m.group(1)] = (regs[m.group(1)] + ins.address + 4) & 0xFFFFFFFF
        m = _LDRRR.match(ins.op_str)
        if ins.mnemonic == "ldr" and m and m.group(2) in regs and m.group(3) in regs:
            vt_sym = img.target((regs[m.group(2)] + regs[m.group(3)]) & 0xFFFFFFFF)
            ti = img.target(vt_sym + 4) if vt_sym else None
            name = img.typeinfo_name(ti) if ti else None
            if name:
                found.append(name)
        tgt = _call_target(ins)
        if tgt is not None and ins.mnemonic == "bl":
            found += vtable_names(img, tgt | 1, depth + 1, seen)
        if ins.mnemonic == "b.w" and ins.op_str.startswith("#"):
            found += vtable_names(img, int(ins.op_str[1:], 16) | 1, depth + 1, seen)
            break
    return found


def class_registrations(img: Image) -> list[dict[str, Any]]:
    """``(kind, class_hash, factory)`` for every ``*ClassInfo(id)`` registration."""
    ctors = img.plt_near(lambda n: "ClassInfoC1Ej" in n or "ClassInfoC2Ej" in n)
    anim = img.plt_near(lambda n: "AnimationClassInfoC" in n)
    setf = img.plt_near(lambda n: "ConverterFactoryMethod" in n)
    start, size = img.text
    o = img.v2o(start)
    insns = list(img.md.disasm(img.data[o:o + size], start))
    out = []
    for i, ins in enumerate(insns):
        tgt = _call_target(ins)
        if tgt not in ctors:
            continue
        cls = None
        for j in range(i - 1, max(i - 6, 0), -1):
            lit = img.literal(insns[j])
            if lit and lit[0] == "r1":
                cls = lit[1]
                break
        regs: dict[str, int] = {}
        factory = None
        for j in range(max(i - 8, 0), min(i + 10, len(insns))):
            p = insns[j]
            lit = img.literal(p)
            if lit:
                regs[lit[0]] = lit[1]
            m = _ADDPC.match(p.op_str)
            if p.mnemonic == "add" and m and m.group(1) in regs:
                regs[m.group(1)] = (regs[m.group(1)] + p.address + 4) & 0xFFFFFFFF
            m = _LDRRR.match(p.op_str)
            if p.mnemonic == "ldr" and m and m.group(1) == "r1" and m.group(2) in regs and m.group(3) in regs:
                factory = img.target((regs[m.group(2)] + regs[m.group(3)]) & 0xFFFFFFFF)
            if _call_target(p) in setf:
                break
        names = vtable_names(img, factory) if factory else []
        out.append({"kind": "animation" if tgt in anim else "widget", "class_hash": cls,
                    "factory": factory, "converter": names[0] if names else None})
    return out


def converter_to_class(converter: str | None) -> str | None:
    if not converter:
        return None
    name = re.sub(r"^N?\d+(?:ux_wgtlay\d+)?", "", converter)
    return re.sub(r"ConverterE?$", "", name)


def converter_properties(img: Image, converter: str) -> list[dict[str, Any]]:
    """Properties registered by converter vtable slot 4, in registration order."""
    vt = img.vtable_of(converter)
    slot4 = img.target(vt + 16) if vt else None
    if not slot4:
        return []
    props: list[dict[str, Any]] = []
    seen: set[tuple] = set()
    r1 = None
    for ins in img.insns(slot4, 1600):
        lit = img.literal(ins)
        if lit and lit[0] == "r1":
            r1 = lit[1]
        tgt = _call_target(ins)
        if tgt is None or ins.mnemonic != "bl":
            continue
        pid = r1
        if pid is None:  # fixed-ID value classes keep the ID in their constructor
            for c in img.insns(tgt, 120):
                cl = img.literal(c)
                if cl and cl[1] and cl[1] > 0xFFFF:
                    pid = cl[1]
                    break
        names = vtable_names(img, tgt | 1)
        key = (pid, names[0] if names else None)
        if key in seen:
            break  # linear disassembly ran into the next body
        seen.add(key)
        props.append({"id": pid, "value": key[1]})
        r1 = None
    return props


def _const_return(img: Image, fn: int | None) -> int | None:
    if not fn:
        return None
    for ins in list(img.insns(fn, 12, stop_at_return=False))[:4]:
        lit = img.literal(ins)
        if lit and lit[0] == "r0":
            return lit[1]
        if ins.mnemonic in ("movs", "mov", "movw") and ins.op_str.startswith("r0, #"):
            return int(ins.op_str[5:], 0)
    return None


def layouts(img: Image) -> list[dict[str, Any]]:
    out = []
    for m in re.finditer(rb"N\d+(LG_[A-Za-z0-9_]+?)\d+(Layout[A-Za-z0-9_]+?)E\0", img.data):
        group, lay = m.group(1).decode(), m.group(2).decode()
        if "Converter" in lay:
            continue
        for tloc in img.inv.get(m.start(), []):
            for vloc in img.inv.get(tloc - 4, []):
                vt = vloc + 4
                slot = [img.target(vt + 4 * i) for i in range(10)]
                scene = _const_return(img, slot[9])
                out.append({"group": group, "layout": lay[len("Layout"):],
                            "group_id": _const_return(img, slot[2]),
                            "layout_id": _const_return(img, slot[3]),
                            "scene": (0x7E000000 | (scene & 0xFFFFFF)) if scene else None})
    return out


def build(lib_dir: Path) -> dict[str, Any]:
    classes: dict[int, str] = {}
    properties: dict[int, set[str]] = {}
    registrations = 0
    for lib in ("libObj.so", "viewUnified2.so"):
        img = Image(lib_dir / lib)
        for reg in class_registrations(img):
            registrations += 1
            name = converter_to_class(reg["converter"])
            if reg["class_hash"] is not None and name:
                classes[reg["class_hash"]] = name
            if reg["converter"] and reg["kind"] == "widget":
                for p in converter_properties(img, reg["converter"]):
                    if p["id"] is not None and p["value"]:
                        properties.setdefault(p["id"], set()).add(re.sub(r"^N2ux6wgtlay", "", p["value"]))
        if lib == "viewUnified2.so":
            lay = layouts(img)
    return {
        "schema_version": 1,
        "lib_dir": str(lib_dir),
        "summary": {"registrations": registrations, "classes": len(classes),
                    "properties": len(properties), "layouts": len(lay)},
        "classes": {f"0x{k:08x}": v for k, v in sorted(classes.items())},
        "properties": {f"0x{k:08x}": sorted(v) for k, v in sorted(properties.items())},
        "layouts": [{**x, **{k: (f"0x{x[k]:08x}" if isinstance(x[k], int) else x[k])
                             for k in ("group_id", "layout_id", "scene")}} for x in lay],
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Map uxc class/property/layout IDs to firmware C++ names.")
    ap.add_argument("--lib-dir", type=Path, required=True, help="unpacked nflasha15_unpacked/lib")
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args(argv)
    for lib in ("libObj.so", "viewUnified2.so"):
        if not (args.lib_dir / lib).is_file():
            ap.error(f"missing input {args.lib_dir / lib}: pass the unpacked nflasha15_unpacked/lib directory")
    table = build(args.lib_dir)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(table, indent=1), encoding="utf-8")
    print(json.dumps(table["summary"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
