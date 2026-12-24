# E2400004 — Caller-side contracts of the six O9R out-of-closure libObj.so imports

Date: 2026-12-14

## Inputs and scope

Unpacked ILCE-6400 2.00 updater 00016147 (`Update_ILCE6400V200.exe`, 314,230,712 bytes)
via `tools.research.unpack_firmware` with the `ma1co/fwtool.py` checkout at
`cdba742b73eed5981480c326aeb30033aabf0223`. Paths are relative to
`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked`.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `lib/libObj.so` | 20,860,436 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `lib/libInfraKikiLogGenerator.so` | 6,792 | `ecd227dc9c038e33da7fb0ead4157b01c0ece549ca49259968b010bc716e8741` |
| `lib/libInfraCameraProfile.so` | 51,908 | `2b994f408b48a6cba8b55e5a30cfe3d18050b0f93447a6b9e5dbde7bf3b3ae71` |

Tools: Python 3.15.2, pyelftools, Capstone 5.0.7 (Thumb), and the local index from
`python -m tools.research.libobj_indexer build <libObj.so> --out artifacts/analysis/libobj-map`
(`{'abi': 10, 'exports': 1853, 'imports': 1919, 'tags': 1548, 'functions': 60213}`).
The load base is 0 throughout.

Scope: the six `imports` rows of `docs/libobj-map/shards/O9R_residue.json` that were
`UNMAPPED` with no evidence. These six are `_Jv_RegisterClasses`, `__gmon_start__`,
`arch_phys_to_cache`, `kikilog_set_notify_cb`, `kikilog_clear_notify_cb`, and
`_ZN18InfraCameraProfile15ReleaseInstanceEv`. They are six of the eight imports that
E2741 left without a provider in the `DT_NEEDED` closure. E8518 then named the defining
library of the four that have one, and characterised the two that have none. The other
two of the eight (`InfraRemoteUsb` C1/D1) belong to shard O2F and are not touched here.

This record locates every reference that libObj.so makes to the six imports, and reads
each caller's handoff in full. It does not execute the providers.

## Method

The reproduction script (below) does the following:

- It decodes every ARM PLT entry (`add ip, pc` / `add ip, ip` / `ldr pc, [ip, #n]!`) to
  its GOT slot. It accepts the Thumb `bx pc; nop` veneer at entry−4 as a second entry
  point (hazard HOBJ02).
- It scans `.init`, `.text` and `.fini` at every halfword for 32-bit Thumb `bl`, `blx`
  and `b.w` into those entries. It scans every word for ARM-mode `b`, `bl` and `blx`.
  It also scans every `PT_LOAD` word for an absolute pointer to an entry.
- For the two `R_ARM_GLOB_DAT` slots, it searches `.text` for the GOT-relative literal
  (`slot − DT_PLTGOT`).
- It finds the callers of each wrapper function, by the same branch scan and through
  `R_ARM_RELATIVE` words.

For the `arch_phys_to_cache` thunk, the script also checks every `add rN, pc` (with a
literal within 1 KiB), 16-bit `adr` and 32-bit `adr.w` in `.text` for a PC-relative
reference.

## Observed relocations and PLT entries

| Import | Relocation (`r_offset`, type) | PLT entry | GOT word in file |
| --- | --- | --- | --- |
| `kikilog_set_notify_cb` | `0x0136b310` JUMP_SLOT (22) | `0x000ffd84` | — |
| `kikilog_clear_notify_cb` | `0x0136b954` JUMP_SLOT | `0x00101158` | — |
| `InfraCameraProfile::ReleaseInstance()` | `0x0136bbfc` JUMP_SLOT | `0x001019a4` | — |
| `arch_phys_to_cache` | `0x0136bce4` JUMP_SLOT | `0x00101c80` (veneer `0x00101c7c`) | — |
| `__gmon_start__` (weak) | `0x0136bd0c` JUMP_SLOT; `0x013713a4` GLOB_DAT (21) | `0x00101d04` (veneer `0x00101d00`) | `0x013713a4` = 0 |
| `_Jv_RegisterClasses` (weak) | `0x01371f6c` GLOB_DAT only | none | `0x01371f6c` = 0 |

