# E6700004 - opt-in AP ROM-boot mode (Mira ROM from RVBAR `0xFFFF0000`), eMMC boot0/boot1 through QEMU's eMMC layout, `crypt-emmc-xts` AES-XTS window model, SPAcc log region and ID words, USB3 PHY CR storage: the a6700 eSRAM loader Ver.00.76 runs to `DwnCom:InitCom` and stops with -305 on the unmodelled Darwin SIO

**Date:** 2026-12-13 · **Round:** E6700004 (stream BOOT of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** a new opt-in boot-mode alternative and opt-in models in the emulators worktree `emulators-wt-boot` (branch `ilce7m4re/boot` off `fe65c70`, uncommitted), one new Rust tool in this repository, static decodes of the A7IV Mira ROM [W] and the a6700 `crypt-emmc.ko`/`emmc.ko`, bounded runs. No camera, USB, serial or flash access. Claim: **C6700004**.

Labels: [O] observed, [O-neg] searched and absent, [I] inferred, [A] chosen, [U] unknown, [W] upstream lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`, A7 IV), not a6700 evidence.

**Integration status:** pending. The machine code sits in the worktree branch `ilce7m4re/boot`; the `emulators` main checkout was still at `fe65c70` when this record was filed, and stream MERGE's `merge_report.md` did not exist yet.

**Integration status (updated 2026-12-13):** merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge_report.md`. Stream MERGE applied the FIX, WEBUI, SPI and BOOT patches (in that order) to the working tree of the `emulators` main checkout (still at `fe65c70`, nothing committed) and built `$A6700_QEMU_BUILD/merged/qemu-11.1.4/build/qemu-system-aarch64` (sha256 `513cd932…95de2`); every stream control was reproduced on it (mg-ctl 145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). For this record: `mg-rom11` ends at the same PCs with the same loader log and -305 word as `b4-rom11`, and `mg-xts2` equals `b4-xts2` (icount 14,581,255,381, `uart0.log` byte-identical). The status line above is kept as filed.

Results (details in section 6):

- With the a6700 boot0 [O, E6700009], the A7IV Mira ROM [W] and the warm eMMC path, the chain runs Mira ROM -> boot0 -> eSRAM loader "eMMC Loader Ver.00.76".
- That run needs a plaintext-marker boot0 built offline [A]. The raw a6700 boot0 stops in the ROM: at its SPAcc probe on the warm path, at the eMMC boot operation on the cold path. Neither is modelled.
- The loader stops with fatal error -305 in step `DwnCom:InitCom`: its Darwin state read over AP SIO ch0 gets all-zero data.
- `crypt-emmc-xts` serves an XTS-encrypted eMMC image to the stock kernel with a UART log identical to the plain-image control (285 lines, same icount and PC at the 60 s budget). The guest-programmed key fingerprint equals the offline `a6700-emmc` fingerprint.
- Regression control (new options off): `boot-uart` icount 145,058,138, unchanged.

Working notes (git-ignored): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/record_boot.md` (the stream's draft), inputs folder `boot-inputs/`; scratch scripts `tmp/boot-stream/scripts/{dis.py,movpairs.py,lits.py,ap_bkup_pins.py,mk_enc_image.sh,romrun.py}` (`romrun.py` sha256 `447b15c5c58a273017d00d66879862a176e1a92eb3de3e782d293ab2e6ee322b`). No ROM byte, loader byte or key is in this record; keys are identified by fingerprint only.

## 1 Inputs and tools

| Input | SHA-256 | Label |
|---|---|---|
| `artifacts/upstream/ilce-7m4-re-38edb6da/bootrom/CXD90057_Mira_0xFFFF0000.bin` (48 KiB) | `f93eaef410a47ec65f3487cd1edf63e1982df77163f3461206118ba5d6ee3fc3` | [W] A7IV AP ROM |
| `.../emmc_boot/emmc_boot0.bin` (4 MiB) | `1a7a5c3cc40910f9365f023703f72a175fddb8d163dedb515f8e942d49452846` | [W] A7IV boot0 fw 2.00 |
| `.../emmc_boot/esram_0xfe040000.bin` | `2e37d90bc8f489db13a0319a3e7f8f1e746921c380484147b922957af3e95d74` | [W] decrypted A7IV loader |
| `artifacts/firmware/a6700-2.00/kmod/kmod/crypt-emmc.ko` | `521589c8eac8b851f1cab29f95f449c7bbaf31639a01331d3bf0ca8866b488b8` | [O] a6700 2.00 |
| `artifacts/firmware/a6700-2.00/kmod/kmod/emmc.ko` | `14d17ea8065e3bc751a699dc644f00d247225640175d2957fb2a44bea39e5e4d` | [O] a6700 2.00 |
| `artifacts/firmware/a6700-complete/boot/cxd90057.dtb` | (E9201) | [O] a6700 DTB |
| GPL `artifacts/sony-gpl/ilce-6700-v200/src/linux-kernel/drivers/usb/dwc3/{cxd-phy.c,dwc3-of-cxd.c}` | | [O] a6700 GPL |
| `artifacts/dumps/a6700-live-2026-12-13-boot/nflashaB0.bin` (4 MiB) | `bc3f8b82071930a161750d5c85f88ba9da45f8ecedbff373d5657f093cfd735d` | [O] a6700 boot0, live read-only capture (E6700009) |
| `artifacts/dumps/a6700-live-2026-12-13-boot/nflashaB1.bin` (4 MiB) | `bb9f8df61474d25e71fa00722318cd387396ca1736605e1248821cc0de3d3af8` | [O] a6700 boot1 (all zero) |
| `artifacts/a6700-boot/emmc-full.img` (4 GiB) | `a35527844e76202507ba40e923e868a18f5e20bc343c027db98ccb14e0cdd36d` | [O] plain user area used by the h28 ladder |
| `run/fat/Backup.bin` (stock) | `63a1f044…` | [O] AP Backup for the pin ids |
| `boot-inputs/a6700-esram-0xfe040000.bin` (`a6700-emmc boot0 --mira <A7IV Mira>`) | `9ad6bc5822a1a22e600e20a3b7b1dc42ffbfc9f7f9d90f7f3717b994c24d5ccf` | [O] bytes, [A] pad |
| `boot-inputs/a6700-boot0-plain.bin` (`a6700-ap-boot plain-exbl`) | `a32cac6ced09f883611c84766dacf51e3f241f9f370c2ff8f44b33a0fd14afb5` | [A] constructed |
| `boot-inputs/a7iv-boot0-plain.bin` | `d1faa3703096411bac17882e5e7227587fdda4088466b404c13083c0a7012255` | [A] constructed, [W] input |
| `boot-inputs/emmc-full-xts.img` | `b8f4aea0dc37a78b6bcd253d2f6706a918d5b5b38f119bd1a4cd78c8c656d7f5` | [A] constructed (section 5) |

**a6700 boot0 (superseded [O-neg]):** before the live capture there was no `nflashaB0`/`nflashaB1`/`mmcblk0boot*`/`boot0` file and no other 4 MiB `EXBL` image under `artifacts/` (E6700007 section 7). That statement is superseded by the capture of E6700009, which is now the primary input; the A7IV boot0 stays a [W] comparison only.

**a6700 boot0 decode [O]:** the EXBL header has the A7IV layout: start sector 4, load `0xFE040800`, length `0x2E000`, entry `0xFE049000`, the same word at `0x200` as the A7IV. There is no plaintext marker at `0x280`. `a6700-emmc boot0 --mira <A7IV Mira>` decrypts the loader to an image that contains "eMMC Loader Ver.00.76 (Sep 20 2022 23:56:21)" and meaningful strings, so the A7IV ROM pad and table bytes used for the boot0 key equal the a6700 ones for those indices [I]; the a6700 ROM itself is not available [U].

Tools: capstone (venv) linear sweep of the ROM with MOVZ/MOVK composition; Apple `objdump -d -r` on the two kernel modules; new crate `tools/native/a6700-ap-boot` 0.1.0 (`src/main.rs` sha256 `4cc7a1d419fbdd08af2fb3b8c7315357684bbecd20e91c65daa8b0b562647a19`; `show`, `plain-exbl`, `compose`; `cargo test`: 5 passed); `tools/native/a6700-emmc` (`key`, `sdm2`, `xts`, `boot0`) unchanged.

## 2 Static decode: A7IV Mira ROM boot path [O on a W input]

- Reset `0xFFFF0000..0xFFFF00B0`: `SCR_EL3 |= 0xE`, `VBAR_EL3 = 0xFFFF5E80`; per core: byte `0xFE00501C + core = 0xFF`, SP `0xFE02F400 + 0x400 * core`, trace word "Start->" + digit at `0xFE005800 + 16 * core`; core 0 branches to `0xFFFF091C`, cores 1..3 `wfe`-poll the byte until 0, then jump to the word at `0xFE00500C + 4 * core`.
- Main `0xFFFF091C`: serial-carrier check `0xFFFF427C` (timer0 `0xF1042000` CTRL 0x30/+4 0x10/CTRL 0x1030 and timer1 `0xF1043000`, bounded polls of `+0xC`); LED/gate init `0xFFFF0784`; BOOTMODE `0xF1388F10` bits 3, 2, 1, 7 cached at `0xFE010010/14/18/1C`. Bit 3 set: error path `0x1003`. Bit 2 set: `0xFFFF5D78` + SPAcc self-test `0xFFFF4ECC`. Both clear: `0xFFFF347C` (SDHCI power/init `0xFFFF2A00(1, 2, 0x9C4)`), then bit 1 clear (or bit 1 set and bit 7 clear) -> eMMC boot `0xFFFF3700`. BOOTMODE bit 5 clear -> GPIO `0xF102F038 = 1` (`0xFFFF0AA4`, `0xFFFF3C3C`).
- eMMC boot `0xFFFF3700`: card init (CMD0 `0xF0F0F0F0`, ...), CMD7 RCA 1 `0xFFFF34C0`, partition select `0xFFFF2FC4`: CMD6 `0x02B30700` (clear the access bits of EXT_CSD[179]) and CMD6 `0x01B3xx00` (set them), CMD13 polls; header read `0xFFFF3644`: 0x800 bytes to `0xFE040000`; loader read `0xFFFF36A0`: `[0x74]` bytes from sector `[0x68]` to `[0x6C]`.
- Plaintext path `0xFFFF3864..0xFFFF38B8`: header words `0x280..0x28C` equal to the Cetus-ROM marker of E6700002 skip the decrypt; otherwise the key comes from the pad `0xFFFFB800` through the u32 table at `0xFFFF6984` and SPAcc runs: `0xFFFF15B8` -> init `0xFFFF4D54` (SRC_PTR `+0x20` written `0x55AA00FF`, must read `0x55AA00F8`; DST_PTR `+0x24` `0x8765432F` -> `0x87654328`; then clears the job registers and all 128 context pages `0xF7FC4000..0xF7FC7FFF`), key `0xFFFF15D8`, jobs `0xFFFF17F4` (FIFO_STAT `+0xC` bits 8:0 and 24:16 at `0xFFFF4E04/0xFFFF4EB8`). Errors `0x200D/0x200E/0x200F`.
- Hand-off `0xFFFF41F0` then `0xFFFF6770`.

## 3 Static decode: `crypt-emmc.ko` key-programming contract [O, a6700 2.00]

Offsets from `0xF10E0000` (helper `.text+0xE8` = `readl(base + off)`); struct `g_aes_xts` (`.bss+0x10`): `+0` regs, `+8` window `0xF8000000`, `+0x10` key-load type, `+0x18` `bypass`, `+0x1C` `fifo_thresh`, `+0x20` key-loaded byte. Module parameters (`__param`): `fifo_thresh` (`.data+8`, default 16), `kltype` (`.bss+0x74`), `early_init` (`.bss+0x68`), `bypass` (`.bss+0x70`), all 0 by default.

- `cryptEmmc_setKeyCovertly` (`0x88`): gathers 2 x 32 key bytes from the pad `0xFFFFFFFFFFFFB800` through the helper at `.text+0` (index tables, `a6700-emmc`) and calls `cryptEmmc_setKey({1, key[64]})`.
- `cryptEmmc_setKey` (`0x650`): STATUS `+4` bit 0 set -> return 8; type > 1 -> 1; `bypass` -> return 0 before any key write; else key words to `+0x40..+0x7C` (16 LE words of the 64 bytes), key-loaded byte = 0, then one parameter write `{dir 1, unit 0x30, tweak 0, length 0x30}` and a 48-byte zero self-test through `pio_write`/`pio_read`.
- Parameter writer (`0x2E8`, behind `cryptEmmc_setParam` `0x638`): requires STATUS bit 20 and then bit 18 set (else register dump and `brk`); with the key-loaded byte set it zeroes `+0x40..+0x7C` and sets CONFIG bit 1; unit `0x30..0x2000`, multiple of 16, length `0x30..0x4000000`, multiple of the unit; writes tweak `+0x30..+0x3C`, LENGTH `+0x24`, then CTRL `+0x00` = `fifo_thresh << 24 | (CTRL & 0x7C0) | 0x11 | (dir == 1 ? 0x20 : 0)` (with `bypass`: `| 0x08`, no tweak/length), then CONFIG `+0x20` = `unit << 16 | (kltype == 1 ? 8 : 0) | (dir == 1 ? 4 : 0) | key-reuse bit 1`; sets the key-loaded byte.
- `cryptEmmc_pio_write` (`0x190`): 16-byte blocks to window + offset while FIFO level `+0x1C` low byte <= 0x1F; STATUS bit 20 must stay set. `cryptEmmc_pio_read` (`0xF8`): stops when STATUS bit 18 is set.
- `emmc.ko` `0x4890`: `P[0] = (dir != 2)`, unit = global data-unit size, tweak = `sector << 9 / unit`, length = `count << 9`.
- [I] CONFIG bit 1 means "keep the key the engine loaded" (the driver wipes the key words right before every such operation).
- CONFIG bit 3 is key type 1: the key type is word 0 of the `cryptEmmc_setKey` argument and `setKeyCovertly` passes 1; there is no other `setKey` caller in `crypt-emmc.ko` or `emmc.ko` [O-neg, relocations]. The stock boot's first operation writes CTRL `0x10000031`, CONFIG `0x0030000C` [O, run `b4-xts`].
- **Superseded first reading:** the first draft of the model refused CONFIG bit 3 set, which stopped the stock boot at operation 1 (run `b4-xts`, failed receipt, preserved). Corrected: the model now refuses bit 3 clear, whose key source is [U].
- [U] Exact meaning of STATUS bits 18/20.

## 4 Emulator changes (worktree `emulators-wt-boot`; all opt-in)

`emulators/qemu-a6700/hw/arm/sony-a6700.c`, `README.md` (section "AP ROM boot, eMMC boot partitions, crypt-eMMC XTS, SPAcc, USB PHY CR"). No QEMU core patch, no change to any default-on model, no struct field outside `SonyA6700MachineState` (one new file-scope struct `A6700CryptXts`), no new qdev device.

| Option | Group | Behaviour |
|---|---|---|
| `ap-rom-boot` | stand-in | `rvbar = 0xFFFF0000` on every CPU, no trampoline/kernel (`-kernel/-initrd/-dtb` refused), needs `ap-bootrom`; the eMMC loader hand-off stand-in is marked done |
| `emmc-rom-warm` | stand-in | Needs `ap-rom-boot` and `emmc-boot-size`. At VM start the card goes to Standby with PARTITION_CONFIG `0x09` (CMD0, CMD1 x2, CMD2, CMD3, CMD7, CMD6 `0x03B30900`, CMD7 0), so the ROM takes its warm path: CMD5 awake, CMD7, reads with partition mode `0xFF` = no CMD6 (`0xFFFF2DA8..2DB4`). Standby stands in for Sleep [A]: QEMU 11.1.4 `sd.c` refuses all commands but CMD0 in Sleep (`sd.c:2541`) and `sd_mode()` asserts there (`sd.c:365`; runs `b4-rom3`/`4` abort) |
| `ap-bootmode` | param | SCU `+0xF10` reset word (read-only under `scu-decode`; nonzero with `scu-decode=off` refuses). Power-on launcher value `0x131` (plan O, 2026-12-15): bits 0-5, 7, 8 from the live post-boot read `0x171` (E6700012); bit 6 cleared [A] because the CP sits in its ROM monitor at loader time and the only reader (loader DOWNLOAD gate `0xFE062068`) needs 0; bit 6 rising when the CP leaves the monitor is not modelled |
| `emmc-boot-size` | param | card `boot-partition-size` (QEMU eMMC: boot0 \| boot1 \| user in one drive) |
| `crypt-emmc-xts` | stand-in | AES-256-XTS on the crypt window per section 3; needs `crypt-window-wait=on`; migration blocker; REFUSE stops the run |
| `spacc-id` | stand-in | SPAcc ID/CONFIG words [W] |
| `usb-phy-cr` | stand-in | `0xF10A0000 + 0x1C000` plain storage (A6700Regs blob only when on) |

Default change (log label only): `0xF7FC0000..0xF7FFFFFF` is the log-only region `a6700-spacc` (plain memory region, priority -999 above `a6700-pcie`), with the same reads (0) and the same unimplemented-device line format.

Not done by design: the AP PL022/SPI0 link and CP-reset forwarding (stream SPI, E6700003) and the SPAcc job engine (the ROM's encrypted path). `a6700_options.json` was regenerated in the worktree on the coordinator's instruction (`python3 options_manifest.py`): 28 added lines, the seven new options with the groups above, no other change; `--check` passes.

## 5 Tool: `tools/native/a6700-ap-boot` (new)

- `show FILE`: prints the EXBL header (source sector, load address, length, entry, marker present or not); no key material.
- `plain-exbl --boot0 BOOT0 --esram ESRAM --out FILE`: boot0 + its decrypted eSRAM image -> boot0 with the plaintext marker at `0x280` and the decrypted loader at its source sector; refuses a header mismatch, a non-0xFF marker area and a load address other than `0xFE040800`.
- `compose --boot0 FILE [--boot1 FILE] --user FILE --out-dir DIR`: zero-copy monolithicFlat VMDK (boot0 | boot1 | user FLAT extents), all-zero boot1 when none is given; checked with `qemu-img info` and a 4 MiB `qemu-img dd` read-back through a qcow2 overlay (sha256 of the first 4 MiB = the boot0 file).
- Inputs folder (git-ignored) `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/boot-inputs/`: `drive-a6700-raw/` (live boot0, live boot1, zero user area; primary [O]), `drive-a6700-plain/` (`a6700-boot0-plain.bin`, live boot1, zero user area), `drive-plain/` and `drive-raw/` (A7IV [W] comparison), `user-zero-64m.bin`, `emmc-full-xts.img` (every valid SDM2 partition (17) of `emmc-full.img` XTS-encrypted with the `a6700-emmc` key, made with `a6700-emmc sdm2`/`xts` and `tmp/boot-stream/scripts/mk_enc_image.sh`; the key is never written to disk).
- The VMDK extents point at the inputs. Runs open them only through a fresh qcow2 overlay, so the live dump is never written.

## 6 Build and runs

**Build:** `sh emulators/qemu-a6700/build_qemu.sh <build root>/qemu-11.1.4 <build root>/wt-boot`, run from `emulators-wt-boot`. QBIN = `artifacts/toolchains/qemu-a6700-build/wt-boot/qemu-11.1.4/build/qemu-system-aarch64`. Binaries in order:

| sha256 | Change |
|---|---|
| `ab2564b6…` | first build |
| `a4bf066a…` | warm path with Sleep |
| `ace6aa1a…` | Standby |
| `834ca752…` | PARTITION_CONFIG `0x09` |
| `9ecfa9fc3b8f34368c949898d89feac8e28c8e8a069c2fedd43e1db871f211ce` | final: CONFIG bit 3 refusal inverted; only `crypt-emmc-xts` code differs from `834ca752` |

**Regression control (new options off), observer-free [O]:**

```
QBIN=<final> venv/bin/python -m tools.research.a6700_run --cold "E6700004 regression control (final binary): new options off, boot-uart icount" --machine-opts "$(cat artifacts/a6700-boot/h28-033f-opts.txt)" --until uart-stop --stop-on-uart "Brought up 4 CPUs" --max-wall 900 artifacts/a6700-boot/b4-ctl2
```

`b4-ctl` (`ab2564b6`) and `b4-ctl2` (`9ecfa9fc`) both: verdict reached, guest 595,720,400 ns, icount 145,058,138, PC `0xffffff80082f4ad4` = the canonical `boot-uart` value.

**ROM-boot runs.** Command: `venv/bin/python -I tmp/boot-stream/scripts/romrun.py QBIN artifacts/a6700-boot/<run> <boot-inputs>/<drive>/emmc.vmdk "<opts>" <wall> 4`.

- `romrun.py` launches QEMU directly, because `a6700_run` always passes `-kernel`/`-dtb`, which `ap-rom-boot` refuses: `-M sony-a6700,<opts> -smp 4 -m 4G -display none -no-reboot -rtc base=2026-01-01T00:00:00,clock=vm -drive if=sd,format=qcow2,file=<fresh overlay> -icount shift=1,sleep=off -d unimp,guest_errors`.
- The window is bounded wall time. After it the script makes one HMP read (`info registers -a`, `xp`, `pmemsave` of eSRAM), the only observer; then SIGTERM via `terminate_tree`.
- Base opts: `ap-rom-boot=on,ap-bootrom=<A7IV Mira>,emmc-boot-size=4194304,spacc-id=on,log-level=full`, plus `emmc-rom-warm=on` where marked.

| Run | Binary | Drive | Warm | Wall | End PC core 0 / cores 1..3 | Stop reason |
|---|---|---|---|---|---|---|
| b4-rom1 | ab2564b6 | a6700 raw | no | 60 s | `0xFFFF1FDC` / `0xFFFF0098` | Polls the SDMA of the boot-operation read [O] |
| b4-rom2 | ab2564b6 | a6700 raw | no | 240 s | `0xFFFF5E28` / `0xFFFF0098` | SDHCI/sdcard trace: CMD5 refused (card idle) -> CMD0 `0xF0F0F0F0` -> CMD0 `0xFFFFFFFA` (eMMC boot operation; QEMU sends no boot data) -> timeout -> CMD0 0 -> error LED loop. Error code `0x100A` [I] |
| b4-rom3, b4-rom4 | a4bf066a | raw, plain | yes (Sleep) | - | QEMU abort (exit -6) | `sd_mode()` assertion on a sleeping card (QEMU bug); failed receipts, preserved |
| b4-rom5, b4-rom6 | ace6aa1a | raw, plain | yes (Standby) | 120 s | `0xFFFF5E28` | Header read with partition mode `0xFF` came from the user area (all zero); failed receipts, preserved |
| b4-rom7 | 834ca752 | a6700 raw | yes | 120 s | `0xFFFF5E28` / `0xFFFF0098` | CMD5, CMD7, CMD18 sector 0, CMD18 sector 4 read header and loader from boot partition 1. Raw image, no plaintext marker; the SPAcc probe writes `0x55AA00FF` to SRC_PTR and reads 0, init fails (error `0x200D` [I]), LED loop |
| b4-rom8, b4-rom9, b4-rom10 | 834ca752 | a6700 plain | yes | 120 s | `0xFE05B168` / `0xFE0494F4` | ROM sees the marker, skips decrypt, jumps to the loader at `0xFE049000`; cores 1..3 park in the loader. Loader stop: below |
| b4-rom11 | 9ecfa9fc | a6700 plain | yes | 120 s | `0xFE05B168` / `0xFE0494F4` | Same as rom10 on the final binary; same loader log; the eSRAM end dump differs from rom10 in 33 bytes, all in one stack range (`0xFE15FFxx`: the window ends at another point of the blink delay) |

**eSRAM loader with the a6700 boot0 (b4-rom8..11), observation and stop [O unless labelled]:**

- Log buffer at `0xFE20C028`: "eMMC Loader Ver.00.76 (Sep 20 2022 23:56:21)", "LDR:FIQ_STATE:[1]", "LDR:DDR is unaccessible. Skip log save".
- Serviced: eMMC init (CMD8, then CMD6 to the user partition, 8-bit bus and HS timing; CMD21 (HS200 tuning) is unknown to QEMU, the loader continues past it, then CMD12); SPI0 PL022 init (CPSR 6, CR0 `0x1CF`, CR1 2).
- About 1610 exchanges on AP SIO ch0 (`0xF1005000`, Darwin), all with zero data (not modelled).
- **Stop:** fatal error -305 (stack word `0xFFFFFECF`; blink LDR2=0 LNG=3 SHT=5) at loader step 5 `DwnCom:InitCom`. Call path: `0xFE04E75C` -> `0xFE06070C` -> Darwin state read `0xFE053A78`, which returns 4/5 -> -305 at `0xFE0607BC`; strings around it are "PWR_E:darwin ...". Fatal handler `0xFE05A110` ("ERROR: Blinking LED[LDR2=%d LNG=%d SHT=%d]"), called from `0xFE05E050`; the end PC is in its LED delay `0xFE05DCA4`.
- Step table `0xFE069FE0`: GPIO Init, DBG/UPD SW Read, Init InfSec, Init eMMC, Init SPI, DwnCom:InitCom, Setup PCIe, Wake DDR, ..., SPI 1st. The SPI CP boot (steps after Wake DDR) is not reached.
- UART0 stays empty (`pl011_write: Bad offset 0x1c` in `unimp.log`).

**CP boot strap and handshake pins the a6700 loader reads** [O: a6700 loader MOVZ/MOVK Backup-id loads; the same ids as the A7IV loader (E6700006); the loader labels `0xF909CF/D0` "EXT:SPI_REQ"]. Values from the stock `Backup.bin` through `a6700_cp_backup_overlay.ldrbkup_values` (`tmp/boot-stream/scripts/ap_bkup_pins.py a|b`). Which map the AP loader selects is [U]; both are shown.

| Item | Backup ids | Map A | Map B |
|---|---|---|---|
| SPI_BOOT_MODE port/bit | `0xF90AC6/C7` | P17.2 | `0xFFFFFFFF` (absent) |
| SPI0 SCK | `0xF909B5/B6` | P1.3 | all FF |
| SPI0 SCS | `0xF909B7/B8` | P1.2 | all FF |
| SPI0 TXD | `0xF909B9/BA` | P1.1 | all FF |
| SPI0 RXD | `0xF909BB/BC` | P1.0 | all FF |
| REQ (AP out) | `0xF909CF/D0` | P17.6 | P18.1 |
| ACK (AP in) | `0xF909D1/D2` | P17.5 | P17.8 |
| DEBUG_MODE_SW | `0xF909D5/D6` | P18.9 | P18.3 |
| `0xF909D7` | | 18 | 18 |
| XFORCE_UPDATE | `0xF90AFD/AFE` | FF | FF |

**crypt-emmc-xts runs** (stock kernel + h28 ladder options, `--cold` because the eMMC image under test differs from the ladder's):

```
QBIN=<final> A6700_EMMC=<boot-inputs>/emmc-full-xts.img venv/bin/python -m tools.research.a6700_run --cold "E6700004 crypt-emmc-xts check on an XTS-encrypted eMMC image" --machine-opts "$(cat artifacts/a6700-boot/h28-033f-opts.txt),crypt-emmc-xts=on,ap-bootrom=<A7IV Mira>" --until uart-stop --stop-on-uart "open screen: scr0039_boot -> rep_boot" --fail-on-uart "Kernel panic" --budget 60 --max-wall 1800 artifacts/a6700-boot/b4-xts2
```

- **b4-xts** (`834ca752`), failed receipt, preserved: `REFUSE CONFIG bit 3 ... (op #1, CTRL 0x10000031 CONFIG 0x30000c LENGTH 0x30)`; wrong refusal semantics (section 3).
- **b4-xts2** (`9ecfa9fc`): verdict budget at guest 60 s, icount 14,581,255,381, PC `0xffffff8008097988`, last UART line "[UDTR_MEDIA] end". Key fingerprint `key sha256 1d1b8d30f4bc2224 (half0 3f62ba35d8aee6d7, half1 37237aa0d58680a3)`, equal to the offline `a6700-emmc` derivation [O]. Operation 1 is the encrypt self-test (0x30 bytes), then decrypts with the kept key: 2612 operations and 279,259 units in total; no REFUSE. All FAT partitions mount, and "AL_EMMC_SEQ" reads the CID.
- **b4-xts2-ctl** (`9ecfa9fc`, plain `emmc-full.img`, same options without `crypt-emmc-xts`): same verdict, icount 14,581,255,381 and PC; its UART text with timestamps stripped is identical to `b4-xts2` (285 lines, empty diff) [O]. Earlier ladder runs with these options (e9414..e9426) also end at "[UDTR_MEDIA] end" within their budgets, so the boot-screen marker is not reached within 60 s with this option set; that is not an XTS effect.

**Observers:** QEMU `-trace` events are host-side logging and touch neither guest state nor icount; listed anyway. `b4-rom2` traced `sdhci_send_command`, `sdcard_normal_command`, `sdcard_response`, `sdhci_error`, `sdcard_switch`, `sdcard_ext_csd_update`, `sdcard_read_block`; `b4-rom3..10` traced `sdhci_send_command`, `sdhci_error`, `sdcard_ext_csd_update`; `b4-rom1` and `b4-rom11` ran without trace, their only observer is the HMP read after the window. The loader stop claim rests on `b4-rom11` (no trace; one HMP read after the window, so the stop point is not perturbed before it is read).

## 7 Assumptions, failures, repeatability

- [A] the A7IV Mira ROM stands in for the a6700 ROM; [A] the plaintext-marker boot0 is a constructed fixture, not a camera image; [A] Standby stands in for Sleep in `emmc-rom-warm`; [W] SPAcc ID/CONFIG words.
- Failed receipts kept: `b4-rom3`, `b4-rom4` (QEMU assertion), `b4-rom5`, `b4-rom6` (wrong partition on the warm path), `b4-xts` (inverted CONFIG bit 3 refusal).
- Repeatability: `b4-ctl` and `b4-ctl2` match; `b4-rom8/9/10/11` end at the same PCs with the same loader log (`rom11` on the final binary); `b4-xts2` and its control give the same icount at the budget.

## 8 Next boundary

- Loader: a Darwin model on AP SIO ch0 (`0xF1005000`, the state read at `0xFE053A78`; Darwin firmware facts in E6700006 section 4) to get past -305. Then PCIe setup, Wake DDR and the SPI CP boot over SPI0 with REQ/ACK (E6700003).
- ROM with the raw boot0: a SPAcc DDT job engine (warm path; the ROM decrypts the loader itself), or the eMMC boot operation in QEMU `sd.c` (cold path; needs a core patch). Planned by the coordinator together with a Mira serial-bootrom backdoor emulation.
- Gaps: the a6700 ROM itself [U]; the AP strap value [U]; the Backup map selection [U].
