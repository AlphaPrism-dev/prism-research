# E9631 - libmpr.so M2B remaining 7 LOCATED tag decompile (`DSCMP4MMGR`, `MPF_CLIPPROFILE_MP4`, `PlayMovieFtCtrl*`, `XAVC*`)

2026-12-10. Offline static analysis of the packaged ILCE-6400 2.00 updater `libmpr.so`. No camera, USB, service mode, or network access. No proprietary firmware string text is reproduced below; only `[TAG]` identifiers, ELF virtual addresses, instruction decodes, struct offsets, and external/exported symbol names are recorded.

This record advances the remaining 7 `LOCATED` tags in shard `M2B` (`M2B_xavcs_mp4_muxer.json`) to `DECOMPILED` (`13/13` M2B tags decompiled): `DSCMP4MMGR`, `MPF_CLIPPROFILE_MP4`, `PlayMovieFtCtrlMp4`, `PlayMovieFtCtrlXavc`, `XAVC`, `XAVC_PROXY`, and `XAVC_PXSTYLE`.

## Inputs

| Input | Identity |
| --- | --- |
| Updater installer | `Update_ILCE6400V200.exe` (314,230,712 B), unpacked via `tools.research.unpack_firmware` and `fwtool.py` |
| `libmpr.so` | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so`, 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `.text` | ELF VA `0x00193560`, size `0x007ca814` |
| SQLite index | `artifacts/analysis/libmpr-map/libmpr_map.sqlite` built via `python -m tools.research.libmpr_indexer build ... --out artifacts/analysis/libmpr-map` |
| Disassembler / ELF | Capstone (`CS_ARCH_ARM` + `CS_MODE_THUMB` / `CS_MODE_ARM`), pyelftools, Python 3.15.2 |

## Commands

```bash
python -m tools.research.unpack_firmware "/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe"
python -m tools.research.libmpr_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so \
  --out artifacts/analysis/libmpr-map
