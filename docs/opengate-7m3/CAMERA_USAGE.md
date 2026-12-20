# Open Gate v27 on the camera: install, daily use, desqueeze, expected log, stop criteria

English adaptation of the owner's camera instructions for the v27 pack
(`<A7III>/packs/a7m3-fw404-opengate-v27/LEEME_FASE_D.txt`, Spanish, not in the repository). Body: ILCE-7M3,
firmware 4.04. Hub and background: [README.md](README.md).

**Status:** built, tested in the host simulator, Unicorn and QEMU ([v27/QEMU_V27_RESULTS.md](session-29/v27/QEMU_V27_RESULTS.md)).
**Not yet loaded on the camera.** Nothing touches the camera without the owner's OK, command by command. Everything
lives in RAM: pulling the battery returns the camera to stock.

## 1. What v27 is

v27 is v26 with a daily-use menu. **The image does not change:** R726, R731, R739 and A3rL17 write exactly the same
bytes as in v26 (same sites, same values, same order), checked byte for byte on the host and in QEMU.

- R726 is the good mode of the 2026-12-19 camera test: 99.9 % of the width x 99.8 % of the height of the 3:2 photo.
- R731 and R739 were also clean; they stay as alternatives. A3rL17 stays as a control.
- Removed: the "Full height" row, T2, R750, R739m (the one with yellow lines) and the v25 P/T modes.
- R726 is **preselected** after loading: only Mod Status ON is needed (in stills mode).

Pack contents (verify first; they must match `SHA256SUMS` and the pins inside `run_a7m3_ram_test.py`):

| file | size | sha256 |
|---|---|---|
| `MLV2.TAR` | 1003520 bytes | `cb08612f5a5c6c112d6086db7d370e3ad05a3c0bab17d454799ce84f12443369` |
| `libJit.so` | 17116 bytes | `3ff673ed801482d70a3ba44815c1cf4cbb811771638fbbcad0c5bf20ef88726f` |
| `OpenGate7M3.mod` (inside the TAR) | - | `2ce1ae47b2d4dd25c48bf7537bbca05f7d78b357bd6519c86ca191baccc6e7be` |

Relative to v26 only `OpenGate7M3.mod` inside the TAR changes; `libJit.so` and the runner change only their pins.
The TAR is slightly smaller than v26's (shorter mod), so `--run` uploads **49 chunks (49/49)**, not 50 (v24 also
uploaded 49).

## 2. Rules (unchanged from earlier versions)

- (a) The camera must **not** hold an old mod in RAM. **Before `--check` and `--run`:** power off, **remove the
  battery**, wait 10 s, reinsert it, power on.
- (b) Run the commands **from the pack folder**: `<A7III>/packs/a7m3-fw404-opengate-v27`.
- (c) Apply and remove **always in stills (photo) mode**, never in movie mode or while recording.
- (d) To **change mode**: in stills, Mod Status OFF -> choose the mode -> Mod Status ON. Choosing a mode while Mod
  Status is ON writes nothing (the log says `nothing_written`).
- (e) Before pulling the battery: back to stills, Mod Status OFF (and read the log if it should be kept).
- (f) Read the menu **text**, not the position.
- (g) Guard 0x40 = On and DFE log = Off. Do not change them.
- (h) Video: XAVC S 4K, 24p, NTSC (59.94 Hz). At 50 Hz the mod writes nothing (`st=refused_ntsc_only`).

## 3. Menu (MENU -> Mods -> Open Gate 7M3)

Page 1 (shown on entry):

| row | options | setting |
|---|---|---|
| `< Back` | | |
| Mod Status | OFF / ON | the on/off switch |
| Mode | `OpenGate R726 3:2` / `R731 3:2` / `R739 3:2` / `A3rL17 17:10` / `Probe read-only` | starts at `OpenGate R726 3:2`; there is no "Off" option any more: to apply nothing, keep Mod Status OFF |
| Guard 0x40 | On / Off | leave On |
| DFE log | Off / Every start / Mode change | leave Off |
| PAL B | Refuse / Allow exp. | leave Refuse (moved here from page 2; it takes the place of the old "Full height" row) |

Page 2 (not needed; the buttons cannot reach it): RC fit Auto / Stock 16:9, stays Auto.
The "Full height" row no longer exists.

## 4. Installation (once per battery load), step 1

1. Power off, **remove the battery**, wait 10 s, reinsert, power on (rule a).
2. On the Mac: `cd "<A7III>/packs/a7m3-fw404-opengate-v27"` (rule b).
3. Camera: Menu -> Setup -> USB Connection -> Mass Storage. Connect USB.
4. `~/.venvs/a7m3-usb/bin/python run_a7m3_ram_test.py --check` (read only: checks hashes and USB).
5. `sudo ~/.venvs/a7m3-usb/bin/python run_a7m3_ram_test.py --run` (writes RAM; type `YES`; must end with
   `Uploading MLV2.TAR to RAM: 49/49`). Disconnect USB. Only one `--run` per battery load.
