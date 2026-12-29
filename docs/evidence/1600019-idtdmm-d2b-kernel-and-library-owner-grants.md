# E1600019 — `#idtdmm` `D2B`: nine units requested by kernel modules and libraries

- **Date:** 2026-12-29
- **Status:** Verified offline (Unicorn replay). No camera, USB or QEMU run.
- **Test:** `tests/test_idtdmm_d2b_kernel_and_library_owner_grants.py` (8 tests).
- **Inputs:** ILCE-6400 2.00 `backup.ko`, `usbg_stillimage.ko`, `osal_uipc.ko`, `dmm.ko`,
  `libInfraPtpControl.so`, `libInfraMtpServer.so`, `libsencore.so`, `libInfraKikiLogGenerator.so`,
  `libJiritsu.so`, `av-cam.bin`,
  `DmmConfig.bin` (`3e68b4f4…`).
- **Follows:** E1600018.

## Correction to E1600011

E1600011 said that none of its 171 units had a proven ILCE-6400 owner. That was wrong for four of them:
`0x192`, `0x288`, `0x304` and `0x3c8`. E2771 had already found their owners in `libsencore.so` and
`libJiritsu.so`, and their notes said so. The later counts (161, 158, 149 and so on) repeat the error.
The states E1600011 restored were still right, because no grant had been replayed for those owners.

## Result

| Unit | Owner | Grant (PA, size) |
| --- | --- | --- |
| `0x1a3917` | `backup.ko` `backup_senser_malloc` | `0x1c800000`, 0x200000 B |
| `0x2c3` | `usbg_stillimage.ko` `sicd_data_ioctl` | `0x10994000`, 0x400 B |
| `0x27e` | `libInfraPtpControl.so`, through `usbg_stillimage.ko` | `0x15f05000`, 0x10000 B |
| `0x252` | `libInfraMtpServer.so` `mtpw_objmgr_InitManager` | `0x1a600000`, 0x400000 B |
| `0x3d2` | `libInfraKikiLogGenerator.so`, when it copies a log out | `0x3eafd000`, 0x100000 B |
| `0x192` | `libsencore.so` `dmm_alloc` | 0x1400000 B |
| `0x304` | `libJiritsu.so` `DmmMgr`, sizes below 0x500000 | 0x500000 B |
| `0x3c8` | `libJiritsu.so` `DmmMgr`, sizes below 0xf00000 | 0xf00000 B |
| `0x288` | `libJiritsu.so` `DmmMgr`, sizes below 0x3200000 | 0x3200000 B |

**Size checks in Sony's code** agree with the grants for five units:

- `backup_senser_malloc` rejects a grant smaller than the size it was asked for. Its callers with a fixed
  size ask for 0x200000 B.
- `PTPT_open_remote` requests `0x27e` when its first buffer is smaller than 0x10000 B.
- `CheckUnitType` moves to the next unit exactly at each unit's grant size.

## The paths

All of them send opcode 1 to `dmm.ko`'s queue `0x0061003c`, with the unit at `+4`. The mode is 1, except
for `0x3d2`, which uses 4.

- **`backup.ko`.** `backup_senser_malloc(out, size)` holds the unit as a constant, sends the request, waits for the
  reply and compares the granted size with `size`.
- **`usbg_stillimage.ko`** (USB still image). `sicd_data_ioctl` calls `usb_sync_alloc_phys_buffer` twice. One call
  passes the constant `0x2c3`. The other, for `ioctl` `0xc00ce602`, takes the unit from user space.
- **`libInfraPtpControl.so`.** `PTPT_open_usb` passes `0x27e` with that `ioctl`.
- **`libInfraMtpServer.so`** at `0x10362`, **`libsencore.so`** at `0x132b0` and
  **`libInfraKikiLogGenerator.so`** at `0xef4` build the message with a constant unit.
- **`libJiritsu.so`.** `CheckUnitType` returns the unit for a size, and `sync_alloc_dmm_buffer` sends it.

## Replay

- **The two kernel modules run.** The seven-binary VM loads `backup.ko` before `osal_uipc.ko` is linked, so the
  test loads a second copy of each module, linked to the VM's `osal_uipc.ko`. The module's own allocator
  then sends the request and reads the reply. Asking `backup.ko` for one byte more than the grant makes it
  return 0.
- **The libraries' requests are message-equivalent** (E2800): av-cam sends each unit with the library's field
  values. `CheckUnitType` itself runs for the sizes on both sides of each limit.

**Declared assumption (opt-in), only for the kernel modules:** E2788's receive loop. When the module calls
`osal_rcv_msg_tmo` for its reply, `dmm.ko`'s own `dmm_ctrl_Main` runs once. Without it the call returns 0.

There are no ORIL slot stub hits.

## Assumptions and limits

- **`libsencore.so` takes the word at `+0x14` from its caller.** The replay uses 0.
- **The `ioctl` step** from `libInfraPtpControl.so` to `usbg_stillimage.ko` is read in the code, not run. That the
  file it opens belongs to this module is inferred from the matching `ioctl` numbers.
- **Which of these features run** on a camera is not shown.
- **Addresses are first placements** on a fresh VM.
- **Replay, not live QEMU.** E0886 asked for live QEMU rows for D2B, so promoting is a reviewer judgement.

## Shard change

All nine go from `DECOMPILED` to `SPEC_READY`. D2B: 439 `SPEC_READY`, 90 `DECOMPILED`, 63 `LOCATED`. Eight of
them are among E1600011's 171 units, and 125 of those are still not `SPEC_READY`.
