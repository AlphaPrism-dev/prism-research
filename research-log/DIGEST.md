# Loop digest — 2026-11-26 (one page, read-only)

Sources: loop/NOTICES.md (newest first overrides older), loop/LESSONS.md, .claude/CLAUDE.md, .claude/skills/loop-orchestrate/SKILL.md. Per-bullet source text in sources.txt.

## 1. Standing human decisions in force (not already in CLAUDE.md / skill)

- Dispatch at most ONE lead at a time; never start a second while a lead, red team or its scoring/promote is in flight (overrides the skill's up-to-3). [loop/NOTICES.md:423]
- 2026-11-26 13:27: never wait for the tick; start the next job as soon as one ends. 3300 s wakeup = fallback and cache keepalive only. [loop/NOTICES.md top]
- Every upstream PR MUST carry a docs/evidence record (E-number, README row, knowledge-map entry), owned by the lead brief. [loop/NOTICES.md:243]
- A draft PR opened on one tick is marked ready on the next tick if mergeable and all CI checks passed; never merge. [loop/NOTICES.md:447]
- Each tick: one evidence-backfill docs PR for the oldest loop PR lacking a record (queue loop/scratch/orch/backfill-queue.txt). [loop/NOTICES.md:467]
- Do NOT run `oracle.py certify`: ladder.json baseline_request is stale (names build L0108) and would replace the baseline. [loop/NOTICES.md:75]
- The oracle was widened once with human approval to admit TV_SYSTEM=pal (allowed_env + instr hook); BASELINE unchanged. [loop/NOTICES.md:74]
- loop_guard.py stays OFF by human choice (re-enable by renaming _PreToolUse_disabled to PreToolUse in .claude/settings.json); guard-off also removes this session's confinement checks. [loop/NOTICES.md:84]
- liro-kliro_66 init-order crash leads are stagnation-exempt until the fix lead is scored. [loop/NOTICES.md:294]

## 2. Open questions waiting on the human

- PAL direction: (a) reopen PAL, (b) declared button press under NTSC (ladder change), (c) camera captures for coverage, (d) perf for a speed profile, (e) another area; no PAL lead without an answer. [loop/NOTICES.md:33]
- The remaining 41 unmodelled pairs need camera captures or a human reset-0 decision; capture handover is loop/HANDOVER-capture.md. [loop/LESSONS.md:235]

## 3. Closed routes — do not re-propose

- mttcg / time-dilation speed leads (L0141, L0141b) closed as not pursued: ~1/S guest s per wall s cannot beat default by 10% at crash-safe S>=12; no new mechanism -> no new lead. [loop/LESSONS.md:197]
- Speed-profile leads (nosleep/icount-auto/mttcg: L0061, L0092) failed twice in a row; no new profile without a fresh profiled target. [loop/LESSONS.md:109]
- DMA-copy device models (L0039) are forbidden: loop/roles/safety.md forbids device models writing guest RAM. [loop/LESSONS.md:55]
- Coverage by mapping a window over unknown registers (L0033; L0112 RF; L0120-L0124) hides addresses and/or makes state non-deterministic; needs captured values, ZERO-only is not automatically neutral. [loop/LESSONS.md:45]
- TV_SYSTEM=pal (L0143b) passes Q3 but regresses to index 32 / 0x8A3C bit 2 and drives new page 0xF30B0004..1C; L0145's block-B read-back model did not fix the PAL stall. [loop/LESSONS.md:205]
- PAL CamPig teardown chain (L0150-L0158): a firmware state-machine teardown, correlated but not causal; PAL stall work stopped until the human picks a direction. [loop/LESSONS.md:233]
- liro-kliro_66 crash (L0130-L0141): firmware post-then-initialise staleness race, no emulated device on either path -> no device-model fix; only realistic guest time (dilation) or default-only. [loop/LESSONS.md:189]

## 4. Operating hazards that have cost time

- Oracle t_reach sits on a 5 s sample grid (~12% of a 43 s boot): a 10% speed verdict cannot separate a real change from grid alignment; score speed only against a same-epoch default control. [loop/LESSONS.md:106]
- The baseline is NOT deterministic (~1 off in 26 runs; window leads 6/34), so one off-state run is not proof a change broke it. [loop/LESSONS.md:163]
- Promote needs a quiet host: wait for load1 < 1.0-1.5 (oracle quiet limit load1 <= ncpu/2; ncpu is now 6). Never run the unit suite right before promote. [loop/LESSONS.md:142]
- Never run a worker/red team while scoring determinism: red team first, then score quiet; score window leads 3 x --repeat 2. [loop/LESSONS.md:150]
- After every accept, run the lead's own qemu-a6400 test from the repo root on main (unittest discover misses qemu-a6400/tests); tests must not read the live BASELINE.json. [loop/LESSONS.md:170]
- Two oc.sh workers started in the same second fail with "database is locked"; stagger starts by ~20 s. [loop/LESSONS.md:21]
- Two QEMU-booting leads must not overlap sample.py runs (its stop timer starts before it waits for pgrep 0). [loop/LESSONS.md:228]
- gdb breakpoints perturb the PAL teardown/timing; prefer a TCG plugin (NO_REGS) or a --wp-only run with no --bp for ordering. [loop/LESSONS.md:225]
- Check Backup.sha256 before PAL/NTSC comparisons (PAL 8f22e5e7 / NTSC 13345a90; L0147/pal dirs are NTSC). [loop/LESSONS.md:226]
- perf runs but perf_event_open is blocked by the container seccomp filter (EPERM); a profiler needs a host-side change. [loop/LESSONS.md:237]
- Push to private only as its own bare literal Bash call: no -q, no cd prefix, nothing chained, no redirection. [loop/LESSONS.md:199]
- pr.sh is not idempotent after a partial failure (branch pushed, PR creation failed -> non-fast-forward); read the --check body before every PR. [loop/LESSONS.md:186]
- Evidence/doc workers have invented red-team claims: check every "the red team showed" sentence against redteam.md. [loop/LESSONS.md:236]

## 5. Where sources contradict each other

- Skill allows up to 3 leads / "At most 3 write slots"; NOTICES (newer) says at most ONE lead at a time. [.claude/skills/loop-orchestrate/SKILL.md:109] [loop/NOTICES.md:423]
- Skill routes every worker to opencode-go deepseek; NOTICES 2026-11-24 switched to Claude Haiku (allowance exhausted), but the 2026-11-25 routing notice supersedes it back to opencode deepseek. [.claude/skills/loop-orchestrate/SKILL.md:200] [loop/NOTICES.md:479]
- Host CPU count disagrees: BRIEF says 16, LESSONS measured nproc=4, later os.cpu_count()=6 (current quiet limit load1<=3). [loop/LESSONS.md:174] [loop/LESSONS.md:195]
- NOTICES 15:00 says "no emulated device on either path" for liro-kliro_66; NOTICES 16:30 says an emulated device IS on that path (evsel frame IRQs); the newer overrides. [loop/NOTICES.md:267] [loop/NOTICES.md:287]
- NOTICES 2026-11-21 forbids scoring speed leads until sample_s is finer; the skill still schedules speed leads when it pays, and later speed leads were scored (grid caveat remains). [loop/NOTICES.md:495] [.claude/skills/loop-orchestrate/SKILL.md:46]
- LESSONS 105 reported a "real ~11.5% slowdown" for sync 2b19112; LESSONS 106 corrects it: it was the 5 s sampling grid. [loop/LESSONS.md:105] [loop/LESSONS.md:106]
