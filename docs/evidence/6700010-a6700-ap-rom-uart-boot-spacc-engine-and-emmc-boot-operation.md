# E6700010 - opt-in AP mask-ROM UART boot mode (`ap-uart-boot`, upstream `push_payload.py` unchanged), SPAcc job engine (`spacc-engine`), eMMC boot operation (`emmc-boot-op`, core patch `patch_sd_boot_op.py`) and real Sleep on the warm path (`emmc-rom-sleep`): the encrypted a6700 boot0 now boots through the Mira ROM [W] on both eMMC paths; the fastboot payload runs, its DWC3 session does not answer

**Date:** 2026-12-13 · **Round:** E6700010 (stream MIRA of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** static decode of the A7IV Mira ROM [W], four new opt-in options and one QEMU core patch in the emulators worktree `emulators-wt-mira` (branch `ilce7m4re/mira` off `fe65c70`, carrying the merged FIX/WEBUI/SPI/BOOT state plus this stream; uncommitted), one private build per plan step and bounded runs. No camera, USB, serial or flash access; the UART "line" is a host pty into QEMU. Claim: **C6700010**.

Labels: [O] observed, [O-neg] searched and absent, [I] inferred, [A] chosen or assumed, [U] unknown, [W] upstream lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`, A7 IV), not a6700 evidence.

**Integration status:** pending (MERGE2). The machine code sits in the worktree branch `ilce7m4re/mira`; stream MERGE2 is merging it into the `emulators` main checkout working tree on 2026-12-13.

*Update 2026-12-13:* merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge2_report.md`, build `254fe841…3ada`. Runs: m2-ctl 145,058,138 (= mg-ctl); m2-rom11 (= mg-rom11); m2-w-raw (= mr-w-raw, `spacc-engine`); m2-c-plain and m2-c-raw (= mr-c-plain, mr-c-raw, `emmc-boot-op`).

Results (details in section 5):

- **(a) Encrypted boot0, warm path (`mr-w-raw`).** With `spacc-engine` the Mira ROM [W] decrypts the unmodified, encrypted live a6700 boot0 (E6700009) itself: 368 AES-256-XTS jobs, 188,416 bytes. The guest-programmed key fingerprint equals the offline `a6700-emmc boot0` fingerprint. The loader "eMMC Loader Ver.00.76" then ends at the same PCs as the plaintext-fixture run of E6700004 (`mg-rom11`): -305 in `DwnCom:InitCom` [O].
- **(b) Cold path (`mr-c-plain`, `mr-c-raw`).** With `emmc-boot-op` the ROM loads boot0 through the eMMC boot operation (CMD0 `0xFFFFFFFA`), for the plaintext fixture and for the encrypted boot0. Both reach the same loader stop [O].
- **(c) UART boot (`mr-ub1`).** Upstream `push_payload.py`, unchanged, run against a `-chardev pty`, delivers the upstream fastboot payload through the ROM's UART boot mode (76 records, 37,820 bytes). The ROM starts it at `0xFE020000` and core 0 runs payload code [O].
- **(d)** Machine init now refuses `spi0-link` with `scu-decode=off` (open point 1 of the merge report) [O].
- **Not reached:** the fastboot session over the DWC3 host socket gives no reply (`mr-ub-fb`, `mr-ub-fb2`); cause [U].
- **Controls (new options off):** `boot-uart` icount 145,058,138 (`mr-ctl`); the E6700004 warm ROM boot is unchanged (`mr-rom11`) [O].

The plaintext-marker boot0 of E6700004 [A] is therefore no longer needed for track R: the encrypted camera boot0 boots on the warm path (SPAcc) and on the cold path (boot operation). Both paths still rest on the A7IV ROM [W] standing in for the a6700 ROM [U].

Working notes (git-ignored): the stream's plan and execution notes `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/plan_mira.md` (sha256 at filing `b73e983cb810fbbd88e2ccd834a9b97297b60c50ed3c629e9622e9c3be5230d2`) and draft `record_mira.md`; scratch `tmp/mira/` (scripts `scripts/{env_mira.sh,mbuild.sh,ubrun.py,initcheck.py,esram_cmp.py,fb_mon.py}`, build logs `logs/`, payload tree `fastboot-src/`). No ROM byte, loader byte or key is in this record; keys are identified by fingerprint only.

## 1 Inputs and tools

| Input | Identity | Label |
|---|---|---|
| `artifacts/upstream/ilce-7m4-re-38edb6da/bootrom/CXD90057_Mira_0xFFFF0000.bin` | sha256 `f93eaef410a47ec65f3487cd1edf63e1982df77163f3461206118ba5d6ee3fc3` | [W] A7IV AP ROM |
| upstream commit | `38edb6daf3ab517cce1989eb7c0798cb2ebb9ee2` | [W] |
| `.../scripts/push_payload.py` | sha256 `0e48dacf14ae98f8c72a551cec4f536151edfec12f88c715fd052369ac412b26`, run unchanged | [W] |
| `.../tools/uart_boot/uart_boot.ino`, `serialboot.pio` (protocol source of the bridge model) | `4bd0d66080aa1eeabb00d6d39809d8ae9fb4fa314e532b06f760e47ed7f925b8`, `951422c52af2dd6f2431fc65cf0df9e9b2102f88b60924d6fb172ad2307c3d22` | [W] |
| `artifacts/dumps/a6700-live-2026-12-13-boot/nflashaB0.bin` (raw encrypted boot0; drive `boot-inputs/drive-a6700-raw/emmc.vmdk`) | `bc3f8b82071930a161750d5c85f88ba9da45f8ecedbff373d5657f093cfd735d` | [O] E6700009 |
| `boot-inputs/a6700-boot0-plain.bin` (drive `drive-a6700-plain`) | `a32cac6ced09f883611c84766dacf51e3f241f9f370c2ff8f44b33a0fd14afb5` | [A] constructed, E6700004 |
| `boot-inputs/a6700-esram-0xfe040000.bin` (offline `a6700-emmc boot0` decrypt; the comparison reference) | `9ad6bc5822a1a22e600e20a3b7b1dc42ffbfc9f7f9d90f7f3717b994c24d5ccf` | [O] bytes, [A] pad |
| fastboot payload `tmp/mira/fastboot-src/build/fastboot.bin` (36,756 B) and `cetus/build/cetus.bin` (3,112 B) | `df90b3d804e04a6508bce341ad486ca7be8910d5a957969315f3b04b336c1fa4`, `7d89bb9b191bebc7cb05205928035b05f26884ea5324c70869367eedcd905441` | upstream `payloads/fastboot` [W], built here (below) |
| push venv `artifacts/toolchains/push-venv` | pyserial 3.5, tqdm 4.67.1 | host tool |

Tools: capstone (venv) sweeps of the Mira ROM; the payload was built with Homebrew clang 23.1.7 and rust-lld (LLD 23.1.5) through a shim directory `tmp/mira/fbshim/` (plan_mira step F2), at `-Os`; at `-O2` the link overflows ESRAM by 3888 bytes. Run scripts: `tmp/boot-stream/scripts/romrun.py` (E6700004, sha256 `447b15c5c58a273017d00d66879862a176e1a92eb3de3e782d293ab2e6ee322b`), `tmp/mira/scripts/ubrun.py` (`e86d493c6eeb74f03e0e3476234199342448974116b6dfb7e1b855dc591c0fbc`), `initcheck.py` (`91e1b1f6…ce70`), `esram_cmp.py` (`2ecdca74…9079`), `fb_mon.py` (`703378c8…2c2a`).

## 2 Static decode: A7IV Mira ROM [O on a W input]

**UART boot.**
- BOOTMODE bit 3 makes main (`0xFFFF09B8..`; bits 3, 2, 1, 7 cached at `0xFE010010..1C`) branch to `0xFFFF0E3C`, then to the receiver `0xFFFF0FA0`. (E6700004 section 2 listed this branch only as "error path `0x1003`"; this decode shows the UART receiver on it. Whether `0x1003` is that receiver's failure code was not re-checked [U].)
- The line is SCU BOOTMODE `0xF1388F10` bit 0, sampled against hwtimer1 (counter `0xF1043000 +0xC`; restart through CTRL `0x30`, `+4 0x10`, CTRL `0x1030` at `0xFFFF14D4`).
- Timing table from `0xFFFF1390`, selected by BOOTMODE bit 4: bit 4 = 1 gives no-edge timeout 1184 ticks, long threshold 909, next start edge 830..1802, bit table `0xFFFF6BAC` (28 + 84 n); bit 4 = 0 gives table `0xFFFF6BD8`. Run `mr-ub1` reads `[0xFE010008] = 0xFFFF6BAC` [O].
- Preamble: 60 consecutive long half periods. Byte receiver `0xFFFF494C`: start bit, 8 data bits LSB first, odd parity, stop bit, each sampled three times one tick apart; errors `0x100C`/`0x100D`.
- Records: u32 length (at most `0x1000`, including the 10 header bytes), u16 type, u32 value, payload written to `[value]`, then u32 ~CRC32. Type `0xFFFF` sets the entry word `0xFE00500C`. Type 0 is stored at `0xFE02F3AC` and never checked. The session ends at the record whose type equals the first record's type.
- Then BOOTMODE bit 5 is cleared and GPIO `0xF102F038` set to 1; the ROM branches through `0xFFFF6770` to `[0xFE00500C]`.

**SPAcc.**
- Init probe `0xFFFF4D54`: writes `0x55AA00FF` to SRC_PTR and expects `0x55AA00F8`; writes `0x8765432F` to DST_PTR and expects `0x87654328`.
- Key type 1: key at context page `+0x00..+0x1C` and `+0x30..+0x4C`; KEY_SZ gets `0x80000020 | ctx << 8`; IV at page `+0x20..+0x2C`.
- Each unit: DDT `{addr, len}`, PROC_LEN `0x200`, CTRL `0x2000CA02 | ctx << 16`, then STAT_POP; STATUS bits 26:24 = 0.
- The a6700 boot0 header gives tweak 4, unit `0x200`, `0xFE040800`, `0x2E000`, so the ROM issues 368 jobs.

**eMMC boot operation.**
- `0xFFFF31C8` sends CMD0 `0xF0F0F0F0`, then calls `0x1F74(0xFE040000, 0x800)`.
- `0x1DEC` sets up the transfer: SDMA, BLKSIZE `0x7200`, TRNMOD `0x33`, host control byte 2 `|= 0x60`, ARG `0xFFFFFFFA`, CMD 0; it waits for NORINTSTS bit 14 (block gap).
- `0x20C4` handles the second chunk (`0xFE040800`, `hdr[0x7C] - 0x800`): resume with CLKCON `|= 4`, then `+0x2A &= 0x9F` and CMD0 argument 0.

## 3 Emulator changes (worktree `emulators-wt-mira`; all opt-in)

| Option | Group | Behaviour |
|---|---|---|
| `ap-uart-boot=<chardev id>` | harness | The ROM UART boot line (SCU BOOTMODE bit 0). The chardev speaks the upstream RP2040 bridge protocol (`uart_boot.ino`) [W], so `push_payload.py` runs unchanged against `-chardev pty`. Bits are clocked in virtual time at the bridge's 96 kHz PIO rate; each BLOB is acknowledged when its last bit has left the line. Bridge RESET = `SHUTDOWN_CAUSE_SUBSYSTEM_RESET` plus a CPU reset hook back to RVBAR [A]. Needs `ap-rom-boot` and `ap-bootmode` bits 3 and 4 set, bit 0 clear (`0x18`); blocks snapshots |
| `spacc-engine=on` | stand-in | Needs `spacc-id`. SPAcc DDT jobs of the ROM's boot0 decrypt (`0xFFFF15B8..0xFFFF1BE0`) as AES-256-XTS through QEMU qcrypto; key and tweak only from the guest-written context page; any other job shape refuses and stops the run; logs key fingerprints only; blocks snapshots |
| `emmc-boot-op=on` | stand-in | Needs `ap-rom-boot` and `emmc-boot-size`, excludes `emmc-rom-warm`. CMD0 `0xFFFFFFFA` in Idle streams the boot partition selected by EXT_CSD[179] bits 5:3 through SDHCI SDMA with block-gap stop and CLKCON resume; blocks snapshots |
| `emmc-rom-sleep=on` | stand-in | With `emmc-rom-warm`: the card is put into real Sleep (CMD5) after the CMD7 deselect, replacing E6700004's Standby stand-in, so the ROM's CMD5 awake finds a sleeping card |

- Init refusals (run `g1-initchecks`, section 5): `spi0-link` with `scu-decode=off`; `spacc-engine` without `spacc-id`; `emmc-boot-op` with `emmc-rom-warm`; `ap-uart-boot` with `ap-bootmode=0x8`; `ap-uart-boot` without a chardev of that id.
- New core patch `emulators/qemu-a6700/patch_sd_boot_op.py` (357 lines, sha256 at filing `3a565eac03d9613c0f315b4dd73969e353ce14cd5134241a8cad40427b147d5d`), run by `install_machine.sh` after `patch_sd_inserted_fast.py` on 11.1 trees: `hw/sd/sd.c`, `hw/sd/sdhci.c`, `include/hw/sd/sdhci.h`; device properties `a6700-boot-op` (card and `generic-sdhci`) and `a6700-sleep-fix` (card), all default false, no vmstate field. With `a6700-sleep-fix` CMD5 is accepted in Sleep and `sd_mode()` no longer aborts there (the E6700004 `b4-rom3`/`b4-rom4` assertion). New test `emulators/qemu-a6700/tests/test_a6700_sd_boot_op_patch.py` (apply once, idempotent, missing anchor refuses without writing, needs `patch_sd_emmc.py` first).
- **F-060:** with this install the private tree's core files differ from `q11.1.4` in 8 files instead of 6 (`hw/sd/sdhci.c` and `include/hw/sd/sdhci.h` are new). The core identity of binaries built this way differs from earlier builds; the snapshot layout check reported no drift.
- `a6700_options.json` regenerated in the worktree (`sony-a6700`: 130 options), README section "ROM UART boot mode, SPAcc job engine, eMMC boot operation (E6700010, opt-in)" plus rows `spi0-link`, `emmc-rom-warm`, `spacc-id`. In this repository the stream classified `spacc-engine`, `emmc-boot-op` and `emmc-rom-sleep` as stand-in in `tests/test_a6700_default_on.py`.

## 4 Build and tests

- Build per plan step (b0 to e5): `sh emulators/qemu-a6700/build_qemu.sh $A6700_QEMU_BUILD/qemu-11.1.4 $A6700_QEMU_BUILD/wt-mira` (wrapper `tmp/mira/scripts/mbuild.sh <step>`), all rc 0 with no `error:`; logs `tmp/mira/logs/`.
- Final QBIN `artifacts/toolchains/qemu-a6700-build/wt-mira/qemu-11.1.4/build/qemu-system-aarch64`, sha256 `6d681742a819f6bf28d31c9cc5d3e0161c0794eef2d180eb6ba3fbf50dbb27a1`.
- `options_manifest.py --check` rc 0; `tests.test_a6700_default_on` 11 OK (with `ALPHAPRISM_EMULATORS=<emulators-wt-mira>`); `test_a6700_options_manifest` + `test_a6700_sd_boot_op_patch` 5 OK.

## 5 Runs

All in `artifacts/a6700-boot/`, QBIN above, `-icount shift=1,sleep=off`, `-smp 4`. ROM runs (E6700004 launcher, unchanged):

```
venv/bin/python -I tmp/boot-stream/scripts/romrun.py $QBIN artifacts/a6700-boot/<run> <boot-inputs>/<drive>/emmc.vmdk "<opts>" 120 4
```

Base opts `ap-rom-boot=on,ap-bootrom=<Mira ROM>,emmc-boot-size=4194304,spacc-id=on,log-level=full`. UART boot (new launcher; QEMU with `-chardev pty,id=ub0`, then `push_payload.py` from the push venv against that pty, then one HMP read):

```
venv/bin/python -I tmp/mira/scripts/ubrun.py $QBIN artifacts/a6700-boot/mr-ub1 <boot-inputs>/drive-a6700-plain/emmc.vmdk \
  tmp/mira/fastboot-src/build/fastboot.bin artifacts/toolchains/push-venv/bin/python \
  "ap-rom-boot=on,ap-bootrom=<Mira ROM>,ap-bootmode=0x18,ap-uart-boot=ub0,emmc-boot-size=4194304,log-level=full" 20
# inside: push-venv/bin/python -I push_payload.py -p /dev/ttysNNN -u 0x2CF25621 --no-forward fastboot.bin
```

`-u 0x2CF25621` is push_payload's documented A7IV value for the type-0 record; the ROM stores it and never checks it. Without `-u`, push_payload's default overwrites the saved LR of the receiver frame (`0xFE02F398`) in this ROM image.

| Run | Options / command | Result |
|---|---|---|
| g1-initchecks | `initcheck.py` per refusal (`tmp/mira/logs/g1-initchecks.txt`) | the five refusals of section 3 exit 1 with their text; `ub-ok` and `eng-ok` stay alive with the startup lines `a6700-uart-boot: ap-uart-boot on chardev 'ub0'` and `a6700-spacc: spacc-engine=on` [O] |
| mr-ctl | default; `a6700_run --cold --stop-on-uart 'Brought up 4 CPUs' --budget 60 --max-wall 600` (observer-free) | reached, guest 595,720,400 ns, **icount 145,058,138**, PC `0xffffff80082f4ad4` = `mg-ctl` [O] |
| mr-rom11 | base + `emmc-rom-warm=on`, plain drive (the E6700004 control) | core 0 `0xfe05b16c` (`mg-rom11`: `0xfe05b168`; same final loop, sampling instant), cores 1..3 `0xfe0494f4`; `unimp.log` 166,531 lines; uart0 empty; 31 eSRAM bytes differ, only in the live stack `0xfe15ff50..a0` [O] |
| mr-w-sleep | + `emmc-rom-sleep=on` | same as `mr-rom11`; the card is in Sleep, CMD5 awake accepted, no QEMU abort; loader log at `0xfe20c029` [O] |
| mr-w-raw | raw drive, `emmc-rom-warm=on,spacc-engine=on` | `a6700-spacc: key loaded at job #0: key sha256 f8c20b768a70d016 (half0 c9c1e08d01ea465d, half1 c447fd5f5fd8a30c)` = the offline `a6700-emmc` boot0 fingerprint; `368 jobs, 188416 bytes transformed`; no REFUSE; PCs `fe05b168` + 3x `fe0494f4`; loader log "eMMC Loader Ver.00.76" / "LDR:FIQ_STATE:[1]" at `0xfe20c029` [O] |
| mr-c-plain | `emmc-boot-op=on` (cold), plain drive | `SD: boot operation: streaming boot area 1, drive bytes 0x0..0x400000`; same PCs; loader log present [O] |
| mr-c-raw | cold, raw drive, `spacc-engine=on` | same key line, 368 jobs; same result as `mr-c-plain` [O] |
| mr-ub1 | UART boot (command above) | push rc 0 in 258 s wall (about 147 B/s; each 526-byte record is 135.7 ms of guest line time); `a6700-uart-boot: 76 records, 37820 bytes sent`; `[0xFE00500C] = 0xfe020000`; payload `.text` (first `0x7378` bytes) identical in eSRAM, 1 byte differs in data; core 0 at `0xfe025efc` (payload `fatal`: no CP, no USB gadget), cores 1..3 in the ROM at `0xffff0098` [O] |
| mr-ub-fb, mr-ub-fb2 | as `mr-ub1` + `dwc3-gadget=on`, `-global cxd90045-dwc3.chardev=usbh` (ubrun `fb`), `fb_mon.py` after 10 s / 100 s (settle 120 / 300 s) | push rc 0; payload in `dwc3_event_poll` (`0xfe02167c`); no device line in reply to CONN / SETUP / OUT 2 within 30 s per command: no fastboot transcript [O]; cause [U] |

**Image comparison [O].** Against the offline decrypt over `0x800..0x2E800`, the warm-path end dumps (`mr-w-raw`, `mg-rom11`) differ at the same 79 runtime-written addresses and nowhere else, so the ROM-decrypted image equals the offline one. The cold runs differ at 108 addresses: the 79 plus the eMMC info block `0xfe06b220..0xfe06b252` that the loader fills after a cold start; the tail `0xFE06E000..E800` is zero in both. Against `mg-rom11` directly, `mr-w-raw` differs in 6 runtime bytes (`0xfe06b320..b329`, `0xfe06cee8..cee9`, timer-derived) and the cold runs in 39.

**Observers:** romrun/ubrun make one HMP read at the end of the wall window (`info registers -a`, `xp`, `pmemsave`); ubrun also runs `info chardev` at start to find the pty (host-side query). No gdbstub, no `-trace`. `mr-ctl` is an observer-free `a6700_run`.

## 6 Assumptions, failures, repeatability

- [U] the a6700 mask ROM; every ROM behaviour above is the A7IV Mira ROM [W]. [I] the a6700 loader decrypts with the A7IV pad (E6700004).
- [I] the BOOTMODE bit-4 timer table matches the 4 MHz hwtimer model; the a6700 strap value is [U].
- [A] bridge RESET = system reset with the CPUs reset to RVBAR; the error reply to an empty record is a model addition.
- [A] SPAcc STATUS / IV_OFFSET / FIFO semantics beyond what the ROM checks (upstream `spacc.h` [W]).
- [A] SDHCI boot bits (host control byte 2 bits 5..7, block-gap stop and CLKCON resume). The boot operation streams the partition selected by EXT_CSD[179] bits 5:3; boot ACK is not modelled because the ROM's ack flag is 0 [O].
- The payload logs through the CP UART, which is absent with `ap-rom-boot` alone, so `mr-ub1` has no payload log.
- Failures kept: `mr-ub-fb` and `mr-ub-fb2` (no fastboot reply). Plan deviations: `mr-rom11` sampled core 0 one instruction later in the same loop, and the eSRAM comparisons against `mg-rom11` show runtime bytes (both recorded above, not stops).
- Repeatability: ROM runs are icount-deterministic up to the wall-time instant of the final HMP read (PC inside the final loop, live stack bytes). UART runs are host-scheduled: bridge commands arrive at host times, so the guest times of record starts vary; the bit timing inside a record is virtual-time exact [I]. About 3.6 s wall per 526-byte record on this host; pyserial's 5 s read timeout in push_payload leaves little margin on slower hosts [O/I].

## 7 Next boundary

- Loader: unchanged from E6700004 (-305 in `DwnCom:InitCom`; the Darwin peer is E6700011, which moves this stop to "Wake DDR").
- Fastboot: read DWC3 DCTL / DEVTEN / GEVNTADR once with the payload in `dwc3_event_poll` (HMP `xp` in the model's window at `0xF10CC000`) to see why CONN raises no event; the model emits events only when DEVTEN enables them and DCTL run/stop is set. `oem cetus` needs a CP in any case.
