# ILCE-6700 AP/CP co-sim: next-session handoff (2026-12-24, current through E6700059)

This file is the handoff only: current state, open items, next steps. It holds no rules; the rules are in
[AGENTS.md](AGENTS.md) (ILCE-6700 research) and `emulators/qemu-a6700/AGENTS.md` (emulators checkout).
Older handoffs: [docs/archives/next-session-history-2026-12.md](../archives/next-session-history-2026-12.md) and Git.

Look things up on demand: `python -m tools.research.knowledge_map query <id|address|term> --short`, then the one
section you need of [FINDINGS.md](FINDINGS.md), [INVENTORY.md](INVENTORY.md), [frontier/F33.toml](frontier/F33.toml) or
[A6700_SESSION_SETUP.md section 3.11](../A6700_SESSION_SETUP.md#311-rom-only-power-on-a6700-power-on-e6700020-e6700029).

## Regression heads (the one place for these numbers)

AP `boot-uart` head (`--stop-on-uart 'Brought up 4 CPUs' --budget 60`, runner passes `-smp 4 -m 4G`):

| Configuration | icount | guest ns | Since |
| --- | --- | --- | --- |
| Default (every default-on model on) | **145,053,219** | 595,710,400 | emulators `1ff261f` (AP-02 `scu-seed`), unchanged through `5c310ca` (ROM-path plans D-T.1, E6700020-E6700034; reported unchanged after N, O, P, R2 and T.1 in run x-e3-default) |
| `scu-seed=off` control | **145,058,138** | 595,720,400 | the pre-AP-02 canonical head (`defon-r1`); records before 2026-12-14 cite it; unchanged in run x-e3-scuoff (E6700034) |

PC `0xffffff80082f4ad4` in both. A default-on head that moves is a signal, not a failure, as long as the
`=off` control reproduces its value (E6700019 section 1). A ladder build must reproduce the head that
matches its options (E9431).

The heads are from the legacy `boot-uart` preset. They were not re-run on the builds of E6700052 to E6700059.

## Binaries

Build from the current `emulators` HEAD with `emulators/qemu-a6700/a6700-build`; a run on an older binary is no receipt for
newer code. Check an option with `strings $QBIN | rg '<option>'`.

## Current state

The power-on reaches the shooting screen with colour live view, menus, keys, dials, touch, eye sensor, hinge, SD card,
idle Wi-Fi and Bluetooth, and playback of card pictures (E6700052 to E6700059; start: setup section 3.11). Stand-ins and
assumptions are labelled in those records (test scene, battery stand-in `darwin-battery-sim`, pin levels).

## Open items (frontier [F33](frontier/F33.toml))

- **Still picture (E6700058):** the full raw frame is in CP RAM and the CP capture sequence ends. The panel then shows the
  camera error screen and no development runs; who raises it is [U]. Then development, JPEG, file, review picture. In
  progress at this handoff.
- **Power-off (E6700056):** the AP waits for C2M_OFF. Find the CP handler of request 0x92015d and its GPIO write. In progress.
- **Playback (E6700059):** picture turned by 180 degrees; live view does not restart after a half press. In progress.
- **Touch in selfie (E6700055):** needs one real-camera observation (does a tap on a footer icon open it); owner question.
- **Smaller:** live view restart shows a short green picture after PLAY [O, run pc-3]; DSI and video codec details [U];
  op_mode and scans of Wi-Fi (E6700057); lens, IMU, audio not modelled.
- **Older, not scheduled:** R2 acceptance step 3 (E6700031 section 7); F12 frozen, F26 (owner go-ahead per run), F27 paused.

## Next steps (ranked)

1. Finish the three packages above, each with its own record.
2. Repeat the `boot-uart` regression head on the current HEAD.
3. Then lens, IMU, audio, speed (AP and CP in parallel is an owner decision: at most 28 % and it changes guest timing).

## Live camera data

Live-state captures: E9566 and the dumps of 2026-12-13 (E6700012-E6700018). Camera access rules: root `AGENTS.md` section 2
and [AGENTS.md](AGENTS.md) hard rules; no go-ahead is open.

## Questions for the owner (not decided here)

- AP-14: accept a GIC saved-state change (every pinned rung refuses and must be re-pinned) to match the live
  288-INTID GIC?
- Push of the battery stand-in (`darwin-battery-sim`): needs the owner's decision before any push.
- The selfie touch check above.