The scan finds exactly one branch into each PLT entry: five Thumb sites, zero ARM-mode
branches, and zero absolute words naming an entry. Each GLOB_DAT offset appears as a
literal exactly once: `0x7084` at `0x00104924` and `0x7c4c` at `0x00104988`.

## Caller-side contracts

### `__gmon_start__` — `.init` profiling hook

- `DT_INIT` is `0x000fcb31`. `.init` (`0x000fcb30`, 10 B) calls `0x00104910` at
  `0x000fcb32`.
- `0x00104910` builds the GOT base `0x0136a320` by `ldr`+`add pc`. It loads
  `[GOT + 0x7084]` (the GLOB_DAT slot `0x013713a4`), and returns at `0x0010491e` if the
  value is zero.
- If the value is non-zero, it tail-branches `b.w 0x00101d00` at `0x0010491a` into the
  JUMP_SLOT veneer. No argument register is set up, and the return goes to `.init`.
- E8518 found no definer anywhere in the tree, so this is the standard "no profiling"
  shape: the branch is not taken.

### `_Jv_RegisterClasses` — `.init_array[0]` class registration

- `.init_array` word `0x012fd6c0` (`R_ARM_RELATIVE`) is `0x00104969`.
- `0x00104968` forms `&.jcr` = `0x012fdafc` and loads its word. If that word is zero, it
  returns at `0x0010497e`.
- Otherwise it loads `[GOT + 0x7c4c]` (GLOB_DAT `0x01371f6c`). If that is non-zero, it
  calls it with `blx r3` at `0x0010497c`, with `r0 = &.jcr`.
- The `.jcr` word in the file is 0, so the import is not reached in this build. There is
  no PLT entry; the GOT word is the only path.

### `arch_phys_to_cache` — field-forwarding thunk with no caller found

- The only site is the thunk `0x0030ce7c`:
  `push {r7, lr}; add r7, sp, #0; ldr r0, [r0, #0x18]; pop.w {r7, lr}; b.w 0x00101c7c`.
- It passes the word at `+0x18` of the object in `r0`, and returns the import's result
  directly to the thunk's caller.
- No `bl`, `blx` or `b.w`, no `R_ARM_RELATIVE` word, no `add rN, pc` literal and no
  `adr`/`adr.w` reaches `0x0030ce7c`/`0x0030ce7d`. The thunk has no `.dynsym` export.
- E8518 shows that no ELF with a `.dynsym` under `0700_part_image/dev` defines the
  symbol; it is a kernel-side name.

### `kikilog_set_notify_cb` — notify registration after a sync queue callback

The site is in the wrapper `0x0037c3fc`:

1. It calls `0x003df3b8(0x16130002, 2)` and then `0x003df394()`.
2. It calls `osal_reg_sync_msg_queue_cb` (PLT `0x000fe62c`) with:
   - `r0 = 0x008702e5`, a literal at `0x0037c44c` with no relocation, so a constant and
     not an address;
   - `r1 = 0x013ee464`, an `R_ARM_RELATIVE` handle cell;
   - `r2 = 0x0037c381`, an `R_ARM_RELATIVE` Thumb callback at `0x0037c380`;
   - `r3 = 0`.
3. If that call returns non-zero, it reports through `0x0037c2fc(1, 0x1f, ret, 0)` and
   returns.
4. Otherwise it calls `kikilog_set_notify_cb(0x008702e5)` at `0x0037c42c`. That is the
   same constant that was passed to the queue registration.
5. A non-zero return goes to `0x0037c2fc(1, 0x26, ret, 0)`.

