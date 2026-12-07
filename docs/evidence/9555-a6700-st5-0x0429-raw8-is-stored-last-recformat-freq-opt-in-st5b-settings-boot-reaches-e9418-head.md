# E9555 - ILCE-6700 `0x92840747` cmd `0x0429` (ST5) carries the stored `last_recformat_freq` (key `0x02cf1118`; `0x0a` on a PAL 100p camera); opt-in row ST5b behind `cp-adf-st5-freq10`. With IMG-4 and ST5b, a boot that loads stored settings follows the decoded upstream rows, without PROBE options, to the E9418 head (`0x9059000e` len 40, VDF cmd `0x020b`)

Date 2026-12-03. Static analysis of the hash-verified firmware 2.00 `appFw.so` and two simulator boots.
No camera write, no USB, SD, host `/dev/mem` or service mode. The owner read two camera menu settings,
read-only. Follows E9292 (ST5) and E9554 (IMG-4).

Labels: **[O]** observed, **[I]** inference, **[A]** assumption, **[U]** unknown. Addresses are
**ELF VAs** of `appFw.so` (Ghidra +0x100000).

Inputs: `appFw.so` SHA-256 `e65fd595052be5d0e98ce8000dfcb94f90a2f8309de70ef140375052009b0ef3`, extracted
read-only from the owner's `emmc-full.img` (nflasha15 `/lib/appFw.so`); original `Backup.bin`
`df999c8b26bed4007dee04c87633f63036a2426437c2360dc714c714f98689ee`; constructed type-1 Backup
`9b97a7813eadcde577e2c26333e3fc7653afc0c6fd3a25345cc01d26ec777e66` (E9554 section 4).

---

## 1. Result in brief

1. **[O]** With IMG-4 on (E9554), the settings-loading boot stops at head 19 on
   `0x92840747 len 10 src 0x81cf61d0 w0 0x0429200d w1 0x8001000a`, body `0d 20 29 04 0a 00 01 80 0a 00`.
   ST5 (E9292) pins `raw[8] == 0`, so this trips the named ST5 family tripwire.
2. **[O]** `raw[8]` is `to_vdf_frame_rate(last_recformat_freq)`: FUN_0358e564 (`0x348e564`) loads
   `*(this+0x1d0)` and calls FUN_031dc520 (`0x30dc520`), whose assertion path names it
   `model::vdf_frame_rate_t model::to_vdf_frame_rate(model::last_recformat_freq_t)`
   (`model_data_utility.cpp`, line 2006 = `0x7d6`). It is a 14-entry switch (table `0x3f37ba0`,
   bytes `3e 00 02 04 06 08 12 12 12 12 0a 0c 0e 10`) that returns inputs 0..5 and 10..13 unchanged and
   asserts on 6..9 and above 13.
3. **[O]** `last_recformat_freq` is `BKID_APP_last_recformat_freq` = `0x1118`, key **`0x02cf1118`**. Both the
   original and the constructed Backup store **`0a`**. The camera's menus show the NTSC/PAL selector set
   to PAL (it offers "change to NTSC") and a movie record frame rate of 100p.
4. **[I]** E9292's `raw[8] = 0` is the value of a boot that skipped the bulk settings read. This is the
   same mechanism as E9554 (C8863), now on a second, independent key.
5. Model: new opt-in `cp-adf-st5-freq10` (default off, needs `cp-adf-status-reply=on`) adds **ST5b** for
   exactly `raw[8] = 0x0a, raw[9] = 0` (no range, emulator AGENTS rule): LOW ack only, nothing published,
   own bound of 8. With the flag off, the ST5 family tripwire is byte-identical.
6. **[O] Boots (section 5):** ST5b acks (head 19 -> past). The boot then stops at lap-2 head 39 on the
   `0x90030001` pid `0x4022` body that the E9314 boot froze on, with byte-identical w0/w1/w2. With the later
   decoded upstream rows added (`cp-adf-img4022/4023/4084/40fb`, `cp-adf-svc909a-0127`, `cp-adf-svc0330`,
   `cp-adf-svc033f`, `cp-adf-so10`, `cp-vdf-timecode`), every one of them matched with no tripwire, and the
   boot stops at **head 32 on `0x9059000e` len 40, VDF cmd `0x020b`**: the same row and payload as the E9418
   stop. E9418 reached it with two PROBE options (`cp-adf-so10-vdf`, `cp-adf-svc0165-zero`). This boot used
   none (no `-zero`, `probe` or stand-in option).

## 2. Value domain [O]

| `last_recformat_freq` | FUN_031dc520 returns |
|---|---|
| 0, 1, 2, 3, 4, 5 | same value |
| 6, 7, 8, 9 | assert (`model_data_utility.cpp`:2006), usleep 100000, abort path `0x356ecd4` |
| 10, 11, 12, 13 | same value |
| > 13 | assert (same path) |

[U] The value names of `last_recformat_freq_t`: no `VAL_last_recformat_freq*` strings exist in this image.
[I] 0..5 and 10..13 are two rate families. This PAL 100p camera stores 10, so 10..13 are probably the
50 Hz family.

## 3. Sender path [O]

```
0x348e610: ldr w2, [x0, #0x1d8]; 0 -> b 0x348e564 ; 1 -> bl 0x348e5ec (0x0500 raw[8]=0) ; else ret
0x348e564: w0 = *(this+0x1d0); bl 0x30dc520 (to_vdf_frame_rate); store as raw[8]; bl 0x3496584 (lock 0xa8) -> 0x0429 sender
           if ((this+0x1c8) & ~2) == 0: bl 0x3496544 (0x0428, WAIT); then raw[8] = 1: bl 0x34965c4 -> 0x0500
```

