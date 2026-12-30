# opengate v27 design: daily-use menu, same image

Date: 2026-12-19. Desk + host simulator + Unicorn + QEMU only (no camera, USB, sudo or /dev/mem; no git operation).
Inputs: v26 (`../v26/DESIGN.md`, `../v26/BUILD.md`, `../v26/QEMU_V26_RESULTS.md`), the v26 camera result of
2026-12-19 (as relayed by the lead; camera logs `packs/a7m3-fw404-opengate-v26/recibo-v26-b`/`-c`, read only).
Build: `BUILD.md`. QEMU: `QEMU_V27_RESULTS.md`.

## 0. Why v27

v26 on the camera (2026-12-19): **R726 is clean** (99.9 % width x 99.8 % height of the 3:2 still); R750, R739, R731
clean; A3rL17 clean (control); R739m (mask origin 34) shows yellow PD row lines, i.e. term 12 is the wrong c = 0
mask origin and term 8 (R739/R731/R726) is right; T2 is useless (wrong list). The v25 P/T modes are obsolete.

v27 changes **only the menu / mode set** so the owner can use R726 every day. The image path is not touched: the
R726, R731, R739 and A3rL17 writes are byte-identical to v26 (section 3).

## 1. Menu

`MENU -> Mods -> Open Gate 7M3`, page 1 (Back, Mod Status + 4 items):

| row | item | options (index) | default |
| --- | --- | --- | --- |
| 2 | Mod Status | OFF / ON (core) | OFF |
| 3 | **Mode** (cfg[0]) | **OpenGate R726 3:2** (0) / R731 3:2 (1) / R739 3:2 (2) / A3rL17 17:10 (3) / Probe read-only (4) | **0 = R726** |
| 4 | Guard 0x40 (cfg[1]) | On / Off | On |
| 5 | DFE log (cfg[2]) | Off / Every start / Mode change | Off |
| 6 | PAL B (cfg[3]) | Refuse / Allow exp. | Refuse |
| page 2 | RC fit (cfg[4]) | Auto / Stock 16:9 | Auto |

- **Default.** The SMNU framework does not force an "Off" option (each item's default index is a field of the
  trailer, `pack_mod_v2 --submenu-item LABEL:DEFAULT:...`), so the Mode item has no Off option at all and R726 is
  index 0. A fresh load therefore shows "OpenGate R726 3:2" and Mod Status ON applies R726; Mod Status remains the
  only on/off switch (OFF restores, as before). Index 0 is also what a zero-filled cfg byte means, so the default
  holds whether or not the loader copies the trailer default into the cfg byte.
- **Label.** The SMNU option field holds at most 17 ASCII bytes; "Open Gate R726 3:2" is 18, so the option text is
  **"OpenGate R726 3:2"** (17).
- **Removed:** the Full height item (v25 "Pace test" slot, cfg[3]); T2, R750, R739m; A3r and A3rL leave the Mode
  item (as A3/A3s in v23: tables kept, Probe classifies them). The v25 P/T modes had already left the tables in v26.
- **Layout consequence.** With four items again the cfg layout is the v24 one: PAL B moves back to cfg[3], i.e. the
  sixth row of page 1 (where Full height was), RC fit to cfg[4] on page 2 (not reachable with the buttons, as in
  v25/v26). Values and behaviour of Guard, DFE log, PAL B and RC fit are unchanged (defaults On / Off / Refuse /
  Auto).
- **Selection.** One selector: `sel_mode() = menu_mode(cfg[0])`, map {R726, R731, R739, A3rL17, Probe}; an out of
  range byte = Off (nothing applied; ON only restores a held mode). The v25/v26 conflict path
  (`OG_SEL_CONFLICT`, `st=refused_two_selections`) became dead code and was removed, together with `pace_mode()`,
  `CFG_PACE` and the `pace=` log key.

Unchanged: menu presses only record (`OG_CFG ... nothing_written`), apply and restore only on Mod Status ON/OFF in
stills; NTSC-only refusal (`st=refused_ntsc_only`) for every 4K mode; fail-closed stock checks of the mode's own
segments and of every other mode's segments (`refused_not_stock` / `refused_mixed`); restore / rollback rules;
writes only inside the av-cam memrsv.

