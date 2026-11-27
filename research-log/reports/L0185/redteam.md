# Red team L0185 (read-only; write only /home/alex/Bionz-x-research-QEMU/loop/scratch/L0185/redteam-report.md)

Folder S = /home/alex/Bionz-x-research-QEMU/loop/scratch/L0185/. Claim: S/report.md (written by the orchestrator from
the worker's files). Check every table row and total against the per-mod directories, with commands, no QEMU:
1. For each mod dir: moddev-60s.txt / moddev-off.txt loader_log and mod_logs; timeline.log; was the .mod loaded in that
   session the one built under S/mods or S/out (panel argv in commands.txt/panel.out), never one from mods/ilce_6400a/?
2. Was any mod_on logged before the driver's ON action (auto-on)? For each mod_off: did it follow the driver's OFF action
   in that same session? Do any dirs show a failed or contradicting attempt the report omits (all attempts count)?
3. sha256 prefixes match the built files; the loader was built --target ilce_6400 (S/build_mods.out, S/out/build.log).
4. Liveness: which sessions have no emu-running record or no frame change after a key (report any the claim hides).
5. WiFiSync: what do `power_apply_failed 2` and `on_refused_ap 0` mean in mods/wifisync/*.c (run
   `graphify query "wifisync power_apply_failed on_refused_ap" --graph /home/alex/Bionz-x-research-QEMU/graphify-out/graph.json`
   first), and does panel option --bcm4339 matter (absent from the commands)?
Verdict line first (UPHELD / UPHELD WITH CORRECTION / REFUTED), then at most 14 lines with file:line evidence.
