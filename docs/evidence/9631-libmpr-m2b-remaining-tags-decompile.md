# E9631 - libmpr.so M2B remaining 7 tags decompile (DSCMP4MMGR, MPF_CLIPPROFILE_MP4, PlayMovieFtCtrl*, XAVC*)

2026-12-10. Offline static analysis of the packaged ILCE-6400 2.00 updater `libmpr.so`. No camera, USB, service mode, or network access. No proprietary firmware string text is reproduced below; only `[TAG]` identifiers, ELF virtual addresses, instruction decodes, struct offsets, and external symbol names are recorded.

This record advances the remaining 7 `LOCATED` tags of shard `M2B` (`M2B_xavcs_mp4_muxer.json`) to `DECOMPILED`: `DSCMP4MMGR`, `MPF_CLIPPROFILE_MP4`, `PlayMovieFtCtrlMp4`, `PlayMovieFtCtrlXavc`, `XAVC`, `XAVC_PROXY`, and `XAVC_PXSTYLE`.

## Inputs

| Input | Identity |
| --- | --- |
| Updater installer | `Update_ILCE6400V200.exe` (314,230,712 B), unpacked via `tools.research.unpack_firmware` and `ma1co/fwtool.py` (`cdba742b73eed5981480c326aeb30033aabf0223`) |
| `libmpr.so` | `firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so`, 12,740,352 B, SHA-256 `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12` |
| `.text` | ELF VA `0x00193560`, size `0x007ca814` |
| SQLite index | `artifacts/analysis/libmpr-map/libmpr_map.sqlite` built via `python -m tools.research.libmpr_indexer build ... --out artifacts/analysis/libmpr-map` |
| Disassembler / ELF | Capstone 5.0.9 (`CS_ARCH_ARM` + `CS_MODE_THUMB`), pyelftools 0.33, Python 3.15.2 |

## Commands

```bash
venv/bin/python -m tools.research.unpack_firmware "/Users/axlcorpuz/Pictures/a6400researchthings/Update_ILCE6400V200.exe"
venv/bin/python -m tools.research.libmpr_indexer build \
  firmware/extracted_Update_ILCE6400V200/firmware.tar_unpacked/0700_part_image/dev/nflasha15_unpacked/lib/libmpr.so \
  --out artifacts/analysis/libmpr-map
venv/bin/python -m tools.research.knowledge_map query M2B
venv/bin/python -m tools.research.knowledge_map query XAVC_PROXY
venv/bin/python -m tools.research.knowledge_map query PlayMovieFtCtrlXavc
venv/bin/python -m tools.research.knowledge_map query DSCMP4MMGR
venv/bin/python -m tools.research.knowledge_map query MPF_CLIPPROFILE_MP4
```

## Results

### 1. `DSCMP4MMGR` (`0x00af6897`) — `_ZN9MMgr_McmdC1EN4MMgr8MMgrTypeEN3MPR10DeviceTypeEm` (`0x00786a14..0x00786afc`, 232 B)

- **Literal-pool reference:** `0x00786a8e` (`ldr r3, [pc, #0x5c]`) loads `[0x00786aec] = 0x00af6897`.
- **Direct `BL` callers (3):** `0x0076734c`, `0x0079c144`, `0x007a031e`.
- **Behavior:**
  - Constructor `(this=r0, MMgrType=r1, DeviceType=r2, r3)` sets `[this] = 0x00af6628`, clears 5-slot handler tables at `0x00cea7a4` and `0x00cea764` plus `0x00cea058` to `0x0078696d`, and initializes `[this + 0x04] = 0x00b1565d`.
  - Dispatches on `MMgrType` (`r1`): `1` checks `DeviceType` `1`/`7`; `2` uses a `tbb [pc, r2]` on `(DeviceType - 2)` (`0..7`); `5` selects `0x00af6897` (`DSCMP4MMGR`) at `0x00786a8e` and stores it to `[this + 0x04]` (`0x00786aa0`).