The provider (`0x00000bb5`, 48 B) stores its argument in a global and returns 0, or
−127 (`mvnne r0, #0x7e`) when its inner call fails.

### `kikilog_clear_notify_cb` — first step of the notify teardown

The site is in the wrapper `0x0037c458`:

1. It calls `kikilog_clear_notify_cb` at `0x0037c45e` without setting `r0`, so its own
   incoming `r0` is passed through. The provider (`0x00000be5`, 36 B) overwrites `r0`
   before it reads it, so the value is not consumed. It returns 0 or −127.
2. A non-zero return goes to `0x0037c2fc(1, 0x37, ret, 0)`.
3. It then calls `osal_unreg_msg_queue_cb(0x008702e5, [0x013ee464])` (PLT `0x00103f94`),
   with the handle cell that the set wrapper filled. A non-zero return goes to
   `0x0037c2fc(1, 0x3d, ret, 0)`.
4. It ends with `0x003df3b8(0x16130003, 2)` and a tail branch to `0x003df394`.

`0x003df3b8` receives `0x16130002` at the start of the set wrapper and `0x16130003` at
the end of the clear wrapper. This pass does not interpret them.

### Callers of the two kikilog wrappers

- `0x004e7306` calls the set wrapper at `0x004e730e`. `0x004e72d2` calls the clear
  wrapper at `0x004e72da`. Each passes its `r0` (kept in `r5`).
- Each then computes `0x004e7284(this + 0x84)` and reads the byte at `this + 0x8d`. It
  calls `0x003fe394(this, 0xc, K, byte, result, 0, 0, 0)`, with `K = 0x217` (set) or
  `0x22b` (clear).
- The 14-case switch `0x004e7754` dispatches on `r1`:
  - `r1 == 4` → `b.w 0x004e7306` (set), at `0x004e77a0`;
  - `r1 == 5` → `b.w 0x004e72d2` (clear), at `0x004e77a8`;
  - `r1 > 13` branches to `0x004e77ec`.
- The switch's address sits in the function-pointer table word `0x01341bb4`
  (`R_ARM_RELATIVE` → `0x004e7755`).
- The function `0x004e7340` calls clear and then set, between `testmode_debugPrint`
  calls (PLT `0x000fe3c4`). The script finds no branch and no relocated word that
  reaches it.

### `InfraCameraProfile::ReleaseInstance()` — guarded by the library handle

The site is in `0x003e304c`, reached by `bl` at `0x003e3092` from `0x003e308c`:

1. It forms the GOT base, then calls
   `osal_unreg_msg_queue_cb(0x015b043e, [0x013ef03c] + 0x14)`:
   - `0x015b043e` is an unrelocated constant at `0x003e307c`;
   - GOT `0x0136d694` (`R_ARM_RELATIVE`) points to the object pointer cell `0x013ef03c`.
2. It loads the cell `0x013ef038` through GOT `0x0136ee40` (`R_ARM_RELATIVE`). E8571
   identifies this as the `dlopen` handle of `libInfraCameraProfile.so`.
3. If the handle is non-zero, it calls `ReleaseInstance()` at `0x003e306a`, then
   `dlclose(handle)` (PLT `0x001012c8`), and stores 0 into the cell.
   - The call sets no argument; `r0` still holds the unreg return value. The provider
     (`0x0000672d`, 128 B) overwrites `r0` at once, so it does not consume `r0`, which
     matches a static member.
   - The return value is ignored.
4. Back in `0x003e308c`, if `[0x013ef03c]` is non-zero, it calls the object's second
   vtable entry (`[[obj] + 4]`) with `r0 = obj`, and clears the cell.

`0x003e308c` is reached only by `b.w` at `0x003ca8a8`, from the 12-byte function
`0x003ca8a0`. That function sits just before the exported
`CameraProfileServiceIf::activate` (`0x003ca8ac`) and has no `.dynsym` export. It is
called by `bl` at `0x003fd5e8` in `0x003fd594`, whose address is the `R_ARM_RELATIVE`
table word `0x0133e444`.

