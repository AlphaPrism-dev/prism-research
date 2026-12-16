# E2300003: Cross-Binary QEMU Readiness & Unicorn IPC/ABI Replay (`libmpr.so` + `libosal_uipc.so` + `av-cam.bin`)

## 1. Inputs & Identities (ILCE-6400 2.00)

- `libmpr.so`: `40a86215a4a03d30be0f12a492739898c509a5eb221586e774478c545b09bb12`
- `libosal_uipc.so`: `b6ded35add9582413b401cf4db78ec2c9a201b632e78c2731d6bbb379249b3eb`
- `libosal_utm.so`: `dcdb2ac0cae38fe6a1960e3bc9d9aca9cfdf117068db06fecf76ffbaab1023e8`
- `av-cam.bin`: `90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e`
- Tool: `tools/research/libmpr_qemu_ipc_trace.py`
- Receipt: `artifacts/analysis/libmpr/qemu_ipc_receipt.json`
- Tests: `tests/test_libmpr_qemu_ipc.py` (`Ran 3 tests in 5.800s`, `OK`)

## 2. Live QEMU `sony-a6400` Readiness (Fail-Closed)

- WSL QEMU binary is present (`~/sony-a6400-qemu-11.1.3/build/qemu-system-arm`, `QEMU emulator version 11.1.3 (v11.1.3-dirty)`), and `emulators/qemu-a6400/run.sh` is present.
- Live `ILCE-6400 2.00` QEMU boot and `savevm` snapshot replay are **unavailable** on this host because prepared boot/snapshot inputs are absent under `emulators/qemu-a6400/data` (and `A6400_QEMU_DATA_DIR` / `A6400_PACKAGED_DATA_DIR` are unset):
  - Missing: `emmc.img`, `setting.tar` (`Backup.bin`), `nflasha3-Image`, `nflasha3-initrd`, `kemco.txt`, `manifest.json`, and `savevm` snapshot bundle.
  - Present: `av-cam.bin`, `vmlinux.bin`, `initrd.img`, `libmpr.so`, `im.elf`, `libosal_uipc.so`, `libosal_utm.so`, `libInfraFsys.so`.

## 3. Cross-Binary Unicorn IPC & ABI Replay

With `LinkedImage` (`libmpr.so` at `0x00000000` + 16 `DT_NEEDED` libraries), `libosal_uipc.so` (`0x12000000`), `libosal_utm.so` (`0x12200000`), and `av-cam.bin` (`0x635C6000`) mapped in one Unicorn ARM/Thumb engine with zero fabricated returns for firmware code:

1. **`osal-uipc-bridge` (`M1A`)**:
   - All 14 `libmpr.so` `osal_*` imports resolve to `libosal_uipc.so` (9) and `libosal_utm.so` (5).
   - Real `libosal_uipc.so` execution (`101` VAs) issues `/dev/uipc` `ioctl` `0x80000006` (`u_osal_snd_sync_direct` for `qid=0x00910040`, `blk_size=32`) and `0x80000007` (`u_osal_rcv_msg_tmo` for `qid=0x0061003c`).
   - `av-cam.bin` (`43` VAs) at `0x638e8d11` (`UpmCtrl`, `qid=0x00920277`, `blk_size=32`) executes cleanly through `av-cam.bin`'s OSAL dispatch stub `0x635dd420` (`avcam_osal_snd_sync_direct`).
   - `av-cam.bin` 32-bit literal census confirms shared queue IDs: `0x0061003c` (DMM, 98), `0x00930101` (SacLib, 14), `0x00910040` (utimer 0, 122), `0x00910041` (utimer 1, 66), `0x00910042` (utimer 2, 139), `0x00920277` (UpmCtrl, 11), `0x008f013a` (218), `0x008f0313` (100), `0x008f0139` (7), `0x00a00214` (GPS, 1), `0x019c0506` (META_SUPPLIER, 2).
   - Honest gap: `0x0055001f` and `0x00c70047` codec queues have 0 32-bit literal hits in `av-cam.bin`, and live `/dev/uipc` kernel-driver IPC requires `emmc.img` / `Backup.bin`.
2. **`fea-core-lifecycle` (`M1B`)**: `utimer 0x00910040` verified through `libosal_uipc.so` `ioctl 0x80000006` (`122` `av-cam.bin` references); `FeaCore` accept (`0x0051b159`) and ring init (`0x0051aea9`) executed to their exact stop boundaries (`0x006cec5a` unmapped write `-4`, `0x000007f4` unhooked PLT).
3. **`mpr-if-command-bus` (`M1B`)**: `MprIfMcmd::SetRegionInfo` (`0x0088340d`) returned cleanly (`r0=0x00000001`).
4. **`wfs-fsys-io-contract` (`M1C`)**: `MMgrWfsFileAccessCtrl` handle alloc (`0x00880949`) and find (`0x008809fd`) both returned cleanly (`r0=0x00000000`) with `libInfraFsys.so` mapped.
5. **`xavc-multiplex-abi` (`M2B`)**: `XavcMRecFltMgr_bni::IsAllowedChangeProxyRecType` (`0x003e8985`) returned `1` for `CodecType=0x13` and `CodecType=0x06`.
6. **`ifo-metadata-abi` (`M2E`)**: `MMgrXavcIfoAcsr::UpdateParams` (`0x007c1431`) and `MMgrMp4IfoAcsr::UpdateParams` (`0x007bba3d`) both returned cleanly (`pc=0xf0000000`).

Live-executed VAs captured: `479` in `libmpr.so`, `101` in `libosal_uipc.so`, `43` in `av-cam.bin`.
