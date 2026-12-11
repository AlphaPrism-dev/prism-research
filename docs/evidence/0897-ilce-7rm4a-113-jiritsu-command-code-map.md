# E0897: ILCE-7RM4A 1.13 Jiritsu AdjustControl command-code map re-derived — matches the proven ILCE-7M3 route (`SET_FILE2` `0x10` → `adj_cmd_set_file2` → `dlopen`)

- **Date:** 2026-12-11
- **Status:** static disassembly of the 1.13 `libJiritsu.so` only. **Not run in QEMU, not run on a
  camera.** Firmware is never committed.
- **Firmware:** `libJiritsu.so` from `0700_part_image/.../nflasha15_unpacked/lib/`, SHA-256
  `6c7ae7e7055e50ae862a2cffaff04cdebee81d0d9cb140b1ee1b51adf1685aaf` (166,664 B) — the same binary as
  [E0895](0895-ilce-7rm4a-113-jiritsu-set-file2-first-install-route-candidate.md).
- **Motive:** E0895 §2/§4 left the 1.13 AdjustControl command-code map "not re-derived" — the one
  piece needed to state that the proven [E0811](0811-ilce-7m3-jiritsu-ram-route-and-read-only-partition-capture-on-the-camera.md)
  first-install sequence (`MOUNT` → `SET_FILE_PATH` → `SET_FILE2` of `libJit.so` → `FILE_DELETE2`)
  carries over to the 7RM4A at the code level. This record derives it.

Tags: [S] static disassembly; [I] inference. No [C]: nothing was executed.

## 0. Short answer

- [S] The 1.13 `libJiritsu.so` command dispatcher is at **`0x7028`**: it reads the command halfword at
  message offset **`0x1A`** (`ldrh r3,[r0,#26]`), subtracts one, bounds-checks `≤17`, and branches
  through an 18-entry Thumb `tbb` table at `0x7036` — the exact shape [E0554](0554-a6400a-v101-jiritsu-command-dispatch.md)
  found on the ILCE-6400A.
- [S] The resulting **code map is identical to the ILCE-7M3 4.04 map E0811 used on the camera**:

  | Command | Code (`0x1A` halfword) | 1.13 handler | E0811 7M3 |
  | --- | --- | --- | --- |
  | MOUNT | `0x02` | `cmd_mount` (`0x6440`) | `0x02` ✓ |
  | SET_FILE_PATH | `0x0F` | `adj_cmd_set_file_path` (`0x5218`) | `0x0F` ✓ |
  | SET_FILE2 | `0x10` | `adj_cmd_set_file2` (`0x5a70`) → **`dlopen`** | `0x10` ✓ |
  | GET_FILE2 | `0x11` | `adj_cmd_get_file2` (`0x5f58`) | `0x11` ✓ |
  | FILE_DELETE2 | `0x12` | `cmd_file_delete2` (`0x5e88`) | `0x12` ✓ |

- [S] The full control-flow from the on-wire `SET_FILE2` code to the library load is a chain of direct
  branches, every jump table resolved: **`code 0x10` → top `tbb` idx 15 → `0x7112` → `cmd_high_capacity_send_file`
  → inner `tbb` (`0x6ae6`, `subs #6`) idx 10 → `0x6b20` → `adj_cmd_set_file2` → `blx dlopen`** with
  `r8 = "/tmp/jiritsu/libJit.so"`, `r1 = RTLD_LAZY` (E0895). No data-dependent indirection remains
  unresolved.
- [I] Therefore the E0811 first-install sequence is wired on the 7RM4A 1.13 at the code level. This
  upgrades E0895's "code map not re-derived" caveat to "derived, and equal to the proven route".

## 1. Dispatcher and the two-level table [S]

Top dispatcher (function prologue `0x701c`):

```
7028: 8b43        ldrh  r3, [r0, #26]   ; message offset 0x1A = command halfword
702a: 3b01        subs  r3, #1
702c: 2b11        cmp   r3, #17         ; 18 entries, index 0..17 (codes 1..18)
702e: f200 8086   bhi.w 713e           ; out of range -> error
7032: e8df f003   tbb   [pc, r3]        ; table base 0x7036
```

The top table dispatches each code to a `cmd_*` wrapper; two wrappers sub-dispatch to the
`adj_cmd_*` handlers:

- top table (code → wrapper): `0x02`→`cmd_mount`, `0x03`→`cmd_format`, `0x04`→`cmd_start`,
  `0x05`→`cmd_debug`, `0x06/0x07/0x0C/0x0F/0x10`→`cmd_high_capacity_send_file`,
  `0x08/0x0A/0x0B/0x0D/0x11`→`cmd_high_capacity_get_file`, `0x09`→`cmd_file_delete`,
  `0x0E`→`cmd_factory`, `0x12`→`cmd_file_delete2`, `0x01`→`cmd_mode`.
- `cmd_high_capacity_send_file` inner `tbb` (`0x6ae6`, `ldrh [r0,#26]`, `subs #6`, 11 entries):
  `0x06`→`adj_cmd_set_firm`, `0x07`→`adj_cmd_set_file`, `0x0C`→`adj_cmd_compare_media`,
  **`0x0F`→`adj_cmd_set_file_path`**, **`0x10`→`adj_cmd_set_file2`**.
- `cmd_high_capacity_get_file` inner `tbb` (`0x6ef2`, `subs #8`, 10 entries):
  **`0x11`→`adj_cmd_get_file2`** (`0x6f48`→`blx adj_cmd_get_file2`).

Handler addresses are from the `.dynsym` of this binary (section 0 table).

## 2. What this does and does not establish

- **Establishes:** the on-wire Jiritsu code → handler map for 1.13, and that it equals the map the
  7M3 route was driven with end-to-end on a camera (E0811). Combined with E0895 (`adj_cmd_set_file2`
  → `dlopen(/tmp/jiritsu/libJit.so)`) and [E0896](0896-ilce-7rm4a-113-volatile-ram-route-in-qemu.md)
  (what the dlopened constructor does: the RAM-only loader install), the control path from a
  `SET_FILE2` packet to a live loader is traced at every step except the USB byte transport.
- **Does not establish (all still open, and none resolvable by a QEMU `libJiritsu` run):**
  - **The AdjustControl envelope / `cmd_mask`.** 7M3 sends command `0x4000 | code`, ILCE-7C sends
    `code` alone; the 1.13 value is set by `adjstctl.elf` (which logs "adjust block: 0x%04x,
    code: 0x%04x"), not by the `libJiritsu` table above, and was not derived here.
  - **Service-mode entry and auth** (`senserShellCommand`) on 1.13, and the 7RM4A USB MSC/service
    product IDs.
  - **The USB transport itself** — there is no Senser device in QEMU; E0896 fired the constructor
    with an `LD_PRELOAD` stand-in for exactly this reason.
- Nothing here was executed. No service mode, `SET_FILE2`, `dlopen`, QEMU run or camera.
