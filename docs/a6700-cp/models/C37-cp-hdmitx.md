# C37 CP HDMI TX block (0xF1280000..0xF129FFFF)

Status: model
Audit: partial

Index: [INVENTORY.md](../INVENTORY.md), section 2. Added 2026-12-16 by E6700047 (plan AL); the index keeps one compact row.

## Identity

- Side: CP (Cetus, AArch32).
- Device: one window `0xF1280000..0xF129FFFF` (0x20000 bytes). Extent [O]: the window descriptor `{0xF1280000, 2, 0xF1280000, 0x20000}` is written to RAM `0x1ACDC00` by the owner open function `0x58823C`. Sub-pages `0xF1284000` and `0xF128C000` belong to the same device, not to separate devices [O].
- Identity [I]: an HDMI transmitter. Strings `hdmitx r_phy_reg`, `HDMI PHY ADDR Read` and `PHY i2c error` name it; the shell commands `hdmitx connect/reso/tmds/power` are at `0x586864..0x586ABC`. The owner function `0x58823C` has no name string.
- Owner: `0x58823C` is reached from the sequential CP module init list `0x66D87E` (task `0x670172`). It runs seven sub-driver entries from table `0xE80E48`; the entry-1 probe `0xBEC722` maps the windows below.
- Other windows of the entry-1 probe: `0xF12C0000` (size 4) and `0xF1348000` (size `0x308`). Owner [U]: mapped by the hdmitx probe `0xBEC7A0..0xBEC7C6`, possibly shared; not known to be HDMI registers. Both are modelled as one 0x1000 storage page each. `0xF13A1000` (GIC distributor) is mapped by the same probe and is already modelled (A1).
- Boot-path access: `pc 0xBEF630` (the u32 get helper of `bulk_register_read_service` `0xBEF4D8`) reads `+0x400` (word index `0x100`) [O]. The caller that issues the index is [U]: no run log with LR exists yet.

## Status and options

- Status (as recorded): **model** (`cp-hdmitx`, default on). `=off` leaves the three windows unmapped (fail-closed), and then `cp-reg-store` maps `0xF128C000` as before.
- Options (`=off` control, default on; names checked against a6700_options.json): `cp-hdmitx`.
- Layout: a file-scope static (`cp_hdmitx`), no struct field and no qdev property beyond the bool. The windows are created in the machine init after the `cp-idt-sa` block; the `0xF128C000` page of `cp-reg-store` is created only when `cp_hdmitx` is off.

## Sources audited

- `cpapp-b.bin` (VA = file offset + 0x108000): the owner function `0x58823C`, the init list `0x66D87E`, the probe `0xBEC722`, the bulk read service `0xBEF4D8` and its get helper `0xBEF630`, the window descriptor at `0x588340`, the shell strings and commands [O].
- Run `ak-acc` (default, build `fc8fc8276491-2d1dad68`): stop `UNMAPPED read addr=0xf1280400 size=4 val=0x0 pc=0x00bef630` [O].
- Run `ak-look` (mmio-stop=off, diagnostic): reads through `0xBEF630` of `F1280400..424`, `F12805C0`, `F1280600..624`, `F12807FC`, `F1280800..81C`, `F1282000..201C` and `F1284000..406C` (log cap). No poll on the window [O].
- Static decode: E6700047 section 3 [O] and the register contract below.

## Register contract

Offsets are relative to `0xF1280000`.

| Offset | Access (accessor) | Meaning | Boot path? | Model |
| --- | --- | --- | --- | --- |
| +0x400 (word index 0x100) | R u32 via bulk read (`0xBEF630`) | value copied to a caller buffer; meaning [U] | yes (the stop point) | storage, reset 0 |
| +0x420 | R, `and #3`, `cmp #2`; W `strb 3` (`0x58737E`, `0x58739C`, `0x587482`) | completion status [U producer of 2] | no (shell commands) | storage, no completion |
| F128C080 | W 0x69 (`0x58733C`, `0x58742C`) | PHY I2C slave address | no (shell) | storage |
| F128C084, F128C088, F128C08C | W register address and data bytes (`0x587346`, `0x587434`, `0x58744A`, `0x58744C`) | PHY I2C command block | no (shell) | storage |
| F128C090, F128C094 | R, log only (`0x5873A0`, `0x58739E`) | PHY read data | no (shell) | storage |
| F128C098 | W 1 (read) or 0x10 (write) (`0x587352`, `0x58744E`) | start | no (shell) | storage |
| F1284000+0x2D8 | W 8 (`0x58993E`, gated by `[0x19D7058]` and a bit of the state) | [U] | [U] | storage |

## Function coverage

| Function | Evidence | Used by | Modelled | Label |
| --- | --- | --- | --- | --- |
| Boot-path read of +0x400 | run `ak-acc` stop, `ak-look` reads | `bulk_register_read_service` `0xBEF4D8` | partial | [O] address, [U] meaning; zero storage |
| Completion status +0x420 | shell paths `0x58737E`, `0x587482` | `hdmitx r_phy_reg` / `w_phy_reg` shell commands | no | [O] refused |
| PHY I2C block F128C080.. | shell paths `0x58733C..0x58744E` | shell commands | partial | [O] addresses, [I] meaning; storage only |
| Completion waits `0x558F38` (50000 units) | `0x587320`, `0x587408` | shell commands | no | [O] shell only |
| Interrupt registered by the probe (`0x5893FC`, descriptor `0x11A9510`) | probe `0xBEC722` | none on the boot path | no | [U] INTID not decoded |

## Code

- `hw/arm/sony-a6700-cp.c`: the file-scope `cp_hdmitx` with its comment block (after `cp_stp`), the `cp-reg-store` condition `if (!cp_hdmitx)` for `0xF128C000`, the window block `if (cp_hdmitx)` after the `cp-idt-sa` block, the accessors and the `cp-hdmitx` property in the class init.

## Not modelled

- The HDMI interrupt (INTID [U]): no wait on it is known on the boot path [U].
- The `+0x420` completion status and its producer of value 2 [U]; the PHY I2C engine [U]. Refused until a stop needs them.
- Semantics of `0xF12C0000` and `0xF1348000`: storage only, owner [U].
- Windows of the other sub-drivers (e2, e3, e4, e6 in table `0xE80E48`): not decoded; a stop will name them.

## Open

- Acceptance: pending (one default 5 s power-on, E6700047 section 7). Pass: no stop in `0xF128xxxx..0xF129xxxx`, `0xF12C0000` or `0xF1348000`.
- The caller that issues index `0x100` at `0xBEF630`: one gate run with LR at that pc [U].
- `F6E0xxxx` (`0xBE7CF4`) is a further unmodelled page, not part of this device [O].

## Records

- E6700047
- E6700046 (the acceptance run that reached the `F1280400` stop)
