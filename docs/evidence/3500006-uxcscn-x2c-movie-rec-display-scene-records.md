# E3500006 — Five X2C recording-display scene record locations and ViewStlrecToInstance

Date: 2026-12-13

## Inputs and scope

Unpacked ILCE-6400 2.00 updater 00016147 (`Update_ILCE6400V200.exe`, 314,230,712 bytes)
via `tools.research.unpack_firmware` with the `ma1co/fwtool.py` checkout at
`cdba742b73eed5981480c326aeb30033aabf0223`. Paths below are relative to
`firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked`.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| `lib/libObj.so` | 20,860,436 | `60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1` |
| `lib/viewUnified2.so` | 11,530,552 | `1e2867b6bff2d4fd4d3b93bacf8c7da0b9a86f266b4ba1763230e33badb6e7f2` |
| `share/app/viewStlrec.uxc` | 32,104 | `f5aaa2f70f9b262b515a529ee2d80bf21928f0898504643cc7f174efa405d4f5` |
| `share/app/viewMoviePb.uxc` | 12,168 | `623df18c29e4a99f166c52c7028795a3b20457e76566104be9e708cbb2280ad7` |
| `share/app/viewPictureProfile.uxc` | 1,292 | `66a66c2b800331e8a76246321888a3264f0249b48aa51df86c8686d4076f2d71` |
| `share/app/viewCustomZebra.uxc` | 1,440 | `9e6bc9543f89f2bb51941baec448d2cea4774602b3e5d678a329dcd537aa9080` |
| `share/app/viewFocusMagnification.uxc` | 8,012 | `1110b158a3781b8961e071d9eafd76afbaa6ebca346463d1b10c6299f152f550` |

The five container hashes equal the `sha256` fields already recorded in
`docs/uxcscn-map/shards/X2C_shooting_rec_playback_scenes.json`. A Phase-0 rebuild
(`uxcscn_indexer build` into `artifacts/analysis/uxcscn-phase0`) reproduces 228
containers (220 `uxc\x07`, 8 `uxd\x07`), and every per-container record equals the
tracked `docs/uxcscn-map/denominators.json` entry (only list order differs).

`knowledge_map query` returned no prior entry for `viewStlrec`, `viewMoviePb`,
`viewPictureProfile` or `viewCustomZebra`; `viewFocusMagnification` matched only its
movie sibling `viewFocusMagnificationMovie.uxc` (UXC06, E9572).

## Original-code mode-0 lookup replay

Method of E9573 and E9632. All five containers carry `uxc\x07` magic, `tag=0x08`
(`table_mode=0`) and offset tables at file offset `0x10`. On Unicorn 2.1.4 (Thumb
mode, one 4 KiB page of `libObj.so` mapped at `0x0079d000`, 256-instruction bound per
call, no imported services or device access), `libObj.so:0x0079d5a4` was called
with `r0 = container + 8` and `r1 = slot`. It returned the expected record pointer
for all 54 occupied slots, `0` for all 70 sparse (`0xffff`) slots, and `0` for all 5
first out-of-range indices (129 calls). Every call returned to the sentinel link
register.

| Container | Valid/total | Base ID | Records start | Populated slots and file offsets |
| --- | ---: | --- | --- | --- |
| `viewStlrec.uxc` | 24/85 | `0x7e008000` | `0xbc` | `0:0xbc 6:0x1a8 7:0x23c 17:0x53c 18:0x8b4 22:0xaa4 24:0xb14 37:0xc70 38:0xd30 39:0x1674 40:0x2010 41:0x29d4 42:0x3394 50:0x3ddc 53:0x4858 55:0x528c 56:0x5cdc 57:0x6798 78:0x719c 79:0x73c8 80:0x7470 81:0x751c 83:0x7c4c 84:0x7cf8` |
| `viewMoviePb.uxc` | 16/19 | `0x7e040000` | `0x38` | `2:0x38 3:0x1d0 5:0x418 6:0x5cc 7:0xad0 8:0xd78 9:0x1000 10:0x146c 11:0x15e8 12:0x1a50 13:0x1cc0 14:0x1ef8 15:0x2180 16:0x2334 17:0x28d0 18:0x2dd4` (slots `0,1,4` sparse) |
| `viewPictureProfile.uxc` | 5/8 | `0x7e15e000` | `0x20` | `2:0x20 4:0x114 5:0x274 6:0x3d0 7:0x478` (slots `0,1,3` sparse) |
| `viewCustomZebra.uxc` | 2/2 | `0x7e16a000` | `0x14` | `0:0x14 1:0x4f4` |
| `viewFocusMagnification.uxc` | 7/10 | `0x7e010000` | `0x24` | `0:0x24 1:0x51c 2:0x988 3:0xdfc 4:0x12dc 5:0x182c 9:0x1d14` (slots `6,7,8` sparse) |