6. **On the camera, before anything else:** MENU -> Mods -> Open Gate 7M3 and check:
   - the Mode row shows `OpenGate R726 3:2` (or the start of that text if the screen truncates it);
   - pressing on Mode cycles through `R731 3:2`, `R739 3:2`, `A3rL17 17:10`, `Probe read-only` and back to
     `OpenGate R726 3:2` (leave it on `OpenGate R726 3:2`);
   - there is **no** "Full height" row: the last row of page 1 is `PAL B` (Refuse);
   - Mod Status OFF, Guard 0x40 = On, DFE log = Off.

   If "Full height" appears or Mode starts at "Off", an old version (v25/v26) is in RAM. **Do not continue:**
   pull the battery and repeat from step 1.

## 5. Daily use

1. In stills: choose the Mode (normally `OpenGate R726 3:2`, already selected) and set Mod Status ON.
2. Switch to movie: XAVC S 4K, 24p, NTSC. Record normally.
3. To change mode, or before pulling the battery: back to stills, Mod Status OFF. For another mode: choose it and
   set Mod Status ON again (always in stills).

Pulling the battery always leaves the camera stock (the mod lives only in RAM; repeat step 1 to load it again).

## 6. Editing: desqueeze

The file is 3840x2160 (16:9) but carries the complete 3:2 image, squeezed vertically. To restore the proportions,
use either (equivalent):

- stretch **vertically x1.185** -> 3840x2560 (keeps the full width; recommended for a 3:2 export), or
- shrink **horizontally x0.844** -> 3240x2160 (keeps the file height).

In DaVinci Resolve / Premiere: scale Y = 118.5 % (or scale X = 84.4 %) on a 3:2 canvas/timeline. A 1080-class 3:2
export is 1620x1080. R731 and R739 desqueeze the same way (also 3:2). A3rL17 is 17:10: x0.956 horizontal (or x1.046
vertical).

## 7. First load: short test (confirms v27 = v26), step 2

Scene: tripod, the **same** scene for all three clips, with something moving. Write down the clip number (C0xxx),
mode and time of each clip.

1. **Stock:** Mod Status OFF (apply nothing). Movie 4K 24p: 10 s. Back to stills.
2. **R726:** in stills, Mode = `OpenGate R726 3:2`, Mod Status ON. Movie: 10 s. Back to stills.
3. **R726 long:** (still applied; do not touch the menu) movie: 5 minutes continuous. Back to stills. Check that the
   picture is still live at the end (no freeze, no stutter) and that the camera does not overheat.
4. In stills: Mod Status OFF.
5. Read the log (camera on and in stills, before pulling the battery): Menu -> Setup -> USB Connection -> Mass
   Storage, connect USB and run `sudo ~/.venvs/a7m3-usb/bin/python leer_logs.py recibo-v27-a` from the pack folder.
   Disconnect USB. Copy the three clips to the Mac.

## 8. Expected log (`recibo-v27-*/tmp_bt__mods__opengate_7m3.log`)

- On each ON: `OG_ON ... mode=R726 guard=on dfelog=off pal=refuse rcfit=auto held=0 ...` (`pace=` no longer
  appears; `held=0` means the previous OFF restored correctly).
- `apply mode=R726 tbl=95c68890281ff8ac ... tv=59.94 rcfit=auto` (`tbl=95c68890...` = v27 in RAM; `tbl=44d34e41...`
  is v26: that load does not count).
- `chk segs=27 stock=27 target=0 other=0 xsegs=15 xdirty=0` for R726/R731/R739 (other modes may show other segment
  counts; what matters is stock = segs, target=0, other=0, xdirty=0).
- R726: `final_rb=ok units=209 bytes=409 batches=16 tbb=14->0e ... st=ok`. R731 and R739: the same.
- A3rL17: `final_rb=ok units=208 bytes=260 ... code_units=2 icache=unverified tbb=14->33 ... st=ok`.
- On each OFF: `restore mode=<mode> ... units restored=<units> stock=0 skipped=0 err=0 ...` and `st=off`.
- `maps=` and `xsegs=` differ from v26 (v27 checks fewer modes); what matters is units, bytes, `err=0`, `st=ok`
  and `st=off`.
- `OG_CFG ... nothing_written` just before a recording means that mode was **not** applied (rule d).

## 9. Stop criteria (same as v26)

Warm reboot, frozen picture (live view not moving), exception/error screen, "Recovering data", card error, black
screen, REC refused, battery below 50 %, hot body. Also: any log line with `err=` other than 0, `st=refused...`, or a
`tbl=` other than `95c68890...`.

What to do: note what was seen. If the camera responds: back to stills, Mod Status OFF and read the log over USB
before pulling the battery. If it does not respond: pull the battery (everything returns to stock).

If the R726 clip differs from v26 (for example broken at 2/3 height, or with thin repeated lines): **stop and
report**; v27 writes the same as v26, so this should not happen.
