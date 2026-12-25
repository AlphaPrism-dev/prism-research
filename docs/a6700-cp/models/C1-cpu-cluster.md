# C1 CPU cluster, 4 cores

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Row text moved here unchanged on 2026-12-15 (plan S); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Block: CPU cluster, 4 cores.
- Base / IRQ (as recorded): `tmon_cpu=0x0F`.
- Clocks, resets and nets: not recorded in the old row; [U] until a stop names them.

## Status and options

- Status (as recorded): **model** (Cortex-A15 AArch32 by choice; secondary release via the loader mailbox + `sev`)
- Options (`=off` controls; opt-in; names checked against a6700_options.json): `cp-cores=4`, `cp-rr-slice-ns` [param]
- Plan V (default on, `=off` restores QEMU's TLB behaviour): `cp-tlb-retention` [model]. Applies to the CP cores that run AArch64 walks (`cp-loader-exec=on`); the AArch32 default path has no retained walks.

## Sources audited

- CP MINI loader (scratch disassembly, decoded 2026-12-15): the switch to the 64 GiB map at 0xFE0A8040 (TTBR0_EL3 0xFE200000, TCR T0SZ 28); the last accesses before the jump are `str wzr` to 0xB_FE0B0000 (0xFE0A7784, 0xFE0A6E48, 0xFE0A7560); then dsb at 0xFE0A6E68, `dc isw` all levels at 0xFE0A50A8 (dsb, isb; no TLB maintenance), sev, `br 0xFE049000`. [O] for the instructions; the scratch disassembly is not a record.
- CP 2nd loader entry: every core writes SCTLR_EL3 = 0 (0xFE049090), TTBR0_EL3 0xFE202000, TCR_EL3 0x122520 (T0SZ 32); core Aff0 0 builds the tables and enables the MMU (0xFE049208); its step "PCIe 1st" (0xFE052B70) copies 0xC0 bytes from 0xB_FE0B0400 (constant, 0xFE058360), the same 2 MiB block as the MINI loader's last access; the switch to T0SZ 28 (0xFE05AEC8) happens in the next step, Wake DDR. [O]. Neither loader contains a TLBI instruction [O].
- Emulator without retention (plan V.1 baseline, run z-fail): ESR 0x96000004 (level-0 translation fault) at ELR 0xFE04BFA4, fatal -0x133; core roles and MPIDRs match the designed path [O].
- Arm ARM: changing TCR/TTBR, or SCTLR.M, without TLB maintenance makes earlier cached translations CONSTRAINED UNPREDICTABLE in use; the Cortex-A53 does not invalidate its TLBs on these register writes [W, Arm ARM / A53 TRM as cited in plan V]. [I] On the real CP the MINI loader's entry for the 0xB_FE0xxxxx block is still in the TLB and serves PCIe 1st.

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Per-CPU retained translations, separate from the softmmu TLB; survive SCTLR/TTBR/TCR writes and QEMU's softmmu flushes | CP MINI loader 0xFE0A7784, 2nd loader 0xFE052B70 | CP loaders (PCIe 1st) | partial | [I] |
| Allocation: successful AArch64 VMSAv8 single-stage walk with the MMU on; the entry keeps descriptor-level values (PA, leaf size, AP, XN/PXN, nG, AF, SH, resolved MAIR byte, regime, security space) | plan V.1.2 | every CP core (cp-loader-exec=on) | partial | [I] |
| MMU-off accesses allocate nothing | plan V.1.2 | CP loader before the MMU enable | yes | [I] |
| Lookup before the table walk; permissions (PAN, EL, access type) computed at each use from the stored fields; PAN and non-PAN MMU indexes share one entry | reviewer round 1, note 2 | every fill | yes | [I] |
| TLBI invalidation by regime, VA and ASID (nG only for ASID scope); IS and OS variants and force-broadcast reach every enabled CP core; non-IS only the issuing core | reviewer round 1, note 1 | CP TLBI in the loaders and kernels | partial | [A] for the global-entry rule of ASIDE1 |
| vCPU reset clears the retained table (CP_RESET hold and release included) | reviewer round 1, note 1 | cp-reset-hold path | yes | [I] |
| Divergence diagnostic: first use of an entry logs a fault or a changed PA, attribute set or permission set of the current tables; side-effect-free walk (no allocation, no fault, no AF/dirty update, no softmmu change); the entry still wins | reviewer round 1 note 3, round 2 | diagnostic only | yes | [I] |
| AT and debug accesses neither allocate nor consult retained entries | reviewer round 1, note 1 | gdbstub, AT | yes | [A] |
| Eviction (real A53 main TLB 512 entries and micro-TLBs): not modelled, unbounded table | plan V.1.2 | - | no | [A] |
| Stage 2, two-stage walks, PIE, FEAT_LPA2, GCS, RME granule checks, AArch32 walks: not retained | plan V (scope) | - | no | [A] |
| AP cores (sony-a6700): no retention, option absent | plan V | sony-a6700 | no | [U] |

## Code

- hw/arm/sony-a6700-cp.c (CP machine); function names not recorded in the old row (file level). Plan V: `cp-tlb-retention` option, file-scope `cp_tlb_retention`, enabled per core after `qdev_realize`; boundary JSON member `tlb_retention_peak` while the option is on.
- emulators/qemu-a6700/patch_cp_tlb_retention.py (run by install_machine.sh, 11.1 trees only): target/arm/ptw.c (retained table, lookup, allocation, diagnostic, vmstate subsection `cpu/a6700-tlbret`), target/arm/tcg/tlb-insns.c (one hook per TLBI helper; do_rvae_write takes ri), target/arm/internals.h, target/arm/cpu.c (reset), target/arm/machine.c (subsection).

## Open

- MIDR never read [U]
- Plan V (CP TLB retention): eviction and micro-TLBs [A]; the ASIDE1 rule for global entries [A]; the real A53 behaviour for the CP_RESET path [I] until the run replays it; AArch32 walks not retained (default cp-loader-exec=off path) [A].

## Records

- E9231, E9432, E6700014
- Plan V (CP TLB retention): record citation pending (coordinator, after the QEMU run and the before/after replay of the CP regression heads).