`viewStlrec.uxc` sparse slots (61): `1–5, 8–16, 19–21, 23, 25–36, 43–49, 51, 52, 54,
58–77, 82`.

Every one of the 54 records begins with a 64-byte header whose `res_id` equals
`0x7e000000 | (file_id << 13) | slot`, with little-endian words `2`, `9` and `0x38`
at record-relative offsets `+0x0c`, `+0x14` and `+0x1c`, and with the word at
`+0x24` equal to the word at `+0x28`. The word at `+0x20` differs from `+0x24` in
every record of this slice (for example `viewStlrec.uxc` slot `79`: `0x9f` vs `0xa0`;
`viewFocusMagnification.uxc` slot `0`: `0x3a7` vs `0x4f0`). Its meaning is not
established here.

## `viewUnified2.so` factory disassembly

`viewUnified2.so` has `PT_LOAD` segments `off=0x0 vaddr=0x0 filesz=0x8abbc4` (R+X) and
`off=0x8ac000 vaddr=0x8b4000 filesz=0x252ba8` (R+W). Of the five views, only
`viewStlrec` has an exported `*ToInstance` factory in `.dynsym`; no `.dynsym` symbol
containing `MoviePb`, `PictureProfile`, `CustomZebra` or `FocusMagnification` and
`ToInstance` exists in this library. Disassembly with Capstone 5.0.7 (Thumb mode):

| ELF VA | Symbol | Observed sequence |
| --- | --- | --- |
| `0x0019e1cc` | `ViewStlrecToInstance` (`dynsym` `0x0019e1cd`, size `0x24`) | Saves `r4, r5, r7, lr`, passes `0x8f0` in `r0` to `blx 0x0014f254` (the same target the E9573/E9632 factories call for the object allocation), keeps incoming `r1` in `r5`, passes `(obj, r1)` to `bl 0x00171ad0`, and returns `obj`. Cleanup block at `0x0019e1e6..0x0019e1ec` calls `0x00150794` and `0x001506d8`. |
| `0x00171ad0` | (internal constructor) | Calls `blx 0x00151bfc` on `r0`. Loads the GOT base as PC-relative pool word `0x7d2bbc` + `0x00171ae4` = `0x009446a0` and the slot offset `0x8220`. GOT slot `0x0094c8c0` carries an `R_ARM_RELATIVE` relocation with stored value `0x008ded88` (no `.dynsym` name). Stores `0x008ded88 + 8` to `[obj]` and `0x008ded88 + 0x1c8` to `[obj + 0x28]`. Calls `blx 0x00150554` on `obj + 0x38c`, `obj + 0x39c` and `obj + 0x3ac`, `bl 0x00586068` on `obj + 0x3dc`, then `blx 0x00152c64(obj, 1)`, and returns `obj`. The unwind path destroys the same members in reverse (`0x00586014`, `0x00155bec` ×3, `0x00155ebc`). |

E9632's `ViewShootingInfoDisp` constructor ends with `blx 0x00152c64(obj, 0)`; this
constructor passes `1`. What the second argument selects is not established.

## Grade

The five containers (`viewStlrec.uxc`, `viewMoviePb.uxc`, `viewPictureProfile.uxc`,
`viewCustomZebra.uxc`, `viewFocusMagnification.uxc`) are promoted from `UNMAPPED` to
`LOCATED`: their record table roles and record offsets are verified by the original
lookup code. They are not `DECOMPILED`, because the variable-length widget payload
after each `+0x38` body offset is not decoded.

## Assumptions

- The replay maps only the `libObj.so` page holding `0x0079d5a4`; the function
  touches no other code or data in these 129 calls (each call returns to the sentinel
  within the bound).
- `r0 = container + 8` is the argument convention established in E9573; the runtime
  `ResourceManager` caller is not replayed here.
- Thumb decoding of `viewUnified2.so` from offset 0 relies on `vaddr == offset` for the
  first `PT_LOAD` segment, shown by the program header above.