python -m tools.research.knowledge_map query M2B
python -m tools.research.knowledge_map query XAVC
python -m tools.research.knowledge_map query PlayMovieFtCtrlMp4
```

All 14 `.text` references were located via `.rel.dyn` `R_ARM_RELATIVE` literal-pool entries and disassembled with Capstone.

## Results

### 1. `DSCMP4MMGR` (`0x00af6897`) — `_ZN9MMgr_McmdC1EN4MMgr8MMgrTypeEN3MPR10DeviceTypeEm` / `C2` (`0x00786a14..0x00786afc`, 232 B)

- **Literal-pool reference:** `0x00786aec` (`ldr r3, [pc, #0x5c]` at `0x00786a8e`).
- **Signature:** `MMgr_Mcmd::MMgr_Mcmd(MMgr::MMgrType r1, MPR::DeviceType r2, unsigned long r3)` (exported `.dynsym` C2 constructor at `0x00786a14`).
- **Behavior:**
  1. Stores vtable `0x00af6628` at `[this + 0x00]`, initializes three callback tables (`0x00cea7a4` 5 slots, `0x00cea764` 5 slots, `0x00cea058` 1 slot) to `0x0078696d`, and sets a default tag at `[this + 0x04]` (`0x00b1565d`).
  2. Maps `MMgr::MMgrType` (`r1`) to the subsystem tag pointer stored at `[this + 0x04]`:
     - `1`: `[DISCMMGR]` (`0x00af6803`), or `[DISCMMGR][ExtDVD]` (`0x00af680e`) when `DeviceType == 7`.
     - `2`: `tbb` over `DeviceType - 2` (`0..7`) selecting `[AVIMMGR][HDD]`, `[AVIMMGR][MS1]`/`[MS2]` (`r3 == 1`), `[AVIMMGR][SSD]`, `[AVIMMGR][FLASH]`, `[AVIMMGR][NAND]`, `[AVIMMGR][USB]`, or default `[AVIMMGR]`.
     - `3`: `[MMGRCTRL]` (`0x00af68ae`).
     - `5`: `[DSCMP4MMGR]` (`0x00af6897`).
     - `6`: `[BGMMMGR]` (`0x00af68a4`).
     - other: `[UNKOWN]` (`0x00af68b9`).

### 2. `MPF_CLIPPROFILE_MP4` (`0x00a6e2f0`) — Proxy & sub-stream clip-profile builders (`0x00614d64`, `0x00614f2c`)

Both functions take `(r0 = this, r1 = out_profile, r2 = src_param)` and populate a `0x1c`-byte clip-profile slot with `fileType = 2` (`MPF_CLIPPROFILE_MP4`):

1. **`0x00614d64..0x00614efc` (408 B code + pool) — Proxy recording profile builder:**
   - Literal-pool reference at `0x00614f20` (`ldr r0, [pc, #0xe8]` at `0x00614e36`).
   - Checks `uint8_t` flag at `[src_param + 0xe1]`:
     - When non-zero: reads `src_param` fields `+0xec` (u16), `+0xee` (u16), `+0xf0` (u32), `+0xe8` (u32), `+0xfc` (u32), `+0xf4` (u32), `+0xf8` (u32), `+0x10c` (u32). Selects target slot `r6` = `out_profile + 0x164` when `[this + 0xb074] == 1`, otherwise `out_profile + 0x148` (clearing `[out_profile + 0x164] = 0`, `[out_profile + 0x168] = 5`).
     - Populates `[r6 + 0x00] = *(u8*)(src_param + 0xe1)`, `[r6 + 0x08] = 2` (`MPF_CLIPPROFILE_MP4`), `[r6 + 0x0c]` via `0x006149c8`, `[r6 + 0x10]` via `0x00613c00`, `[r6 + 0x18] = *(u16*)(src_param + 0xf8)`, `[r6 + 0x14]` via `0x00614be0`, `[r6 + 0x04]` via `0x00614c6c`, and `[r6 + 0x1a] = ([this + 0xb074] == 1) ? 1 : 0`.
     - When zero: clears `[out_profile + 0x164] = 0`, `[out_profile + 0x168] = 5` (and `[out_profile + 0x148] = 0`, `[out_profile + 0x14c] = 5` if `[src_param + 0x110] == 0`).
2. **`0x00614f2c..0x00615080` (340 B code + pool) — Sub-stream recording profile builder:**
   - Literal-pool reference at `0x006150a0` (`ldr r0, [pc, #0xd4]` at `0x00614fc8`).
   - Checks `uint8_t` flag at `[src_param + 0x110]`: when non-zero, reads `src_param` fields `+0x11c` (u16), `+0x11e` (u16), `+0x120` (u32), `+0x118` (u32), `+0x12c` (u32), `+0x124` (u32), `+0x128` (u32), and populates `out_profile + 0x148` (`+0x148 = flag`, `+0x150 = 2`, `+0x154` via `0x006149c8`, `+0x158` via `0x00613c00`, `+0x160 = *(u16*)(src_param + 0xf8)`, `+0x15c` via `0x00614be0`, `+0x14c` via `0x00614c6c`, `[+0x162] = 0`).

### 3. `PlayMovieFtCtrlMp4` (`0x009d0119`) & `PlayMovieFtCtrlXavc` (`0x009d1c68`) — Playback filter-control log wrappers

Each tag has an identical pair of log wrappers called by neighboring playback filter-control methods:

- **`PlayMovieFtCtrlMp4` (`0x009d0119`):**
  - `0x003c28b4..0x003c28d4` (pool `0x003c28d0`): logs prefix `0x009d0119` via `0x0039b408(prefix, 0)` then tail-calls `0x0039b408(msg, 0)`. Called at `0x003c28e4` inside `0x003c28d4` when `[r0]->vtable[+0x40]()` returns `0`, before `[r4 + 0x80]->vtable[+0x08](0x1001)`.
  - `0x003c2978..0x003c2998` (pool `0x003c2994`): logs prefix `0x009d0119` via `0x0039b428(prefix, 0)` then tail-calls `0x0039b428(msg, 0)`.
- **`PlayMovieFtCtrlXavc` (`0x009d1c68`):**
  - `0x003c717c..0x003c719c` (pool `0x003c7198`): structural twin of `0x003c28b4` using `0x0039b408`; called at `0x003c71ac` inside `0x003c719c` before `[r4 + 0x80]->vtable[+0x08](0x1001)`.
  - `0x003c7240..0x003c7260` (pool `0x003c725c`): structural twin of `0x003c2978` using `0x0039b428`.

### 4. `XAVC` (`0x00a5d2a1`, `0x00a5d2c4`) — XAVC recording write-unit dispatcher & buffer usage dumper

1. **`0x005e61b4..0x005e6478` (708 B, pool `0x005e6464 -> 0x00a5d2a1`) — Write-unit dispatcher `(this, writeCount)`:**
   - Rejects `writeCount != 1` with `0x50000002` (pool `0x005e6474`).
   - Calls `0x005e5e10(this, [this + 0x110], &unit_ptr)`. Iterates 3 stream slots (`0..2`) via `0x005e5de2` / `0x005e5dec`; when top-border flag is `1` or `[this + 0x109] != 0`, adds `[this + 0x104]` to `[unit_ptr + 0x20]`, subtracts `[this + 0x104]` from `[unit_ptr + 0x24]`, and clears `[this + 0x109]`.
   - Formats unit bytes at `unit_ptr + {0x00, 0x01, 0x06, 0x07, 0x08, 0x0e, 0x0f, 0x10}` under `[XAVC]` (`0x00a5d2a1`) via `0x005dc4b0`.
   - Calls `[this + 0xd8]->vtable[+0x34](1)` and, on last/divide/relay-stop, calls `0x005e5d1e` and `0x005e5d30`, adding returned bytes to `[unit_ptr + 0x20]`.
2. **`0x005e7838..0x005e7a8c` (596 B, pool `0x005e7a5c -> 0x00a5d2c4`) — Buffer usage dumper `(this)`:**
   - Copies 15-byte tag `0x00a5d2c4` to stack via PLT `0x00192410` (`memcpy` via GOT `0x00c08aac`).
   - Queries 5 virtual buffer objects at `[this + 0xd4]`, `[this + 0xdc]`, `[this + 0xe0]`, `[this + 0xd8]`, `[this + 0xe4]` (`vtable[+0x10]()` total, `vtable[+0x24]()` free) and computes `(used * 100) / total` via PLT `0x00191cc0` (`__aeabi_uldivmod` via GOT `0x00c08850`).

### 5. `XAVC_PROXY` (`0x00b07185`, `0x00b07b2b`) & `XAVC_PXSTYLE` (`0x00b07b38`) — `MMgrCtrl` load-info bitmask & remount ordering

Three functions in `mmgrcontrol` (`MMgrCtrlCmd.cpp`, `MMgrCtrlState.cpp`) manage a 5-entry `12`-byte table at `0x00ceab14` (`+0x00` `mmgrId`, `+0x08` `uint16_t contentMask`) where bit `0x0200` is `XAVC_PROXY` and bit `0x0400` is `XAVC_PXSTYLE` (alongside `0x0001` DVD, `0x0002` AVCHD, `0x0004` M2PS, `0x0008` STILL, `0x0010`/`0x0040`/`0x0080` MP4/XAVC, `0x0100` MXF):

1. **`0x0079e8cc..0x0079eb40` (628 B, pool `0x0079eb30 -> 0x00b07185`) — `GetRemountOrderList`:** Queries `0x007a1ca0` (count), `0x007a1be4` (entries), and `0x007a1f50` (16-bit mask), and reorders remount entries (`mask == 0` first, `mask == 8` second, remainder third), logging bit `0x200` and `0x400`.
2. **`0x007a1cb8..0x007a1f50` (664 B, pools `0x007a1f38 -> 0x00b07b2b`, `0x007a1f3c -> 0x00b07b38`) — `SetMMgrLoadInfo(mmgrId, loadMask)`:** Finds matching `mmgrId` in `0x00ceab14` (`5` entries, stride `0xc`), logs old/new bitmasks including `[XAVC_PROXY]` (`0x200`) and `[XAVC_PXSTYLE]` (`0x400`), stores `loadMask` at `[entry + 0x08]`, and tail-calls `0x007a197c`.
3. **`0x007a2070..0x007a221c` (428 B, pools `0x007a220c -> 0x00b07b2b`, `0x007a2210 -> 0x00b07b38`):** Contains `SetMp4CompositeConfig` (`0x007a2070..0x007a20e8`, validates `mode <= 5` and stores to `0x00ceaa94`, error `0x31000001`) and `DumpMMgrLoadInfo` (`0x007a20e8..0x007a221c`, dumps all `0x00ceab14` entries including bits `0x200` and `0x400`).

## Assumptions and open questions

- **Assumptions:** Thumb-2 disassembly assumes `.ARM.exidx` starts and literal-pool targets in `.text` are unshifted link-time VAs in `libmpr.so`, confirmed by exact `.rel.dyn` `R_ARM_RELATIVE` entries and `.dynsym` matches.
- **Open:** None of these 7 tags are promoted to `SPEC_READY` because no Unicorn original-code replay was executed for them. For Open Gate (`F02`), `MPF_CLIPPROFILE_MP4` (`0x00614d64` / `0x00614f2c`) identifies the `src_param` offsets (`+0xec`/`+0xee` and `+0x11c`/`+0x11e` u16s) feeding the MP4 clip-profile builder, while the runtime store-watch at clip close (`tkhd` `[r5 + 0x5c]` / `[r5 + 0x60]`) remains open.
