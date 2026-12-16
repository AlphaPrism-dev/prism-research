# E6700047 - ILCE-6700 CP HDMI TX block 0xF1280000..0xF129FFFF as one device (cp-hdmitx, plan AL)

**Date:** 2026-12-16 (session) · **Round:** E6700047 · **Type:** device model (default on, plain storage over the device's window extent) and the plan for the next stop. Follows E6700046. Emulators commit `43c838d1f332ba606c03f959fd677a7252dae53b` (`hw/arm/sony-a6700-cp.c`, `a6700_options.json`). Build `BUILD_ID=43c838d1f332-ac9eeb12` (section 6). No power-on run was made for this record; acceptance is pending.

Labels: [O] observed (disassembly, bytes, loader strings, run log line), [I] inferred, [A] assumed, [U] unknown, [W] upstream lead.

Runs that led to this plan: `ak-acc` (default run, build `fc8fc8276491-2d1dad68`, 27 s wall, E6700046): the CP passes F48A and the two Adam PHY training runs, and stops at `UNMAPPED read addr=0xf1280400 size=4 val=0x0 pc=0x00bef630`. `ak-look` (mmio-stop=off, diagnostic): reads through the same pc of `F1280400..424`, `F12805C0`, `F1280600..624`, `F12807FC`, `F1280800..81C`, `F1282000..201C` and `F1284000..406C` (log cap reached there); Adam reaches the G11 wait (section 1 of E6700046). The static decode of this round is the session scratchpad file `cp-f128.md`; its register table is reproduced in section 3 here.

## 1 Goal [O] [I]

The CP's first unmapped access after the Adam DDR init (the F1280400 read) hits a device model, so the boot continues past the HDMI TX block. The model is the whole 128 KiB device, not only the page the stop names.

## 2 Identity, extent and owner [O] [I] [U]

- [O] `pc 0xBEF630` is the generic u32 get helper (`ldr r0,[r0]; str r0,[r1]`, vtable 0x11C6870 slot 5) of `bulk_register_read_service` 0xBEF4D8. The faulting address is its source argument. Address = regmap base + index*4, so `0xF1280400` = base `0xF1280000` + word index `0x100`.
- [O] Window descriptor at 0x588340, written to RAM 0x1ACDC00: `{0xF1280000, 2, 0xF1280000, 0x20000}`. The device is `0xF1280000..0xF129FFFF`. `0xF1284000` and `0xF128C000` are sub-pages of it.
- [O] Owner open function 0x58823C, reached from the module-init list 0x66D87E (task 0x670172). It runs seven sub-driver entries from table 0xE80E48. The entry-1 probe 0xBEC722 maps three more windows: `0xF12C0000` (size 4), `0xF1348000` (size 0x308) and `0xF13A1000` (GIC distributor, already mapped).
- [I] Identity HDMI TX, from the strings `hdmitx r_phy_reg`, `HDMI PHY ADDR Read` and `PHY i2c error` (the `F128C080` byte PHY I2C block) and the shell commands `hdmitx connect/reso/tmds/power`. The owner function itself has no name string.
- [U] Owner of `0xF12C0000` and `0xF1348000`: mapped by the hdmitx probe 0xBEC7A0..0xBEC7C6, possibly shared. They are not known to be HDMI registers.

## 3 Register contract (static decode) [O] [I] [U]

Offsets are from `0xF1280000`.

| Offset | Width | Access | Value or branch | Site | Boot path? | Label |
| --- | --- | --- | --- | --- | --- | --- |
| +0x400 (word index 0x100) | u32 | R via the bulk read service (0xBEF630) | copied into a caller buffer | 0xBEF630; callers of 0xBEF4D8 | yes (the stop) | [O] address, [U] meaning |
| +0x420 | u8 | R, then W | `and #3; cmp #2`; any other value logs "Error:PHY i2c error. stat=0x%x" and then writes 3 | 0x58737E, 0x58739C, 0x587482 | no (shell only) | [O] |
| F128C080 | u8 | W 0x69 | PHY I2C slave address | 0x58733C, 0x58742C | no | [O] |
| F128C084 | u8 | W register address | result of 0x61147C | 0x587346, 0x587434 | no | [O] |
| F128C088 / 08C | u8 | W data bytes (write command) | hi/lo of arg 2 | 0x58744A, 0x58744C | no | [O] |
| F128C090 / 094 | u8 | R, log only | read data | 0x5873A0, 0x58739E | no | [O] |
| F128C098 | u8 | W 1 (read) or 0x10 (write) | start | 0x587352, 0x58744E | no | [O] |
| F1284000+0x2D8 | u32 | W 8 | in 0x5897FC, gated | 0x58993E | [U] | [O] |

- [O] No poll on `F128` on the boot path. The `+0x420` completion status is used only by the shell commands. The `0x558F38` waits (50000 units) at 0x587320 and 0x587408 are in the shell paths too.
- [O] Nothing on the boot path branches on the bulk-read values; they are copied into buffers.

## 4 Model (cp-hdmitx, default on) [O] [I]

1. `0xF1280000..0xF129FFFF`: one 0x20000 plain storage region, byte, halfword and word access, reset 0, writes read back. It replaces the `cp-store-f128c` page of `cp-reg-store`. That page stays mapped only with `cp-hdmitx=off`, the same conditional form as `cp-store-f3590`/`f3591` on `cp-idt-sa`.
2. `0xF12C0000`: one 0x1000 storage page (the probe maps 4 bytes).
3. `0xF1348000`: one 0x1000 storage page (the probe maps 0x308 bytes).

- Refused: the IRQ registered by the probe (`0x5893FC`, descriptor `0x11A9510`; INTID [U]), the `+0x420` completion status, and the PHY I2C engine. There is no boot-path evidence for them; a stop that needs one names it.
- `=off` leaves the three windows unmapped (fail-closed), and `cp-reg-store` maps `0xF128C000` as before.
- Layout: a file-scope static `cp_hdmitx` (the `cp-stp` form), not a struct field. `a6700-layout-src check-source --base fc8fc82`: "layout-neutral by these checks (no struct, qdev property or VMSTATE entry changed)".
- Snapshot key change: the register blob of `0xF128C000` (key `base >> 12` = `0xF128C`) is replaced by the window key `0xF1280` (128 KiB). The new pages `0xF12C0` and `0xF1348` add keys. Accepted by the owner, note only.

## 5 Overlap check [O]

- Grep of `hw/arm/sony-a6700-cp.c` and of the whole `emulators/qemu-a6700` tree for the literals `0xF128*`, `0xF129*`, `0xF12C*` and `0xF134*` (case-insensitive) found only the three `0xF128C000` references, all in the cp-reg-store block (now conditional).
- The `cp_create_regs` calls and the macro bases were checked too (`CP_*_BASE`, `CP_*_PAGE`, the Adam macros, `A6700_DDRC_BASE`, `CP_SA_BASE`, `CP_STP_BASE`, `CP_CAMCORE_PAGES`): none falls inside `0xF1280000..0xF129FFFF`, `0xF12C0000..0xF12C0FFF` or `0xF1348000..0xF1348FFF`. The nearest regions are `0xF1250000`, `0xF1246000/0xF1247000`, `0xF1388000` (SCU), `0xF138E000` and `0xF13A1000` (GIC). No other overlap was found, so nothing was stopped on.

## 6 Tests and build

- Build `sh emulators/qemu-a6700/a6700-build` from the emulators checkout (commit `43c838d`, clean tree): exit 0, `BUILD_ID=43c838d1f332-ac9eeb12`, binary sha256 `ac9eeb120508d9a065f440a7deff91713ca2b4e47bbbc4f0c6c83392de288cc1`. The only warning is the pre-existing `%u` format at `sony-a6700-cp.c` line 10550 (the `CP_DMAC_PEER_SIZE` format, noted in E6700044/E6700046 as line 10523 before this change).
- `python3 -m unittest discover -s emulators/qemu-a6700/tests`: Ran 140 tests, OK (skipped=10).
- `options_manifest.py --check`: exit 0. `options_manifest.py` regenerated `a6700_options.json` with one entry, `cp-hdmitx` (group `model`, type `bool`).
- Layout check: `a6700-layout-src check-source --base fc8fc82` reports layout-neutral (section 4).

## 7 Acceptance and the next stop

- Pass criterion: no stop in `0xF128xxxx..0xF129xxxx`, `0xF12C0000` or `0xF1348000`.
- Acceptance run `al-acc` (default power-on, budget 5 s, build `43c838d1f332-ac9eeb12`): **passed**.
  - [O] `stop=budget` at AP guest 5.08 s. The CP log has no `UNMAPPED` line, so this is the first default ROM power-on that
    runs its whole budget without a fail-closed stop. Wall time 70.7 s, with boundary channel `ctl`.
  - [O] End state from `cp-regs.txt`:
    - Adam CPU#4 waits in the boot-2 `wfi` loop, pc `0x0FEC5F1C`, r4 = r5 = `0x0101B000` (G11 reached).
    - CP CPUs 0, 2 and 3 are in the idle loop at pc `0x005E94F8`.
    - CP CPU1 is at pc `0x006C874C`, in a straight-line halfword copy, not a poll.
  - [O] AP kernel log: 156 lines, the last is `[1.592721] Restarting tasks ... done.`
- Next blocker [I]: there is no unmapped stop now. The open items are waits:
  - Adam waits for boot 2, which needs `adam_app.bin` through the AP file service (gate G8).
  - The AP is idle after its resume.
  The missing-model check (SOLVER_PLAYBOOK 2d) decides the next model.

## 8 Device completeness

- Mapped: the whole register extent of the device (`0xF1280000..0xF129FFFF`) as storage, and the two probe windows (`0xF12C0000`, `0xF1348000`) as storage.
- Open [U]: the IRQ number (probe `0x5893FC`); the completion status semantics (`+0x420`, producer of value 2); the PHY I2C engine; the windows of the sub-drivers e2, e3, e4 and e6 (not decoded; a stop will name them); the caller that issues word index `0x100` (one gate run with LR at `0xBEF630`); `F6E0xxxx` (`0xBE7CF4`), a further unmodelled page outside this device.

## 9 Refused

- Any poll or wait model on `F128` without a boot-path poll address and value.
- Stateless contents for `+0x400`: plain zero storage is the faithful default until the first stop shows a poll.

## 10 Deviations from the plan [O]

- The reviewer corrections are applied: `0xF12C0000` and `0xF1348000` are owner [U] (mapped by the hdmitx probe, possibly shared), not HDMI registers; the `0xF128C000` page is conditional on `cp-hdmitx=off` (the `cp-store-f3590` form), and the cp-reg-store descriptions say "(0xF128C000 only when cp-hdmitx=off)"; the snapshot key change is noted in section 4.
- The state flag is a file-scope static, not a struct field: the brief allowed either, and the `cp-stp` form is layout-neutral (section 4). The cp-reg-store description count is now "22 pages (23 with cp-hdmitx=off)".
- The record id is E6700047 (`knowledge_map next-ids`).

## Records

- E6700046 (the acceptance run `ak-acc` that reached the F1280400 stop; section 7 there).
- E6700045 (the STP block, the file-scope form that cp-hdmitx follows).
- E9870 (the `cp-reg-store` page list that loses `0xF128C000` when cp-hdmitx is on).
