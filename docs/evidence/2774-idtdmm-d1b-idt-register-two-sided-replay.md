# E2774 - IDT buffer-address register: av-cam and dmm.ko replay, stopped at dmm.ko's timer request (D1B)

2026-12-08. Offline Unicorn replay for shard `D1B` of
[docs/IDTDMM_RESEARCH_MAP.md](../IDTDMM_RESEARCH_MAP.md). No camera, USB,
service mode, QEMU or network access. Under the
[E0886](0886-tier1-strict-bar-grade-recalibration.md) strict bar, `SPEC_READY`
needs a replayable contract. This record shows how far original code replays
**without supplied replies**, where it stops, and what changes only if a timer
reply is supplied. No D1B state changes.

## Inputs

| Item | Value |
| --- | --- |
| `av-cam.bin` | ILCE-6400 2.00, `0700_part_image/dev/nflasha3_unpacked/av-cam.bin`, SHA-256 `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e` |
| `dmm.ko` | `0700_part_image/dev/nflasha15_unpacked/kmod/dmm.ko`, SHA-256 `c5cb62579f4719bed9248b8e3dabe4d95c6fa57481e07908f10b68098e54a74f` |
| `DmmConfig.bin` | `0800_appli/setting/DmmConfig.bin`, SHA-256 `3e68b4f482ba24fceea1b572c8e2c5ee132f3fdd93ade64e634df47448bd3abd` |
| av-cam harness | `tools/research/avcam_linked_specs.LinkedHarness`, unchanged; it checks its own identities for `osal_uipc.ko`, `liro.ko`, `backup.ko` and `CX62600_UC2.bin` |
| dmm.ko harness | `tools/research/dmm_config_trace.DmmConfigProbe` (cold-module slice), with `dmm_unit_ctrl_Init` run first |
| Tool | `tools/research/idt_register_replay.py` (new) |
| Tests | `tests/test_idt_register_replay.py`: 6 rule tests that always run, plus 5 firmware tests that skip without the extracted updater. All passed here with the updater supplied. |

## Commands and results

| Mode | Command | Result | Receipt SHA-256 (two runs, identical) |
| --- | --- | --- | --- |
| default | `python -m tools.research.idt_register_replay --tar-root <firmware.tar_unpacked> --out artifacts/analysis/idtdmm-map/idt_register_replay.default.json` | `ok=True checks=11/11`, no behaviour supplied | `1de43cb47ae608e7cb6ad92d86189b09125f3a0b99fbb2a6086c3b973de86aa8` |
| conditional | same, plus `--conditional-timer` | `ok=True checks=16/16`, timer used twice | `7791f850905365f6bf75a42ab87819576cb89daa35fe65a072ff1ac3841da8c6` |

Receipts are under `artifacts/` and are not committed.

## 1. Static facts used (read in the code)

- **`0x63b3aa14` (IDT setup, one-time, guard `0x643D1A48`).** It calls the AllocNew wrapper `0x63940be4` with unit `0x20600` (literal), flags 1 and a descriptor at `0x643D16CC`. On success it writes `[desc+8]` (the granted physical base) to `0xF30317C4`, keeps a copy at `0x643D17D8` and returns the guard count.
- **`0x63b37f3c` (read-back).** It reads `0xF30317C4` into `out[0]` and copies two halfwords of the structure returned by `0x63b3bc90` (`0x6443E112`, zero in the image) into `out+4`/`+6`.
- **`0x63b3bc9c` (sibling).** The same pattern with unit `0x346` and register `0xF303159C`.
- **ORIL service slot 176** (table offset `0x2C0`) is `liro.ko`'s `.init.data` reference to `dmm.ko`'s `dmm_direct_call`. The linked harness does not link `dmm.ko`, so in the harness the slot is a `return 0` stub.
- **`dmm_direct_call(B)`** calls `dmm_ctrl_SyncMsg([B], B+4, [B+0x74])`. `dmm_ctrl_SyncMsg` performs these steps:
  1. Copies `min(len, 0x18)` bytes from `B+4` to its message at `+0x0C`.
  2. Zeroes `B+4..`.
  3. Calls `sync_msg_hdlr[opcode](M, R, R+0x10)`.
  4. Copies the reply back with the length from `.text+0x5420`, and returns 0.

The tool reproduces exactly this hand-off. The layout is not assumed: av-cam
itself checks the reply opcode `0x8001` at `B+4`, the status at `B+6` and the
class `0x55` at `B+0xA`.

## 2. Default mode (no supplied replies)

The `dmm.ko` side services only `__memzero`, `memset` and unsigned division (the `DmmConfigProbe` rules); every other import stops the run.

- **Allocator core** (`dmm_unit_ctrl_Alloc` and `dmm_unit_ctrl_Open`, each returning normally, run in a fresh instance in this order):

  | Unit | Handle | Extent (base, size) | Cross-check |
  | --- | --- | --- | --- |
  | `0x20600` | `0x403` | `0x16796000`, `0x25800` | the value DMM12/E0796 saw written to `+0x17C4` (ILCE-7M3, QEMU) |
  | `0x346` | `0x404` | `0x17AE3000`, `0x25800` | |
  | `0x296` (VPH ch51) | `0x405` | `0x14E90000`, `0x10A400` | equals the live `/proc/udm/dmm_units` row in E0870 |
  | `0x280` | `0x406` | `0x202E0000`, `0x2000000` | equals the live row in E0870 |

