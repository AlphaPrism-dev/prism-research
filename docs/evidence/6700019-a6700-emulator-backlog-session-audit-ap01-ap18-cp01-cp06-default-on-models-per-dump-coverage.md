# E6700019 - ILCE-6700 emulator backlog session audit: AP-01..AP-18 and CP-01..CP-06 disposition against the 2026-12-13 camera dumps, default-on models with =off controls, paired regression receipts, and the dump-by-dump coverage table

**Date:** 2026-12-13 (session) · **Round:** E6700019 · **Type:** session audit (offline analysis plus host-side emulator runs; no write to the camera, no camera access of any kind).

Labels: [O] observed in a raw dump or firmware file (path given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: `artifacts/a6700-boot/analysis/notes/wifi-shell-20261213/` (`EMULATOR_BACKLOG.md`, `hwmap_live.md`, `CP_FINDINGS.md`, `AP_FINDINGS.md`, `cp_mmu_live.md`, `cp_mmu_contexts.md`, `cp_live_dynamics.md`, `cp_cmd_channel.md`, `DATA_INDEX.md`), `docs/a6700-cp/FINDINGS.md` (live section), `docs/a6700-cp/NEXT_SESSION.md` (handoff points), `docs/a6700-cp/AP09-SCOPING-2026-12-13.md` (commit `4032a6e37`).

## 1 Scope and method

The session worked `EMULATOR_BACKLOG.md` (24 items, P0-P3, Top-10 order) with the 2026-12-13 dumps as the sole evidence base. Rules applied throughout:

- Every new or extended hardware model is **default ON with an `=off` control** (AGENTS section 10; E9605 owner decision 2026-12-08).
- **Paired regression**: a default-on run and its `=off` control against the canonical head. The canonical `defon-r1` head is icount 145,058,138 (guest 595,720,400 ns, pc `0xffffff80082f4ad4`); after AP-02 the default-on head is 145,053,219 (guest 595,710,400 ns) and `=off` reproduces 145,058,138. A head change on default-on is a signal, not a failure, provided `=off` reproduces the canonical value.
- **Deep probe** (30 s guest budget) as effect proof where the 60 s boot head is unchanged; CP runs use `--budget 10` and `--budget 30` with the `--cp-legacy-windows` control.
- **Layout neutrality** (E9771/F-206): no struct field or qdev property that changes saved-state-derived output for pinned rungs; new default-on options are re-pinned with `A6700_REBIND_QEMU` where a rung loads.
- No silent zero/success fakes; fail-closed on undecoded words; evidence labels kept apart.
- `artifacts/` and the dumps are read-only inputs; foreign WIP in the prism-research tree was left untouched; commits used explicit paths only.

## 2 Binary and commit identities

| Identity | Value |
|---|---|
| QBIN (defon build tree) | `artifacts/toolchains/qemu-a6700-build/defon/qemu-11.1.4/build/qemu-system-aarch64`, sha256 `cec53c322c5950dfab92cbb1a71d5e2d14ab28121531861be9e2653a87161235` |
| emulators commits (main, oldest to newest) | `85651cb` (phase 2 + panel camera WIP + AGENTS size cap), `7a0d7cf` (AP-03/AP-04), `3481dd0` + `1ff261f` (AP-02 + table fixup), `f6156ed` (AP-01), `978c7a5` (AP-05), `6e456a7` (AP-07 + AP-01 fixup), `941ecf6` (AP-08), `44c921a` (AP-06), `656bf38` (AP-10), `05662c8` (CP-02/CP-03), `7ebdc92` (AP-15/AP-18) |
| prism-research commits | `4032a6e37` (AP-09 scoping record), `b4bbae7c2` (pin-test classification), this record + the runner control flag + the pin-test CP/AP additions |
| Options manifest | `a6700_options.json` regenerated after each model change: sony-a6700 133 -> 140, sony-a6700-cp 92 -> 94, sony-a6700-darwin 4 |

## 3 Per-item disposition

Status key: **modeled** (default-on model committed with regression receipt), **decided** (checked against the dumps, no code change needed, decision recorded), **scoped** (evidence extracted and plan written, model pending), **[U]** (unknown; missing fact and cheapest unlock given).

| Item | Status | Option(s) | Commit | Regression receipt |
|---|---|---|---|---|
| AP-01 PCIe IATU unrolled + DBI | modeled | `pcie-iatu-unrolled` (DEFON2 bit 39) | `f6156ed` (+fixup `6e456a7`) | head 145,053,219 ON=OFF; deep 30 s ON 14,180,906,613 vs OFF 14,141,999,230 |
| AP-02 SCU seed + 2 KiB window | modeled | `scu-seed`, `scu-size-2k` | `3481dd0` (+fixup `1ff261f`) | head moves to 145,053,219 ON (signal: guest reads the live words); OFF stays canonical 145,058,138; deep ON 14,141,999,230 vs OFF 14,138,811,985 |
| AP-03 GPIO absent-port fault | modeled | `gpio-absent-fault` (DEFON2 bit 38, drops with `gpio-model=off`) | `7a0d7cf` | head 145,058,138 ON=OFF (canonical, identical pc) |
| AP-04 PL330 abort lines | modeled | `pl330-abort-line` (dedicated SPI 0x70/0x91 = INTID 144/177) | `7a0d7cf` | head 145,058,138 ON=OFF |
| AP-05 GIC live targets | modeled | `gic-live-targets` (DEFON2 bit 42) | `978c7a5` | head 145,053,219 ON=OFF; deep ON 14,167,789,584 vs OFF 14,180,906,613 (OFF bit-identical to pre-AP-05) |
| AP-06 default_cpus 1 -> 4 | modeled | machine default; `-smp` stays the control | `44c921a` | bare run (no `-smp`) `Brought up 4 CPUs` at guest 0.595643 = canonical; `-smp 1` control boots 1 CPU |
| AP-07 RC caps live | modeled | `pcie-rc-caps-live` (DEFON2 bit 40) | `6e456a7` | head 145,053,219 ON=OFF; deep ON = caps-off 14,170,448,033 (guest does not branch yet at 30 s; fidelity-first), both-off 14,172,475,388 |
| AP-08 EP caps live | modeled | `pcie-ep-caps-live` (DEFON2 bit 41) | `941ecf6` | head 145,053,219; deep ON 14,181,429,802 vs OFF 14,170,448,033 (+10.98 M, guest walks the new chain); EP trains L0 |
| AP-09 DesignWare I2C | scoped | planned `i2c-designware` (DEFON2 bit 43) | scoping `4032a6e37` (prism-research) | n/a; see section 5 |
| AP-10 default RAM 512 MiB -> 4 GiB | modeled | machine default; `-m` stays the control | `656bf38` | bare run (no `-smp`/`-m`): `Memory: 217500K/4194304K available` + `Brought up 4 CPUs` at 0.595643; pre-change 512 MiB control `233136K/524288K`; runner head unchanged |
| AP-11 watchdog | decided | none (catch-all kept) | this record | [O-neg]: INTID 230 absent from the live GICD ISENABLER set and the reset word `0xF13883A0` reads `0x00000000` in `mmio_scu_f1388000.bin` -> not armed at dump time; backlog rule "only if armed" says keep the catch-all |
| AP-12 SDHCI mmc1/mmc2 + vendor block | [U] deferred | - | - | see section 5 |
| AP-13 GPIO seed + edge config | scoped | planned seeding + ICFGR marking | this record | data extracted (appendix 5a: 15 ports; appendix 3a: ICFGR edge list); see section 5 |
| AP-14 GIC num-irq 480 -> 288 | [U] | - | - | see section 5 |
| AP-15 PCIe PHY window size | modeled | `pcie-phy-size-256k` | `7ebdc92` | head 145,053,219 ON=OFF (inert by design: no driver touches the window today; no deep probe needed) |
| AP-16 SPI1-4 / SIO1-2 / memory stick | [U] deferred | - | - | see section 5 |
| AP-17 unverified blocks (ADC/GPE1/SYSV/INTID 69) | [U] | - | - | see section 5 |
| AP-18 stale comments | done | comment-only | `7ebdc92` | hwtimer comment fixed (default on since E9605); the G21/G24 fixes live in `hwmap_live.md` under `artifacts/` (read-only) and are recorded here instead |
| CP-01 CP DRAM window | decided (closed earlier) | `cp-dram-window` (default on since `f11f572`, E9605) | - | re-assessed against the 2026-12-13 MMU evidence: consistent ([0x10000000, 0x80000000) RAM at overlap -1, `cp.memcfg2` keeps attributes, above 0x80000000 fail-closed) |
| CP-02 live CP MMU windows | modeled | `cp-live-windows` | `05662c8` | CP runs ON=OFF identical: budget 10 s icount 5,000,000,000 pc `0x5fb460`; budget 30 s icount 15,000,000,000 pc `0x5fb458`; no UNMAPPED stop (firmware does not touch 0xC0000000..0xD3FFFFFF in-window) |
| CP-03 memcfg4 Device | modeled | `cp-memcfg4-device` | `05662c8` | same receipt as CP-02 (0xD4000000..0xDFFFFFFF log-only instead of [A] RAM; firmware makes no read today) |
| CP-04 NC windows | deferred | - | - | P3, "no impact until firmware touches"; the 0xFE000000..0xFFFFFFFF NC window overlaps the bootrom (0xFFFF0000), the loader windows and the DMAC - mapping needs that interaction solved first |
| CP-05 Adam path | no action (per backlog) | - | - | backlog: "none now ... do not default-on the stub" (a real Adam device model needs cp-ospi-model/cp-ospi-flash/cp-dma330) |
| CP-06 frame/producer state | no action (per backlog) | - | - | backlog: "none in this backlog. Revisit after AP-01 and AP-07 give a live AP-CP link" - AP-01/AP-07 are now modeled; the revisit is a future session |

## 4 Frontier item resolutions (NEXT_SESSION.md handoff points)

1. **CP stamp/FIFO producer stop between snapshots s2 and s9** - honest [U] record already exists and is current: E6700018 (incident record; cause [U], onset bracketed between s2 at AP uptime 8399.8 s and s9 at 8521.5 s; AP external aborts at 7948-7954 s align only [I]). The producer path is decoded as far as the dumps allow: enqueue `0x662A0A` (0x90 B slots, tail=(tail+1)%20, count>0x13 -> 0x189520), only caller `0x181250` inside func `0x1811F8`, message built through helpers `0x65E6A6`/`0x6679B8`/`0x6679B0`; the trigger and the stamp field writers (`0x010AF9D4`, `0x010B1B90`) stay [U] (`CP_FINDINGS.md` item 112). The 2026-12-13 cp-access dumps are the session that produced E6700018; they do not advance the cause further.
2. **CP DRAM extent above 1 GiB** - resolved into a model: `cp-dram-window` (CP-01, default on) backs [0x10000000, 0x80000000) from window table row 1 [O] (E9358: image VA 0xCD0980, src 0x8_00000000, dst 0, len 0x80000000) plus `cp_mmu_contexts.md` section 5's 2 GiB DRAM window [I, medium]; CP-02 adds the 0xC0000000..0xD3FFFFFF live spans. Whether physical DRAM exists above 1 GiB stays [U] - unanswerable offline (no camera access); the emulator's VA-range mapping does not depend on it.
3. **Endpoint BAR2/link values vs model** - resolved by AP-07 (`6e456a7`) + AP-08 (`941ecf6`), both default on: the EP cap chain is now the live one from `cpcfg.bin` (PM 0x40 -> MSI 0x50 -> PCIe 0x70 -> MSI-X 0xB0, LNKCAP `0x00466C43` 8 GT/s x4, LNKSTA `0x1041` x4 2.5 GT/s, BAR2/BAR3 one 64-bit BAR with base unassigned `0x00000004`, class 0x100000). FINDINGS' "[U] until the model changes" condition is satisfied; the live words were re-verified from the dump this session (`+0x18=0x00000004`, `+0x74=0x00C08FE1`, `+0x7C=0x00466C43`, `+0x80=0x10410143`, `+0xB0=0x00200011`).
4. **GICD/SCU/PCIe IATU+DBI register contracts** - modeled: AP-05 (`978c7a5`, live ITARGETSR targets), AP-02 (`3481dd0`, 91 live SCU words + 2 KiB window), AP-01 (`f6156ed`, DBI +0x900..0xFFF live reads + 26 unrolled iATU words), all default on with `=off` controls.

## 5 [U] records with the cheapest unlock

- **AP-09 (DesignWare I2C, the last Top-10 item).** Scoping complete (`AP09-SCOPING-2026-12-13.md`, `4032a6e37`): DTB facts (i2c0 `0xF1012000` +0x1000, i2c1 `0xF1013000`, `snps,designware-i2c`, 400 kHz), the guest's `Unknown Synopsys component type: 0x00000000` for both blocks, the INTID discrepancy (DT SPI 216/217 + 16 -> guest requests 232/233; live camera IRQ dirs show 248/249 with 248 at 326 interrupts - a DT revision difference [O]), and the driver register offsets extracted from `vmlinux-kallsyms.elf` (`i2c_dw_read_comp_param`, `i2c_dw_isr`, `i2c_dw_init`, `i2c_dw_probe`, `i2c_dw_xfer`; init reads 0xFC/0xF4/0xF8/0x00/0x7C, writes 0x14/0x18/0x1C/0x20/0x7C/0x3C/0x00/0xAC/0xB0/0x24/0x28; xfer reads 0x70/0x00/0x9C/0x40/0x6C, writes 0x00/0x04/0x6C; isr reads 0x6C then 0x34/0x2C/0x30 (+write 0x30 clear), 0x68/0x64/0x60/0x5C). The offsets do not match the classic DW_8 layout - this component version needs the Synopsys DWC I2C databook. **Missing facts:** (1) the component-type value the probe accepts (the `0xF4` check around the `Unknown Synopsys component type` xref), (2) the data-FIFO/command write path and IC_DATA_CMD semantics for this version, (3) which INTID pair to wire (232/233 for emulator-internal consistency vs 248/249 live). **Cheapest unlock:** Ghidra decompile of the probe check in `vmlinux-kallsyms.elf` + the DWC I2C databook for the component version. Risk M / Effort M - deliberately not modelled hastily.
- **AP-11 (watchdog).** Decided, not [U]: [O-neg] INTID 230 absent from the live GICD enabled set and reset word `0xF13883A0` = 0 -> not armed at dump time; catch-all kept per the backlog rule. Whether a later boot stage arms it is [U]; unlock: a GICD ISENABLER read at a later boot point (next camera session) or `wdt` driver analysis.
- **AP-12 (SDHCI mmc1/mmc2, vendor block).** [U] deferred: the Wi-Fi/SDIO device contract is undecided (`bcmdhd`, `wlanIrq` [I]; mmc2 INTID 210 carries 3,728,913 live interrupts). Backlog: "add mmc2 ... only after the Wi-Fi path is decided"; out of scope for a UI boot. Unlock: the Wi-Fi path decision / bcmdhd driver analysis; window sizes (0x2000) and the vendor block as storage are already specified in the backlog.
- **AP-13 (GPIO seed + edge config).** Scoped, model pending. Data extracted: appendix 5a gives DIR/RDATA/IEN/PORT/WDATA for the 15 live ports (0-8, 10-13, 17, 18; ports 9/14/15/16 SIGBUS live - already modeled as `gpio-absent-fault`), port 17 RDATA `0x007EA76E`; appendix 3a gives the ICFGR edge SPIs (69-71, 88-92, 94, 96-111, 199, 201, 218-219; all others level). Remaining steps: (1) seed the port state from the table at init, (2) decide the GIC ICFGR question - the live edge config may be what the guest's own GIC driver writes from the DT at boot, in which case pre-seeding is redundant (needs a check of the emulator GPIO lines vs the guest DT edge properties), (3) verify INTID 69 (the backlog says "after a check": the model drives it level, live says edge), (4) paired regression - seeding changes guest-visible boot state, so a head move is expected and `=off` must reproduce the canonical head. P2; deferred on session budget, not on evidence.
- **AP-14 (GIC num-irq 480 -> 288).** [U]: `num-irq` is a qdev property whose change alters the GIC saved-state size - pinned rungs refuse (E9771). The backlog says "only do it with the snapshot-compat decision". Unlock: owner decision on snapshot compatibility + re-pin the rungs with `A6700_REBIND_QEMU`. The live TYPER is `0x0000FC68` (288 INTIDs, 4 CPUs); the highest live INTID used is 264, so `A6700_NUM_SPI 256` is safe wiring-wise.
- **AP-16 (SPI1-4 PL022, SIO1/2, memory stick).** [U] deferred: P3, "none expected on the UI boot; SPI devices return zero data otherwise". Bases/INTIDs are specified in the backlog (SPI1-4 `0xF1018000..0xF101B000` INTIDs 226-229, SIO `0xF1006000`/`0xF1007000` INTIDs 262/263, MS `0xF10D1000` INTID 220; PL022 exists in QEMU). Unlock: model when an SPI/SIO path matters.
- **AP-17 (unverified blocks).** [U]: no capture exists of `0xF1040000` (ADC), `0xF3190000` (GPE1) or `0xF3402000` (SYSV); `im.elf` maps 0xF3400000 len 0x1000, which does not include 0xF3402000. INTID 264 (ADC) has 724,780 live interrupts, so the ADC line is real [O]. Blocked by the host-only constraint (no camera access). Unlock: register capture of those blocks in the next camera session.
- **s2/s9 producer stop.** See section 4 item 1: [U] (E6700018); cheapest unlock = caller xref of func `0x1811F8` in `cpapp-b.bin` to name the trigger, then match the stamp words against the snapshot series; the AP-abort alignment hypothesis needs a live re-run (blocked).
- **CP DRAM physical extent above 1 GiB.** [U]: unanswerable offline; the model's VA-range mapping (section 4 item 2) does not depend on it. Unlock: a CP DRAM size probe from the live CP (next camera session).

## 6 Dump-by-dump coverage table (2026-12-13)

| Dump / input | Analyzed in | Decided for the emulator | Landed in |
|---|---|---|---|
| `artifacts/a6700-boot/` (DTB `cxd90057.dtb`, `vmlinux-kallsyms.elf`, `cp-fw/`, kernel cmdline) | AP09 scoping; backlog | DTB i2c facts, driver offsets, `wdt.timeout=500 wdt.mode=1`, memrsv cmdline | AP-09 scoping record; AP-06/AP-10 (memrsv via kemco override); AP-11 decision |
| `analysis/notes/wifi-shell-20261213/EMULATOR_BACKLOG.md` | - | the 24-item backlog itself, Top-10 order | this audit, sections 3-5 |
| `hwmap_live.md` + `hw3/irq_dirs.txt` + `hwinv2/devices.txt` | AP-05/AP-13 scoping | GICD ITARGETSR/ISENABLER/ICFGR tables, INTID 230/248-249 facts, udm_gpio 15-port table, device list | AP-05 (`978c7a5`), AP-11 decision, AP-13 scoping, AP-09 INTID discrepancy |
| `mmio_scu_f1388000.bin` (8 KiB SCU readback) | AP-02 | 91 live non-zero SCU words; reset word `0xF13883A0` = 0 | AP-02 (`3481dd0`), AP-11 decision |
| `mmio_gicd_f13a1000.bin` | AP-05 | TYPER `0x0000FC68`, IIDR `0x0200143B`, 95 enabled INTIDs, ITARGETSR CPU masks | AP-05 (`978c7a5`), AP-14 [U] |
| `dumps/a6700-ram-20261213/ftp/cpcfg.bin` (4096 B EP config) | AP-07/AP-08; frontier 3 | EP cap chain, BAR2 64-bit unassigned, LNKCAP/LNKSTA, DevCap | AP-08 (`941ecf6`), frontier item 3 resolved |
| DBI dump (backlog appendix 4a/4b) | AP-01/AP-07 | DBI +0x900..0xFFF reads, RC cap chain words, 26 unrolled iATU words | AP-01 (`f6156ed`), AP-07 (`6e456a7`) |
| `dumps/a6700-cp-access-20261213/` (cpdump logs, cpmem, win.txt, scans, atu.txt, pci_tty.txt, wshd_session.jsonl) | E6700014/E6700018; `cp_mmu_live.md`, `cp_live_dynamics.md` | CP MMU live table (CP-02/03/04 evidence), stamp freeze s2-s9, CP DRAM extent, producer decode | CP-02/CP-03 (`05662c8`), CP-04 deferred, E6700018 [U], frontier items 1-2 |
| `dumps/a6700-wifi-shell-20261213{,-2,-3,-3-client,-4,-5,-normal}/` | E6700012; `AP_FINDINGS.md`, `hwmap_live.md` | AP live hardware map (UDM, GIC, clocks, SCU, GPIO), input path producers | AP-02/AP-05/AP-11/AP-13 evidence base |
| `dumps/a6700-nflasha23-20261213/`, `dumps/a6700-flash-gaps-20261213/` | `CP_FINDINGS.md` (OSPI/NOR context) | NOR flash facts around the CP boot path | no model change this session; CP-05 stays no-action per backlog |
| `firmware/a6700-2.00/` (kernel, `cxd90057.dts`, cpapp-b.bin) | AP-09 scoping; E6700014 | firmware DTS agrees with the DTB (i2c0 at line 205); CP image window table | AP-09 cross-check; CP-01 window-table evidence [O] |

## 7 Property check and test status

`strings $QBIN` (sha256 `cec53c32...`) - each property present exactly once: `gpio-absent-fault`, `pl330-abort-line`, `scu-seed`, `scu-size-2k`, `pcie-iatu-unrolled`, `gic-live-targets`, `pcie-rc-caps-live`, `pcie-ep-caps-live`, `pcie-phy-size-256k`, `cp-live-windows`, `cp-memcfg4-device`.

Tests: emulators `python3 -m unittest discover -s tests` -> `OK (skipped=3)` after every commit. prism-research narrow modules: `tests.test_a6700_default_on` OK (AP_HW_ON +5 this session: scu-seed, scu-size-2k, pl330-abort-line, gic-live-targets, pcie-phy-size-256k; CP_HW_ON +2: cp-live-windows, cp-memcfg4-device), `tests.test_a6700_run_owner_defaults`, `tests.test_a6700_wifi_shell`, `tests.test_a6700_gate_run_proctree` OK.

## 8 Run receipts (this session's final pair)

All runs observer-free (no gdbstub, no monitor), fresh run dirs, `QBIN` = the defon binary above; `summary.json` in each run dir holds the full command.

- CP-02/CP-03: `venv/bin/python -m tools.research.a6700_cp_run cp02-{on,off} --budget 10 --max-wall 150` (off adds `--cp-legacy-windows`) -> both verdict `budget`, guest 10,000,000,000 ns, icount 5,000,000,000, pc `0x00000000005fb460`, no UNMAPPED stop. Deep: `--budget 30` -> both icount 15,000,000,000, pc `0x00000000005fb458`.
- AP-15/AP-18: `venv/bin/python -m tools.research.a6700_run --budget 60 --stop-on-uart 'Brought up 4 CPUs' --cold '<reason>' --max-wall 300 ap15-{on,off}` (off adds `--machine-opts pcie-phy-size-256k=off`) -> both verdict `reached`, guest 595,710,400 ns, icount 145,053,219, pc `0xffffff80082f4ad4`, uart t=0.595643.
- Runner control flag added this session: `a6700_cp_run --cp-legacy-windows` (passes `cp-live-windows=off,cp-memcfg4-device=off`). Note: the CP runner resolves QBIN through the same default chain as the AP runner (`a6700_run._qemu_binary`); without the `QBIN` env override it picked the stale shared `det-b69f3fc7` binary, which refused the new properties (`Property 'sony-a6700-cp-machine.cp-live-windows' not found`); that run was discarded and every run in this record used `QBIN=<defon binary>`.

## 9 Remaining open items (exact status)

Modeled default-on with receipts: AP-01..AP-08, AP-10, AP-15, AP-18 (comment), CP-02, CP-03. Decided without code: AP-11, CP-01. No action per backlog: CP-05, CP-06. Scoped, model pending: AP-09 (section 5), AP-13 (section 5). [U] with unlock: AP-12, AP-14, AP-16, AP-17, s2/s9 producer trigger, CP DRAM physical extent. Deferred with reason: CP-04 (bootrom/loader/DMAC interaction), AP-12 (Wi-Fi decision). The backlog's Top-10 order is complete except AP-09, which is scoped with its missing facts and cheapest unlock recorded; the cross-repo PRs (emulators first, then prism-research citing `7ebdc92`/`05662c8`) carry the code.
