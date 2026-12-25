# E6700013 - AP PCIe root complex `pcie_i` and the CP endpoint 1556:1100 as read on 2026-12-13: unrolled iATU (OB0 MEM window 0xDFFE0000 identity, OB1 CFG0, IB1 disabled), link 2.5 GT/s x4, RC and EP capability chains, one unassigned 64-bit BAR2, PCIe address equal to CP address, 1 GiB aliasing, and the +0x108000 offset error in the read scripts

**Date:** 2026-12-13 · **Round:** E6700013 · **Type:** live read-only capture analysis (AP PCIe controller and CP endpoint config space), offline consolidation; no write to the camera, no new run.

Labels: [O] observed in a raw capture or a procfs/debugfs file (path given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/AP_FINDINGS.md` (sections 2, 5, 13), `CP_FINDINGS.md` (sections 5, 8), `CP_DOC_CONTRADICTIONS.md` (A4, B1, B2, D1), `DATA_INDEX.md` (caveat 2, section 7).

## 1 Inputs

| Input | Path (relative to prism-research) | Identity |
|---|---|---|
| RC DBI header and caps | `artifacts/dumps/a6700-hwinv-20261213/mmio_pcie_i_dbi_f7000000.bin` | 4096 B, not hashed |
| RC unrolled iATU | `artifacts/dumps/a6700-hwinv-20261213/mmio_pcie_i_iatu_f7300000.bin` | 16384 B, 8 of 32 regions hold data, not hashed |
| iATU snapshots | `artifacts/dumps/a6700-hwinv-20261213/st_*/atu.txt`, `artifacts/dumps/a6700-cp-access-20261213/atu.txt` | text |
| Driver state | `artifacts/dumps/a6700-hwinv-20261213/hwinv2/drv/driver_pcie_0..4_*` | text |
| Endpoint config | `artifacts/dumps/a6700-ram-20261213/ftp/cpcfg.bin` | 4096 B, not hashed |
| PCIe CP-DRAM fetches | `artifacts/dumps/a6700-ram-20261213/ftp/cp_pcie_0_64M.bin` (sha256 9e482be70d8f1892206d257c382268e63cce96b3dca4809160d08fc842db72db), `cp_pcie_20000000.bin` (sha256 44bde6f7862c287764d89e404d93626f917ed1481677309d2f0e9357fb8bc48b), `cp_pcie_64M_256M.bin` (sha256 5eda993f439c492a23485f1a330f604a1798c3970d8aa86b8f6d4e79476460ee) | from `DATA_INDEX.md` section 7 |
| CP RAM by CP VA, 1 GiB | `artifacts/dumps/a6700-ram-20261213/cp_ram_va0_1GiB.bin` | sha256 4ac3e3d37b66b2a993a46c2fc903ad479b099421c7446c9dac5de1e57e888a37 |
| 1 GiB scans | `artifacts/dumps/a6700-cp-access-20261213/scan_512M_1536M.txt`, `scan_1536M_3392M.txt`, `scan_0_512M.txt` | text |
| Live DT | `artifacts/dumps/a6700-wifi-shell-20261213-normal/live_fdt.dts` | text |

## 2 RC `pcie_i` identity and link

[O] DT: the five RC nodes (`pcie_i`, `pcie_m0`, `pcie_m1`, `pcie_c`, `pcie_n`) have `status = "disabled"` in `live_fdt.dts`; the kernel registered `pcie_i` anyway (dmesg "found pcie_i in the list").

Controller order (udm index to DT node): 0 pcie_i (ctrlreg 0xF7000000, config 0xDFFC0000, PHY 0xF11C0000, INTID 198, 4 lanes); 1 pcie_m0 (0xF6800000, INTID 200, 2 lanes); 2 pcie_m1 (0xF6C00000, INTID 202, 2 lanes); 3 pcie_c (0xF7400000, INTID 204, 1 lane); 4 pcie_n (0xF6400000, INTID 206, 1 lane). [O] Controllers 1-4 read empty in `driver_pcie_*`.

[O] Link of `pcie_i`: `driver_pcie_0_link_speed` = 1, `link_width` = 4, dev_state READY. DBI LnkCap = 8.0 GT/s x4 (speed 3, width 4) and LnkSta = 2.5 GT/s x4 (speed 1, width 4) at read time. So the link is up at Gen1 with width x4 while the port advertises Gen3.

[O] RC header (`mmio_pcie_i_dbi_f7000000.bin`): vendor 0x104D, device 0x911D, class 0x060400 (PCI-PCI bridge, root port), bus 0/1/0xFF, BAR0 64-bit with address 0 (unassigned). Capability pointers: PM at 0x40, MSI at 0x50, PCIe at 0x70, MSI-X at 0xB0. Extended: AER at 0x100, VC, DSN, Power Budgeting, Secondary PCIe, L1SS, VSEC. [O] Kernel log: `BAR 0: no space for [mem size 0x1000000000000 64bit]` (`hw3/dmesg.txt`).

## 3 Outbound and inbound iATU

[O] Unrolled iATU at 0xF7300000, 0x200 bytes per region, OB at +0, IB at +0x100:
- Region OB0: enabled, type MEM, CPU base 0xDFFE0000..0xDFFEFFFF, target (PCIe address) 0xDFFE0000. This is the CP window. Identity mapping.
- Region OB1: enabled, type CFG0, base 0xDFFC0000..0xDFFCFFFF, target 0x01000000 (bus 1, device 0).
- Inbound region IB1: programmed but disabled, base 0xD8000000..0xDFFFFFFF, target 0x8_00100000.
- Regions 2 to 7 hold reset values.

[O] The `atu.txt` snapshots (`st_base_S`, `st_s1_menu`, `st_s2_play`, `hung/st_s9_hung`, `a6700-cp-access-20261213/atu.txt`) all show OB0 at its identity target. [O] `atuwin` (artifacts/a6700-wifi-shell/atuwin.c, read as described in AP_FINDINGS 12.3) restores the OB0 target after each block. [I] A transient retarget during a snapshot is therefore not visible in the saved files. The effect of transient retargeting is open (E6700018).

[O] DW register map used: DBI at the controller base (0xF7000000), iATU unrolled at 0xF7300000 (`DATA_INDEX` section 1).

## 4 CP endpoint 1556:1100 (config space, `cpcfg.bin`)

[O] Vendor 0x1556, device 0x1100 (bytes 0..3). Command 0x0406, status 0x0010 (capability list present). Capability pointer 0x34 = 0x40.

[O] Standard capability chain: PM at 0x40 (id 0x01), MSI at 0x50 (id 0x05), PCI Express at 0x70 (id 0x10), MSI-X at 0xB0 (id 0x11).

[O] Extended capabilities: AER 0x100, VC 0x148, DSN 0x178, Power Budgeting 0x188, Secondary PCIe 0x198 (id 0x19), LTR 0x1B8 (id 0x18), L1 PM Substates 0x1C0 (id 0x1E), Vendor-specific 0x1D0 (id 0x0B).

[O] PCIe capability at 0x70: LNKCAP (0x7C) = 0x00466C43 (max x4, Gen3); LNKCTL (0x80) = 0x0143; LNKSTA (0x82) = 0x1041 (x4, 2.5 GT/s at read time). The LTSSM exists.

[O] BARs: BAR0, BAR1, BAR3 to BAR5 = 0. BAR2 = 0x00000004, a 64-bit memory BAR (BAR2 with BAR3 as its upper half). The base is not assigned in this read and the size was not probed. Linux shows the BAR at config 0x18 as 64-bit with `[mem 0x0-0xfffffffff]` and base 0 (`hw3/dmesg.txt`) [I] not assigned by Linux. Expansion ROM at 0x30.

[O-neg] No other memory BAR is present. [I] BAR2 is the CP DRAM window seen from the AP.

[U] The actual size and base of BAR2. Reading it requires a BAR write, which was not done (not done here, and no BAR write is part of this record).

## 5 Address identity and the CP DRAM window

[O] CP DRAM reads through the endpoint iATU return CP addresses unchanged: the PCIe address equals the CP address. Evidence: the 64 MiB PCIe fetches `cp_pcie_0_64M.bin`, `cp_pcie_20000000.bin` and `cp_pcie_64M_256M.bin` (about 160 MiB in total) match `cp_ram_va0_1GiB.bin` page for page (16384/16384, 16384/16384, 39264/39264 pages). The 512-sample scan of 0..512 MiB matches the dump in 501 of 512 samples; 11 differ, consistent with live change (CP_FINDINGS 28).

[O] 1 GiB aliasing: `scan_512M_1536M.txt` (PCIe 0x20000000..0x3FFFFFFF) and `scan_1536M_3392M.txt` (PCIe 0x60000000..) agree in 63 of 64 sampled 64-byte blocks at a 1 GiB offset. So PCIe 0x60000000 mirrors 0x20000000 for these samples. [I] A real 2 GiB decoder that wraps, or a 1 GiB device. Not resolved.

[O] The AP reads the endpoint through the iATU-owned config window 0xDFFC0000 (OB1, `ctrl2 = 0x80000000`). The inbound region from the AP side maps base 0xD8000000 to target 0x8_00100000 (disabled). [U] whether any AP-programmable eDMA or iATU path reaches arbitrary CP AXI (MMIO) addresses (0xF1xxxxxx to 0xF7xxxxxx). Only the DRAM windows were read.

## 6 Errors in the read scripts (offset bug)

[O] `artifacts/a6700-wifi-shell/cpfetch.sh` and `cpread.py` compute PCIe address = CP VA + 0x108000. The notes cite the line as 6 in `CP_DOC_CONTRADICTIONS.md` and as 7 in `AP_FINDINGS.md` and `DATA_INDEX.md`; the two notes disagree on the line number, so the line is not cited here. [O] The +0x108000 is the cpapp-b.bin file-to-VA offset (link base 0x108000), not a PCIe offset. Files fetched by `cpfetch.sh` or read by `cpread.py` carry the wrong offset; the 64 KiB blocks `ftp/cpblk_*.bin` are named by PCIe address already and need no rename. [O] Of 7 fetched blocks inside the dump, 4 match at address == file name and 3 differ in 2 to 5 pages (live change, not resolved).

[A] Correct form for the OB0 window: `pcie = va` (identity). This record does not edit the scripts; that is a follow-up.

## 7 Relation to the emulator

[O] The emulator's endpoint (`pcie-ep=on`, `qemu.a6700-pcie-ep`) was modelled with "no BAR" (summary text, see the correction in `docs/map/sources/qemu-a6700.toml`). The real endpoint has one 64-bit memory BAR at BAR2/BAR3, unassigned at read time.

[O] Real standard caps are PM 0x40, MSI 0x50, PCIe 0x70, MSI-X 0xB0. The default model's earlier values (LNKCAP 0x00100011 default, 0x00100013 with `pcie-link-gen3`; LNKSTA 0x2011 at L0) describe x1 and x2 link widths, not the real x4 (LNKSTA 0x1041, LNKCAP 0x00466C43) [O vs model text in `docs/a6700-cp/FINDINGS.md`; that file is outside this record's scope].

## 8 Open items

- [U] BAR2 base and size.
- [U] Whether CP MMIO is reachable from the AP through any iATU or eDMA path.
- [U] Whether DRAM above 1 GiB (0x40000000..0x7FFFFFFF) is real.
- [I] The +0x108000 script offset makes earlier blocks in `ftp/` mis-addressed for the 3 differing blocks; re-fetch with the corrected mapping before using them as a comparison.
