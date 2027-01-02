# ILCE-6700 research: agent rules and workflow

These rules apply under `docs/a6700-cp/`, to the a6700 evidence records, and to every ILCE-6700
research, run or tooling task. They add to the repository root `AGENTS.md`; where the two
conflict, the root file wins. Each rule lives in exactly one file; the others link to it:

| Rule area | Canonical home |
|---|---|
| Labels, camera access, ids, commits, subagents and persisting, Ghidra use, standing owner decisions | this file |
| Emulator run discipline, contract rules, a6700 tests, default-on policy (section 10) | `emulators/qemu-a6700/AGENTS.md` (emulators checkout) |
| RE workflow (strmap first, address conversion) and record contents | `emulators/qemu-a6700/docs/AGENT_RULES_RE_EVIDENCE.md` |
| Tool code (repo split, Rust first, reproducible setup) | [tools/AGENTS.md](../../tools/AGENTS.md) |
| Current state, open items, regression heads | [NEXT_SESSION.md](NEXT_SESSION.md) |
| Host-specific shell rules (Windows + WSL, macOS, Linux) | [A6700_SESSION_SETUP.md section 2.8](../A6700_SESSION_SETUP.md#28-host-notes-macos-linux-and-windows) |
| Procedures (gates, probes, ladders, storage, parallel agents) | [A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md), [SOLVER_PLAYBOOK.md](SOLVER_PLAYBOOK.md) |

**Session start.** Run `python -m tools.research.a6700_preflight`, read [NEXT_SESSION.md](NEXT_SESSION.md),
then open only what the task needs: the open rows of the frontier table, one section of
[A6700_SESSION_SETUP.md](../A6700_SESSION_SETUP.md) or [FINDINGS.md](FINDINGS.md). These reference files
are large; never read them end to end.

## The loop

1. **Orient.** The current frontier is the `frontier/F<n>.toml` whose `status` is not `resolved`
   (`frontier_check` lists them). Look up terms with `knowledge_map query <term> --short` before
   opening evidence.
2. **Pick the question.** Choose the open hypothesis with the cheapest discriminator.
3. **Ask the wide questions first.** Use the table below, starting with static tools and
   existing run data. The backward writer chase (`a6700_refs writes`) only confirms.
4. **Run only to find the next blockage.**
   - Make one finding run with all gates for the question and `--trace`, from the nearest
     pinned rung.
   - No verification runs and no cold boots.
   - A log-only plugin run without gdb counts as observer-free (E9211).
   - When forcing a value is the cheapest sufficiency test, use a fenced probe
     (`--probe-poke`, run names `probe-*`, QEMU only). The agent runs it without a per-probe owner yes.
     A probe is never evidence, a rung or a model, and never touches the real camera.
5. **Record.**
   - Confirmed names, structs and slots go in through `annotations add`.
   - Update the hypothesis row and keep `frontier_check` passing.
   - Write a full evidence record only when a claim changes the map or a hypothesis is decided
     or a new blocker is found.
   - A run that only narrows a question gets a run note in [RUN_NOTES.md](RUN_NOTES.md): one
     paragraph with run id, gate file sha256, verdict, receipt path and frontier row. A run note
     is not a material record and cannot back a claim.
   - Every change to a device contract updates its model file under [models/](models/) (and the
     [INVENTORY.md](INVENTORY.md) index row if Status or Audit changes) in the same change (cross-repo:
     the prism-research commit of that change).
   - Test code changes with `python -m tools.research.a6700_tests` (a6700 and CP behaviour
     tests; doc and source-text pins skipped). Add `--with-pins` before a doc commit.
   - Regenerate FINDINGS, AGENTS and CURRENT_STATE with `a6700_summaries --write`.
   - Persist every decoding (owner rule, 2026-12-10). Names, structs, slots, fields, message
     formats and refuted leads all count. They go into the ledger, a record, a run note or a
     frontier row. A note under `notes/eNNNN/` alone is not durable.
6. **Close the frontier.** When it is resolved, set `status = "resolved"` with `resolved_by`,
   and open `F<n+1>.toml` for the new blocker.
7. **Model missing hardware.** A missing hardware model becomes an option in the emulators repo,
   default-on with an `=off` control (policy: `emulators/qemu-a6700/AGENTS.md` section 10).
   - Every value comes from a contract with evidence; record what is decoded and what is assumed.
   - Before a stand-in, a boundary or an "external peer" conclusion, run the missing-model check
     ([SOLVER_PLAYBOOK.md section 2d](SOLVER_PLAYBOOK.md)): a sync send that returns by timeout, a
     driver entry that never runs, unmodelled MMIO polls or a never-raised enabled IRQ, matched
     against the index rows with Status **missing** and the Function coverage rows with
     Modelled = no (in the model files under [models/](models/)), is a model to build.
   - Every plan for a stop carries a "Device completeness" section taken from the Function coverage
     of the model file it touches. Audit becomes **complete** only when every Sources audited item
     has been checked.

## Subagents, notes and commits

- Subagents are used whenever the user's global instructions or the current request call for them
  (root `AGENTS.md` section 3). The coordinator owns scope, the hypothesis table and the shared files.
- A subagent returns its findings as text in its final reply. It writes no report or note files
  (the agent harness refuses them). Ledger entries through `annotations add` (or `--no-apply` when
  the brief says Ghidra read-only) are allowed when the brief allows writes.
- A subagent brief names the model file(s) under [models/](models/) to read, never the whole
  [INVENTORY.md](INVENTORY.md). Model files are written by the coordinator or by an agent explicitly
  tasked as persister for the named model files. The index stays coordinator-only.
- The coordinator, or an agent explicitly tasked as persister, turns those findings into notes under
  `artifacts/a6700-boot/analysis/notes/eNNNN/`, run notes, frontier rows and records. Only the
  coordinator writes FINDINGS, the INVENTORY index and NEXT_SESSION.
- Research subagents do not commit. Whoever commits stages only their own hunks, after
  `git pull --rebase --autostash`, with `git commit -o <own files> -m ...` (new files first:
  `git add -N <file>`, else `-o` refuses them). The index is shared: a plain `git add` + `git commit`
  picks up other agents' staged hunks. Never stage a rename (`git mv`) before the commit that
  completes it, and never stage `docs/map/index.json` unless you regenerated it.

## Which tool answers which question

All commands are `python -m tools.research.<tool>`.

| Question | Tool |
|---|---|
| At a hardware wait (a loop that polls a device register or a RAM flag): what does it wait for, and which values leave it? | `a6700-poll-oracle explain RUN_DIR [--pc STALL_PC]` (Rust, `tools/native/a6700-poll-oracle`; the first step, then the tools below) |
| What is each CP task waiting for, and who signals it? | `a6700_cp_waits --rung R [--run RUN]` |
| What never ran in a window? | `a6700_trace never-ran ...` |
| Which enabled IRQ never fired? | `a6700_trace irqs --enabled-never-raised` (uses the rung GIC state) |
| Who wrote a value, and where did it come from? | `a6700_trace who-wrote ADDR` (one hop), `a6700_trace slice` (full chain) |
| Which device registers have no model? | `a6700_trace mmio --unmodelled` |
| Which OSAL sends, flags or wake-ups happened? | `a6700_trace sends [--queue ID]` |
| What differs between two runs? | `a6700_trace diff RUN_A RUN_B` |
| Which AP module ran this code? | `a6700_trace modules` (rootfs index, built on first use) |
| Which inputs reach a branch? | `a6700_symreach` (leads only, labelled [I]) |
| Typed C, classes, vtables | derived Ghidra on port 8093 (`ghidra_mcp start`), read-only |
| Name or type something | `annotations add`; `annotations drift` checks the ledger against Ghidra |
| Callers and vtable slots of an address | `a6700_refs who/tree/chain/check` (pre-filter) |
| CP function name from its strings | `a6700_refs strings ADDR` |
| Switch (TBB/TBH) case-to-target map in a function | `a6700_refs switch ADDR` (do not decode tables by hand; F-181) |
| Calls in a long function (any binary) | `a6700_disasm disasm FILE --addr A --len N --calls` |
| appFw.so or kernel callers | `a6700_strmap callers --depth N`, `a6700_disasm xrefs` |
| Anything known about an address | `knowledge_map query 0x...` (map, cp-map shards, ledger names) |
| Importer, qid or constant search across binaries | `a6700_binsearch importers/qid/consts` |
| Similar functions in another binary | `derived_ghidra bsim query` |
| Does a machine source change alter the snapshot layout (every pinned rung would refuse)? Before the build | `a6700-layout-src check-source [--base REV]` (Rust; exit 1 = layout-changing) |
| Walk a value backwards: rung content, writers, copy source, next hop, until MMIO / Backup / receive | `a6700-trace chain DIR ADDR --rung R --symbols NM [--depth N]` (Rust) |
| Gates, traces, watches, probes | `a6700_gate_run` (setup sections 3.2 and 3.3) |
| Does an edited pi extension still load (outside the host process)? | `pi-ext-check EXT_FILE` (Rust, `tools/native/pi-ext-check`; F-222) |
| Which kernel module / `av-cam.bin` ran in a window; what differs between two AP runs by module (needs `cov.bin` only) | `a6700-trace cov-modules DIR MAPS`, `a6700-trace cov-diff DIR_A DIR_B MAPS` (Rust; MAPS from `a6700-ap-tasks --modules --write-maps`) |
| Every distinct writer (pc, size, byte) of a word range, not only first and last | `a6700-trace writers DIR LO HI` (Rust; reads `writers.bin` (record with `A6700_TRACE_WRITERS=1`) and `watch.bin`) |
| Which caller functions send on queue X; who owns a queue id (decode, construction sites in every code image, senders) | `a6700-trace senders DIR --queue ID --symbols NM`, `a6700-trace qid ID [--rung R] [--kernel-callers] [--cp DIR] [--ap DIR]` (Rust; automatic image set, waiting CP task, kernel-module callers; F-218, F-201, F-205) |
| Loaded kernel modules of a rung (base, size); `abs` gate line for a kernel-module symbol; `maps.txt` that names kernel `x30` | `a6700-ap-tasks --rung R --modules [--gate FILE.ko SYMBOL[+OFF]] [--write-maps RUN/ap/maps.txt --avcam av-cam.bin]` (Rust) |
| Windows host only: run a `tools.research` CLI that needs WSL (rung RAM, trace) from the Windows shell | `a6700-wsl a6700_ram --rung R ...` (Rust; paths are converted) |
| First difference between two runs' gate hit sequences | `a6700-gatelog diff RUN_A RUN_B --side ap --regs x0,x30` (Rust) |
| Which gate hit has VALUE in a logged register | `a6700-gatelog any-reg RUN VALUE --side ap` (Rust) |
| 64-bit pointer search / table of records in a raw image | `a6700-binsearch ptr FILE VALUE... --base B`, `a6700-binsearch table FILE --off O --size S --count N` (Rust) |

Example of the ledger write path (setup section 2.12):
`python -m tools.research.annotations add cp function --addr 0x... --name NS::Cls::m --evidence E####`.
Other kinds are `label`, `comment`, `slot` and `field`; use `ap:<program>` for the AP ledger. The
command validates the entry, writes the ledger and applies it live to the derived Ghidra, so the
next agent sees the name in typed C right away. Port 8093 refuses edits, so `add` is the only
way in. `ap:libosal_uipc` and `ap:osal_uipc` apply headless onto the derived appfw and kmods
projects. With `--no-apply` it validates and writes the ledger only; the coordinator runs
`annotations apply cp` or `apply ap` afterwards. `add` prints the names already at that address
(other kind, vtable slot impl); C types `uint`, `int`, `undefined4` map to `u32`/`i32`.

Build, run and environment tools (`build_qemu.sh`, `a6700_run`, `a6700_cp_run`, `a6700_link_harness`,
`a6700_snapshot_ladder`, `a6700_env`): [A6700_TOOLS.md](../A6700_TOOLS.md) and
`emulators/qemu-a6700/AGENTS.md` section 2.

## Hard rules

- Label every claim **[O]** observed, **[O-neg]** negative observation, **[I]** inference, **[A]**
  assumption or **[U]** unknown, and keep them apart in records. **[W]** marks an upstream lead
  (for example the A7IV ROMs), not a6700 evidence (E6700002).
- No camera, USB, SD or `/dev/mem` access in simulator work. A real-camera observation goes to the
  owner as one justified question, tied to a hypothesis row with `needs_go_ahead = true`. A camera
  go-ahead covers one run; power-cycle the camera before it and never start a second run in the same
  boot (hazard H27). Camera rules: root `AGENTS.md` section 2.
- No host-written or zero replies for reply-required rows, no fabricated status and no weakened
  guards. Stand-ins follow the default-on policy (qemu-a6700 AGENTS section 10) and stay labelled as
  stand-ins in records. Do not change a machine's RAM or CPU configuration to make a run fit or
  pass; defaults change only to match the live camera, with a record (AP-06, AP-10: E6700019).
- The shared Ghidra projects (ports 8089–8092) are read-only (H22): no renames, retypes or
  re-analysis, never `save_all_programs`, never close a program you did not open. Before closing a
  program you opened, check `get_metadata`: `unsaved_changes: true` is someone's analysis, so leave it
  open; otherwise close it with `save=false`.
- Static lookups start with the command-line tools in the table above (one call, batch
  addresses), not with Ghidra MCP: the Ghidra tools are deferred and cost several turns to load,
  and `ghidra` and `ghidra-appfw` expose no xref or call-graph tools at all (only `ghidra-cp`
  does). Use Ghidra for typed C (8093) and for decompiling. Load the tools with one
  `ToolSearch select:` of the exact names. For listings over the reply limit, use
  `a6700_disasm --calls` or `--count`, not `disassemble_function`.
- Ghidra "Function not found" or `caller_count 0` is not a negative result: the shared projects
  lack many vtable-only methods. Check with `a6700_refs who`/`check`/`strings` (prologue sweep
  and vtable slots) or on the derived project 8093, which is seeded with those entries.
- A ledger comment or note that says a branch is taken ("logs the error and returns 0") cites a
  `a6700_trace never-ran` or run count for that branch; without one, write it as [I] and say the
  branch was not checked (F-150).
- **Ids.** New E-ids and C-ids are lane ids from `knowledge_map next-ids` (`E67NNNNN`, file
  `docs/evidence/67NNNNN-a6700-<slug>.md`, title `# E67NNNNN - ...`, claim `C67NNNNN`; lane 67 is the
  `qemu-a6700` map area, [docs/map/README.md](../map/README.md#ids)). Never continue the old
  four-digit numbers (`E9884`, `C9508`): `knowledge_map check` refuses them and `knowledge_map renumber`
  converts them. Records up to E9883 and claims up to C9507 keep their ids. The coordinator allocates
  the id before the brief (one number per task, used for gate files, runs and notes: setup section 5
  "Naming"); the printed number is one past the highest lane number used in `docs/evidence`, the gates,
  the notes and the runs (`A6700_RUNS`). `knowledge_map find <E-id|run>` lists every receipt, gate
  file, note and run whose name holds the id. A notes folder may hold receipts of a later run name
  (E9634 holds `e9637-*`).
- A note that cites a receipt names its path; check it with `knowledge_map find` before a record
  cites the note. Option names in records and commit messages are the names the code accepts
  (`a6700_options.json`); a wrong name in a pushed commit is corrected by a follow-up note, never
  by rewriting history.
- Probe runs get their own record (E9645 pattern): the probe stamp fences the whole file, so a
  record with static claims must not also describe probes.
- Ledger TOML patches (`docs/map/sources/qemu-a6700.toml`, `frontier/F*.toml`): claims are
  `[[claim]]` array-of-tables with `entities`/`status`/`text`/`evidence` (not `records`); keep raw `"`
  out of basic strings (use single-quoted literal strings or rephrase); re-run `knowledge_map check`
  and `frontier_check` right after the patch (F-227).
- `frontier_check` forms (F-230, F-231): a row status is one of `open`, `supported`, `refuted`,
  `superseded`, `not-reached` (zero hits in every run), `implausible` (an [I] argument against); a
  decided, answered row is `supported`; `resolved` is a frontier status only. `refuted`,
  `not-reached` and `implausible` rows carry a `reason` and `evidence_against` whose every `E` id
  already has `docs/evidence/<id>-*.md` (write the record first, then cite it). A frontier's status
  and title come from its table, so a status change edits only `frontier/F<n>.toml` (then
  `a6700_summaries --write`).
- Full-suite stderr noise (empty-fixture messages, temp run logs) is not a failure: read only the
  final `Ran N tests` / `OK` / `FAILED` lines.

## Standing owner decisions (ILCE-6700)

Only decisions that hold beyond one session are listed; one-off go-aheads stay in the records and
the [NEXT_SESSION history](../archives/next-session-history-2026-12.md).

- 2026-12-14: the simulator boots only the way the real camera does: one simulator, one power-on, no special
  builds, no band-aids. A missing behaviour is modelled, not bypassed; a stand-in is labelled [A] and follows the
  default-on rule above (records E6700020-E6700025).
- 2026-12-14: power-on order follows the camera: Darwin starts first; AP and CP stay held until Darwin reaches its
  Seton state (power word `0x200026D4` = 1, gate [A]); the 0x6B I2C stand-in ACKs writes (default on, `=off`).
  Launcher and decision record: E6700023; loop and frontier: [frontier/F32.toml](frontier/F32.toml).
- 2026-12-15, "whole-device models": when a stop points at a block, that block is modelled as completely as the
  evidence allows (GPL drivers and headers, every firmware reader including later kernel and module paths, dumps,
  datasheet timings). Shared things (memory map, PCIe, GPIO nets, clocks, links) are modelled once across AP, CP
  and Darwin; unevidenced functions stay fail-visible [U]. Not "only the function that stopped".
- 2026-12-15, "tracking without fragmentation": one index ([INVENTORY.md](INVENTORY.md)) plus one model file per
  hardware model under [models/](models/). Subagents read only the model files they need, never the whole inventory.
- 2026-12-15, "boundary micro-quanta": link frames between the emulated machines are applied only at the paused
  timebase boundaries, with micro-quanta while link traffic runs, so runs are bit-identical (`spi0-boundary-apply`,
  default on, `=off` restores on-arrival delivery). Decision text and receipts: E6700028; SIO is still on arrival (F32-H14).
- 2026-12-15, "Non-inverted, pull-down": the PRSNT net is the CP's P0.21 output on AP P17.7 with no inverter; while the CP
  does not drive it the AP reads 0 (board pull-down [A]), and the AP's PCIe state 7 opens only after the CP's Init-Dev
  success (replaces the inverted net of plan Q). Decision text and receipts: E6700030.
- 2026-12-15, "Command-driven DDRC": a WRMODE EXEC write completes after a modelled time and then latches INTSTAT bit 26;
  LPSTATE reads IDLE while no LP command is active; the SREF LP command completes per chip select (`ddrc-cmd`, default on,
  `=off` control). Decision text and receipts: E6700031.
- 2026-12-15, "Annahme 0xB00": the Darwin battery ADC (unit 0 channel 0) reads raw 0xB00 for a charged battery, an owner
  assumption [A] until a measured value exists (F32-H19). Decision text and receipts: E6700033.
- 2026-12-11: fenced simulator probes need no per-probe owner yes (loop step 4).
- 2026-12-10, early-development phase: a hardware model may be implemented as soon as one
  firmware-derived contract names its registers and values, integrated default-on at once (with
  `=off`); restore opt-in-until-verified once the emulator matures. Persist every decoding.
- 2026-12-08 and 2026-12-13: default-on models and stand-ins with `=off` controls (canonical text:
  qemu-a6700 AGENTS section 10; history: emulators `docs/archives/agents-default-on-history.md`).
- 2026-12-02: as few emulator runs as possible; answer from existing data first, forward from the last
  working snapshot (qemu-a6700 AGENTS section 2).

## Friction log

Log every inefficiency, turn sink, slow tool and ad-hoc helper in [DEV_FRICTION.md](DEV_FRICTION.md),
following the rules at the top of that file:

- Each entry has a Type (bug or improvement) and a Category.
- Take the id from the `Next free id` line, then increase that line by one. Ids are never reused.
- Delete an entry once it is implemented.

Bugs and minimal fixes are fixed right away. A major change needs 3 occurrences before it
becomes a proposal and 5 before it gets an implementer.
