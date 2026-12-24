# E6700005 - ILCE-7M4-RE port follow-up: `=off` controls for the unconditional E6700002 AP/CP changes (`timer-count-reset`, `usbphy-sram-bypass`, `cp-scu-straps`), `xreset-req` and `cp-bootmode` prerequisite refusals, provenance relabels ([O upstream] -> [W]), OSPI/UART/SIO/TCA documentation and stale README text; default boot unchanged

**Date:** 2026-12-13 · **Round:** E6700005 (stream FIX of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** contract-control change in the emulators worktree `emulators-wt-fix` (branch `ilce7m4re/fix` off `fe65c70`, uncommitted): three new default-on `[model]` controls, two init-time refusals, comment/description relabels, README fixes; two private builds and twelve observer-free runs (nine AP, three CP; one AP run failed on a plugin mismatch and is preserved). No camera, USB, serial or flash access. Claim: **C6700005**.

Labels: [O] observed, [O-neg] searched and absent, [I] inferred, [A] chosen, [U] unknown, [W] upstream A7IV lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`), not a6700 evidence.

**Integration status:** pending. The change sits in the worktree branch `ilce7m4re/fix`; the `emulators` main checkout was still at `fe65c70` when this record was filed, and stream MERGE's `merge_report.md` did not exist yet.

**Integration status (updated 2026-12-13):** merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge_report.md`. Stream MERGE applied the FIX, WEBUI, SPI and BOOT patches (in that order) to the working tree of the `emulators` main checkout (still at `fe65c70`, nothing committed) and built `$A6700_QEMU_BUILD/merged/qemu-11.1.4/build/qemu-system-aarch64` (sha256 `513cd932…95de2`); every stream control was reproduced on it (mg-ctl 145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). For this record: `mg-fix` reaches G1 at icount 11,356,163,527 with a byte-identical `uart0.log`, and `mg-cpctl` equals the CP control. The status line above is kept as filed.

Working notes (git-ignored): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/{audit_ap,audit_cp}.md` (the audits this round implements) and `record_fix.md` (the stream's draft). Section 5 was written before the runs; section 5.1 holds the receipts.

## 1 Inputs and tools

- Audits `audit_ap.md`, `audit_cp.md`, sections "mismatches", "deliberate differences", "cheap fixes".
- Emulator worktree `emulators-wt-fix`. Files changed: `emulators/qemu-a6700/hw/arm/sony-a6700.c`, `hw/arm/sony-a6700-cp.c`, `hw/usb/cxd90045_dwc3.c`, `README.md`, `a6700_options.json` (regenerated, `python3 options_manifest.py --check` exit 0). `build_qemu.sh` carries the coordinator's diff, not touched.
- Upstream `artifacts/upstream/ilce-7m4-re-38edb6da/` [W]: `bootrom/CXD90057_Mira_0xFFFF0000.bin` (sha256 `f93eaef4…3fc3`), `bootrom/CXD90058_Cetus_0xFFFF0000.bin` (sha256 `27a06e28…2b89`), `payloads/fastboot/include/scu.h`, `cetus/include/ospi.h`, `cetus/src/ospi.c`, `cetus/include/uart.h`, `src/darwin.c`.
- a6700 GPL v2.00 `drivers/usb/dwc3/core.c`, `cxd-phy.c` (`artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/`).
- Static tool: capstone (venv) on the two ROM files, linear sweep with skipdata.

## 2 Static checks made in this round

- [O, A7IV Mira ROM, static] `0xFFFF0784` (upstream's `led_init`) builds `0xF1388404` (`mov w10, #-0xec80000; movk w10, #0x8404` at `0xFFFF0798`) and stores 1 to SCU `+0x404/+0x4E4/+0x5C8/+0x6A8/+0x788` at `0xFFFF07AC..0xFFFF07BC`. The E6700002 code comment attributed these gate words to "the Mira ROM" but cited a CP-ROM audit; the attribution is now verified on the Mira ROM and the comment cites the address. The same ROM reads BOOTMODE `+0xF10` (bit 5 at `0xFFFF0F2C/0x3C34/0x419C`, bit 4 at `0xFFFF13AC`) [O, not decoded further].
- [O, A7IV Cetus ROM, static] indirect read `0xFFFF0768..0xFFFF0794`: with the driver-config word `[0xFE010030 + 0x14]` non-zero the ROM skips the SRAM fill wait and copies chunks of `0x20000` bytes (`mov w10, #0x20000` at `0xFFFF076C`); completion waits on `+0x60` bit 2 clear (`0xFFFF08B0..0xFFFF08C0`).
- [W, upstream source] `cetus/src/ospi.c:201-245`: `INDRD_START` bit 0, `INDRD_DONE` bit 5, both only written; the AHB window is read at its fixed base; `OSPI_AHB_SIZE 0x10000`; `+0x40` only written `0xFFFFFFFF` at init. `ospi.h:7-11`: the upstream unit reports `2C 5B 1A`; `C2 80 3A` is the expected second source.
- [W, upstream source] `darwin.c:109-148`: the AP SIO ch0 exchange polls `SIO_CTRL` bit 29 until clear (20 ms timeout), `SIO_CFG_ON = 0x01000000` written before and 0 after each exchange.
- [O, GPL source] `core.c:856-884`: `dwc3_core_init` calls `dwc3_core_is_valid` (GSNPSID `0x5533xxxx`/`0x3331xxxx`) before `setup_cxd_uphy`; `core.c:1570-1587`: `dwc3_cxd_init_typec` runs only after `dwc3_core_init` succeeded. Every TCA (`DWC3 + 0x10000`) access in `cxd-phy.c` is behind one of the two.

## 3 Audit items and what each became

| # | Item | Result |
|---|---|---|
| 1a | Timer `+0x04` bit-4 counter reset unconditional | **done**: new `[model]` `timer-count-reset` (default on). `=off` restores the pre-E6700002 path: with `hwtimer-irq=off` a `+0x04` write only logs `flags <- 0x.. (W1C, no source)`. With `hwtimer-irq=on` (default) pre and post are identical code paths [I, by reading the diff]. File-scope switch `a6700_timer_count_reset` (layout-neutral). |
| 1b | USB PHY `0xF1080020` reset value unconditional | **done**: new `[model]` `usbphy-sram-bypass` (default on). `=off` leaves the reset word 0 (pre-E6700002). Bit 18 stays forced on read either way. |
| 1c | ROM relabel unconditional | **no control needed**: text only. The default region is byte- and name-identical to pre-E6700002 (`a6700.otp`, 0x1000 read-only zeros at `0xFFFFB000`); the ROM file mapping is the opt-in `ap-bootrom`. Label changed to [W]/[I]. |
| 1d | DWC3 VER_NUMBER | **no control needed**: returns 0 as the old default case did (which also logged an unimp line); exists only under opt-in `dwc3-gadget`; with GSNPSID `0x5533290A` the GPL probe never reads it. Labels [W]. |
| 2a | `[O upstream …]` labels | **done**: AP `sony-a6700.c` (SCU block comments, BOOTMODE write, timer bit 4, ROM page, USB PHY) and `cxd90045_dwc3.c` relabelled [W]; CP `cp-uart` ch1..3 comment relabelled [W]. |
| 2b | Flash ID `C2 80 3A` source | **done**: `CP_OSPI_FLASH_ID_LO` and the `cp-ospi-nor` block say: value from the cpapp RDID check E9356 [A], which per C1155 is Adam's interface; upstream's unit reported `2C 5B 1A`, `C2 80 3A` only an expected second source [W]; the NOR's own part is [U]. |
| 2c | `cp-bootmode` "bit 0 = BOOT_SERIAL_IN" | **done**: description and SCU comment attribute it to the AP (Mira) BOOTMODE [W upstream `scu.h:64`]; CP bit 0 has no meaning in the model; upstream's CP-side `+0xF20` "NOR enable" is noted [W] as not modelled. |
| 2d | Indirect-read progress/completion bits | **done**: bit 2 "in progress" credited to the A7IV ROM read [O on W input]; `+0x60` bit 5 and `+0x40` bit 2 completion labelled non-upstream assumptions [A]. |
| 2e | BOOTMODE read-only and `+0xF1C/+0xF20` latches | **done (label)**: [W] upstream `scu.h` only, GPL has no such offsets, latches drive nothing. Kept default-on by the owner's decision (section 4). `scu-decode=off` remains the control. |
| 3a | `xreset-req` inert with `gpio-model=off` | **done**: `A6700_DEFON_XRESET_REQ`; a defaulted `xreset-req` is dropped with the standard `default-on options inert` line when `gpio-model=off`; an explicit `xreset-req=on` with `gpio-model=off` exits 1. README documents the interplay (also `models=none`). |
| 3b | `tca` inert without `dwc3-gadget` | **done (documented, verified on GPL source)**: reached only with `dwc3-gadget=on`; GSNPSID not faked. Per the owner decision no drop/refusal logic: `tca` stays default-on even with `dwc3-gadget=off`. |
| 4a | OSPI window 128 vs 64 KiB | **kept 128 KiB with label**: `CP_OSPI_AHB_SIZE` [A] (the model pops bytes in order regardless of offset; the A7IV ROM's 0x20000 chunk path; the E6700002 ROM runs used 128 KiB; a6700 decode [U]). |
| 4b | Stale CP ch0 UART comment | **done**: "[A] same IP assumed" -> [W] upstream `uart.h`, [I] same family, no a6700 ch0 observation. |
| 4c | `sony-a6700.c` header "SoC blocks NOT modelled" | **done**: rewritten (blocks are added contract by contract; unmodelled addresses stay the logging catch-all). |
| 5 | `cp-uart` ch2/ch3 default-on without a6700 observation | **done (label; behaviour unchanged)**: ch1 [O], ch2/ch3 [W] + [I]; kept default-on by the owner's decision; no `cp-uart-ext` split. |
| 6 | SIO bit 29 / `+0x10` bit 24 conflict | **done (comment only)**: both readings documented above the `cp-sio-xfer` model; no polled-mode variant (no a6700 polled user found; only a knowledge-map query and the existing records were consulted, no exhaustive scan). E6700006 section 5 has the static decode. |
| 7 | README stale text | **done**: GPIO section (default on since E9605, `gpio-key-idle-high` interplay, `xreset-req` dependency), machine heading and build section (11.1.4 default with its tarball hash, 10.0.0 frozen), licensing line; SYSV and ADC sections (`sysv-clock`, `adc-complete` default on per `sony_a6700_instance_init`); new subsection "E6700002 SoC models from the A7IV port (default on by owner decision)". |
| 8 | Options manifest | **done** for this worktree (`a6700_options.json` +3 entries; `--check` exit 0). The coordinator regenerates after the merge. |
| 9 | CP SCU `0xF10..0xF2F` plain words + read-only BOOTMODE had no `=off` | **done**: new CP `[model]` `cp-scu-straps` (default on; file-scope `static bool cp_scu_straps = true;`). `=off` restores the pre-E6700002 rule (those words follow the page's SET/CLR alias; `+0xF10` reads its stored word and is writable). A non-zero `cp-bootmode` with `cp-scu-straps=off` exits 1 at init. `models=none` switches it off like every `[model]`. |

## 4 Owner decision 2026-12-13: E6700002 default-on items without an a6700 observation

The coordinator first decided (rule: a value enters a default-on model only with an a6700 observation, `docs/RELATED_REPOSITORIES.md` and emulator `AGENTS.md` section 10) to move the [W]-only parts to opt-in. **The owner overrode that the same day: every E6700002 default-on model stays default-on.** No E6700002 default-on item became opt-in here. Items that stay default-on as the documented exception (recorded in the code comments, the README subsection and here):

- AP `scu-decode`: BOOTMODE `+0xF10` write-ignore and the `+0xF1C/+0xF20` latches ([W] upstream `scu.h` only; control `scu-decode=off`). The bank layout part is [O] GPL.
- AP `tca`: [O] GPL contract, unreachable without `dwc3-gadget` ([I] GPL probe order); stays default-on and is not dropped.
- CP `cp-uart` channels 2/3 ([W] + [I]; ch1 is [O]); control `cp-uart=off`.
- CP `cp-scu-straps` ([O] on the A7IV Cetus ROM, [W] upstream; no a6700 observation); control `cp-scu-straps=off` (new here).
- AP `timer-count-reset` ([W] + [O] kernel write of `0x11`, meaning [I]) and `usbphy-sram-bypass` ([W]): default on, controls new here.

Snapshot/identity impact: no device struct, vmstate or snapshot blob changed (the timer switch is file-scope, the USB PHY value is the same `A6700Regs.r[]` word with an option-dependent init value, the xreset change is init-time only); two new machine-struct bools and one CP file-scope bool, not snapshotted. Three new default-on `[model]` properties appear in `model_on` of the `a6700-options:` lines; with `gpio-model=off` the effective AP set now shows `xreset-req` off (it was on but inert). Any rung pinned on an earlier binary loads on this binary only through `A6700_REBIND_QEMU=<rung qemu sha256>` (plus `A6700_REBIND_DROPPED_OPTS` where the runner recorded options) and should then be re-pinned.

## 5 Plan (written before the runs)

- Default boot (`a6700_run`, cold) reaches the same head as an `fe65c70` build made the same way.
- `gpio-model=off`: start line `a6700: default-on options inert (...): ... xreset-req`; `gpio-model=off,xreset-req=on`: exit 1 before the guest runs.
- CP: `cp-scu-straps=off,cp-bootmode=4`: exit 1; a default CP run with `cp-scu-straps` on or off must not differ ([O-neg] cpapp touches none of `+0xF10..+0xF2F`).
- `hwtimer-irq=off,timer-count-reset=off`: `+0x04` writes log the pre-E6700002 text; `hwtimer-irq=off` alone logs `clear <- ... count reset`.
- `usbphy-sram-bypass=off`: measurable only if the guest reads `0xF1080020` before writing it; otherwise the control is the default-boot icount equality.

### 5.1 Receipts

Builds (both from the pristine `$A6700_QEMU_BUILD/qemu-11.1.4` tree into private dirs, same core identity `b99aafe78c872ff8` (5948 files); both print the same F-060 warning that 6 core files differ from the canonical `q11.1.4` tree: `accel/tcg/plugin-gen.c`, `accel/tcg/tcg-accel-ops-rr.c`, `hw/sd/sd.c`, `include/plugins/qemu-plugin.h`, `plugins/api.c`, `target/arm/gdbstub.c`; therefore the comparison value is an `fe65c70` build made the same way, not the det-ladder canonical number):

| Binary | Sources | Command | SHA-256 |
|---|---|---|---|
| wt-fix | `emulators-wt-fix` (`fe65c70` + this change; build-info `fe65c70…-dirty`) | `sh emulators-wt-fix/emulators/qemu-a6700/build_qemu.sh $A6700_QEMU_BUILD/qemu-11.1.4 $A6700_QEMU_BUILD/wt-fix` | `11dcf15af97d361ee1c005e136067cce27811989cc54b9cef4675ab328ed08e1` |
| fe65c70 baseline | `git archive fe65c70 emulators/qemu-a6700` into `prism-research/tmp/wt-fix/base-src/` plus the coordinator's `build_qemu.sh` (build infrastructure only) | same script, private dir `$A6700_QEMU_BUILD/wt-fix/fe65c70` | `df29b34e15a89dbb280ad3019cc4228cb61df7af3d082103ad3c3d1f9964d565` |

`strings` on the wt-fix binary finds `timer-count-reset`, `usbphy-sram-bypass`, `cp-scu-straps` and the refusal text (6 hits); the baseline has none. The build warning at `sony-a6700-cp.c:8667` (`%x` for an unsigned long long, `standin-wake-cmd`) is pre-existing.

AP runs: run dirs under `artifacts/a6700-boot/e5f/`; all `tools.research.a6700_run` runctl mode, `--cold` with the reason in `summary.json`, `--machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)"` plus the listed extras, `--gates artifacts/a6700-boot/gates/e9401_appfw_gates.txt --until G1_frame_loop --budget 60 --max-wall 1200` (1500 for the `-log` runs), `-rtc base=2026-01-01T00:00:00,clock=vm`, icount on; no gdbstub, no HMP.

| Run | Binary | Extra options | Verdict | G1 icount | guest ns | PC |
|---|---|---|---|---|---|---|
| `base-def` | fe65c70 | none | **error** (failed receipt, preserved): QEMU exit 1, the runner picked the flat legacy `plugins/libpc_gate_trace.dylib` (plugin API 4, QEMU needs 7); rerun as `base-def2` with `--pc-gate-plugin plugins/fe65c70/…` | - | - | - |
| `base-def2` | fe65c70 | none | reached | 11,356,163,527 | 23,183,091,436 | `0x7f57fbfa5c` |
| `fix-def` | wt-fix | none | reached | **11,356,163,527** | 23,183,091,436 | `0x7f57fbfa5c` |
| `fix-usboff` | wt-fix | `usbphy-sram-bypass=off` | reached | 11,356,163,527 | 23,183,091,436 | `0x7f57fbfa5c` |
| `base-hwoff` | fe65c70 | `hwtimer-irq=off` (`--unimp`) | reached | 10,750,704,717 | 21,972,239,210 | `0x7f3825ba5c` |
| `fix-hwoff-tcoff` | wt-fix | `hwtimer-irq=off,timer-count-reset=off` (`--unimp`) | reached | 10,750,704,717 | 21,972,239,210 | `0x7f3825ba5c` |
| `fix-hwoff` | wt-fix | `hwtimer-irq=off` (`--unimp`) | reached | 10,750,704,717 | 21,972,239,210 | `0x7f3825ba5c` |
| `fix-hwoff-log` | wt-fix | `hwtimer-irq=off` (`--unimp --keep-big-logs`) | reached | 10,750,704,717 | 21,972,239,210 | `0x7f3825ba5c` |
| `fix-tcoff-log` | wt-fix | `hwtimer-irq=off,timer-count-reset=off` (`--unimp --keep-big-logs`) | reached | 10,750,704,717 | 21,972,239,210 | `0x7f3825ba5c` |

- **Regression control [O]:** the default boot on the wt-fix binary reaches the same head as the fe65c70 build: G1 at the same icount, guest time and PC, and `uart0.log` is byte-identical (267 lines, `cmp` equal).
- **`timer-count-reset` [O]:** with `hwtimer-irq=off` the guest writes `0x11` to `+0x04` of timers 0..3 once each before G1 (`fix-hwoff-log/unimp.log.gz`: `a6700-timerN: clear <- 0x11 (pending=0, count reset)`, N = 0..3); with `timer-count-reset=off` the same four writes print the pre-E6700002 text `a6700-timerN: flags <- 0x11 (W1C, no source)` (`fix-tcoff-log`), so the control restores the old branch. The counter reset does not change the path to G1: all five `hwtimer-irq=off` runs reach G1 at the same icount. (The `--unimp` logs of the first three were 491 MB and deleted by the runner's 50 MB rule; the two `-log` runs keep them gzipped.)
- **`usbphy-sram-bypass` [O-neg on this path]:** `=off` reaches G1 at the default icount, so the `0xF1080020` reset value does not influence the boot to G1; whether the guest reads the word before writing it is [U] (no observer was used).
- **Init checks [O]** (`artifacts/a6700-boot/e5f/initcheck.json`; QEMU started paused with `-S`, no kernel; exits come from the missing `-kernel`/image after init unless noted):
  - `sony-a6700,gpio-model=off,xreset-req=on`: exit 1 with `xreset-req=on requires gpio-model=on: XRESET_REQ is GPIO P0.9 and is only seen by the a6700-gpio write path`.
  - `sony-a6700,gpio-model=off`: the `default-on options inert` line now ends with `xreset-req`; `sony-a6700` (default) does not list it.
  - `sony-a6700-cp,cp-scu-straps=off,cp-bootmode=4`: exit 1 with `cp-bootmode=0x4 needs cp-scu-straps=on (the read-only BOOTMODE strap)`; `cp-scu-straps=off` alone passes init.
- **CP controls [O]** (`tools.research.a6700_cp_run`, default image `cpapp-b.bin`, `--budget 15 --max-wall 600`, straps off via `--qemu-arg=-machine --qemu-arg=cp-scu-straps=off`, confirmed in the `a6700-options` line `model_off`): `cp-base` (fe65c70), `cp-fix` (wt-fix default) and `cp-fix-stoff` (wt-fix `cp-scu-straps=off`) all end `budget` at guest 15,000,000,000 ns, icount 7,500,000,000, PC `0x5fb438`, with empty `cp-uart.log` and identical `stderr.log` apart from wall/sha/path lines. This matches the [O-neg] that cpapp touches none of `+0xF10..+0xF2F`.
- All QEMU processes were started by the runners (or the init-check script, SIGTERM after 15 s) and ended with them; `pgrep` afterwards found no QEMU of this stream.

## 6 Assumptions, failures, repeatability

- [A] `CP_OSPI_AHB_SIZE` 128 KiB; [I] identical code paths for `timer-count-reset` with `hwtimer-irq=on`; [U] whether the guest reads `0xF1080020` before writing it.
- Failed receipt kept: `base-def` (wrong plugin API; the runner's flat legacy plugin path).
- Repeatability: every option pair ends at the same icount, guest time and PC as its baseline; `fix-hwoff` and `fix-hwoff-log` (same options) match.
- Not done: no co-sim pair run (the CP change cannot affect cpapp, see above, and the AP head is unchanged); no ladder build or rung pinning.

## 7 Not done / out of scope (reported)

- AP `scu-decode` also makes `0x800..0xFFF` other than `+0xF10..+0xF2F` plain (E6700002 [A]/[I]: media detect `+0xF44` and the CP command block `+0xF40..+0xF5F` are scalars, from a6700 kernel/cpapp accesses, not from GPL). Unchanged; covered by the owner decision.
- `build_qemu.sh` header still calls 10.0.0 "current" (coordinator's file).
- Emulator `AGENTS.md` is 12,692 bytes at `fe65c70`, over its 12,288-byte cap: `tests/test_agents_size_cap.py` fails before and after this change (pre-existing).
- `tests/test_a6700_default_on.py` (this repository) must classify the three new properties: `timer-count-reset`, `usbphy-sram-bypass` in `AP_HW_ON`, and `cp-scu-straps` in `CP_HW_ON_FILE_SCOPE`. Checked in a scratch copy (11/11 against this worktree); the edit of the tracked test belongs to stream MERGE.
- Rule texts: `docs/RELATED_REPOSITORIES.md` carries the owner's exception since E6700006; emulator `AGENTS.md` section 10 did not mention it when the stream reported (coordinator scope).

## 8 Next boundary

None of its own: this round changes controls and labels, not the frontier. The default-path frontier stays where E6700001 left it; the CP boot track continues in E6700003 (eFuse/DDR stop) and E6700004 (Darwin stop).
