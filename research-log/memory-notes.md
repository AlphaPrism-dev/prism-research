# Standing notes copied from the previous orchestrator's memory (2026-11-28)

## a6100-capture-upstream
On 2026-11-26 the user ran the register capture on their own camera, an ILCE-6100 (they have no A6400), and approved:
register values may go upstream as constants in emulator models, labelled "observed on ILCE-6100", like other accepted
work. Raw capture files, logs and receipts never go upstream.

**Why:** the standing rule says captures never go upstream, so this approval is the specific exception, for values only.

**How to apply:** label each value as A6100 (not proof for the A6400); data lives in
`loop/scratch/captures/a6100-20261126/` (`artifacts/` is read-only in the container). A new capture or a different kind
of data needs a fresh question. The camera's debugger is protocol v1 (no `ping`, no `df`).

## always-merge-docs
On 2026-11-27 the user said "Always merge docs". When `git merge origin/main` conflicts ONLY in README.md,
docs/evidence/README.md, docs/images/*.svg or docs/map/*, resolve and push to private main without asking.

**Why:** this conflict recurs every time one of our docs PRs merges upstream, and it blocked syncs while waiting.

**How to apply:** keep both sides' rows, regenerate with `knowledge_map build` and `render_research_status --write`,
require both checks and the two docs tests, confirm no row is lost, and check ids on both sides: renumber our unsent
claim/record ids, never upstream's. Any other conflicting file still stops the sync and goes to the user.

## goal-mods
On 2026-11-27 the user chose `goal mods` (typed "goal mode"): the emulator loop's main goal is now testing their own
firmware modifications in the QEMU sony-a6400 machine.

**Why:** the oracle ladder is nearly exhausted (last sequencer step reached, 0 unmodelled device pairs).

**How to apply:** rank leads by how much they help booting and exercising the mods (tools in `loop/tools/mods/`,
findings X-0003, X-0006..X-0008). Same day they asked to keep two unscored fixes on main (L0176 snapshot restore,
L0179 CPU2 wait); sending those upstream was not approved. Current details: `loop/NOTICES.md`.

## loop-retrospective
Designed with the user on 2026-11-27 (/grill-with-docs, all recommendations accepted except: after EVERY closed lead;
writer changed same day from the Opus advisor to an opencode deepseek runner, `loop/roles/retro.md` template). Step 7b in loop-orchestrate SKILL.md; metrics by
`loop/tools/retro_metrics.py`; records in `loop/retro/` (R-NNNN.md, actions.jsonl, pending.json); terms in
`loop/GLOSSARY.md`. Auto-apply only loop/roles, brief templates, loop/tools; skill/CLAUDE.md/DIGEST changes need the
user's yes. Actions are judged after 3 closed leads (helped/no effect/worse -> keep/drop/revert).

**Why:** the user wants the loop to learn from what went wrong, could be better, and went well.

**How to apply:** dispatch the next lead first, then run the retro while it works. Related: [[goal-mods]],
[[never-idle-on-pending-decisions]].

## never-idle-on-pending-decisions
While a decision is pending with the user, ALWAYS find something else to work on: a new idea, chores,
housekeeping, tooling, backlog, whatever brings the goal closer faster and more efficiently. Ask, then keep working.

**Why:** the user said so ("New rule") after replies that ended in a list of items waiting on their answer.

**How to apply:** never end a tick or reply with only "waiting for your answer"; start independent work first.
Safety gates, approvals and destructive-action confirmation still apply. Also recorded in `.claude/CLAUDE.md` and
loop-orchestrate step 2a.

## never-wait-for-tick
Never wait for the loop tick to continue work. Start the next lead or chore as soon as the current one finishes.
The 55-minute wakeup exists only to resume work if stuck and to keep the prompt cache warm.

**Why:** the user said so after I delayed experiments until "the next tick".

**How to apply:** keep one lead in flight, chain them back to back, still arm the 3300 s wakeup. Supersedes the
2026-11-25 "plan a lead only on the tick" notice. See [[never-idle-on-pending-decisions]].

## no-mttcg-dilation-speed
On 2026-11-25 the user closed L0141 and L0141b (TCG time-dilation for mttcg) as not pursued. The branches stay
unmerged on `lead/L0141`; finding F-0141 is kept. The request for a ladder profile and a multi-thread quiet rule
was withdrawn.

**Why:** the guest runs at about 1/S guest seconds per wall second, so it cannot beat the default profile (about
1/10.9) by 10% while S >= 12 is the crash-safe range (S=8 faults). It also costs about 2x host CPU on a 4-CPU host.

**How to apply:** do not plan mttcg or time-dilation speed leads again unless there is a new mechanism. Speed work
needs a profiler (perf is not installed) or more host CPUs first. Related: [[q3-ntsc-banner]].

## q3-ntsc-banner
The oracle's VPH image was the stock power-on "Running on NTSC." banner (whole-file sha b2705bc0), not a device
gap. On 2026-11-25 the user chose to change the NTSC/PAL setting rather than inject a button press. It is done as
an opt-in `TV_SYSTEM=pal` that patches only the per-run Backup.bin copy (TV-system unit 0x010704FD, plus the BK4
checksum at 0x20). The captured setting.tar is never modified. Lead L0143b showed the VPH centre at 1.0 (bars) vs
0.0314 for the control.

**Why:** the user prefers a declared settings change over a stimulus press.

**How to apply:** scoring needs the user to refresh the oracle's frozen instrument copy (it runs its own run.sh)
and to add TV_SYSTEM to the ladder allowed_env; the loop never edits loop/oracle itself. Related:
[[no-mttcg-dilation-speed]].

## stagnation-rule-suspended
On 2026-11-26 the user said: "reset the stagnation, remove that rule for now". Do not count unmoved leads toward a
stop or stop the loop for stagnation until the user restores the rule. Also recorded in `loop/NOTICES.md`.

**Why:** the picture work produces useful unscored diagnostic leads that would have triggered the 6-lead stop.

**How to apply:** skip loop-orchestrate step 2 (stagnation). `loop/STOP`, usage budget, oracle, approval and PR gates
still apply. It is temporary: treat it as active until the user or a newer notice says otherwise.