- **Writer `0x63b3aa14`.** It reaches slot 176 with request `00000500 0100 0000 00060200 ... 5500 0100`: AllocUnitNew, unit `0x00020600`, class `0x55`, flags 1. The original `dmm_ctrl_AllocUnitNewHdlr`, given that message, **does not return**. Call chain at the stop: `dmm_ctrl_AllocUnitNewHdlr` → `dmm_unit_ctrl_SetUnitAccInfo` → `dmm_timer_GetSyscnt` → import `osal_snd_sync_direct(queue 0x910042, request 0x20)` (status `unsupported_kernel_import`). At that point the reply buffer already holds `0x8001`, status 0, handle `0x0403`, class `0x55`, one extent `0x16796000` + `0x25800`. This is an observation of a handler that did not finish, not a delivered reply. No reply goes to av-cam, so av-cam stops at slot 176 and **writes nothing** to the register page.
- **Reader `0x63b37f3c`** (from the harness's boot state). It returns normally and makes exactly one page access, a read of `0xF30317C4` (`0x0` here). That value is stored in `out[0]`.
- **Sibling `0x63b3bc9c`.** It reaches slot 176 with an AllocUnitNew request for unit `0x346` and stops the same way.

## 3. Conditional mode (`--conditional-timer`, opt-in)

These are supplied behaviours, listed in the tool's `ASSUMPTIONS`; any other import still stops the run.
- **Timer:** `dmm_timer_GetSyscnt` gets the counts 1, 2, … in the reply layout it reads (status `+0x14`, count `+0x18`). In `dmm.ko` the count is stored as a log timestamp, a lock time and a unit access time.
- **ULOGIO:** a zero-filled 64 KiB buffer is installed as the ULOGIO buffer.
- **Copy and locks:** `memcpy` is a byte copy, and spin lock and unlock are no-ops. Neither was used on this path.

With those behaviours the handler returns, the reply is copied back as
`dmm_ctrl_SyncMsg` does, and the chain completes. Everything below is
**conditional** on the supplied timer count:
- **Writer:** it writes `0x16796000` to `0xF30317C4` exactly once, sets its copy to `0x16796000` and returns 1. A second call makes no request and no page access.
- **Reader:** it reads `0xF30317C4` = `0x16796000` back into `out[0]`.
- **Sibling:** it writes `0x17AE3000` to `0xF303159C`.

## 4. Failures and assumptions

- **Unsupplied timer service.** Answering the timer request as "service absent" (an error return) is not a way out: `dmm_timer_GetSyscnt` then logs through `dmm_log_Put`, which reads the timer again, and the recursion ends in a stack fault (observed during development).
- **Missing ULOGIO buffer.** Without a supplied ULOGIO buffer, `dmm_unit_ctrl_SetUnitAccInfo` faults on `NULL+0x828`. That point lies after the timer stop, so the default run never reaches it.
- **No module setup.** Running `dmm.ko`'s full controller init (`dmm_ctrl_Init`) needs OSAL message queues (`osal_valloc_msg_wait`) and is not attempted.
- **Supplied values are not evidence.** The timer count and the ULOGIO buffer are supplied values. No state change rests on them.

## 5. Shard effect (`D1B` only)

All three items stay `DECOMPILED`; E2774 is added to each with the reason.

| Item | State | Why not `SPEC_READY` |
| --- | --- | --- |
| `rcraw-idt-register` | `DECOMPILED` | The write/read contract completes only with a supplied timer reply. Without it the `dmm.ko` handler stops at `osal_snd_sync_direct` (queue `0x910042`) and av-cam writes nothing. |
| `rcraw-page` | `DECOMPILED` | Only `+0x17C4` and `+0x159C` are reached, and their writes depend on the same timer reply. The page `0xF3030000`-`0xF3031FFF` has about 150 literal references to dozens of registers. |
| `vph-ch51-buffers` | `DECOMPILED` | The buffer layout replays without supplied behaviour (unit `0x296` at `0x14E90000` + `0x10A400`, matching live QEMU), but the YUV layer geometry is not derived. |

D1B stays at 60.00%, and the overall maturity is unchanged.

## 6. Delivery ledger

`docs/map/coverage.toml` row `U-10` (map area `dmm-idt`, backlog phrase:
`ERR_DMM 0xe0b00` live-view/capture errors on sony-a7m3) stays **partial**. Its
gap, sony-a7m3 capture-path verification (frontier F02), is unchanged by this
record.

## Next boundary

The `dmm.ko` reply path needs the timer service on queue `0x910042`. The next
step is to locate and replay the original handler of that queue (in the kernel
or another module), so `dmm_timer_GetSyscnt` gets a real reply, or else to
observe the register write at runtime. The other page registers and the
channel-51 geometry need their own replays.
