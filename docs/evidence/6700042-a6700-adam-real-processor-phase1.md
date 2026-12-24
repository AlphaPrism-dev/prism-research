# E6700042 - ILCE-6700 Adam as a real processor, phase 1: OSPI slave, two cortex-a7 cores, boot release (plan AI)

**Date:** 2026-12-16 (session) · **Round:** E6700042 · **Type:** owner decision, device models (default on with `=off` controls), and an evidence record for the next stop. Follows E6700041. Emulators commit `590e96d` (`cp-ospi-model` STIG and chip-select dispatch, `adam`, `cp-dma330` default on; file-scope statics, no new struct field, no new qdev property). Build `BUILD_ID=fa6c866e1e38-62766aff`. **Acceptance pending:** no power-on or CP run was made for this change; only the build and the unit suites were run.

Labels: [O] observed in a log, a run summary, bytes or decoded code (source given), [O-neg] searched and absent, [I] inferred, [A] assumed, [U] unknown, [W] upstream lead (not a6700 evidence).

## 1 Owner decision (2026-12-16) [O]

- Adam is modelled as a real processor: its own loader and app run on emulated ARMv7-A cores. Only INTROM is replaced by its CP-visible hardware behaviour, because no INTROM dump exists (E9423 section 3, scoping notes).
- Phase 1 is this record: the CP gets through the OSPI hardware init and G2..G7, and Adam starts its loader. Phase 2 (peripherals, DDR, GIC and timer, G8 and later) is a separate plan.
- The AD4 "never as a model" note is reversed: DDR and the PHY become a model in phase 2.

## 2 Architecture: Adam as a CPU cluster inside the CP process [O reasons, I design]

Adam is not a fourth QEMU process. Reasons:

1. **Synchronous accesses.** The CP reaches Adam synchronously: OSPI STIG reads, direct-window reads and writes, and DMA330 transfers into Adam memory. Across processes CP-initiated synchronous reads are not in any existing link (spi0 MEM is AP to CP; cp-link is asynchronous) [O, E6700028 link contracts]. A process split would need a new reverse link and lockstep changes in the launcher.
2. **One QEMU process supports it.** A second CPU cluster with its own address space is standard QEMU: `cpu-cluster` with a per-CPU `memory` link, as `hw/arm/xlnx-zynqmp.c` does for the A53 and R5 clusters [O, q11.1.4-ce78732dcadc tree].
3. **Memory is a region, not a message.** Adam SRAM is one host buffer that the Adam cores, the OSPI bridge (CP window 0xD4000000) and the pl330 (through the window) reach at the access instant, as on the board [I].
4. **Scheduling.** The parallel-time rounds (plan AF) and icount cover more CPUs. PT_MAX_CPUS is 8 and the machine enforces 4 CP cores + 2 Adam <= 8 [O patch_rr_parallel_time.py].

Cost: the CP snapshot gains the Adam sections (`cp-adam` blobs 0..2); saved rungs rebind once (section 8).

Implementation (emulators `590e96d`, `hw/arm/sony-a6700-cp.c`, line numbers at that commit):