## Open

- Which `viewUnified2.so` classes consume `viewMoviePb.uxc`, `viewPictureProfile.uxc`,
  `viewCustomZebra.uxc` and `viewFocusMagnification.uxc` (no exported factory found).
- Which `viewStlrec.uxc` scene IDs the `0x00171ad0` object selects at run time, and
  whether any of them depends on `isPanelAspect16_9` (VWU05, E9377) or on the movie
  recording frame size.
- The widget/tag bytecode after `+0x38` in every record, and the meaning of the
  `+0x20` word.

## Reproduction

Run from the repository root with Python 3.15.2, Capstone 5.0.7, Unicorn 2.1.4 and
pyelftools.

```bash
python -m tools.research.unpack_firmware "<path>/Update_ILCE6400V200.exe"
root=firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked
python -m tools.research.uxcscn_indexer build --app-dir "$root/share/app" \
  --out artifacts/analysis/uxcscn-phase0
for q in viewStlrec viewMoviePb viewPictureProfile viewCustomZebra viewFocusMagnification 0x0079d5a4; do
  python -m tools.research.knowledge_map query "$q"
done
python - "$root" viewStlrec.uxc viewMoviePb.uxc viewPictureProfile.uxc \
  viewCustomZebra.uxc viewFocusMagnification.uxc <<'PY'
from hashlib import sha256
from pathlib import Path
from struct import unpack_from
import sys

from unicorn import Uc, UC_ARCH_ARM, UC_MODE_THUMB, UC_PROT_READ, UC_PROT_EXEC
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

root = Path(sys.argv[1])
lib = (root / "lib/libObj.so").read_bytes()
assert sha256(lib).hexdigest() == "60ffd2b0f31f4bc139a7c13a4f62c25cdeb6a531ad5ef35df48471e6e36e88b1"
code, input_base, stack, stop = 0x79d000, 0x10000000, 0x20000000, 0x30000000
total = 0
for name in sys.argv[2:]:
    data = (root / "share/app" / name).read_bytes()
    tag, _, file_id, packed = unpack_from("<BBHI", data, 8)
    assert data[:4] == b"uxc\x07" and tag & 3 == 0
    count = packed & 0x1fff
    table = 8 + (tag & 0x7c)
    base = table + ((packed >> 11) & 0x7ffc)
    uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    uc.mem_map(code, 0x1000, UC_PROT_READ | UC_PROT_EXEC)
    uc.mem_write(code, lib[code:code + 0x1000])
    uc.mem_map(input_base, (len(data) + 0xfff) & ~0xfff, UC_PROT_READ)
    uc.mem_write(input_base, data)
    uc.mem_map(stack, 0x1000)
    for slot in range(count + 1):
        expected = 0
        if slot < count:
            encoded, = unpack_from("<H", data, table + slot * 2)
            if encoded != 0xffff:
                offset = base + encoded * 4
                header = unpack_from("<16I", data, offset)
                assert header[0] == (0x7e000000 | file_id << 13 | slot)
                assert (header[3], header[5], header[7]) == (2, 9, 0x38)
                assert header[9] == header[10]
                expected = input_base + offset
        uc.reg_write(UC_ARM_REG_R0, input_base + 8)
        uc.reg_write(UC_ARM_REG_R1, slot)
        uc.reg_write(UC_ARM_REG_SP, stack + 0x1000)
        uc.reg_write(UC_ARM_REG_LR, stop | 1)
        uc.emu_start(0x79d5a5, stop, count=256)
        assert uc.reg_read(UC_ARM_REG_PC) == stop
        assert uc.reg_read(UC_ARM_REG_R0) == expected, (name, slot)
        total += 1
    print(name, sha256(data).hexdigest(), count + 1, "passed")
print("total", total)
PY
python - "$root" <<'PY'
import sys
from capstone import Cs, CS_ARCH_ARM, CS_MODE_THUMB

data = open(sys.argv[1] + "/lib/viewUnified2.so", "rb").read()
md = Cs(CS_ARCH_ARM, CS_MODE_THUMB)
for start, end in ((0x19e1cc, 0x19e1f0), (0x171ad0, 0x171b50)):
    for insn in md.disasm(data[start:end], start):
        print(f"{insn.address:#010x} {insn.mnemonic} {insn.op_str}")
PY
```

Expected replay output: five `passed` lines with the SHA-256 values above and
`total 129`.
