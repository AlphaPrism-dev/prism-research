#!/usr/bin/env python3
"""Copy the loop's text knowledge into research-log/ (tracked, private repo only). Never binaries, boot logs,
screendumps, disassembly listings or captured data. Usage: python3 loop/tools/sync_research_log.py [--dry-run]"""
import glob, os, re, shutil, sys
R = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.chdir(R)
PATTERNS = ["loop/findings/*.md", "loop/retro/*.md", "loop/retro/*.jsonl", "loop/retro/*.json", "loop/*.md", "loop/leads.jsonl", "loop/refuted.jsonl",
            "loop/oracle/BASELINE.json", "loop/oracle/history/*.json", "loop/scores/*/score.json",
            "loop/scratch/pal-research/*/report.md", "loop/scratch/*/rt_report.txt", "loop/scratch/*/rt2_report.txt",
            "loop/scratch/*/redteam.md", "loop/scratch/*/redteam/verdict.md", "loop/scratch/*/summary.txt",
            "loop/scratch/*/contract.txt", "loop/scratch/*/evidence/*.md", "loop/scratch/xref-29320c0/report.txt",
            "loop/scratch/reader-guest/check.txt", "loop/tools/capture/*.c", "loop/tools/capture/*.py",
            "loop/tools/capture/*.sh", "loop/tools/capture/README.md", "loop/tools/*.sh", "loop/tools/*.py", "loop/tools/watch/*.c", "loop/tools/watch/*.sh", "loop/tools/watch/*.md",
            "loop/pr.sh", "loop/oc.sh", "loop/pr_body.py", "loop/pr_docs.py"]
SECRET = re.compile(rb"ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,}|sk-[A-Za-z0-9_-]{24,}|"
                    rb"BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}")
LIMIT = 300 * 1024
copied, skipped, total = 0, [], 0
out = "research-log"
for pat in PATTERNS:
    for src in sorted(glob.glob(pat)):
        if os.path.islink(src) or not os.path.isfile(src):
            continue
        data = open(src, "rb").read()
        big_ok = os.path.basename(src) in ("LESSONS.md", "NOTICES.md", "leads.jsonl")
        if b"\0" in data or SECRET.search(data) or (len(data) > LIMIT and not big_ok):
            skipped.append((src, len(data), "secret-like" if SECRET.search(data) else "binary/large"))
            continue
        copied += 1; total += len(data)
        if "--dry-run" not in sys.argv:
            rel = os.path.relpath(src, "loop")
            if rel.startswith("scratch/"):          # .gitignore drops any "scratch/" folder
                rel = "reports/" + rel[len("scratch/"):]
            dst = os.path.join(out, rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copyfile(src, dst)
if "--dry-run" not in sys.argv:
    open(os.path.join(out, "README.md"), "w").write(
        "# Research log (private)\n\nCopy of the unattended loop's text records: findings, lessons, lead registry,\n"
        "scores, research and red-team reports, handovers and tools. PRIVATE repository only: never include this\n"
        "folder in an upstream pull request. Refresh with `python3 loop/tools/sync_research_log.py`.\n\n"
        "Start with `PAL-RESEARCH.md`, `HANDOVER-capture.md`, `DIGEST.md`, then `findings/`.\n"
        "Records are claims unless a score file or a red-team report backs them.\n")
print(f"files {copied}, {total/1e6:.2f} MB; skipped {len(skipped)}")
for s in skipped[:20]:
    print("  skip", s)
