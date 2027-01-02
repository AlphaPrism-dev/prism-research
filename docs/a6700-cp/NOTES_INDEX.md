# ILCE-6700 decoding notes: index and persistence status

The working notes under `artifacts/a6700-boot/analysis/notes/` are git-ignored and local only (273 folders plus a
`README.md`, about 4.3 GB on 2026-12-14, almost all of it in `ilce7m4re-audit-20261213/`). Nothing there is deleted; this tracked index
says what each folder holds and whether its decodings are durable. Owner rule (2026-12-10, [AGENTS.md](AGENTS.md#the-loop)
loop step 5): a decoding that lives only in a notes folder is not durable; it goes into the annotation ledger, a record,
a run note or a frontier row. The local `notes/README.md` keeps its older one-line-per-note list.

Status words: **persisted** (its decodings are in the cited records, ledger entries or rows), **superseded** (its
question was answered or replaced by the cited records; leftover leads are listed only when they still matter),
**open** (it holds decodings that are not durable yet; listed below under "Pending persistence"),
**open (coordinator)** (today's folders; the coordinator persists them). Sizes from `du -sh` on 2026-12-14. Record
ids resolve with `python -m tools.research.knowledge_map query E<id>`.

This Mac is the record host since 2026-12-14: the 235 folders of the Windows/WSL desktop were added that day (second
table); the desktop's text run receipts are in `artifacts/a6700-runs-desktop/` (git-ignored; lookups need
`A6700_RUNS=<checkout>/artifacts/a6700-runs-desktop/a6700-runs`). A folder id is the working id of its round, not always
a record id: several numbers were later taken by records of other areas (E9573 uxcscn, E9884 libmpr), and the
2026-12-10 working ids E9672-E9765 were consolidated into lower record numbers.

## Folders: first pass (2026-12-01..07 and 2026-12-13/14)

| Folder | Date | Topic | Status | Size | Key files |
| --- | --- | --- | --- | --- | --- |
| `bonobo-20261214` | 2026-12-14 | Bonobo SIO peer follow-up | open (coordinator) | 24K | 1 note |
| `ddr-20261214` | 2026-12-14 | DDR controller/PHY contract (NEXT_SESSION step 2) | open (coordinator) | 4.1M | 4 notes, 40 files |
| `dwc3-20261214` | 2026-12-14 | fastboot DWC3 session (NEXT_SESSION step 4) | open (coordinator) | 0B | empty |
| `f26-20261214` | 2026-12-14 | F26 DWC3 M2 | open (coordinator) | 0B | empty |
| `ilce7m4re-audit-20261213` | 2026-12-13 | ILCE-7M4-RE port audit and MERGE/MERGE2 reports (E6700002-E6700011 stream work, binaries) | open (coordinator) | 4.2G | `merge_report.md`, `merge2_report.md`, 21 notes |
| `defon-all-20261213` | 2026-12-13 | plans for the "everything default-on" change (Pi C and runner plans) and a read-only fact gathering on runs `gate-m6c`/`gate-m6e` (AP liveness after the first frame, control input paths) | open | 208K | `plan_pi_c.md`, `plan_pi_runner.md`, `facts_sonnet.md` |
| `wifi-shell-20261213` | 2026-12-13/14 | live AP/CP reads through the Wi-Fi diagnostic shell; source of E6700012-E6700018 and of the E6700019 backlog; 2026-12-14 CP Debug Monitor session | open | 768K | `AP_FINDINGS.md`, `CP_FINDINGS.md`, `EMULATOR_BACKLOG.md`, `cp_dbgmon_live.md`, `cp_live_dynamics.md`, `hwmap_live.md`, `keypath_pi.md`, `keysrc_pi.md` |
| `e6700007` | 2026-12-13 | BODYDATA re-decrypt helper scripts | persisted (E6700007) | 20K | `scripts/*.py` |
| `e9566` | 2026-12-07 | live state-3 versus emulator comparison | persisted (E9566 section 8) | 8K | `state3-vs-sim.md` |
| `e9554` | 2026-12-07 | E9553 open-boundary run r3, static decodes of `process_power_on` / `FUN_01a0b00c`, live state-3 review. Folder id predates the record numbering: record E9554 is a different subject | persisted (E9553, E9567, E9572, E9566) | 60K | `NOTES.md`, `STATIC_PPO.md`, `STATIC_PPO2.md`, `LIVE_STATE3.md`, `cosim.sh` |
| `e9558` | 2026-12-07 | which future `boot_start_seq` waits on (Ghidra `0x02f48814`) (folder id predates record E9558) | persisted (E9420, E9567) | 12K | `STATIC_FUTURE.md` |
| `e9559` | 2026-12-07 | sequence worker threads and the 30-slot queue manager (folder id predates record E9559) | persisted (E9567: manager layout, worker loop `FUN_03391494`), one leftover below | 24K | `STATIC_WORKER.md` |
| `e9555`, `e9557`, `e9560`, `e9561` | 2026-12-07 | co-sim launch wrappers of the same round (folder ids predate the records of those numbers) | persisted (E9567, E9572) | 4-8K each | `cosim.sh`, `launch*.sh` |
| `e9551`, `e9552`, `e9553` | 2026-12-06 | co-sim runs r1/r2: gate logs, harness, model logs (MTG RECV tick, Icdt refusal, UI-thread stall) | persisted (E9551, E9552, E9553) | 1.7M, 2.6M, 16M | `cosim.sh`, `r*/` receipts |
| `e9516`, `e9517`, `e9518`, `e9519` | 2026-12-02/06 | `init_hdmi` and ADF readiness co-sim runs: launchers, gate generators, gate logs | persisted (E9516-E9519; E9517 is superseded by E9518 in the map record status) | 4K-336K | `cosim.sh`, `mk_gates.py`, `logs/`, `cp_pc_gates.log` |
| `e9502`, `e9503`, `e9507`, `e9513` | 2026-12-02 | CP GPE FIFO/sync probes, boot phase task, Backup item `0x00FA006C`: wrappers, read-only QMP samplers, scans, gate logs | persisted (E9502, E9503, E9507, E9513) | 12K-176K | `cosim.sh`, `cpq_*.py`, `*_scan.py`, gate logs |
| `e9405` | 2026-12-02 | frame-loop breakpoint helper | persisted (E9405) | 8K | `bp_frameloop.py` |
| `m0` | 2026-12-02 | `sequence_boot::run_i` gate list (working addresses) | persisted (E9392, E9420) | 4K | `2026-12-02_run_i_gate_list_working.md` |
| `m1` | 2026-12-02 | M1 time base decision | persisted (E9393) | 12K | `2026-12-02_m1_timebase_decision.md` |
| `m4` | 2026-12-01/02 | M4 config-E gate probe and NB header scan scripts | persisted (E9398, E9409) | 16K | `*.py`, `*.sh` |
| `f17` | 2026-12-02 | F17 bell path handoff | persisted (E9376, E9410-E9412) | 4K | `2026-12-02_handoff.md` |
| `f25` | 2026-12-01..03 | CP OctalSPI waits, STIG/RDID, NB load-boot, MMIO trace, GIC abort, store-loop window, log channel `0x8F013A` | superseded (E9351-E9358, E9397, E9398, E9409, E9423, E9428: the Adam boot contract and `adam-stub`) | 1.0M | 17 notes, `README.md`, disassembly dumps, scripts |
| `f12` | 2026-12-01/02 | F12 head-28: the len-52 sender of `0x9059000e`, the `0x033f` sender identity, send-only rows | superseded (E9348, E9362, E9364, E9365; F12 frozen) | 68K | 11 notes, `README.md` |
| `f27` | 2026-12-01 | SD slot plan and the rm2 binding in the Backup keys | superseded (E9461) | 8K | 2 notes |
| `f28` | 2026-12-01 | F28 stall after `[UDTR_MEDIA] end`: the `Created.` dump trigger | open | 12K | `2026-12-01_f28_stall_wait_static.md`, `ap_task_walk.py` |
| `pcie` | 2026-12-01 | AP PCIe error survey (link-speed retry, STALL lines) | persisted (E9344, E9349) | 8K | `2026-12-01_pcie_survey.md` |
| `strategy` | 2026-12-02 | A6400 versus A6700 approach review | superseded (process decisions now in [AGENTS.md](AGENTS.md) and the owner decisions) | 20K | `2026-12-02_a6400_vs_a6700_approach_review.md` |

Counts of this table (grouped rows counted per folder): 5 open (coordinator), 3 open, 26 persisted, 4 superseded; 38
folders.

## Folders: desktop transfer (2026-12-08..13, added 2026-12-14)

"Residual" is the number of hex addresses (5 to 9 digits) in the folder's notes that occur in no a6700 record, no map
source, no annotation ledger, no frontier table and no run note (a rough measure: values and sizes count too).

| Folders | Dates | Topic | Status | Size | Notes |
| --- | --- | --- | --- | --- | --- |
| `e9572`, `e9575`, `e9579`, `e9581`, `e9585`, `e9590`, `e9591`, `e9597` | 2026-12-08 | co-sim launch wrappers | persisted (records of the same ids) | 3-4K each | `launch*.sh` |
| `e9580`, `e9584`, `e9586`-`e9589`, `e9592`-`e9596`, `e9598`, `e9599` | 2026-12-08 | bell channel 1, AWAIT<1>, `0x0119` handler, VDF `0x0101` delivery, panel reverse, Icdt, VPH sync, CP gaps | persisted (records of the same ids) | 6-43K each | one note each |
| `e9574`, `e9576`, `e9577`, `e9578`, `e9582` | 2026-12-08 | `run_i` static, receive blocker, bell latency and pulse, ring channel 1, AWAIT<1> blocker (working ids without a record) | persisted (consolidated into E9575, E9580, E9581, E9592; residual 44, 51, 0, 25, 22) | 11-39K | one or two notes each |
| `e9573` | 2026-12-08 | osdTrans `0x2002` / Icdt q=5 static contract, q5 model survey (id taken by uxcscn record E9573) | superseded (E9594, E9647) | 49K | `osdtrans_0x2002_static.md`, `q5_model_survey.md` |
| `e9600`-`e9629`, `e9632`-`e9636`, `e9639`-`e9644`, `e9646`, `e9647` | 2026-12-08/09 | VPH/VDF/DevPanel chain, F29, F30/F31 opening (one folder per record) | persisted (records of the same ids; largest residuals `e9601` 46, `e9611` 38) | 3K-788K | one note each, gate files, scripts |
| `e9630`, `e9631` | 2026-12-09 | why DevPanel parks `0x0119`; accessor builder | persisted (E9637, E9638; residual 0) | 23-28K | one note each |
| `e9648` | 2026-12-09 | CP clock contract | persisted (F31 rows, map, E9794) | 5K | `e9648_clock.md` |
| `e9649`-`e9652` | 2026-12-09 | F31 offline, F31-H8 static, fbChange producer, hub notifier | persisted (F31 rows and CP ledger cite `note:E9649`..`note:E9652`; no record) | 18K-590K | one note each, scripts |
| `e9659`-`e9662`, `e9664`, `e9666`-`e9670` | 2026-12-09/10 | CP boot type, OSD pin gate, F31-H8 anchor, OSD notify ring, kind-7 handler, VEF SetPath, `0x00C00695` path, OSD pin handshake | persisted (records of the same ids; `e9662` in E9663); large residuals `e9669` 350, `e9670` 159, `e9666` 165, `e9667` 52, `e9668` 84, `e9664` 116 | 0-7.7M | `notes.md`, `handoff.md`, `WORKING_ID.md` |
| 2026-12-10 working round (89 folders, table below) | 2026-12-10 | VEF SetPath, F31-H8 producer, OSD pin chain, AP/CP set path | open | 2K-414K | `notes.md` each |
| `e9737`, `e9755` | 2026-12-10 | OSD pin forward chain; AP live-view VEF set path | persisted (records of the same ids) | 8-35K | `notes.md` |
| `f31h14`, `p9771a`, `p9771b`, `p9772a`, `e9770`, `e9771`, `e9773` | 2026-12-10/11 | capcon `0x3003`, SYS_EVENT op 3, mode sequencer module 3, MTG reference V, LIF sub-state | persisted (E9768, E9770-E9773, RUN_NOTES); `p9771b`/`p9772a` keep raw trace tables (residual 461/272) | 4K-508K | gate files, `notes.md` |
| `e9798`, `e9800`-`e9810`, `e9812`-`e9820` | 2026-12-11 | F29-H4, front-media, board daemon, vcom peer, stand-in wake fires, head advance | persisted (records of the same ids; E9817/E9818 are superseded by E9819 in the map) | 2-86K | `notes.md` |
| `e9862`-`e9883` (21 folders) | 2026-12-12 | SIO, VPH wake, bell line, VPH timing, sibling ports, OSD post gate, Bonobo peer, display output, video output units | persisted (records of the same ids; `e9874` in E9877/E9880/E9883, `e9878` in E9879); large residuals `e9873` 424, `e9879` 74, `e9881` 65 | 6K-15M | run notes, specs |
| `e9884` | 2026-12-12 | E9883 follow-ups: frame status, AP after GO, `0xF4810000` driver second pass, VOUT stop, next-run plan (id taken by libmpr record E9884) | open (driver decode persisted 2026-12-14, rest pending) | 82K | `frame-status.md`, `ap-after-go.md`, `f481-driver-2.md`, `vout-stop.md`, `next-run-plan.md` |
| `e6700001`, `e6700002` | 2026-12-13 | first co-sim frame; ILCE-7M4-RE audits | persisted (E6700001; E6700002-E6700006, residual 156 in the audits) | 82-237K | `notes.md`, `audit-*.md` |
| `bionz-x-research-notes` | 2026-12-11/12 | older copy of the desktop's `bionz-x-research/notes/` folders `e9799`-`e9861`, `e9872`, `scripts` | persisted (records of the same ids; duplicate tree) | 675K | 50 subfolders |
| `cp_waits`, `p003-rungs` | 2026-12-09 | `a6700_cp_waits` outputs for rung e9590 and p003; rung manifests | persisted (tool receipts, no decodings) | 72K-1.9M | `*.json`, `*.txt` |
| `perf` | 2026-12-09 | workflow, run-time and RE-pipeline reviews | superseded (DEV_FRICTION, AGENTS, tools) | 409K | `runtime_analysis.md`, `re_pipeline_review.md` |
| `f152` | 2026-12-09 | friction F-152 comparison scripts | superseded (scripts only) | 2K | `scripts/` |

Counts of this table: 142 persisted, 3 superseded, 90 open (the 89 of the 2026-12-10 round and `e9884`); 235 folders.
Both tables: 168 persisted, 7 superseded, 93 open, 5 open (coordinator); 273 folders.

### 2026-12-10 working round (open)

Working ids E9672-E9765 and P9748-P9764 of one day. Their results were consolidated into records E9663-E9671, E9737,
E9745, E9750 and E9755, which cite many of these folders by name, but most of the decoded addresses are in no record.
Residual per folder in parentheses.

| Topic | Folders (residual) | Consolidated into |
| --- | --- | --- |
| VEF command classes, SetPath leg, item flag `+0x11`, SubsystemFactory callers, PathProcessPrms | `e9672` (169; class descriptors persisted 2026-12-14), `e9674` (6), `e9676` (106), `e9677` (165), `e9678` (17), `e9679` (13), `e9680` (5), `e9681` (52), `e9682` (95), `e9683` (14), `e9684` (74), `e9685` (28), `e9686` (50), `e9687` (40), `e9688` (45), `e9689` (61), `e9690` (97), `e9691` (93), `e9692` (104), `e9693` (92), `e9694` (11), `e9696` (13), `e9734` (78), `e9735` (80) | E9668, E9745 |
| AP ObjMsg producers, `ObjAvAdjCtrl` creation and rung read | `e9695` (79), `e9697` (45), `e9698` (103) | none (no record matches) |
| `0x00C00695` message format and send path | `e9701` (104), `e9702` (105), `e9703` (10), `e9704` (85) | E9669 |
| F31-H8 per-frame producer `{0x2001, 0xF01D}`, routing entries, PinSend census, VDF pump senders, RAM state at `f085-e81501` | `e9673` (174), `e9675` (28), `e9699` (50), `e9705` (65), `e9706` (80), `e9708` (92), `e9709` (75), `e9711` (104), `e9715` (63), `e9725` (69), `e9726` (94), `e9728` (3), `e9717-verify` (3) | E9663, E9664, E9665 |
| OSD notify ring, kind-7 handler and pins, InfoNum writer, gated cold boot `e9718-g1` | `e9700` (13), `e9707` (4), `e9710` (9), `e9712` (36), `e9713` (2), `e9714` (39), `e9716` (67), `e9718` (8), `e9719` (26), `e9720-verify` (1), `e9721` (63), `e9722` (50), `e9723` (38), `e9724` (70) | E9666, E9667, E9670, E9671 |
| OSD pin forward chain, eye-sensor and panel-open consumers | `e9727` (25), `e9727-verify` (23), `e9729` (script), `e9730` (8), `e9731` (58), `e9733` (96), `e9736` (46) | E9737 |
| AP set-path builder, CP live-view set path, AP sequences in the window | `e9738` (0), `e9739` (67), `e9740` (36), `e9741` (9), `e9743` (30), `e9744` (data), `e9746` (31), `e9747` (20), `e9749` (35), `e9754` (2), `e9758` (9), `e9759` (22), `e9765` (script), `p9748` (59), `p9750` (36), `p9751` (19), `p9752` (0), `p9753` (25), `p9756` (43), `p9757` (28), `p9760` (42), `p9761` (99), `p9764` (signatures) | E9745, E9750, E9755 |
| F31-H10: mode dial and Photo/Video/S&Q ring as a missing input | `e9763` (10) | F31-H10 row |

## Persisted in this pass (2026-12-14)

CP annotation ledger (`docs/map/annotations/cp.toml`, written with `annotations add cp ... --no-apply`; the derived
Ghidra is not touched, the coordinator runs `python -m tools.research.annotations apply cp`):

- functions `0x5F39E4` `Shell::shell_add_cmd_list_specified`, `0x5F39B0` `Tomco::on_console_enable` (E6700016);
- data labels `0x011C709C` `g_shell_cmd_lists`, `0x019DBB64` `g_console_enable`, `0x019DBB68` `g_shell_initialised`,
  `0x019DBB6C` `g_shell_cur_cmd_list`, `0x0263BF50` `g_shell`, `0x000E0000` `g_klog_ring` (E6700016);
  `0x010AF9B8` `g_cp_msg_fifo`, `0x010AF9C0` `g_cp_msg_fifo_hdr` (E6700015); `0x01AD4000` `g_mmu_l1_main`,
  `0x010A3000` `g_mmu_l1_image2`, `0x00108F1C` `g_ttbr0_word` (E6700014).

Second pass (2026-12-14, same rules): CP ledger data labels for the 20 VEF command-class descriptor records of
`e9672/notes.md` (`VEF_SystemCmdInit_desc` `0xD286BC` ... `VEF_VefPathCmdSetLut_desc` `0xD23D70`, each with its
`{cat, sub}` serializer stub in the comment; evidence `note:E9672`), and the `0xF4810000` driver decode of
`e9884/f481-driver-2.md` (F31-H37; evidence `note:E9884`): data labels `F481_serial_ctrl` `0x036114B8`,
`F481_serial_ctrl_vtbl` `0xE7F7E0`, `F481_script_engine0/1` `0x03611678`/`0x03611728`, `F481_poll_item_reg60`
`0x011A8810`; functions `F481::poll_reg60_done` `0xBE4228`, `F481::item_write_buffer` `0xBE6902`, `F481::item_read`
`0xBE6D8A`, `F481::item_conditional` `0xBE7144`. `annotations check` warns that `note:E9884` "now has a record": that
record is the unrelated libmpr E9884 (id collision), so the warning is a false positive until a record is written.

## Pending persistence

For the coordinator. Each item names the decoding and its source file (paths relative to the notes folder).

1. **Ledger refused, ARM-state code [U]** (record exists, entry needs a decision): the `annotations` code check reports
   `undecodable`, `in-data` or `mid-instruction` for these E6700016/E6700014 functions, so they are not in the ledger:
   `0x6005CC` shell `d`/`db`/`dw`/`dl` handler, `0x600698` `w*` handler, `0x600324` hexdump helper, `0x5F4E74` shell task
   entry, `0x5F3B08` line callback, `0x5F4940` dispatcher, `0x5F4034` executor, `0x5F3B38` console gate (called at
   `0x5F5898` from boot init `0x5F5880`), `0x010A8000` second-image MMU entry, `0x0060F358` per-core TTBR setter. Either
   the shell module is ARM state (the index decodes Thumb), or the addresses need a re-check on the derived Ghidra (8093).
2. **CP Debug Monitor, live 2026-12-14** (`wifi-shell-20261213/cp_dbgmon_live.md`, raw captures in
   `artifacts/dumps/a6700-hwinv-20261213/`; no record yet, camera observation, so a record is needed): delivery through
   `sndcmd.elf --ibfile F 0x90BE609C` reaches the Debug Monitor callback `0x1A6D38` with the text intact (argc
   `0x016E5E40`, argv `0x016E5E44..` = `0x01E15140 + 4*i`; no 0x18-byte header); current group `0x016E5EC4` (`*stp` = 34);
   `testcmd.elf` does not deliver the string unchanged; the buffer is freed after the callback (fill `0x77777777`);
   printf-class handlers write the klog ring (`GOLK`, write offset `+4`, data `+0x10`, capacity `0x1FFF0`); "none"-class
   handlers (mtg getters, ClkCtrl, lvds, mipidsi, stp) write neither the klog nor the osal_printf ring `0x05778000`;
   monitor output function `0x67AB9A` sends type-8 messages to ulogiod `0x008F0139`; mtg getters print through
   `0xB67BA0` -> `0xBD1726`; ulogiod output switch `0x01A11CDE` (set only by message `0x800D`); register values read
   with `pack reg` (`0xF3C9C100` block) in the note's table. Hazard (already in memory, not in the map): a batch of dump
   commands rebooted the camera; one command per klog read.
3. **AP liveness after the first frame** (`defon-all-20261213/facts_sonnet.md` parts A and C; receipts
   `artifacts/a6700-runs/gate-m6e/`, `gate-m6c/`, preset `e9883-head`; no gate files; the binary identity is not
   recorded in the runspec): the last osdTrans `0x2001` request (`dst 0x9281074E`; m6e request #2394 at epoch 36497,
   m6c #2223 at 35839) gets no CP descriptor and no later `0x2002`, although the CP pulls its payload; non-periodic
   CP->AP descriptors stop at 36381 (m6e) / 35689 (m6c); the last draws precede that request; AP request streams end by
   37502 except one `0x92B4086F` request per about 1000 epochs; kernel printk stops at 33.3/33.6 s. Bears on F31-H38;
   needs a run note or a record (a run note needs the binary identity first).
4. **F28 dump trigger** (`f28/2026-12-01_f28_stall_wait_static.md`): the `Created.` dump is triggered by `uipc_oom`
   (OSAL message/ID allocation failure in `osal_valloc_msg_wait` / `osal_dynamic_id`), so the AP waits on a software
   queue, not a register; `ap_task_walk.py` is a prepared, unrun gdb task walk. Stated only in NEXT_SESSION ("F28: the
   last UART line follows `uipc_oom`"); no a6700 record names the trigger chain, and the map frontier F28 has another title.
5. **Queue manager getter** (`e9559/STATIC_WORKER.md`): manager singleton `DAT_14260180` returned by `FUN_0338b434`
   (Ghidra VA; ELF VA = Ghidra - 0x100000); E9567 records the slot layout but not these two addresses. AP ledger
   (`ap:appfw`) entries need E9567 to name them or a new record.
6. **Live tables not carried into records** (`wifi-shell-20261213/`): the hot-variable table of `cp_live_dynamics.md`
   (E6700015 lists the classes; most addresses of the table are not in any record), the register value tables of
   `hwmap_live.md` and `idle_hw_live.md` (E6700012 cites them by file), the key producer candidates of `keypath_pi.md` and
   `keysrc_pi.md` (E6700017 summarises which are known), and `CP_DOC_CONTRADICTIONS.md` (the doc corrections it lists
   were applied in phase 1; check the rest). Bulk tables stay in the notes; persist only the values a model or a
   frontier row needs.
7. **Negative leads of F12 and F25** (low value, kept for completeness): no constant-dst len-52 sender of `0x9059000e`
   in 313 firmware + 495 usr ELFs (`f12/2026-12-01_head28_imelf_relay.md`, `..._producer_search.md`); no constant-address
   store to the OSPI ops slot `0x016C73AC` (`f25/2026-12-01_ops_table_writer_scan.md`). Both frontiers are closed or
   frozen; persist only if F12 reopens.
8. **2026-12-10 working round residuals** (table above): 4,243 addresses (residual, see above) in 89 folders are in no record or
   ledger. They need a coordinator decision: bulk ledger entries with `note:E97xx` citations, or records per topic.
   Three folders match no record at all (`e9695`, `e9697`, `e9698`: AP ObjMsg producers and `ObjAvAdjCtrl`).
9. **`e9884` remainder** (`frame-status.md`, `vout-stop.md`, `ap-after-go.md`, `next-run-plan.md`): a firmware-drawn OSD
   frame (NTSC notice over the dimmed shooting screen) is recoverable offline from rung `e9883c-e60000`; VOUT_STOP of
   the EVF channel at about epoch 36722 is the shut-down leg started by the AP's second `vdf_set_panel_out`, not an
   error path; `vdf_update_yuv` callers are face-list, auto-review and playback sequences. Partly overtaken by
   E6700001; a record is needed for the rest (the id E9884 is taken: allocate a new one).
10. **Verify folders with partial refutations**: `e9717-verify` C3 (the only enqueue of `{0x1000, 0x102}` onto GRM queue
    `0x9080003B` is `0x67887E`) is refuted as "only"; `e9727-verify` claim 4 (index 8 hardcoded only at `0x6CA3C4`) is
    wrong. Check whether E9664/E9665/E9671 carry those wordings; a record would set `corrected_in_part`.
11. **Gate files not transferred**: `artifacts/a6700-boot/gates/e9598_cp_gates.txt` and `e9607_cp_gates.txt` are
    missing (tests `test_a6700_vph_sync`, `test_a6700_mtg_status`). The receipts hold only merged
    `cp/gates.effective.txt` copies (E9598 runs: 10, 14 or 19 `E9598_` gates; the record says 20), so they cannot be
    rebuilt here; copy the originals from the desktop.