This teardown is distinct from the `activate(false)` path of E8571, which is
`0x003e30b4`: `infra_cameraProfile_exit` plus `dlclose` on the same handle cell.

## Grade

The six imports go from `UNMAPPED` to `DECOMPILED`, citing E8518 (provider attribution)
and this record (sites and caller handoffs).

All evidence is static disassembly, so per hazard HOBJ03 no row goes above `DECOMPILED`.
No `SPEC_READY` is claimed: no original-code replay was run.

## Assumptions

- Instruction boundaries come from linear Thumb disassembly of each named function from
  its first instruction. The branch census does not depend on them, because it tests
  every halfword.
- The provider readings are limited to argument use and return-code shape. Their inner
  calls were not resolved.

## Open

- Who invokes `0x004e7754`, `0x003fd594`, `0x00104968` and `.init` at runtime, and in
  what order. The tables and `.init_array` are located; their consumers are not
  established here.
- Whether `0x0030ce7c` and `0x004e7340` are reachable at all. No static reference was
  found.
- The meaning of the queue constants `0x008702e5` and `0x015b043e`, and of the
  `0x0037c2fc` and `0x003fe394` report arguments.
- Whether the camera process's global scope contains the three out-of-closure provider
  libraries; this is carried over from E8518.
- The provider internals, and the behaviour of the callback `0x0037c380`.

## Reproduction

Run `python -m tools.research.knowledge_map query <symbol>` for each import first.

Save the script below as `artifacts/analysis/e2400001.py`, and run
`python -I artifacts/analysis/e2400001.py` from the repository root (about 6 s). Two
runs gave identical output.

