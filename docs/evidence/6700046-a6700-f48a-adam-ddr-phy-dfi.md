# E6700046 - ILCE-6700 F48A census pages, Adam DDR PHY (4 instances) and the DFI init handshake of DDRC 0x03207800 (plan AK)

**Date:** 2026-12-16 (session) · **Round:** E6700046 · **Type:** device models (default on, plain storage and the Adam DDRC rule), static decode of the Adam loader DDR path, and the plan for the next stop. Follows E6700045. Emulators commit `fc8fc8276491d6d2d50af3688643d6129b9361d9` (`hw/arm/sony-a6700-cp.c`; `a6700_options.json` unchanged). Build `BUILD_ID=fc8fc8276491-2d1dad68` (section 6). The acceptance run is recorded in section 7.

Labels: [O] observed (disassembly, bytes, loader strings, run log line), [I] inferred, [A] assumed, [U] unknown, [W] upstream lead.

Runs that led to this plan: `aj-acc` (default run, build `fc4aca5c53d0-dfcc4ae6`, 27 s wall): the CP passes STP (F443xxxx) and the PQD and CAM2 pages, reaches BOOT_RDY, and stops at `UNMAPPED write 0xf48a3c14 val=0x1 pc=0x00b46c5c`. `aj-look` (mmio-stop=off, 5 s, diagnostic): the F48A3xxx and F48A4800 accesses (writes and RMW reads, pcs 0xB46C2C..0xB503B6); the CP loads the Adam loader, the four security words pass, entry 0x0FEC0000, boot 1; Adam runs two PHY training runs (imem and dmem DMA, MicroReset release, message 0x07), then hangs in the poll helper 0x0FEC1404 with r5 = 0x03207800, r4 = 1 (`cp-regs.txt` CPU#4). The static decode is scratchpad `adam-ddr-decode.md` of this round (loader strings, call sites, the register table of section 3).

## 1 Goal [O] [I]

The CP's F48A accesses stop nothing (every census page is storage), and the Adam loader passes its DDR init: the poll at 0x2654 returns, and the loader reaches the G11 handshake (the `0x0101B000` write) or the CP's next gate.

## 2 F48A block: census pages as storage [O] [I]

- [O] The census scope of the contract (contracts/f48a-block.md) has eight pages: F48A0000, 1000, 2000, 3000, 4000, AA000, AB000 and AC000. The contract states that F48A8000 is not in the census. Before this record, 0, 1, 2, 8, A and B were mapped as `cp-reg-store` plain storage. The plan lists 8000 among the census pages; the page stays mapped as storage (already there) and is not removed here, so the census list of the plan and the contract differ by that page [O].
- [O] The three missing census pages are added to the same `cp-reg-store` page list as 4 KiB storage: `F48A3000` (`cp-store-f48a3`), `F48A4000` (`cp-store-f48a4`) and `F48AC000` (`cp-store-f48ac`). The property description and the summary line list 3000, 4000 and C000, and the page count is 23 (was 20).
- [O] The contract has no poll and no IRQ in the block (its sections e and f). The reads seen in `aj-look` are RMW loads or flag-word reads. Plain storage is therefore the whole model. The doorbell `F48A2404` bit 8 stays storage (contract g.2); its effect is [U].
- [U] The block identity (the research map's "HS block" label is not supported by the contract).

## 3 Adam DDR PHY: Synopsys DWC DDR PHY with four instances [O] [I]

- [O] The loader strings `dwc_ddrphy_apb_wr`, `dwc_ddrphy_apb_rmw` and `dwc_ddrphy_phyinit_userCustom_*` (bringupPower, customPreTrain, customPostTrain, setDfiClk, waitFwDone, readMsgBlock) name the Synopsys DWC DDR PHY phyinit flow with its PMU firmware mailbox.
- [O] Register ids use bits 21:20 as the instance selector; the byte address is `0x02000000 + 2 * id`. The loader writes and RMWs instances 0..3 (647 writes and 129 RMWs in total). Instances 1..3 get 4 writes and 30 RMWs each (static `calls.txt`). The PMU and mailbox ids (imem 0x50000, dmem 0x54000, MicroReset 0xD0099, ack 0xD0031, message 0xD0032 and 0xD0034, UctWriteProtShadow 0xD0004, PIE image 0x90000) appear only at instance 0.
- [O] The loader branches on no instance 1..3 read. The mailbox reads that steer control flow (0xD0004 bit 0, 0xD0032, 0xD0034) are all instance 0. A zero read in instances 1..3 therefore changes no path; the RMW helper 0x13B0 returns nothing [O].
- [I] The window is 8 MiB, `0x02000000..0x027FFFFF` (`CP_ADAM_PHY_SIZE` 0x00800000, previously 2 MiB). Plain 16-bit storage for instances 1..3 (offsets 0x200000 and up). The mailbox compares in `cp_adam_phy_read` and `cp_adam_phy_write` are exact instance-0 offsets (`CP_ADAM_PHY_D0004` 0x001A0008 etc.), so an access in instances 1..3 never matches them and no address is masked.
- [A] The message 0x07 at the training exit and the zero second word (0xD0034) stay the labelled stand-ins of the earlier record (E6700044 section 3). The 0x08 streams and 0xFF failure are not produced.

## 4 Adam DDRC 0x03207800 bit 0: the DFI init handshake [I] [A] [O]

Rule (replaces the revision-2 XOR rule of E6700044; the XOR code and its comment are removed):

- `0x03207800` bit 0 = `dfi_init_complete`. Reset value 1 (`CpAdamDev` is zeroed at reset, and the read is `now >= deadline`, so a zero deadline reads 1).
- A write to `0x03207548` that takes bit 16 (`dfi_init_start`) from 0 to 1 sets `dfi_complete_deadline` = now + `CP_ADAM_DFI_INIT_NS` (1000 ns of QEMU_CLOCK_VIRTUAL) [A: the latency T of the PHY's init_complete; no firmware value is known; it must be short against the loader's 300 ms elapsed check at 0x5E88]. Bit 0 reads 0 until the deadline, then 1.
- Other writes to 0x03207548 (bit 16 cleared, or unchanged at 1) do not touch the deadline. The 0x7548 word itself stays storage.
- The other bits of 0x7800 are storage. The 0x03207760, 0x03207780 and 0x03207860 rules are unchanged (dead in this boot configuration, consistent with the dead pairs).

Why this rule [I]: the three write-to-poll pairs of the loader, with the state at each poll [O]:

| Pair | Write | Poll | Expected | State at the poll |
| --- | --- | --- | --- | --- |
| (a) dead path | 0x1AC4 writes 0x80010000 to 0x7548 | 0x1AD8 | 0 | 7504 = 0x80000000, 7508 = 0x80000000, 7710 = 0x100, 7310 = 1, 7300 = 0x00020200 |
| (b) dead path | 0x1C8C writes 0x80000000 to 0x7548 | 0x1CC4 | 1 | bit 16 cleared, bit 0 already 1 |
| (c) live | 0x2638 writes 0x80010000 to 0x7548 | 0x2654 (helper 0x1404, r4 = 1) | 1 | 7504 = 0x80000000, 7508 = 0x80000000, 7710 = 0x100, 7310 = 1, 7300 = 0x02020202 |

- [O] Pairs (a) and (c) write the same value to 0x7548 and hold the same 0x7504, 0x7508, 0x7710 and 0x7310 state. No function of those registers separates them. 0x7300 and the dead-path-only registers (0x7680, 0x7550, 0x5704) differ, but they are not the rule's inputs. So every stateless rule is refuted: the XOR fit of E6700044 fails (c) (it reads 0), and "bit 16 as is" fails (a).
- [O] Revision 2's premise was wrong. E6700044 said 0x7504 is cleared before the live poll. It is not: `0x275C` (called at 0x2860, the start of the DDR init body 0x2854) writes 0x03207504 = 0x80000000 at 0x27A4, before the 0x2638 write. 0x7504 is cleared only at 0x26AC, after the poll. The XOR was fitted to that wrong ordering.
- [I] The falling edge is the handshake: the loader asserts init_start (0x2638), waits for init_complete (0x2654), and deasserts start (0x2670). This matches the Synopsys phyinit "enter mission mode" step (start, wait complete, stop start). Pair (a) reads 0 on the first poll after the start, pair (b) reads 1 once bit 16 is cleared.
- [I] Only the DDRC time value is assumed. The rule is a virtual-time handshake (not a K-read count), so a guest that polls once sees the 0 and the next poll sees the 1 once T has passed.
- [U] DDRC identity. The loader calls the block "ddrmemc" (APB helpers). Its register contents do not fit a Synopsys uMCTL2 map (for example ADDRMAP would hold 5 bits here, 0x6402DE). Any "uMCTL2" naming in the earlier notes is withdrawn; the block is "DDR controller and pad IO" with identity [U].

Storage layout: the deadline is a field of `CpAdamDev` (the `cp-adam` blob, instance 3), so the snapshot layout changes. Pinned rungs need a rebind (section 6).

## 5 Expected after AK [I]

After 0x2654 the loader clears start (0x2670), returns to main, copies 0x14000 bytes from 0x0FF00000 to DDR 0x10000000 when `[r6+1] != 0` (code 0x5FE8 beq 0x60C8; the census of E6700044 had this condition as == 0), writes G11 (0x0101B000 := 0xFFFFFFFF and 0x0101B004 := 0 at 0x5ED8 and 0x5EE0), sets up SP804 #1 and GIC INTID 0x35, and waits in `wfi` for 0x0101B000 == 0 (boot 2). Every one of these addresses is mapped after this record (SP804 x3, GIC, the reg page 0x0101B000, DDR RAM, the SRAM trace buffer).

## 6 Overlap, tests and build

- Overlap check [O]: no `cp_create_regs` or other region at F48A3000, F48A4000 or F48AC000 (grep of `hw/arm/sony-a6700-cp.c`). The PHY window 0x02000000..0x027FFFFF has no other region in the CP or Adam address spaces (grep of the `0x02xxxxxx` literals).
- Emulator unit suite `python3 -m unittest discover -s emulators/qemu-a6700/tests` (run from the emulators checkout root): Ran 140 tests, OK (skipped=10). `options_manifest.py --check`: exit 0. No new unit test: the CP device has no unit-test harness, and the plan's rule was no harness for one rule.
- `a6700-layout-src check-source --base fc4aca5c53d0` (release binary of `tools/native/a6700-layout-src`): **LAYOUT-CHANGING**, from the `CpAdamDev` struct change (the new `dfi_complete_deadline` field). Accepted by the plan. The pinned rungs without `layout-rebind.json` (e9590, f085-e81501, f142-e80000, f142-e79000) are not loadable by this binary; the build log reports them as not checkable here.
- Build `sh emulators/qemu-a6700/a6700-build` from the emulators checkout (commit `fc8fc82`, clean tree): exit 0, `BUILD_ID=fc8fc8276491-2d1dad68`. The only warning is the pre-existing `%u` format in the standin-wake code (`sony-a6700-cp.c` line 10523, noted in E6700044).

## 7 Acceptance and the next stop

- Acceptance run (default run `ak-acc`, build `fc8fc8276491-2d1dad68`, 27 s wall): **passed** for F48A. No stop at F48A; Adam's two PHY training runs ran. The next stop is `UNMAPPED read addr=0xf1280400 size=4 val=0x0 pc=0x00bef630` (the HDMI TX block, modelled in E6700047).
- Diagnostic `ak-look` (mmio-stop=off): Adam is at the G11 wait. CPU#4 is at pc `0x0FEC5F1C` with r4 = r5 = `0x0101B000`, the boot-2 `wfi` loop. So the DFI handshake rule passed the 0x2654 poll [O].
- Pass criterion (as planned): no stop at F48A (the census pages are storage), Adam passes 0x2654 (the loader returns from the DDR init and the poll at 0x0FEC1404 completes), and the G11 handshake is reached. The F48A and 0x2654 parts pass; the G11 wait is reached as above.

## 8 Refused

- A K-reads variant of the handshake (a fixed count of guest reads instead of time): the physical cause is a time delay, and a count would make the first poll depend on how often the loader polls.
- R4 "always 1 after training": it fails pair (a) (the first poll after the start must read 0).
- Stateless rules on 0x7548, 0x7504, 0x7508, 0x7710 or 0x7310: no function of those values satisfies (a) and (c).

## 9 Deviations from the plan [O]

- The record id is E6700046 (`knowledge_map next-ids`).
- The `cp-reg-store` description count is updated from 20 to 23 pages with the three new pages.
- The plan's census list (nine pages, including F48A8000) differs from the contract's scope (eight pages, F48A8000 excluded). F48A8000 keeps its existing storage mapping; the contract's gap is [U] and recorded in section 2.
- `CP_ADAM_DFI_INIT_NS` (1000) is a named constant with the [A] label; the deadline is stored as an `int64_t` field of `CpAdamDev`.
- The snapshot layout change is accepted by the plan; the layout tool reports LAYOUT-CHANGING, so the older pinned rungs need a rebind before they load.

## Records

- E6700047 (the next stop, `0xF1280400`: the HDMI TX block, cp-hdmitx).
- E6700044 (the revision-2 XOR rule is superseded by section 4 here; see that record's section 9).
- E6700045 (the STP and CAM2 pages whose acceptance run is `aj-acc`, section 7 of that record).
- E9870 (the `cp-reg-store` page list).
