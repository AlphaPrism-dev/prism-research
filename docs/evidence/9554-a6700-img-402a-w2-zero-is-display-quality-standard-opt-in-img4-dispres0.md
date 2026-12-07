# E9554 - ILCE-6700 `0x90030001` pid `0x402a` `PID_SET_DISP_RESOLUTION` with w2 = 0 is the normal body for a stored Display Quality of Standard; IMG-2's w2 = 1 is the body of a boot that skipped the bulk settings read. Opt-in row IMG-4 behind `cp-img-set-dispres0`

Date 2026-12-03. Static analysis of the hash-verified firmware 2.00 `appFw.so` plus one saved
simulator log. No camera write, no USB, SD, host `/dev/mem` or service mode. The owner looked at one
camera menu setting, read-only. The model change below was built into a private QEMU 11.1.4 tree and
booted twice on this branch (base `91969522`): a flag-off control and a flag-on run (section 8). Follows
E9270, E9274 and E9292.

Labels: **[O]** observed in bytes, disassembly, a guest/QEMU log or the machine source;
**[I]** inference from [O] facts; **[A]** a chosen value, not derived; **[U]** unknown.
Addresses are **ELF VAs** of `appFw.so` (Ghidra shows them +0x100000).

Inputs: `appFw.so` SHA-256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`;
original `Backup.bin` SHA-256 `df999c8b26bed4007dee04c87633f63036a2426437c2360dc714c714f98689ee`.

---

## 1. Result in brief

1. **[O]** The live request that stops a boot with the stored settings loaded is
   `dst 0x90030001, len 12, src 0x80020002, payload 05 00 2a 40 01 00 00 80 00 00 00 00`
   = TYPE_PARAM_SET, pid `0x402a`, w1 `0x80000001`, **w2 `0x00000000`**. IMG-2 (E9270 section 8.2)
   accepts only w2 = 1, so the request trips: "not one of the four decoded TYPE_PARAM_SET rows",
   32 trips in 120 s, head stuck at the request.
2. **[O]** The w2 byte comes from `set_disp_resolution_i` (encoder `0x34e29fc`). Its five inputs are
   `display_quality`, `usb_power_state`, `battery_inserted`, `power_supply_type`, `display_output`
   (signature string at `0x40bd188`, printed by the encoder's assertion path).
3. **[O]** For `display_output != 2`, `power_supply_type != 1` and not (battery 0 and USB power 1), the
   byte is **1 for display_quality 0** and **0 for display_quality 1 or 2**.
4. **[O]** `display_quality` is the `.bss` global `0x8d3d990`, stored under Backup key **`0x02cf047d`**
   (`BKID_APP_setting_display_quality` = `0x47d`). The original Backup stores `01`. The owner's camera
   shows **Standard** in its Display Quality menu, and the value-name table lists
   HIGH, STANDARD, INVALID in that order.
5. **[I]** E9270's w2 = 1 body is what a boot sends when the bulk settings read is skipped and the
   global keeps its zero (High) value. A boot that loads the camera's stored settings sends w2 = 0.
   This is a second display configuration, the case IMG-2's own comment asks to be allowed to trip
   before widening.
6. Model: new opt-in `cp-img-set-dispres0` (default off, needs `cp-img-set-ack=on`) adds **IMG-4**
   `0x402a / 0x80000001 / 0x00000000`: ring ack only, nothing published, bounded at 8 on its own
   counter. With the property off, the behaviour and every log line are byte-identical.
7. **[O] Booted (section 8):** with the constructed settings-loading Backup on this branch, the flag-off
   control stops at `0x402a` w2 = 0 (IMG-2 refusal). With the flag on, IMG-4 acks it and the head
   advances 7 -> 19 through IMG-3, ST2, ST3 (twice), ST4 and the upm/notify acks. The next stop is
   `0x0429` (ST5) with `raw[8] = 0x0a` where ST5 pins `0x00` (open item 5).

## 2. Sender and encoder [O]

* Sender `0x3500a68` builds the 12-byte body: `+0` u8 5, `+2` u16 `0x402a`, `+4` = c[0] (the w1 word),
  `+8` zeroed and then written by the encoder. Its only caller is lock wrapper `0x3499404`
  (lock 10 / `0x2f`), called from `0x324e020` in `sequence_display_setup::run()` (`0x324dd84`) and from
  `0x32340bc` (function `0x3234054`).
* At `0x324e020` the struct is `c = {this[444], this[504], this[520], this[524], this[508], this[464]}`,
  and the encoder receives `(c[1], c[2], c[3], c[4], c[5])`.
* `this[464]` (+0x1d0) is what `run()` logs as `set panel out:sel[%d]`, so E9270's "sel" is the
  `display_output_t` argument. The `0x402a` send at `0x324e020` is reachable only on the
  `this[464] == 1` branch (`0x324de58`).
* Send-only, as E9270 established: zero reply length and a NULL reply pointer at `0x3500ad4`/`0x3500ad8`,
  helper `0x34f2360`.

Encoder `0x34e29fc`, complete decision tree (a = display_quality, b = usb_power_state,
c = battery_inserted, d = power_supply_type, e = display_output):

| Order | Condition | w2 byte |
|---|---|---|
| 1 | e == 2 | 0 |
| 2 | d == 1 | 1 |
| 3 | c == 0 and b == 1 | 1 |
| 4 | a == 1 | 0 |
| 5 | a == 0 | 1 |
| 6 | a == 2 | 0 |
| 7 | otherwise | assert (`infra_wrapper_imaging_ipsx_sa_dz_sp_pp_branch.cpp`:10642), usleep 100000, abort path `0x356ecd4`; no write |

## 3. The display-quality input [O]

* `run()` copies display_quality into `this[504]` at `0x325d970`, from pointer getter `0x2f81bb8`,
  which returns `0x8d3d990` (`.bss`, zero at load). Accessors: setter `0x2e9abec`, value getter
  `0x2e9abf8`.
* BKID name table `0x494ef00..0x4961ac0` (4,796 entries `{u32 id, u32 name_len, ptr name}`):
  `BKID_APP_setting_display_quality` = `0x47d`. Cross-check: `BKID_APP_setting_file_format` = `0x1fe`,
  matching the known key `0x02cf01fe`. Key = `0x02cf047d` [I: same module as every `BKID_APP_*` entry].
* Value-name table `0x4941ed0`: `VAL_setting_display_quality_DISPLAY_QUALITY_HIGH`, `_STANDARD`,
  `_INVALID`, `_PRM_ALL`, directly after `power_supply_type`'s names. [I] Indexed by value:
  0 = HIGH, 1 = STANDARD, 2 = INVALID. Confirmed by the camera showing Standard with stored 1.
* The bulk settings loader (`0x31c1078..0x31c114c`) walks the descriptor list at `0x138bf930`
  (`+20` key, `+26` size, `+32` destination) and calls `0x356eefc(keys, ptrs, sizes)`.
  **[U]** The node linking `0x02cf047d` to `0x8d3d990` was not traced (nodes are built at runtime).

## 4. Live receipt

AP-only boot, owner's QEMU 10.0.0 tree at machine source `2ad65df`, original firmware executables,
`cp-peer-stage=3` with the cp-* replies through `cp-adf-status-reply=on`. The startup Backup was a
**diagnostic constructed input**: one change to the raw boot-packet type (4 → 1 at Backup offset
`0x4cedc`, first-map checksum updated), which takes the boot through the bulk settings read that
model boot type 2 skips (gate at `0x31c1078`). This is not a recovered cold-boot state.

* [O] `0x40b8` arrives first with w2 = 0. Its sender (`0x34f5a14`) writes w2 = 1 only when its
  second input (`this[464]`) is zero, so sel != 0, consistent with the `this[464] == 1` branch.
* [O] `0x402a / 0x80000001 / 0` arrives next and trips IMG-2 (section 1).
* [O] None of the owner's 20 earlier local runs reached a `0x402a` record, so there was no local w2 = 1
  control. E9270's w2 = 1 body came from a different configuration.

## 5. Model change

`emulators/qemu-a6700/hw/arm/sony-a6700.c`: 114 added lines, no removed lines.

* Machine property `cp-img-set-dispres0` (bool, default off). Startup error unless
  `cp-img-set-ack=on`.
* CP state: `img_set_dispres0` and `img_set_dispres0_acks`. The IMG-0..IMG-3 table, its matcher and
  the `img_set_acks[4]` counters are unchanged.
* Classifier, `0x90030001` case: when the four-row matcher misses and the property is on, an exact
  IMG-4 match is acked (`A6700_CP_ACT_IMG_SET`, `img_set_row = A6700_CP_IMG_SET_NROWS`). The 9th match
  is the named tripwire "IMG-4 (0x402a w2=0): bounded at 8 acks, no more". Anything else falls through
  to the existing chain unchanged.
* Logs: its own ack line `img-set ack IMG-4 (... row acks n/8)`. The heartbeat appends
  ` img4 acks n` only when the property is on.
* [A] Bound 8, like the other rows.
* Snapshot: the CP state blob grows by two fields, so rungs saved before this change need re-saving
  (as with every new opt-in row).

Checks: object build of `hw/arm/sony-a6700.c` in a QEMU 11.1.4 tree after `install_machine.sh`, before
and after the change. Both build; the only warning (`-Wshadow` for `k`) predates the change. Full build
and boots: section 8.

## 6. Expected next rows (written before the first IMG-4 run)

From the same receipt, the pending list behind the `0x402a` head (`peer pending slot` records) is,
in order: [O]

| idx | Request | Expected handling with the upstream options |
|---|---|---|
| 7 | `0x92840747` cmd `0x014c` (ST3), len 40, src `0x81cf61cd`, first 16 bytes `0d 20 4c 01 28 00 01 80 07 01 01 00 00 00 00 00` | `cp-adf-status-reply` ST3, but only if bytes `0x10..0x1f` match E9273 (`80 02 e0 01`, then zero). The log shows only the first 16 bytes [U] |
| 8 | `0x90030001` pid `0x40af` / 0 / 0 | IMG-3 |
| 9 | `0x92840747` cmd `0x013d` (ST2) `00 01`, len 10 | `cp-adf-status-reply` ST2 |
| 10, 15 | `0x9092083f` `0x0254`, len 8 (w1 `0x249` is a value not seen before) | the existing upm forward ack |
| 11, 16 | `0x9092083f` `0x0255`, len 36 | the existing upm forward ack |
| 12, 18+ | `0x92b4086f` w0 `0x2300`, len 1504 | the existing libObj ack |
| 13, 14 | `0x92a208fc` w0 0, w1 4, len 96 | the existing off-sequence notify ack |
| 17 | `0x912503d0` cmd 4, len 8 | the stage-3 cmd-4 reply `{4, 0}` |

The next run compares its receipt with this table.

## 7. Open items

1. **Answered (section 8):** a boot on this branch that loads stored settings reaches `0x402a` with
   w2 = 0. It trips IMG-2 with the flag off and passes IMG-4 with the flag on.
2. **[U]** The settings-loader descriptor node for `0x02cf047d` (section 3).
3. **[U]** Which startup input is closer to a real cold boot: upstream's rebuilt Backup or a boot that
   loads stored settings. The constructed input in section 4 is diagnostic only.
4. **[I]** Other display-configuration-derived rows (IMG-3 `0x40af`, the E9310 queue) may also change
   when settings are loaded. Let them trip before widening, as for IMG-2.
5. **[U]** The `0x0429` (ST5) argument: `raw[8]` is the low byte of `FUN_031dc520(*(param+0x1d0))`
   (E9292 section 3.4; Ghidra `0x31dc520`, ELF `0x30dc520`). E9292 observed `0x00`; this boot sends
   `0x0a`. The value domain of that function and the source of `param+0x1d0` are not decoded here.
   [I] A second stored-setting dependence like `0x402a` is likely but not shown.

## 8. Run receipt (control and IMG-4)

Host: Windows + WSL (Ubuntu), private build `~/qemu-a6700-build/wes1/qemu-11.1.4` from
`emulators/qemu-a6700/build_qemu.sh` on this branch. QEMU SHA-256 `7b581dadaef4a2da386970b6a2f4a602485e7cb2db3c3555772ed333bb0e5232`.
`strings $QBIN` shows `cp-img-set-dispres0`. Inputs: the default `emmc-full.img`, `vmlinux.bin`,
`cxd90057.dtb`, `initrd.img`, `av-cam.bin` and `kemco.txt` (all PASS in `a6700_preflight`).
`A6700_BACKUP` = the constructed type-1 Backup of section 4 (SHA-256 `9b97a7813eadcde577e2c26333e3fc7653afc0c6fd3a25345cc01d26ec777e66`,
recorded on the source host). Both runs are observer-free cold boots (`--cold`, reason: the startup
Backup is under test). Both end on the 420 s host wall guard (`verdict guard`, not a guest result),
with the head unchanged through the last heartbeat (control at head 7, IMG-4 run at head 19).

```
export QBIN=$HOME/qemu-a6700-build/wes1/qemu-11.1.4/build/qemu-system-aarch64
export A6700_BACKUP=$PWD/artifacts/a6700-boot/analysis/<constructed>/Backup-type1.constructed.bin
BASE="gpe-execute=on,gpe-draw=on,hwtimer-irq=on,sfifo-complete=on,sysv-clock=on,adc-complete=on,gpio-model=on,crypt-window-wait=on,cp-stub=on,pcie-ep=on,pciedma=on,cp-peer=on,cp-peer-stage=3,cp-opt-reply=on,cp-capid-reply=on,cp-capidtbl-reply=on,cp-seq-reply=on,cp-dmm-reply=on,cp-osd-reply=on,cp-icdt-reply=on,cp-adf-016a-reply=on,cp-dmatx=on,cp-adf-async=on,cp-img-set-ack=on"
CTL="$BASE,cp-adf-status-reply=on,cp-adf-st5=on,cp-adf-st6=on,cp-adf-st7=on,cp-adf-svc909c=on,cp-adf-svc909a=on,cp-adf-svc9284=on,cp-adf-svc9004=on,cp-adf-img401c=on,cp-adf-img404e=on,cp-adf-img4043=on,cp-adf-img4070=on,cp-adf-img4028=on,cp-adf-img409c=on,cp-adf-svc9004-4037=on"
ON="$CTL,cp-img-set-dispres0=on"
venv/bin/python -m tools.research.a6700_run $A/w-ctl --machine-opts "$CTL" --timeout 420 --keep-big-logs --cold "<reason>"
venv/bin/python -m tools.research.a6700_run $A/w-on  --machine-opts "$ON"  --timeout 420 --keep-big-logs --cold "<reason>"
```

**Control (flag off), [O]:** IMG-0 (`0x40b8`/0/0) acks, then lap-2 head 7 is
`0x90030001 len 12 src 0x80020002 w0 0x402a0005 w1 0x80000001 w2 0x00000000`, payload
`05 00 2a 40 01 00 00 80 00 00 00 00`: "not one of the four decoded TYPE_PARAM_SET rows (IMG-0..IMG-3)",
32 trips, no ack. The ring fills behind it (heartbeat `acks 69`, head 7). This is the section 4 receipt,
reproduced on this branch.

**IMG-4 (flag on), [O]:** `img-set ack IMG-4 (PID 0x402a, w1=0x80000001 w2=0x00000000): TYPE_PARAM_SET
consumed, nothing published (row acks 1/8)`, head 7 -> 8. Then, in order:

| head | Request | Handled by |
|---|---|---|
| 8 -> 9 | `0x90030001` `0x40af`/0/0 | IMG-3 |
| 9 -> 10 | `0x92840747` `0x013d`, len 10 | ST2 |
| 10 -> 11 | `0x9092083f` `0x0254` w1 `0x249`, len 8 | upm forward ack |
| 11 -> 12 | `0x9092083f` `0x0255`, len 36 | upm forward ack |
| 12 -> 14 | `0x92a208fc` w0 0, w1 4, len 96 (x2) | off-sequence notify ack |
| 14 -> 15 | `0x9092083f` `0x0254` w1 `0x52` | upm forward ack |
| 15 -> 16 | `0x92840747` `0x014c`, len 40 | ST3 (the full 40-byte body matched; section 6's [U] is now [O]) |
| 16 -> 17 | `0x9092083f` `0x0255` | upm forward ack |
| 17 -> 18 | `0x92840747` `0x011a`, len 14 | ST4 |
| 18 -> 19 | `0x92840747` `0x014c`, len 40 | ST3 (second byte-identical body, as E9273 expects) |

Head 19 stops on `0x92840747 len 10 src 0x81cf61d0 w0 0x0429200d w1 0x8001000a`, body
`0d 20 29 04 0a 00 01 80 0a 00`: the named tripwire "a 0x0429 / 0x0500 / 0x0147 shape whose body is not
the exact status row". ST5 (`cp-adf-st5`, E9292) pins `raw[8] == 0`; this boot sends `0x0a`
(open item 5). Heartbeat `acks 81`, head 19.

**Comparison with section 6 [O]:** every request that section 6 lists ahead of the stop was handled
by the row it names (IMG-3, ST2, ST3, the upm forwards with the new w1 `0x249`, the off-sequence notify).
The order differs from the `2ad65df` receipt; the cmd-4 and libObj requests were not reached before
head 19.

**Flag-off equivalence:** the control's refusal text matches the section 4 receipt byte for byte,
except for head/tail indices and the payload PA.