```python
from hashlib import sha256
from pathlib import Path
import struct
from elftools.elf.elffile import ELFFile
from elftools.elf.relocation import RelocationSection

LIB = "0700_part_image/dev/nflasha15_unpacked/lib/"
def find(name, digest):
    path = next(Path("firmware").rglob(LIB + name))
    raw = path.read_bytes()
    assert sha256(raw).hexdigest() == digest, name
    return path, raw

path, raw = find("libObj.so", "60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1")
elf = ELFFile(path.open("rb"))
dynsym = elf.get_section_by_name(".dynsym")
loads = [s for s in elf.iter_segments() if s["p_type"] == "PT_LOAD"]
def word(va):
    for s in loads:
        if s["p_vaddr"] <= va < s["p_vaddr"] + s["p_filesz"]:
            return struct.unpack_from("<I", raw, s["p_offset"] + va - s["p_vaddr"])[0]

rel, slot_sym = {}, {}
for sec in elf.iter_sections():
    if isinstance(sec, RelocationSection):
        for r in sec.iter_relocations():
            name = dynsym.get_symbol(r["r_info_sym"]).name if r["r_info_sym"] else ""
            rel[r["r_offset"]] = (r["r_info_type"], name)
            if r["r_info_type"] == 22:
                slot_sym[r["r_offset"]] = name

WANT = ["_Jv_RegisterClasses", "__gmon_start__", "arch_phys_to_cache",
        "kikilog_set_notify_cb", "kikilog_clear_notify_cb",
        "_ZN18InfraCameraProfile15ReleaseInstanceEv"]
print("relocations")
for off in sorted(rel):
    kind, name = rel[off]
    if name in WANT:
        print(f"  {name} r_offset {off:#x} type {kind}")

# Decode every ARM PLT stub (add ip,pc / add ip,ip / ldr pc,[ip]!) to its GOT slot,
# and accept the Thumb "bx pc; nop" veneer at stub-4 as a second entry (HOBJ02).
plt = elf.get_section_by_name(".plt"); pa, pd = plt["sh_addr"], plt.data()
def rot(w):
    r, v = 2 * ((w >> 8) & 15), w & 255
    return ((v >> r) | (v << (32 - r))) & 0xFFFFFFFF if r else v
stub_sym, off = {}, 20
while off + 12 <= len(pd):
    w0, w1, w2 = struct.unpack_from("<III", pd, off)
    if (w0 >> 12, w1 >> 12, w2 >> 12) == (0xE28FC, 0xE28CC, 0xE5BCF):
        va = pa + off
        sym = slot_sym.get(va + 8 + rot(w0) + rot(w1) + (w2 & 0xFFF))
        stub_sym[va] = sym
        if struct.unpack_from("<HH", pd, off - 4) == (0x4778, 0x46C0):
            stub_sym[va - 4] = sym
        off += 12
    else:
        off += 4
print("plt entries")
for va in sorted(stub_sym):
    if stub_sym[va] in WANT:
        print(f"  {stub_sym[va]} {va:#x}")

def branches(section, targets):
    s = elf.get_section_by_name(section); base, data = s["sh_addr"], s.data()
    out = []
    for i in range(0, len(data) - 3, 2):
        h1, h2 = struct.unpack_from("<HH", data, i)
        if h1 & 0xF800 != 0xF000 or not h2 & 0x8000:
            continue
        S, J1, J2 = (h1 >> 10) & 1, (h2 >> 13) & 1, (h2 >> 11) & 1
        imm = (S << 24) | ((1 ^ J1 ^ S) << 23) | ((1 ^ J2 ^ S) << 22) | ((h1 & 0x3FF) << 12) | ((h2 & 0x7FF) << 1)
        imm -= (1 << 25) if S else 0
        pc, kind = base + i + 4, h2 & 0x5000
        if kind == 0x5000: t, k = pc + imm, "bl"
        elif kind == 0x4000: t, k = ((pc & ~3) + imm) & ~3, "blx"
        elif kind == 0x1000: t, k = pc + imm, "b.w"
        else: continue
        if t in targets:
            out.append((base + i, k, t))
    return out

stubs = {va for va, s in stub_sym.items() if s in WANT}
print("thumb branches into these PLT entries (.init/.text/.fini, every halfword)")
for sec in (".init", ".text", ".fini"):
    for site, k, t in branches(sec, stubs):
        print(f"  {site:#x} {k} {t:#x} {stub_sym[t]}")
arm = []
for sec in (".init", ".text", ".fini"):
    s = elf.get_section_by_name(sec); base, data = s["sh_addr"], s.data()
    for i in range(0, len(data) - 3, 4):
        w = struct.unpack_from("<I", data, i)[0]
        if (w >> 24) & 15 in (10, 11) or w >> 25 == 0x7D:
            o = w & 0xFFFFFF; o -= (1 << 24) if o & 0x800000 else 0
            t = base + i + 8 + (o << 2) + ((((w >> 24) & 1) << 1) if w >> 25 == 0x7D else 0)
            if t in stubs: arm.append(base + i)
absw = [s["p_vaddr"] + i for s in loads for i in range(0, s["p_filesz"] - 3, 4)
        if struct.unpack_from("<I", raw, s["p_offset"] + i)[0] & ~1 in stubs]
print(f"arm-mode branches into them: {len(arm)}; absolute words naming them: {len(absw)}")

GOT = 0x0136A320
print("GOT-relative literal for each GLOB_DAT slot")
text = elf.get_section_by_name(".text"); tdata = text.data()
for name, slot in (("__gmon_start__", 0x013713A4), ("_Jv_RegisterClasses", 0x01371F6C)):
    lit = struct.pack("<I", slot - GOT)
    hits, j = [], tdata.find(lit)
    while j != -1:
        if j % 4 == 0:
            hits.append(text["sh_addr"] + j)
        j = tdata.find(lit, j + 1)
    print(f"  {name} slot {slot:#x} = GOT+{slot - GOT:#x}; literal at {[hex(h) for h in hits]}; file word {word(slot):#x}")

print("callers of the wrapper functions (bl/blx/b.w, and R_ARM_RELATIVE words)")
wrappers = {0x00104910: "gmon init helper", 0x00104968: "frame_dummy-shaped", 0x0030CE7C: "arch thunk",
            0x0037C3FC: "kikilog set wrapper", 0x0037C458: "kikilog clear wrapper",
            0x003E304C: "camera-profile release", 0x003E308C: "camera-profile teardown",
            0x003CA8A0: "12-byte stub", 0x004E72D2: "clear caller", 0x004E7306: "set caller",
            0x004E7754: "14-way switch", 0x004E7340: "clear-then-set"}
for sec in (".init", ".text", ".fini"):
    for site, k, t in branches(sec, set(wrappers)):
        print(f"  {site:#x} {k} {t:#x} ({wrappers[t]})")
for off in sorted(rel):
    if rel[off][0] == 23 and (word(off) or 0) & ~1 in wrappers:
        print(f"  R_ARM_RELATIVE {off:#x} -> {word(off):#x} ({wrappers[word(off) & ~1]})")
# PC-relative references to the arch thunk: add rN, pc with a literal within 1 KiB,
# 16-bit adr, and 32-bit adr.w (add/sub forms)
pcrel, tb = [], text["sh_addr"]
for i in range(0, len(tdata) - 3, 2):
    h, h2 = struct.unpack_from("<HH", tdata, i)
    if h & 0xFF78 == 0x4478:
        for t in (0x0030CE7C, 0x0030CE7D):
            lit = struct.pack("<I", (t - (tb + i + 4)) & 0xFFFFFFFF)
            j = tdata.find(lit, max(0, i - 1024), i + 1028)
            while j != -1:
                if j % 4 == 0: pcrel.append(tb + i)
                j = tdata.find(lit, j + 1, i + 1028)
    if h & 0xF800 == 0xA000 and ((tb + i + 4) & ~3) + ((h & 0xFF) << 2) == 0x0030CE7C:
        pcrel.append(tb + i)
    if h & 0xFBFF in (0xF20F, 0xF2AF) and not h2 & 0x8000:
        imm = ((h >> 10) & 1) << 11 | ((h2 >> 12) & 7) << 8 | (h2 & 0xFF)
        base = (tb + i + 4) & ~3
        if (base + imm if h & 0xFBFF == 0xF20F else base - imm) & ~1 == 0x0030CE7C:
            pcrel.append(tb + i)
print(f"pc-relative references to 0x30ce7c: {len(pcrel)}")
print("selected literal words (value, relocation)")
for va in (0x0037C44C, 0x0037C450, 0x0037C454, 0x0037C4A0, 0x0037C4A4, 0x003E307C,
           0x0136D694, 0x0136EE40, 0x012FDAFC):
    print(f"  {va:#x} {word(va):#x} {rel.get(va)}")

print("providers")
for name, digest, syms in (
    ("libInfraKikiLogGenerator.so", "ecd227dc9c038e33da7fb0ead4157b01c0ece549ca49259968b010bc716e8741",
     ("kikilog_set_notify_cb", "kikilog_clear_notify_cb")),
    ("libInfraCameraProfile.so", "2b994f408b48a6cba8b55e5a30cfe3d18050b0f93447a6b9e5dbde7bf3b3ae71",
     ("_ZN18InfraCameraProfile15ReleaseInstanceEv",)),
):
    p, _ = find(name, digest)
    for s in ELFFile(p.open("rb")).get_section_by_name(".dynsym").iter_symbols():
        if s.name in syms:
            print(f"  {name} {s.name} {s['st_value']:#x} size {s['st_size']} {s['st_info']['type']}")
```

