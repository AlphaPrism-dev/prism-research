#!/usr/bin/env python3
"""Re-derive a lead's evidence-index entries on a fresh upstream tree (used by loop/pr.sh).

A loop accept commit carries its evidence record plus edits to generated or shared index files (the knowledge-map
source list, the evidence README table, the regenerated map, status card and README cache buster). Those shared
files are built on top of earlier loop records that may not be upstream yet, so their diff does not apply to upstream
main. pr.sh therefore applies the commit WITHOUT those files, then calls this script, which:
  1. adds each new record ID (from the record files the commit adds) to `records = [` in
     docs/map/sources/qemu-a6400.toml, if missing;
  2. copies the commit's own new rows of the docs/evidence/README.md "Latest records" table (rows whose ID is one of
     the new records) to the top of that table, if missing.
pr.sh then runs `knowledge_map build` and `render_research_status --write` on the tree.

  python3 loop/pr_docs.py <tree> <commit>     (run from the repository root; stdlib only)
"""
import re
import subprocess
import sys

tree, commit = sys.argv[1], sys.argv[2]


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


added = git("diff", "--name-only", "--diff-filter=A", f"{commit}^", commit).split()
ids = []
for path in added:
    m = re.match(r"docs/evidence/(\d{4})-[a-z0-9-]+\.md$", path)
    if m:
        ids.append(f"E{m.group(1)}")
if not ids:
    sys.exit(0)

toml = f"{tree}/docs/map/sources/qemu-a6400.toml"
text = open(toml, encoding="utf-8").read()
m = re.search(r"^records = \[\n(.*?)^\]", text, re.S | re.M)
if not m:
    sys.exit("pr_docs.py: no `records = [` list in qemu-a6400.toml")
body = m.group(1)
for i in ids:
    if f'"{i}"' not in body:
        body += f'  "{i}",\n'
text = text[: m.start(1)] + body + text[m.end(1):]
open(toml, "w", encoding="utf-8").write(text)

readme = f"{tree}/docs/evidence/README.md"
lines = open(readme, encoding="utf-8").read().split("\n")
theirs = git("show", f"{commit}:docs/evidence/README.md").split("\n")
rows = [l for l in theirs for i in ids if l.startswith(f"| [{i}](")]
try:
    h = lines.index("## Latest records")
    sep = next(k for k in range(h, len(lines)) if lines[k].startswith("| --- "))
except (ValueError, StopIteration):
    sys.exit("pr_docs.py: no 'Latest records' table in docs/evidence/README.md")
new = [r for r in rows if r not in lines]
lines[sep + 1:sep + 1] = new
open(readme, "w", encoding="utf-8").write("\n".join(lines))
print(f"pr_docs.py: records {' '.join(ids)}; {len(new)} README row(s) added")