### 2. `MPF_CLIPPROFILE_MP4` (`0x00a6e2f0`) — MP4 clip-profile builders (`0x00614d64..0x00614f2c`, `0x00614f2c..0x006150ac`)

- **Function 1 (`0x00614d64..0x00614f2c`, 456 B; `BL` caller `0x00615186`):**
  - Literal-pool reference: `0x00614e36` loads `[0x00614f20] = 0x00a6e2f0`.
  - Checks `[r2 + 0xe1]` (enable byte). If non-zero, selects output sub-record `r6 = r8 + 0x164` when `[r5 + 0xb074] == 1` or `r6 = r8 + 0x148` otherwise, reads input descriptor fields `[r4 + 0xe4]`, `[r4 + 0xe8]`, `[r4 + 0xec]` (`u16`), `[r4 + 0xee]` (`u16`), `[r4 + 0xf0]`, `[r4 + 0xf4]`, `[r4 + 0xf8]`, `[r4 + 0xfc]`, `[r4 + 0x104]`, `[r4 + 0x108]`, `[r4 + 0x10c]`, stores `2` at `[r6 + 0x08]`, and calls `0x006149c8`, `0x00613c00`, `0x00614be0`, and `0x00614c6c` to populate `[r6 + 0x00..0x1a]`.
- **Function 2 (`0x00614f2c..0x006150ac`, 384 B; `BL` caller `0x0061517c`):**
  - Literal-pool reference: `0x00614fc8` loads `[0x006150a0] = 0x00a6e2f0`.
  - Checks `[r2 + 0x110]` (enable byte); if non-zero, logs `[r4 + 0x118..0x12c]` and populates `[r6 + 0x148..0x162]` via `0x006149c8`, `0x00613c00`, `0x00614be0`, and `0x00614c6c` using `[r4 + 0xe4..0x108]`.

### 3. `PlayMovieFtCtrlMp4` (`0x009d0119`) & `PlayMovieFtCtrlXavc` (`0x009d1c68`) — Playback filter-control wrappers

Both tags label symmetric MP4 and XAVC playback filter-control triads:

1. **`PlayMovieFtCtrlMp4` (`0x009d0119`):**
   - `0x003c28b4..0x003c28d4` (32 B; 11 `BL` callers; literal `[0x003c28d0]`): calls `0x0039b408(0x009d0119, 0)` then tail-calls `0x0039b408(this, 0)`.
   - `0x003c28d4..0x003c290c` (56 B; vtable slot `.rodata` `0x009d0404`): calls `[this->vtable + 0x40]`; if `0`, logs via `0x003c28b4`, calls `[this + 0x80]->vtable+0x8(0x1001)`, and if non-null tail-calls `0x003c4634([this + 0x40], result)`.
   - `0x003c2978..0x003c2998` (32 B; 4 `BL` callers; literal `[0x003c2994]`): calls `0x0039b428(0x009d0119, 0)` then tail-calls `0x0039b428(this, 0)`.
2. **`PlayMovieFtCtrlXavc` (`0x009d1c68`):**
   - `0x003c717c..0x003c719c` (32 B; 11 `BL` callers; literal `[0x003c7198]`): symmetric `0x0039b408` wrapper.
   - `0x003c719c..0x003c71d4` (56 B; vtable slot `.rodata` `0x009d1ef4`): symmetric `[this->vtable + 0x40]` / `[this + 0x80]->vtable+0x8(0x1001)` -> `0x003c4634` dispatch.
   - `0x003c7240..0x003c7260` (32 B; 4 `BL` callers; literal `[0x003c725c]`): symmetric `0x0039b428` wrapper.

### 4. `XAVC` (`0x00a5d2a1`, `0x00a5d2c4`) — XAVC stream-slot & buffer-usage helpers

