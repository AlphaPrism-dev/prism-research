# E6700007 - a6700 2.00 BODYDATA.DAT re-decrypted with fwtool PR #52: the updater body carries the AP SPI0 master `spicom.elf` (Cetus ROM SPI-monitor client), the first a6700 writer of AP SCU `+0xF1C`/`+0xF20`, and the plaintext CP eSRAM image `nor_ldr.img`; no a6700 eMMC boot0 in artifacts

**Date:** 2026-12-13 · **Round:** E6700007 (stream DECRYPT of the ILCE-7M4-RE port, id reserved by the coordinator) · **Type:** offline decrypt (owner go-ahead 2026-12-13) and static decode (capstone, pyelftools, dtc); no camera, USB, SD, QEMU or Ghidra access; no emulator change. Claim: **C6700007**.

Labels: [O] observed in a6700 bytes, [O-neg] searched and absent, [I] inferred, [A] chosen, [U] unknown, [W] upstream A7IV lead (DavidBuchanan314/ILCE-7M4-RE `38edb6da`), not a6700 evidence.

Working notes (git-ignored): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/ap_spi0_user.md` (full spicom decode, tables) and `emmc_boot0_a6700.md`. Scratch scripts: `prism-research/tmp/decrypt-stream/` (`dis_elf.py`, `scan_exbl.py`, `inventory.py`, `norldr_layout.py`, `bk.py`). Proprietary outputs stay under the git-ignored `artifacts/firmware/a6700-2.00-decrypted/`; no firmware byte and no key is in this record.

## 1 Inputs and tools

| Input | Bytes | SHA-256 |
|---|---:|---|
| `artifacts/firmware/a6700-2.00/BODYDATA.DAT` (Sony ILCE-6700 Ver.2.00) | 1,024,017,848 | `d3c7db5b9b40c89b11ecf03addf0f6ff1d9b917acf9f55e46360462e86db847c` (= E9200) |
| `artifacts/firmware/a6700-complete/images/nflasha1.bin` (updater partition, camera dump, scrubbed, E9201) | 25,100,288 | `40c67ed16c2f40f4263c2a8d74860bc16cf6eb4a2498072ced775731aa662d8e` |
| `artifacts/dumps/a6700-live-2026-11-29-full2/nflasha8.bin` (CP Data, live dump, E9324) | 67,108,864 | `e0629e4ea6cc645ab797db257b8f8b316f88bbcd817f73093c414e9228bdc0b6` |
| `artifacts/a6700-boot/run/fat/Backup.bin` (stock Backup) | 2,351,065 | `63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823` |

- Decrypter: `ma1co/fwtool.py` PR #52 (branch `DavidBuchanan314:a7iv`, still open), head `a2f77d6e471ab084b5c7af85e65a5f1fe64cbfc5` (2026-11-29, "add support for 'drf' wrapped files"), cloned unchanged into the git-ignored `artifacts/upstream/fwtool-a7iv-a2f77d6e/`. It holds the keys; nothing from it is copied into the repository.
- Host: macOS arm64, `prism-research/venv` Python 3.15.2, pycryptodomex 3.24.2, PyYAML 6.0.3, capstone 5.0.7, pyelftools 0.33, `7zz`, Homebrew `dtc`.

## 2 Commands

```sh
source prism-research/scripts/env.sh
OUT=artifacts/firmware/a6700-2.00-decrypted
venv/bin/python artifacts/upstream/fwtool-a7iv-a2f77d6e/fwtool.py unpack \
    -f artifacts/firmware/a6700-2.00/BODYDATA.DAT -o $OUT/fwtool-unpack      # 330 s wall, exit 0