## 2. Tables

The generator keeps every v26 construction; only the mode set changes:
- `WRITER_MODES`: R750, T2, R739m removed (`V27_DROPPED`); R739 / R731 / R726 keep bits 0x2000 / 0x4000 / 0x8000;
  "menu" is the v27 Mode index (R726 0, R731 1, R739 2, A3rL17 3). Bits 0x1000, 0x400, 0x40 are free.
- `V25_MODES` (the rung table), `RCFIT_MODE_CASE`, `RCFIT_MODE_ROWS`, `RCFIT_A3_RULE`, `RCBODY_RATIO`,
  `RCFIT_MODE_ASPECT`, `RCBODY_ROWS`: R750 / R739m entries removed. T2 is no longer appended in `writer_blocks`
  (`t2_blocks()` and its constants stay in the file for the record).
- The v26 T2 confinement check is replaced by a v27 check (fail closed): no dropped mode name is defined, no unit
  sits at the eight T2 sites, no unit or segment carries bits 0x1000 / 0x400 / 0x40, and the Mode item is
  exactly R726 | R731 | R739 | A3rL17.
- Kept but not in the menu (as in v24-v26): A2, A3, B, A3p, A3r, A3s, A3rL, D1. They stay because the writer's
  other-mode stock check and Probe use them, and removing them is outside the brief ("only the menu changes").

Result: writer table **`95c68890281ff8ac`** (1268 units, 46 segments; v26 `44d34e4115ae650a`, 1482 / 53). The
table hash changes because units of dropped modes left and the mode masks of shared units lost the dropped bits.

## 3. Identity of the kept writes (proof)

1. **Plan JSON** (`identity_v27.py`, output `identity_v27.txt`): for every kept mode the **ordered** unit list
   (pa, width, stock, target, sys, class; table order = write order), the segment set (pa, len, sys, fnv, class),
   the page list and the changed-byte counts are identical between `build/opengate-v26` and `build/opengate-v27`.
   Only the table indices move (e.g. R726 units 11..1477 -> 10..1265) and the mode masks lose the dropped bits.
   No unit of v27 is absent from v26 (no new value, no new site). R726 / R731 / R739 209 units, 409 bytes;
   A3rL17 208 / 260 with the two class-6 code units.
2. **Release binaries under Unicorn** (`test_v27_extra.py::V27Release::test_store_sequence_identical_to_v26`): the
   v26 .mod (Mode / Full height selection) and the v27 .mod (Mode item) were run on the same stock image; the
   ordered list of every store into a /dev/mem page (pa, size, value) is identical for apply and for restore, for
   R726, R731, R739 and A3rL17, with RC fit Auto (210 / 209 stores incl. the guard byte) and Stock 16:9.
3. **QEMU** (`QEMU_V27_RESULTS.md`): the R726 REC-window register set is compared with the v26 R726 run.

## 4. R750

Dropping R750 was possible: it was a separate rung with its own bit and its own two body units (20:13); A3rL17's
body units are a different (pa, target) pair and are unchanged. R750 is out of the menu and out of the tables.

## 5. Risks / not changed

- Same image path as v26 (section 3); the camera result of v26 applies to R726 / R731 / R739 / A3rL17 as packed.
- The log format changes slightly: no `pace=` key, a new `tbl=95c68890281ff8ac`, the probe verdict lines are
  `verdict`, `verdict22`, `verdict23` (A3rL D1), `verdict24` (A3rL17), `verdict27` (R726 R731 R739). Counts in
  `chk ... xsegs=` and `maps=` differ from v26 because fewer other-mode segments are checked.
- The MLV2.TAR is 1003520 bytes (v26 1013760): the `--run` upload is **49/49** chunks (as v24), not 50/50. The
  launcher concatenates whatever `p[0-9][0-9][0-9]` chunks arrive and checks the pinned TAR sha; it has no count.
- QEMU does not model the image; the clean picture is the v26 camera result for identical writes.