- `cp_ospi_stored` 1114 and `cp_ospi_producer` 1108: plain storage for 0x00..0xFF except the producers.
- `cp_adam_unmapped` 1732 (catch-all, `adam: UNMAPPED <read|write> addr=0x.. size=N val=0x.. pc=0x..`, then the CP's stop semantics).
- `cp_adam_rp_read`/`cp_adam_rp_write` 1773 (Adam's register page view; a write covering 0x0101B004 sets the status flag).
- `cp_adam_release_work` 1797 (the boot release, section 4).
- `cp_adam_real_reg_write` 1806 (CP writes to the register page: boot request, entry, security words).
- `cp_adam_real_win_write` 1861 and `cp_adam_real_win_read` 1926 (the CP window bridge: write opcode 12/ED, bank, drive, SRAM, status gate), ops at 1953.
- `cp_adam_real_stig` 1966 (CS1 slave: RDSR 05/FA, RDID 9F/60 in the capture window, 72/65 config registers through the stub's `cp_adam_stig`).
- `cp_ospi_flash_start` 2013 (chip-select dispatch: CS1 decode 1 is Adam; any other chip select refuses; without cp-ospi-flash the stand-in decode refuses).
- `cp_adam_cpus_create` 5915 (cluster-id 1, two cortex-a7, `start-powered-off`, `mp-affinity` 0 and 1, `memory` link to the Adam address space).
- `cp_adam_real_reset` 5938 and `cp_adam_real_create` 5956 (Adam address space, window at priority 1, P8.4/P9.7 wiring, snapshot registration).
- Resolution at init (`cp_adam_model` 8770): adam needs cp-ospi-model and icount; cp-cores + 2 <= 8; excludes adam-stub and cp-ospi-nor. Defaulted and inert without its prerequisites; explicit refuses.
- Reset-hold loops (5595, 5619): CP cores only (`cluster_index == UNASSIGNED_CLUSTER_INDEX`).

## 3 Constraints found while implementing [O]

- **icount is required.** MTTCG claims one TCG context per vCPU, and the count is `smp.max_cpus` = cp-cores (4). The two Adam vCPUs need the single round-robin thread of `-icount` (`tcg-all.c`, `tcg.c` `g_assert(n < tcg_max_ctxs)`). The runners pass `-icount` unless `A6700_MTTCG=1` [O a6700_run.py 348-350].
- **arm_set_cpu_on is not used.** Its `arm_get_cpu_by_id` returns the first CPU whose `mp_affinity` equals the id. With the Adam MPIDR Aff0 0/1 (plan AI) it would resolve to CP cores 0/1 [O arm-powerctl.c]. The release is therefore a local work item (`cp_adam_release_work`, modelled on `arm_set_cpu_on_async_work`): cpu_reset gives AArch32 SVC with the MMU off [A].
- **gdb pid.** The Adam cluster has cluster-id 1 (pid 2); loose CP cores use the default process pid [O gdbstub.c 200-214].

## 4 Boot contract with labels

- **Security words** [O]: four CP 4-byte writes to Adam 0x0101B070/74/78/7C = `0xD6BE72CF`, `0x8D6EF302`, `0x5DD19753`, `0x609F1793`, at CP 0x0015411C (G6a, `0x628D7E`) [O E9423 G6a]. Checked exactly; a mismatch refuses.
- **Entry** [O]: CPU write Adam 0x0101B010 = 0x0FEC0000 at CP 0x00154132 (G6b, `0x628DCA`) [O E9423 G6b]. Boot 2 entry 0x0FE10000 is checked the same way.
- **Boot request value: 0, not 1.** Phase-1 plan text says "a write of 1". The evidence says 0: E9423 G7 "boot request: CPU write Adam 0x0101B000 = 0" (CP 0x0015417A, the middle of the three G7 sites) and G13 (0x00154408..0x00154458, boot 2); E9423 section 3 "must be 0, counts boots 1 and 2"; the E9428 adam-r8 run passed G7 under the stub's `v != 0` refusal [O]. The code therefore accepts exactly 0 (`cp_adam_real_reg_write`). This resolves the review pin on the trigger value.
- **Release** [A]: the first request (boots == 0) releases Adam CPU0 at 0x0FEC0000 in AArch32 SVC with the MMU off. Requests without the security words, with a wrong entry, or a third request refuse [O-neg for the non-existing cases].
- **CPU1** stays powered off until Adam's own code releases it [U, phase 2].
- **Status word** 0x0101B004 [O E9423 G11]: a CP read before Adam's code has written it refuses (0 would be the G11 success value). Writes are Adam's own [I].
- **P8.4 / P9.7 / P9.4** [O pins, A timing]: P8.4 rising starts `cp_adam_boot_req`; P9.7 (BOOT_RDY) rises after 1 ms [A]; P9.4 (BOOT_ERR) reads 1 from reset [O the CP requires 1].
- **OSPI slave on CS1** [O opcodes and extension bytes, A values]: 05/FA RDSR returns 0x00 (bits 7:2 clear, [O 0x1608A2]; WIP and WEL clear [A]); 9F/60 RDID returns 0x003A80C2 only inside capture delays 0x20..0x3F [A, E9428 cycle 6], 0 outside; 72/8D and 65/9A config registers at 0x100/0x200 with CRC-32 [O E9428]. Other opcodes or shapes refuse. Real RDSR bits and the real eye window are [U].
- **Bridge** [O, E9423 section 4.2]: CP 0xD4000000..0xDBFFFFFF maps to Adam memory through `cp_adam_xlate` and the bank register 0x01010800 (values 0, 0x101, 0x202, 0x303). Writes need the write opcode 0x12. SRAM 0x0FE00000 (2 MiB [I]) is the only target in phase 1: DDR (0x10000000..) and the NB archive (0x17800000) refuse on both sides. The drive register 0x01010C50 keeps its value (< 1<<22 [O]).
- **Adam catch-all** [O mechanism, A stop]: any unmapped Adam access prints the `adam: UNMAPPED` line and stops like the CP's catch-all (exit 2, or the runctl refusal).
- **Adam address space** [A]: SRAM 0x0FE00000 2 MiB; everything else is the catch-all. GIC and timer bases [U]: no GIC is connected in phase 1.

## 5 CP code points that feed the contract [O]

- The OSPI controller at 0xF1054000 is the CP side (E6700002 and C8 model file). Adam is on CS1 (CONFIG 0x6C1 [O]).
- Hardware init OctalSPI_Adam_hw_init 0x15F854 and the RDSR/RDID sequence follow `cp-ospi-adam.md` section 2 (scoping notes): PHY lock on +0xBC bit 15 after +0xB4 bit 30; RDID sweep 256 steps; final RDSR.

## 6 Argo is not Adam [O-neg]

The A7 V "Argo" ROM in the A7IV upstream repository (`artifacts/upstream/ilce-7m4-re-38edb6da`, [W]) is a different body's boot ROM. Adam is not Argo: the A7 V unit has the AI block integrated with a different layout (R1 F10; `adam-scope.md` section 5, grep of that repository for adam, introm and npu finds no Adam material). Adam INTROM stays [U] with no dump (E9423 section 3).

## 7 Defaults and options changed [O, emulators 590e96d]

- `adam` (new, default on, `=off` control): needs cp-ospi-model and -icount; excludes adam-stub and cp-ospi-nor (set adam=off to use them). Inert with one log line when defaulted and its prerequisite is absent.
- `cp-dma330` (default on; was opt-in): the pl330 pair reaches Adam through the CP window. `cp-dma-window` is the `=off` fallback. Its prerequisite is none.
- `cp-ospi-model` (default on, unchanged): now includes the STIG engine and plain storage (section 2).
- `adam-stub` stays opt-in and is mutually exclusive with `adam`: setting adam-stub=on with adam on is an error. Its log lines now carry the `adam` or `adam-stub` tag.
- `a6700_options.json` regenerated; `options_manifest.py --check` passes.

## 8 Rung note

The new `cp-adam` snapshot sections (index 0 struct and buffers, index 1 register page, index 2 status flag) and the reset-hold change alter the CP machine's snapshot identity. Rungs saved before this build load only with `A6700_REBIND_QEMU=<rung qemu sha256>`, and a new rung is pinned after the first accepted run [A, the rule in qemu-a6700 AGENTS section 10].

## 9 Checks [O]

- Emulators unit suite (`python3 -m unittest discover -s emulators/qemu-a6700/tests -q`): 138 tests, OK, 10 skipped.
- Layout: `a6700-layout-src check-source --base HEAD`: layout-neutral.
- Build `a6700-build` at `590e96d`: rc 0, `BUILD_ID=fa6c866e1e38-62766aff`. The one compiler warning in the log (`%x` for `CP_DMAC_PEER_SIZE`, line 9986) predates this change.
- prism-research: `tests.test_a6700_default_on`, `tests.test_a6700_power_on`, `tests.test_a6700_model_inventory`: 117 tests run, OK. `knowledge_map build` and `knowledge_map check`: OK.

## 10 Acceptance (pending) [A]

The plan's acceptance run (one power-on, 5 s budget, max wall 900 s) has not been made. Expected next stop: Adam CPU0 at 0x0FEC0000 stops at its first unmapped Adam access (the phase 2 census: CRG, DDR, GIC, timer). The run is not claimed here. If G2 or G3 fail on the Backup map-A input (E9423), that is the next stop and not to be worked around.

## 11 Unknowns [U]

- Adam INTROM behaviour before the first request, and whether the bridge is independent of the Adam CPU [I, E9423 section 3].
- CPU1 release mechanism; GIC and timer bases; DDR and PHY; the NPU (VIP) block; real RDSR bits and the RDID eye.
- Whether the CP's G5 DMA330 transfer completes through the window under icount (not run).