Expected output:

```text
relocations
  kikilog_set_notify_cb r_offset 0x136b310 type 22
  kikilog_clear_notify_cb r_offset 0x136b954 type 22
  _ZN18InfraCameraProfile15ReleaseInstanceEv r_offset 0x136bbfc type 22
  arch_phys_to_cache r_offset 0x136bce4 type 22
  __gmon_start__ r_offset 0x136bd0c type 22
  __gmon_start__ r_offset 0x13713a4 type 21
  _Jv_RegisterClasses r_offset 0x1371f6c type 21
plt entries
  kikilog_set_notify_cb 0xffd84
  kikilog_clear_notify_cb 0x101158
  _ZN18InfraCameraProfile15ReleaseInstanceEv 0x1019a4
  arch_phys_to_cache 0x101c7c
  arch_phys_to_cache 0x101c80
  __gmon_start__ 0x101d00
  __gmon_start__ 0x101d04
thumb branches into these PLT entries (.init/.text/.fini, every halfword)
  0x10491a b.w 0x101d00 __gmon_start__
  0x30ce86 b.w 0x101c7c arch_phys_to_cache
  0x37c42c blx 0xffd84 kikilog_set_notify_cb
  0x37c45e blx 0x101158 kikilog_clear_notify_cb
  0x3e306a blx 0x1019a4 _ZN18InfraCameraProfile15ReleaseInstanceEv
arm-mode branches into them: 0; absolute words naming them: 0
GOT-relative literal for each GLOB_DAT slot
  __gmon_start__ slot 0x13713a4 = GOT+0x7084; literal at ['0x104924']; file word 0x0
  _Jv_RegisterClasses slot 0x1371f6c = GOT+0x7c4c; literal at ['0x104988']; file word 0x0
callers of the wrapper functions (bl/blx/b.w, and R_ARM_RELATIVE words)
  0xfcb32 bl 0x104910 (gmon init helper)
  0x3ca8a8 b.w 0x3e308c (camera-profile teardown)
  0x3e3092 bl 0x3e304c (camera-profile release)
  0x3fd5e8 bl 0x3ca8a0 (12-byte stub)
  0x4e72da bl 0x37c458 (kikilog clear wrapper)
  0x4e730e bl 0x37c3fc (kikilog set wrapper)
  0x4e736a bl 0x4e72d2 (clear caller)
  0x4e7370 bl 0x4e7306 (set caller)
  0x4e77a0 b.w 0x4e7306 (set caller)
  0x4e77a8 b.w 0x4e72d2 (clear caller)
  R_ARM_RELATIVE 0x12fd6c0 -> 0x104969 (frame_dummy-shaped)
  R_ARM_RELATIVE 0x1341bb4 -> 0x4e7755 (14-way switch)
pc-relative references to 0x30ce7c: 0
selected literal words (value, relocation)
  0x37c44c 0x8702e5 None
  0x37c450 0x13ee464 (23, '')
  0x37c454 0x37c381 (23, '')
  0x37c4a0 0x13ee464 (23, '')
  0x37c4a4 0x8702e5 None
  0x3e307c 0x15b043e None
  0x136d694 0x13ef03c (23, '')
  0x136ee40 0x13ef038 (23, '')
  0x12fdafc 0x0 None
providers
  libInfraKikiLogGenerator.so kikilog_clear_notify_cb 0xbe5 size 36 STT_FUNC
  libInfraKikiLogGenerator.so kikilog_set_notify_cb 0xbb5 size 48 STT_FUNC
  libInfraCameraProfile.so _ZN18InfraCameraProfile15ReleaseInstanceEv 0x672d size 128 STT_FUNC
```

Disassembly of the functions named above (for example `0x0037c3fc`, 92 B; `0x0037c458`,
84 B; `0x003e304c`, 64 B; `0x00104910`, 24 B; `0x00104968`, 36 B; `0x0030ce7c`, 14 B;
`0x004e7754`) uses Capstone in Thumb mode on the same file. The provider functions are
disassembled at the `.dynsym` values and sizes listed above.