The 0x0429 sender FUN_035b70dc goes through `send_no_wait_i` (E9292 section 3.1), so the faithful action is
an ack only. No direct `bl` reaches `0x348e564`; the only branch to it is the `b` at `0x348e624` in the
dispatcher above. Data pointers to it: none found in `.rela.dyn` [O-neg; register-indirect references are
not visible, H24].

## 4. Model change

`emulators/qemu-a6700/hw/arm/sony-a6700.c`, on top of E9554:

* Property `cp-adf-st5-freq10` (bool, default off). Startup error unless `cp-adf-status-reply=on`.
* CP state `adf_st5_freq10`, `adf_st5_freq10_acks`. The ST1..ST7 table and counters are unchanged.
* Classifier: inside the `cp-adf-status-reply` block, when the seven-row matcher misses and the property is
  on, an exact ST5b body is acked (`A6700_CP_ACT_ADF_STATUS_ACK`, `adf_status_row = NROWS`). The 9th match
  is the named tripwire "ADF status 0x0429 raw[8]=0x0a (ST5b): bounded at 8 acks, no more". Everything else
  falls through to the existing tripwires.
* Logs: its own ack line `adf-status ack ST5b (cmd 0x0429, len 10, raw[8]=0x0a) ... (row acks n/8)`. The
  heartbeat appends ` st5b acks n` only when the property is on.
* Snapshot: the CP state blob grows by two fields (as with every new opt-in row).

Object build of `hw/arm/sony-a6700.c` in a QEMU 11.1.4 tree: builds; the only warning (`-Wshadow` for `k`)
predates the change.

## 5. Run receipts

Host Windows + WSL (Ubuntu). Private build `~/qemu-a6700-build/wes1/qemu-11.1.4` (incremental rebuild with
this change), QEMU SHA-256 `b53186f17ee7c9df3d1520ec8868df373c6ac9a5c88ebacc54b194945d5e870d`. Same inputs and
cold start as E9554 section 8 (`--cold`, reason: the startup Backup is under test; `A6700_BACKUP` = the
constructed Backup). Both runs end on the 420 s host wall guard (`verdict guard`, not a guest result), with
the head unchanged through the last heartbeat. The E9554 IMG-4 run (`w-on`, ST5b off, head 19 on the ST5
family tripwire) is the control for run 1.

```
ON2="$CTL,cp-img-set-dispres0=on,cp-adf-st5-freq10=on"          # CTL: E9554 section 8
ALL="$ON2,cp-adf-img4022=on,cp-adf-img4023=on,cp-adf-img4084=on,cp-adf-img40fb=on,cp-adf-svc909a-0127=on,cp-adf-svc0330=on,cp-adf-svc033f=on,cp-adf-so10=on,cp-vdf-timecode=on"
venv/bin/python -m tools.research.a6700_run $A/w-st5b --machine-opts "$ON2" --timeout 420 --keep-big-logs --cold "<reason>"
venv/bin/python -m tools.research.a6700_run $A/w-all  --machine-opts "$ALL" --timeout 420 --keep-big-logs --cold "<reason>"
```

**Run 1 (`w-st5b`), [O]:** `img-set ack IMG-4 ... (row acks 1/8)`, then `adf-status ack ST5b (cmd 0x0429,
len 10, raw[8]=0x0a): [A] CP-side effect not modelled; message dropped after ack (row acks 1/8)`. Final
heartbeat `acks 101`, head 39, on `0x90030001 len 32 src 0x80020002 w0 0x40220005 w1 0x8000000c w2
0x01400000` ("not one of the four decoded TYPE_PARAM_SET rows"). These are exactly the words pinned by
`cp-adf-img4022` (E9316), which was off in this run.

**Run 2 (`w-all`), [O]:** ack lines from IMG-0, IMG-3, IMG-4, ST1, ST2, ST3 (x3), ST4, ST5b, ST6, ST7,
img-401c, img-queue (x6), img-4022, img-4023 (x2), img-4084 (x4), img-40fb (x2), svc 0x909C015B (x2),
svc 0x909A015A (x2) plus 0x0127, svc 0x92840747 (x6), svc 0x90040193 (x17), and `vdf 0x9059000e ack (cmd
0x0205 set_timecode, len 52)` with its 36-byte reply. **No `TRIPWIRE` line in the whole log.** Final heartbeat
`acks 156`, head 32, on `0x9059000e len 40 src 0x81cf61cd`, first 32 bytes
`cd 61 cf 81 a0 a0 a0 a0 01 00 28 00 18 00 00 00 28 00 00 00 7f 00 00 00 01 20 0b 02 10 00 01 00`
("not the decoded len 52 set_timecode row"), refused 32 times.

**Comparison with E9418 [O]:** E9418 section 1 item 2 reports the same stop: head 32, `0x9059000e` len 40,
src `0x81cf61cd`, payload `01 20 0b 02 10 00 01 00` after the dataflow header (VDF cmd `0x020b`). [I] The
settings-loading boot needs exactly IMG-4 and ST5b to rejoin the decoded upstream chain. Whether the rows
E9418's PROBE options acked (`0x011b`/`0x0160`/`0x0150`, `0x0165`) are absent from this boot or were not
reached is [U]. No ack line for them appears here.

## 6. Open items

1. **[U]** The names of the `last_recformat_freq_t` values (section 2).
2. **[U]** As in E9554, the settings-loader descriptor for `0x02cf1118` is not traced.
3. **[I]** Further rows past `0x020b` may carry settings. E9429 records that a zero-sync probe reply to
   `0x020b` poisons a scoped qid. `0x020b` is send-only per the machine source (FUN_035b141c), but its
   contract is upstream's open boundary, not this record's.