7zz x -o$OUT/nflasha1-updater artifacts/firmware/a6700-complete/images/nflasha1.bin
7zz x -o$OUT/nflasha1-updater/initrd $OUT/nflasha1-updater/boot/initrd.img   # exit 2, cause not investigated; 232 files out, the ones used are hashed
7zz e -o$OUT/cp-data-live artifacts/dumps/a6700-live-2026-11-29-full2/nflasha8.bin nor_ldr.img
python tmp/decrypt-stream/inventory.py artifacts $OUT $OUT/INVENTORY.tsv      # 405 files, sha256 + existing copies
```

fwtool prints only Python 3.15 `SyntaxWarning`s for regex escapes; no error.

## 3 Decrypt result and inventory [O]

- `config.yaml`: `crypterName: CXD90057_k8`, model `0x20030001`, region 0, version `2.00`, 12 normal USB PIDs (`054C:0448 … 0E76`), updater PID `054C:03E2`.
- `firmware.fdat` `e48b0523…3373` and `firmware.tar` `f38eaf5f…dbbdf` are byte-identical to the E9200 outputs: E9200 is reproduced with the documented PR #52 path.
- **New against E9200:** fwtool also writes the FDAT file system part `updater.img` (1,253,376 B, `d4212f2e98d794aecd10d8dd938b05c0daf112c4199b92a868d8ec3445e94802`, squashfs 4.0 zlib, 65 inodes, built 2025-03-17). It is byte-identical to `nflasha15:/bin/udtrbody.bin` (also `analysis/usr_full/bin/udtrbody.bin`), so its bytes were already on the host, compressed and never unpacked. Contents: `bin/` (39 updater tools and scripts), `bodylib/libupdaterbody.so`, `usr/lib/libupdatercommon.so`, `config/` (`chassis` = `CXD90057+CXD90058`, `body_version` = `700.108.042`), `cp/udtrcp.bin` (CP updater, 880,944 B, `c8a26047…daaf`) and `cp/tomco.txt` (`d9401e6a…21f1`).
- `firmware.tar` members never extracted before (E9200 took only `0300_partconf` and `0700_part_image`): `0100_config`, `0110_backup` (12 regional factory Backup images `CX8950x_*.bin`, 2,351,065 B each, none equal to the device Backup), `0650_prfile` (licence texts), `0750_nor_loader/loader_nor.tar` (`1edaab7c…`; members as in E6700002), `0800_appli` (`lensfile.bin`, `DmmCfg.bin`, `facedmy.bin`, `ulogio.bin`, `kemco.txt` and `cxd90057.dtb` already had copies; two `.ltt` font files new), `1050_i2c` (`fw2_normal_app.cyacd` 160,446 B `d4ff6378…`, `fw2_normal_cfg.cyacd`), the `*_sum` files. `0640_darwin/darwin_core.bin` `e4b4b5f1…ad27` is the file audit_ap #36 names (a copy already sits in the DOCS stream's `docs-work/`). Full list with hashes and existing copies: `$OUT/INVENTORY.tsv`.
- Updater partition `nflasha1` (FAT "UPDATER"): `boot/vmlinux.bin` `38b657ee…`, `boot/initrd.img` `ba320a5d…` (squashfs, 343 inodes; an earlier extraction exists at `analysis/bootinitrd/`), `boot/cxd90057.dtb` `87abb2b7…` (spi0 node identical to the main DTB), `boot/loadaddr.txt` `0x400080000,0x408000000,0x400001000,0x400002000`.

## 4 The AP SPI0 master is the updater's `spicom.elf` [O]

Files (AArch64 ELF, stripped, GCC 6.4.0 Sony CE Linux 14.0.0.1): `spicom.elf` `0e92c850…b3fc`, `ud_spicom_boot.elf` `a4c0a816…6de4`, `ud_init_spi_port_setting.elf` `bf5098b4…172b`, `ud_get_boot_ext.elf` `072f6ea8…9e71`, `ud_get_boot_device.elf` `ffd6189c…81dc`, `nor_loader_writer.sh` `78b794fc…c5d6`; `ud_read_lsi_type.elf` `e834c2a7…2133` from the updater initrd.

`nor_loader_writer.sh` `load_cp_updater` (runs when `ud_read_lsi_type.elf` returns 3 = `LSINUM_MIRA_CETUS`):
`ud_spicom_boot.elf -c`; `ud_init_spi_port_setting.elf 0`; `spicom.elf d 0xfe040000 nor_ldr.img`; `spicom.elf d 0xFE049000 loader_spi.bin` (address = `load=` of the `loader_nor.bin` block in `pformat_config.txt`); `spicom.elf e 0xFE049000`; then over PCIe `ud_cp_firmup.elf -l` (link up), `insmod pci_ep_cp.ko`, `-c`, `-u tomco.txt -a 0x100000`, `-u udtrcp.bin -a 0x108000`, `-u Backup.bin -a 0x4000000`, `-j`.

- **`ud_spicom_boot.elf -c`** (`main` 0x4007a0): `/dev/mem` O_RDWR|O_SYNC, `mmap` PA `0xF1388000` (AP SCU), `[+0xF1C] = 0`, `[+0xF20] = 1`, `usleep(1000)`, `[+0xF1C] = 1`. First a6700 writer of these registers (audit_ap #31 had none). Same order as upstream `cetus.c:137-158` [W] without its 50 ms wait.
- **`ud_init_spi_port_setting.elf 0`**: `/dev/gpio` ioctl `0xC0104702` (`GPIO_CMD_SET_MODE`, struct from GPL `include/linux/gpio/gpio.h`): port 1 bits 2, 1, 3 -> `PERIPHERAL` (2), bit 0 -> `PERIPHERAL|INPUT` (6). SPI0 pins = GPIO port 1 bits 0..3 (upstream [W] agrees). Channels 1..3 use bits 4..15, a GPIO chip select (mode 9) and AP SCU `+0xB14` = 4/8/0x10.
- **`spicom.elf`** ("SPI COM BOOT Ver 01.00"): `/dev/spidev0.0`, 4,000,000 Hz, 16 bits per word, mode 3; plain `read`/`write` (no `SPI_IOC_MESSAGE`). Word = data in bits 7:0, tag in bits 15:8. `recv_rdy` waits for `0xC3` with tags `0x10`, `0x11`; `recv_ack` for `0x3A` with tag `0x20 + n`; responses carry tags `0x30 + n` (low nibble increments, reset at every `recv_rdy`); 50,000 us timeout per ready/ack word, none for response words; `usleep(170)` after the ready pair and after every ack. Frames are 16 bytes: STATUS `{0x11}`, HASH `{0x12, +8 addr, +12 size}` (16-byte response, then a 4-byte 32-bit byte sum), ENTRY `{0x13, +8 entry}`, DOWNLOAD `{0x21, 2, +4 len, +8 addr, +12 len/4}`; response byte 0 `0x81` = OK. Every invocation sends STATUS first. Download goes in 4096-byte chunks (zero-padded to 4), each `ready, header, ack, ceil(len/16) data frames each acked, response`. Same framing as upstream `cetus.c` [W]; opcode `0x12` (hash) is now decoded on a6700 bytes (E6700002 had it only from the Cetus ROM).
- `ud_get_boot_ext.elf`: GPIO port 17 bit 2 as input; 1 = `C_BOOT_EXT:SPI`, 0 = `NOR` (pin level [U]). `ud_get_boot_device.elf`: Backup id `0x4B0003`; `ud_read_lsi_type.elf`: Backup id `0x4B0000`.
- Backup values (`a6700_cp_backup_overlay.ldrbkup_values`, both blocks agree): stock device Backup and three regional factory images: `0x4B0000 = 3`, `0x4B0003 = 2` (`MP_EMMC_CP_NONE` in the script's naming). So the updater never writes CP NOR on this model (`nor_update` needs `BOOT_DEVICE != 2`); it always writes `nor_ldr.img` into `nflasha8`.

## 5 `nor_ldr.img` = plaintext CP eSRAM image [O]

`nflasha8` (live) holds `nor_ldr.img` (417,792 B = `0x66000`, `7113dc4eae1bce65779e45d14c57a153c0260d29e3b778ff0be9afda278bfc09`, FAT date 2020-01-01, i.e. written on the camera); it is not in the update and not in `a6700-boot/cp-fw/`. Header `EXBL`, `+0x04 = aa 55 55 aa`, `+0x68 = 0x800`, `+0x6C = 0xFE040800`, `+0x70 = 0xFE049000`, `+0x74 = 0x21800`, `+0x78 = 0xFE049000`, words `0x280..0x28C` zero. Each member sits at `load - 0xFE040000`: DGU (`0x800`), loader_nor.bin (`0x9000`) and pcie_phy_fw.bin (`0x60000`) equal the plaintext files byte for byte; MIS (`0x40000`) differs only in `0x240..0x7FF` ([I] DDR-training data); LdrBkup (`0x8800`) starts `BKSB`, count 66 (the `LdrBkupList.txt` length; layout was [W] in E6700002, magic now [O]). The same image appears at `0x1EB80000` of `a6700-boot/emmc-full-live2.img`. spicom loads it to `0xFE040000`, overlays `loader_spi.bin` (39,184 B, `314d372d…`) at `0xFE049000` and enters there.

## 6 Normal boot and other SPI users

- [O-neg] `rg -uuu -a` over the fwtool trees of `nflasha3` (+ initrd), `nflasha7`, `nflasha8`, `nflasha15`, the updater initrd and `analysis/usr_full/kmod` for `spidev`, `SPI_IOC`, `spicom`, `nor_ldr`, `loader_spi`, `mini_ldr`: only the updater files above, the kernel spidev driver, and WIBU CodeMeter.
- [O] `nflasha15:/lib/libInfraCryptCore.so` (`c0d50211…`) and `libInfraSKD.so` (`6a62688d…`) embed WIBU CodeMeter with an SPI CmChip transport (`SPI_PARAM_DEV_PATH`, `SPI_ENABLE`, `spi_fragment_handshake`) whose default path string is `/dev/spidev0.0`; the same strings sit in the WBI2 image `nflasha5`. [U] whether `SPI_ENABLE` is set; [I] a generic vendor default, not the CP link.
- [W] The A7IV eMMC loader names the same job (`LDR:spi com boot: binary send to bootrom`, `LDR:overwrite nor loader addr`, `FAT:Mounted partition`, `EXT:SPI_REQ/SPI_ACK`, `SPI 1st`).
- [I] In a normal a6700 cold boot the SPI0 master is the pre-kernel AP eMMC loader (boot0): it puts the CP into the ROM SPI monitor, sends `nor_ldr.img` from `nflasha8` plus a loader, then runs the GPIO REQ/ACK "SPI 1st" exchange. Together with `0x4B0003 = 2` this supports E6700002's [I/U] "the CP boots from the AP over SPI" and contradicts the A7IV "NOR is the only boot medium" [W] for this model. Which loader the boot0 places at `0xFE049000` (loader_spi or loader_nor) is [U].

## 7 eMMC boot0 [O-neg]

No a6700 `nflashaB0`/`nflashaB1` image exists under `artifacts/` (names, every 4 MiB file, 512-aligned `EXBL` scan of all eMMC and partition images; the only `EXBL` hits are the CP `nor_ldr.img` copies). The live dump's `/proc/partitions` lists both at 4096 KiB; they were not read (E9324). The 2.00 update has no `loader_emmc.tar`, which `loader_writer.sh` would pass to `pformat.elf /dev/nflashaB0` (`pformat.elf` `3ce2a76f…`, static OpenSSL with AES-XTS, "data encryption error"); so boot0 is not obtainable from this update. Nothing was parsed; `tools/native/a6700-emmc boot0` stays ready.

## 8 Tooling decision

No new decryption tool: the documented path (fwtool PR #52) works unchanged and reproduces E9200 byte for byte; a repository tool would have to carry or fetch the keys. The E9200 reproduce block (OlliV/fx30_fw scripts) is superseded in practice by the single `fwtool.py unpack` command in section 2, which also yields `updater.img`.

## Assumptions, failures, repeatability

- [A] The Backup id meanings come from the updater script's own names (`LSINUM_MIRA_CETUS`, `MP_EMMC_CP_NONE`).
- Failure kept: the first `rg` searches inside the unpacked trees ran without `-uuu` and missed `libInfraCryptCore.so`/`libInfraSKD.so` (ignore filters); every negative search above was repeated with `-uuu`. The audits' "no spicom string in the plaintext images" has the same cause one level up: the tools sit in a compressed squashfs.
- Repeatable: the decrypt is deterministic (hashes equal E9200); the decode is static.
- Not done: no emulator change, no run; `ud_cp_firmup.elf`, `udtrcp.bin`, `pformat.elf` key source and the CodeMeter `SPI_ENABLE` default were not analysed.

## Next boundary

AP SPI0 master <-> CP PL022 slave link (stream SPI): an opt-in master that replays section 4 (STATUS, DOWNLOAD `nor_ldr.img` @ `0xFE040000`, DOWNLOAD `loader_spi.bin` @ `0xFE049000`, ENTRY) against the CP ROM monitor (`cp-bootmode` bit 2), with AP SCU `+0xF1C/+0xF20` now backed by a6700 code. The normal-boot sequence needs the a6700 boot0 (owner go-ahead for a read-only `nflashaB0`/`B1` read).
