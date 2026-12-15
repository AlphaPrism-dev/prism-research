# E6700029 - ILCE-6700 ROM path, next stop after the CP push: the CP MINI Loader takes a synchronous data abort polling for the flag "2ND!" at 0x0000000B_FE0B0000 (run t-cpexc); the AP waits on PCIe PRSNT P17.7; missing contracts (a) to (c); frontier F32

**Date:** 2026-12-15 (session) · **Round:** E6700029 · **Type:** stop record (host-side emulator run and static decodes; no write to the camera, no camera access of any kind). Follows E6700028. Frontier F32.

Labels: [O] observed in a run log, gate file, register dump or run summary (run name and file given), [O static] read from the loader code, [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

## 1 The run [O]

Run `t-cpexc`: build `c6788568d912-dbbc1743` (emulators `c678856`, sha256 `dbbc1743984088b51140a2c8804d54665d2abb430db8886a39fa719edb3d91d2`), zero flags, Darwin first, budget 3.5 s, AP guest time at stop 3,597,079,000 ns (`budget`), host wall 182.7 s. Its SPI0 and icount figures equal those of `s-det1`..`s-det3` (E6700028 section 5), and its `cp.log` and `dw.log` are byte-identical to `s-det1`'s [O md5]. The gate capture with the abort registers (`cp-gates.log`) exists only for `t-cpexc`; the `s-det` runs have no gate file.

## 2 The CP abort [O]

`cp-gates.log` of `t-cpexc`:

- `cp_ml_entry` hit at `0xFE0A4000` (icount 48,178,045): the CP runs the MINI Loader pushed by the AP (E6700027 section 4).
- `cp_exc_e` hit at `0xFE0A838C` (icount 48,950,185) with `x1 = 0x96000010` (ESR: a synchronous external data abort, EC `0x25`), `x2 = 0xFE0A7584` (the faulting ELR), `x30 = 0xFE0A7774`.
- `cp_halt` hit at `0xFE0A72B4` (icount 48,950,487) with `x0 = 0xFFFFFECD` (= -307, the MINI Loader's error return).

[I] The faulting data address is `0x0000000B_FE0B0000`: the MINI Loader polls a flag word there for the magic "2ND!" (`0x21444E32`). The poll loop is `0xFE0A7768`..`0xFE0A7780`, then `0xFE0A6E68` (dsb/sev) and the next block at `0xFE049000`. [O static] for the loop code; [I] for the address, because no fault-address register is captured in `cp-gates.log`.

[O] The CP model maps nothing at `0xB_xxxxxxxx`: the only high alias is `CP_DRAM_ALIAS` at `0x8_00000000` (emulators model source). An access there is therefore an unmapped external abort, which fails closed as designed.

## 3 The AP side [O static] and the 0xB_ window [I]

- The AP loader writes the flag "2ND!" to the same 36-bit address: the stores are at `0xFE05D9F8`..`0xFE05DA1C` via the helper at `0xFE05E24C`. It pushes 16 KiB blocks to `0xB_FE049000` (store at `0xFE05DA28`) and reads the "DDR!" flag at `0xFE05DC7C`.
- [I] The `0xB_` addresses are the AP-to-CP PCIe path: the AP's outbound window maps them into the CP's memory space. Nothing on the CP side maps that window in the model, which is the cause of the abort above.
- [O] The AP's step 27 (`SPI 1st`) is reached: `ap-gates.log` of `t-cpexc` hits `step27` at `0xFE05024C` (icount 35,272,740). The AP's SPI0 counters at the stop are tx 25,578 and rx 25,575 (E6700028).

## 4 The AP PRSNT wait [I] and PRSNT polarity [U]

- [I] After step 27 the AP loops in its PCIe state machine, state 7 (`0xFE05FED0`), polling AP GPIO P17.7 (Backup `0xF909AD/AE`, "PCIe open", the PCIE_PRSNT pin) for the value 1. No gate in `t-cpexc` names this loop, so it is a static read of the loader code, not a captured hit.
- [O static] The MINI Loader's pre-init gates `cp_ld3_preinit` and `cp_ld3_postinit` exist in `cp-gates.log` (`cp_ld3_coreclk` as well). [I] Its pre-init configures its PRSNT pin as an output and clears it (WDATA_CLR); the pin's wiring and the polarity the AP expects are [U].
- Consequence [I]: the AP never sees PRSNT = 1 in this state, so it does not proceed past the PCIe bring-up while the CP waits in its abort. Whether the PRSNT polarity is the cause or the abort comes first is not decided by this run.

## 5 The Darwin side [O]

- AP-Darwin SIO: the AP's InitCom XFER #1 succeeds (`ap.log` `XFER #1 ... Darwin byte0 0x10`). In the P runs the SIO counters stay at one frame each way (E6700028 section 6), so no later XFER is reached before the stop.
- [O] `m3-klog` (ROM path before P, 32 XFERs): XFER #2..#15 get `TX underrun` (`0xFF`) from Darwin; later replies are mixed (`0x10` and `0xFF`). That pattern is not reproduced on the P path (E6700028 section 6; F32-H9, F32-H15).
- [O static] PendSV priority `0xF0` and the scheduler inside PendSV: reported in the session notes; not the main blocker (see E6700028 section 6 for the source label).

## 6 Missing contracts (the next stop)

These three contracts decide the next step. Each is a static decode first (no run); a camera read would need an owner go-ahead.

- (a) **The CP-side view of the 0xB_ window.** What the AP's PCIe outbound window maps into the CP's address space, and where the CP's flag `2ND!` and block buffer live in the CP's memory map. Decides whether `0xB_FE0B0000` must map to CP DRAM or to a mailbox. Frontier row F32-H11.
- (b) **CP PRSNT output and the AP's P17.7 input.** Which CP GPIO drives the PRSNT line, its polarity, and the level the AP's state 7 expects. Frontier row F32-H12.
- (c) **CP PCIe endpoint inbound path.** How an AP write through the outbound window reaches CP memory (the endpoint's inbound iATU or BAR), and whether the model's endpoint (INVENTORY C7, opt-in `cp-pcie-ep=respond`) needs an inbound window at all. Frontier row F32-H13.

## 7 Consequence for the userspace question

- The kernel does not start on this path: `kernel_log` of `t-cpexc` is empty (`all-zero`), and so is that of every P run. The userspace start (F32-H2) is therefore not reachable on the new path until (a) to (c) are decided. No claim about userspace follows from this run.

## 8 Claims and frontier

- Map claims C6700030 (section 2, the abort and its registers, `verified-offline`) and C6700031 (sections 3 and 4, the 0xB_ window and the PRSNT wait, `open`/`inference`).
- Frontier F32: F32-H11 (0xB_ window, new, open), F32-H12 (PRSNT polarity, new, open), F32-H13 (CP PCIe endpoint inbound, new, open). F32-H2 stays open with its discriminator moved behind these rows.

## 9 Limits

- [U] the fault-address register; the `0xB_` address is read from the loop code and the store addresses (section 2 and 3).
- [U] whether the 2ND! poll is the only consumer of the window in the MINI Loader.
- [A] the CP model's refusal of `0xB_` (fail closed) is the model's choice; the CP silicon behaviour for that address is [U].
