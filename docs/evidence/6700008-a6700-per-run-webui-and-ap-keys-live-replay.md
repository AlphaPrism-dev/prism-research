# E6700008 - per-run web UI for every `sony-a6700` run (`a6700_webui_hook`, `a6700_panel.py --run`) and the opt-in `ap-keys-live` live keys, which replay exactly through `ap-keys`

**Date:** 2026-12-13 · **Round:** E6700008 (stream WEBUI, id reserved by the coordinator) · **Type:** interactive tooling plus one opt-in machine property in the emulators worktree `emulators-wt-webui` (branch `ilce7m4re/webui` off `fe65c70`, uncommitted), runner hooks and a new hook module in this repository, one private build and three bounded runs. No camera, USB, serial or flash access. Claim: **C6700008**.

Labels: [O] observed, [I] inferred, [A] chosen, [U] unknown.

The web UI is not an evidence source. The three runs below are ordinary observer-free `a6700_run` runs: no gdbstub, no HMP, and no QMP from the UI (the runner keeps its read-only `runctl-verdict` QMP).

**Integration status:** pending. The emulator side (`ap-keys-live`, the panel's `--run` mode) sits in the worktree branch `ilce7m4re/webui`; the `emulators` main checkout was still at `fe65c70` when this record was filed, and stream MERGE's `merge_report.md` did not exist yet. Until the merge, two tests of `tests/test_a6700_webui_hook.py` fail against the main checkout (section 4).

**Integration status (updated 2026-12-13):** merged into the emulators working tree (uncommitted), `ilce7m4re-audit-20261213/merge_report.md`. Stream MERGE applied the FIX, WEBUI, SPI and BOOT patches (in that order) to the working tree of the `emulators` main checkout (still at `fe65c70`, nothing committed) and built `$A6700_QEMU_BUILD/merged/qemu-11.1.4/build/qemu-system-aarch64` (sha256 `513cd932…95de2`); every stream control was reproduced on it (mg-ctl 145,058,138; mg-fix 11,356,163,527; mg-cpctl; mg-wu; mg-spi2; mg-rom11; mg-xts2). For this record: `mg-wu` reproduces the live key pair ({0x1AC, 1} then {0x1AC, 0}), and `tests.test_a6700_webui_hook` passes against the merged checkout (merge report, focused tests OK), so the two failures of section 4 no longer apply. The status line above is kept as filed.

Working note (git-ignored): `artifacts/a6700-boot/analysis/notes/ilce7m4re-audit-20261213/record_webui.md` (the stream's draft).

## 1 Inputs and tool identities

- Emulators worktree `emulators-wt-webui`: `emulators/qemu-a6700/hw/arm/sony-a6700.c`, `tools/a6700_panel.py`, `tools/a6700_panel.html`, `tests/test_a6700_panel.py` (+9 tests).
- This repository: `tools/research/a6700_webui_hook.py` (new; sha256 at filing `a67d015bbfbb8c69441c1247c4d6628ad34e751408b58e2e951acba02b98ca68`), hook lines in `tools/research/a6700_run.py`, `a6700_cp_run.py` and `a6700_link_harness.py`, `tests/test_a6700_webui_hook.py` (new, 8 tests; sha256 `23e5fc53661968b6083666a2944b1f068777f19917dd2ff2315c025772195dec`).
- Run inputs: machine options `artifacts/a6700-boot/h28-base-opts.txt`; gates `gates/e9401_appfw_gates.txt` and `gates/e9448_gates.txt`; plugin `plugins/wt-webui/libpc_gate_trace.dylib`; `ALPHAPRISM_EMULATORS=<emulators-wt-webui>`; replay schedule `artifacts/a6700-boot/keys/wu-r1-replay.txt` (made by the panel, section 3).

## 2 Changes

- **emulators `hw/arm/sony-a6700.c`:**
  - The `ap-keys` key resolution and device write move unchanged into `a6700_ap_key_parse()` and `a6700_ap_key_apply()`. The schedule path prints byte-identical `a6700-keys: #N ...` lines and exits with the same messages.
  - New `[param]` property `ap-keys-live=<chardev id>` (opt-in, default empty/off, input-bound). A request line (`<key> press|release`, `<key> tap <hold_ms>`) goes through the same parser and the same apply code, from a `QEMU_CLOCK_VIRTUAL` timer at the first whole guest ms at least 10 ms after receipt. Unknown keys and missing prerequisites are refused with a log line.
  - Each event is answered as JSON with its `ap-keys` line, `guest_ns`, `icount` and `late_ns`. The property adds a migration blocker. Layout: no new vmstate; the state is a new heap struct (`A6700ApKeysLive`); the `SonyA6700MachineState` fields are option-only (`OPTION_ONLY_STRUCTS`); `A6700ApKeyEv`/`A6700ApKeys` are unchanged.
- **emulators `tools/a6700_panel.py` / `.html`:** `--run RUNDIR` per-run mode (port 0, `webui.json`, SSE `/events`, file tails only), camera panel, observer toggle (refused while a runner or the harness owns QMP), and `--export-keys` (`keys.live.jsonl` -> an `ap-keys` schedule). The multi-run mode (E9608) is unchanged.
- **prism-research `a6700_webui_hook`:** every `a6700_run` (AP), `a6700_cp_run` (CP) and link-harness co-sim run starts `a6700_panel.py --run <rundir>` as a child (own process group) before QEMU starts and stops it after `summary.json` (plus an `atexit` fallback). The panel binds 127.0.0.1 on an OS-assigned port, writes `<rundir>/webui.json` {url, pid, port}, and the hook prints `a6700-webui: http://127.0.0.1:<port>/ (run <rundir>)` on stderr. Opt-out `--no-webui` (all three runners) or `A6700_WEBUI=0`; `A6700_WEBUI_LINGER=S` keeps the server S seconds after the run. A co-sim serves both sides from the harness directory; its AP/CP runners see `A6700_WEBUI_PARENT` and start none. `a6700_run --webui-control` adds a unix-socket chardev and `ap-keys-live`, records the socket in `<rundir>/webui.keys.json`, writes applied keys to `<rundir>/keys.live.jsonl`, and blocks snapshots (host-made input is outside the snapshot identity); it is refused together with `--no-webui`/`A6700_WEBUI=0`.

## 3 Build and runs

Build: `sh emulators-wt-webui/emulators/qemu-a6700/build_qemu.sh $A6700_QEMU_BUILD/qemu-11.1.4 $A6700_QEMU_BUILD/wt-webui` -> `QBIN=$A6700_QEMU_BUILD/wt-webui/qemu-11.1.4/build/qemu-system-aarch64`, SHA-256 `67a308ea1c64127c4fa8852cea576bc640beb7486f6c6bd5daa88db1e472ab58`. No warning from `sony-a6700.c`. `a6700_layout check-build` reported no drift (only the existing note that 4 pinned rungs lack `layout-rebind.json`). `strings $QBIN | grep ap-keys-live` gives 5 hits; `-M sony-a6700,help` lists the property.

Common run options: `venv/bin/python -m tools.research.a6700_run <rundir> --cold "<reason>" --machine-opts "$(cat artifacts/a6700-boot/h28-base-opts.txt)"` with the plugin above. All runs are cold: the ladder rungs belong to `det-b69f3fc7`, not to this binary.

1. **wu-r0, regression control** (`ap-keys-live` off; the web UI starts by default). Extra: `--gates gates/e9401_appfw_gates.txt --stop-on-uart "Brought up 4 CPUs" --max-wall 300`.
   - [O] verdict `reached`: uart-stop at guest 595,720,400 ns, **icount 145,058,138**, PC `0xffffff80082f4ad4`: the canonical `boot-uart` head, equal to the `ap-boot/boot-uart` manifest.
   - [O] The UI printed its URL and stopped with the runner.
2. **wu-r1, live control.** Extra: `--gates gates/e9448_gates.txt --scanout --budget 45 --max-wall 1500 --webui-control`.
   - [O] The UI connected; its hello lists enter/up/left/down/right/custom as available and power/play/menu as `needs cp-front-key=on`.
   - Serviced: HTTP `POST /key/tap/enter {"hold_ms":300}` (header `X-A6700-Panel: 1`) at guest 26.487 s scheduled `26498 enter press` and `26798 enter release`. `POST /key/down/shutter` was refused: `a6700-keys: live refused 'shutter press': unknown key 'shutter'`, HTTP 422.
   - [O] `run.out`: `a6700-keys: live #1 guest 26.498 s (scheduled 26.498 s) icount 12920223427 26498 enter press -> ADC unit 0 port 0 level 0x02d` and `#2 guest 26.798 s ... icount 13068706707 ... released 0x3ff`. `keys.live.jsonl` holds both records with `late_ns` 0.
   - [O] Guest-visible effect (`pc_gates.log`): `INFRA_KEY_LOOKUP_d1ed4` hit 27 with x1 = `0x1ac` at icount 12,995,629,510; `INFRA_KEY_DEFINED_d2390` hit 12 DEREF = {`0x1AC`, 1} at icount 12,995,629,677; after the release hit 13 DEREF = {`0x1AC`, 0} at icount 13,077,426,291. E9448 recorded the same key pair for a scheduled enter. [I] The burst of about 35 further lookups at icount 13,117,012,547 is the app's reaction (new key registrations); not decoded.
   - Stop: verdict `budget` at guest 45 s, icount 14,356,975,622.
3. **wu-r2, replay.** As wu-r1 without `--webui-control`, plus `ap-keys=artifacts/a6700-boot/keys/wu-r1-replay.txt`; the file is `a6700_panel.py --export-keys wu-r1/keys.live.jsonl` output: `26498 enter press`, `26798 enter release`.
   - [O] `a6700-keys: #1 guest 26.498 s (scheduled 26.498 s) 26498 enter press -> ADC unit 0 port 0 level 0x02d`, #2 likewise.
   - [O] All 216 HIT/REGS/DEREF lines of `pc_gates.log` are identical to wu-r1 (with `wall_ns` removed), including both `INFRA_KEY_DEFINED` payloads and icounts. The scanout draw log is identical (1 draw in 45 s). The budget stop is identical (icount 14,356,975,622, PC `0xffffff8008097988`).
   - The live input is therefore replayed exactly by the `ap-keys` schedule.

## 4 Tests

- Stream report: `tests/test_a6700_webui_hook.py` 8 tests and `emulators/qemu-a6700/tests/test_a6700_panel.py` (+9) pass against the worktree.
- At filing [O]: `venv/bin/python -m unittest tests.test_a6700_webui_hook` in this checkout resolves the panel through `project_paths` to the `emulators` main checkout (still `fe65c70`) and fails 2 of 8 (`test_port0_webui_json_url_sse_and_stop`, `test_cosim_marks_children_and_records_the_key_socket`: the main checkout's `a6700_panel.py` has no `--run`). Expected to pass once the merge lands; not a code defect of the hook.

## 5 Assumptions, failures, repeatability

- [U] The page itself was not rendered in a browser in this session. Endpoints, SSE and the key POST were exercised over HTTP (unit tests and wu-r1).
- [A] `late_ns > 0` (virtual clock past the deadline before arming, e.g. an icount warp) is flagged, not prevented. It did not occur here.
- Co-sim camera control (`a6700_link_harness --ap-extra "--webui-control"`) is covered by the hook test only (parent marker, `ap/webui.keys.json` pick-up). No co-sim QEMU run.
- Failures: the refused `shutter` request (unknown key, by design). No failed run.
- Repeatability: wu-r1 (live) and wu-r2 (replay) give identical gate logs, draw logs and stop points; wu-r0 equals the canonical head.

## 6 Next boundary

None on the frontier: this is tooling. Open: a browser render check of the page, and one co-sim run with `--ap-extra "--webui-control"` after the merge.
