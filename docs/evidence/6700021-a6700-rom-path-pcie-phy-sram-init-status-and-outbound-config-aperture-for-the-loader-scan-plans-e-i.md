# E6700021 - ILCE-6700 ROM path, PCIe bring-up: PHY SRAM-init status at +0x200AC (plan E), the outbound config aperture that follows the guest's iATU regions (plan I), and the PBL ADC 32-bit access

**Date:** 2026-12-14 (session) · **Round:** E6700021 · **Type:** emulator model work with host-side power-on runs (no write to the camera, no camera access of any kind).

Labels: [O] observed in a run log or dump (run name given), [I] inferred, [A] chosen or assumed, [U] unknown, [O-neg] searched and absent.

Source notes: run directories `p-261214180342` (plan E decode, build `4fabd88`), `i-gates` (plan I decode, build `c26de99`), `m2-dram` (end state, build `711ade1`). The planning notes for plans E and I were kept in the session scratchpad and are not durable.

## 1 Commits

| Change | emulators | prism-research |
| --- | --- | --- |
| Plan E: PHY `+0x200AC` SRAM-init status, option `pcie-phy-sram-ready` (default-on stand-in) | `80080a6` | `22d36d822` (default-on stand-in classification in `tests/test_a6700_default_on.py`) |
| Plan I: outbound aperture over `0xD8000000..0xDFFFFFFF` that follows the enabled iATU regions, option `pcie-ob-aperture` (default-on) | `82ffa9b` | `b5ba4e3b8` (classification) |
| PBL ADC accepts 32-bit accesses (upper half RAZ/WI); no plan letter, loader step 18 | `c26de99` | none |

## 2 Evidence [O]

- **Plan E, run `p-261214180342`.** With the eMMC now working (E6700020), step 6 "Setup PCIe" runs. The loader writes SCU `[0xF1388084] = 0x3E`, `[0xF1388034] = 0xC0000`, `[0xF1388338] = 0xC00000`, `[0xF1388318] = 8`, then reads PHY `+0x200AC` (model page `0xF11E0000 + 0xAC`) and writes `value & ~3` back, then `[0xF1388318] = 0xF`. The loop `0xFE05EDC8/0xFE05EDCC` (`ldr [0xF11E00AC]; tbz bit 2`) polls until bit 2 is set. The model returned 0 for every undecoded PHY offset, so bit 2 never set and the loader spun with no timeout or other exit. After the loop the loader copies a 16 KiB image from `0xFE0A0000` into the PHY SRAM window `0xF11D8000` and sets `+0x200AC` bit 1 and `+0x201AC` bits.
- **Plan I, run `i-gates` (build `c26de99`).** The loader's PCIe poll (driver `0xFE05DF8C`, state machine `0xFE05F8F4`, state 9) scans bus 1 device 0 function 0. Function `0xFE05F284` programs outbound iATU region 0 through `0xFE05EA40` (CTRL1 = 4, CTRL2 = `0x80000000` enable, base `0xD8000000`, limit `0xDFFFFFFF`, target `0x01000000` = bus 1, device 0, function 0), stores the aperture pointer `0xD8000000` at `0xFE069CF8`, then reads the type-0 header through it: VID at `0xFE05F218` (ldrh), command, header type, subordinate bus. Before plan I the model decoded outbound CFG only at the Linux window `0xDFFC0000`; nothing decoded `0xD8000000`, so the read was a decode error and an EL3 synchronous abort: ESR `0x96000010`, ELR `0xFE05F218`, loader fatal -307. `i-gates` shows the abort (the `96000010` pattern appears in its logs) and the endpoint identity line `a6700-pcie-ep: 1556:1100 at 0000:01:00.0`.
- [O] The endpoint header (`1556:1100`, E6700013) is served from the AP process; no CP data is needed for the scan.
- [O] The model decoded `0xDFFC0000` only and its ownership matcher accepted slot 1 with base `0xDFFC0000`/`0xDFFD0000`; plan I adds the generic aperture behind it.

## 3 Model and contract

- **Plan E, PHY `+0x200AC` [I naming, O bit positions from the loader].** Bits 0 and 1 are read/write state (file scope, no vmstate). Bit 2 "SRAM init done" is computed on each read from the SCU DATA word `0x310`: bit 2 = ((`0x310` & 0xF) == 0). Basis [O]: in the SCU model `0xF1388318` is the CLR alias of DATA `0x310`; the loader clears DATA bit 3 and then bits 0..3. The loader's read before its release uses bits 0-1 only [O], so the early value of bit 2 is harmless. Other bits of `0xAC` read as zero and writes are ignored (logged once). With the option off, `0xAC` is undecoded and reads 0, which reproduces the spin. The 16 KiB copy to `0xF11D8000` is not modelled (the PHY window is `0xF11E0000`). Which device catches that copy today and whether it floods the log was to be confirmed from the code; that confirmation is not in the session notes [U].
- **Plan I, outbound aperture [O layout, I ordering].** A generic outbound aperture over `0xD8000000..0xDFFFFFFF` at lower priority than every existing region there (the `0xDFFC0000` config window and the `0xDFFE0000` OB0 range keep their behaviour). It scans only the outbound slots (`0xF7300000 + region * 0x200`, offset +0; the inbound copy at +0x100 is ignored) and takes the first enabled region whose base <= address <= limit (lowest index first [I, DesignWare order]). Type 4 and type 5 accesses decode bus `t[31:24]`, device `t[23:19]`, function `t[18:16]`; bus 1 device 0 function 0 is the endpoint body; other BDFs and type-0 memory accesses return all-ones with the write dropped (unsupported request, logged once) [I; the real UR response on this window is [U]]. No enabled region matching returns a decode error, as before.
- **Gate.** `pcie-ob-aperture` (default-on, `=off` restores today's abort). Inert without `pcie-ep` or `pcie-iatu-unrolled` (the iATU storage exists only with the latter). Layout-neutral (file-scope state).
- **PBL ADC [O commit].** The model accepts 32-bit accesses to the PBL ADC; the upper half reads as zero and writes are ignored. The step-18 access that needs it is [I] from the commit; no run receipt for it is in the session notes.

## 4 Results

- In the milestone run `m2-dram` (build `6ed46cfb03b2-78eb5963`, which includes plans E and I) the PCIe scan of `0xD8000000` completes: no `ESR 0x96000010` line in its logs [O-neg] and the loader reaches step 27 (see E6700025).
- Regression: `g-e3-*`, `i-e3-*`, `j-e3-*`, `k-e3-*`, `l-e3-*`, `m-e3-*` show icount 145,053,219 (default) and 145,058,138 (`scu-seed=off`) unchanged.
- The PHY `+0x200AC` loop exits in the milestone run; the `=off` reproduction of the spin is the control named in plan E and is not separately re-run here.

## 5 Open items

- [U] The 16 KiB copy into `0xF11D8000` is not modelled; its catch-all device and log rate are unconfirmed (see section 3).
- [U] The real camera's response to an unsupported request on the `0xD8000000` window is unknown (plan I [U]). Cheapest unlock: a camera read of the same window with an owner go-ahead, tied to F32-H7.
- [O] The milestone kernel log has no PCIe host or endpoint probe line: only the memory-map line `PCI I/O` (0.317 s) and the `pciedma` module line (1.58 s). Whether the kernel later uses the PCIe link is [U] and belongs to F32.