1. **`0x005e61b4..0x005e6478` (708 B; literal `[0x005e6464] = 0x00a5d2a1`):**
   - Requires `r1 == 1` (otherwise logs and returns `0x50000002`).
   - Resolves `[r4 + 0x110]` via `0x005e5e10` into `[r7 + 0x14]`, queries 3 stream slots via `0x005e5de2`/`0x005e5dec`, adjusts `[desc + 0x20]` / `[desc + 0x24]` by `[r4 + 0x104]`, logs descriptor bytes `+0, +1, +6, +7, +8, +0xe, +0xf, +0x10` (tagging `+0` at `0x005e6326`), calls `[r4 + 0xd8]->vtable+0x34(1)`, and runs `0x005e5f08` / `0x005e6118` across the 3 slots.
2. **`0x005e7838..0x005e7a8c` (596 B; literal `[0x005e7a5c] = 0x00a5d2c4`; `BL` caller `0x005dc8ca`):**
   - Copies 15-byte tag prefix `0x00a5d2c4` via `memcpy` (`PLT 0x00192410`), then queries 5 virtual buffer objects at `[r5 + 0xd4]`, `[r5 + 0xdc]`, `[r5 + 0xe0]`, `[r5 + 0xd8]`, and `[r5 + 0xe4]` (`vtable+0x10` total, `vtable+0x24` free) and computes `((total - free) * 100) / total` via `__aeabi_uldivmod` (`PLT 0x00191cc0`).

### 5. `XAVC_PROXY` (`0x00b07185`, `0x00b07b2b`) & `XAVC_PXSTYLE` (`0x00b07b38`) — Stream capability bitmask `0x200` / `0x400`

1. **`0x0079e8cc..0x0079eb40` (628 B; literal `[0x0079eb30] = 0x00b07185`; `BL` caller `0x007a0d80`):**
   - Enumerates up to `0x007a1ca0()` stream entries (`0x007a1be4`), resolves a `u16` capability bitmask via `0x007a1f50`, partitions entries (`u16 == 0`, `u16 == 8`, remaining non-`-1`) into output array `r1` (`*r2 = count`), and logs `XAVC_PROXY` when bit `0x200` is set (`0x0079eaa8`).
2. **`0x007a1cb8..0x007a1f50` (664 B; literals `[0x007a1f38] = 0x00b07b2b`, `[0x007a1f3c] = 0x00b07b38`; 19+ `BL` callers):**
   - Searches the 5-entry `0x0c`-byte table at `0x00ceab14` for `entry[0] == r0`, updates `u16` flags at `[entry + 0x08] = r1`, and logs `XAVC_PROXY` on bit `0x200` (`0x007a1d90`, `0x007a1ea0`) and `XAVC_PXSTYLE` on bit `0x400` (`0x007a1da6`, `0x007a1eb6`).
3. **`0x007a20e8..0x007a221c` (308 B; literals `[0x007a220c] = 0x00b07b2b`, `[0x007a2210] = 0x00b07b38`; `BL` caller `0x007a17ca`):**
   - Iterates `0..0x007a1ca0()` over `0x00ceab14` (`+0x00`, `+0x04`, `+0x08` bitmask), logging `XAVC_PROXY` on bit `0x200` (`0x007a218e`) and `XAVC_PXSTYLE` on bit `0x400` (`0x007a219e`).

## Assumptions and open questions

- **Assumptions:** Thumb-2 disassembly assumes `.ARM.exidx` row starts are valid function entry points (with two inner function boundaries `0x003c28d4`/`0x003c719c` and `0x007a20e8` confirmed via vtable/caller targets) and that 32-bit literal-pool words in `.text` are unshifted link-time VAs in the non-PIC `libmpr.so` layout.
- **Open:** None of these 7 tags are promoted to `SPEC_READY` because no Unicorn original-code replay was executed for them. For `M2B` Open Gate, `MPF_CLIPPROFILE_MP4` (`0x00614d64` / `0x00614f2c`) and the `0x00ceab14` `XAVC_PROXY`/`XAVC_PXSTYLE` stream-capability table remain candidates for future Unicorn replay alongside the `F02` clip-close store-watching frontier.
