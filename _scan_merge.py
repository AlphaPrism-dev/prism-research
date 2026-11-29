import json
from collections import defaultdict
from pathlib import Path

ids = defaultdict(list)
for path in Path("docs/evidence").glob("*.md"):
    num = path.name.split("-", 1)[0]
    if num.isdigit():
        ids[num].append(path.name)
for num, names in sorted(ids.items()):
    if len(names) > 1:
        print("DUP", num)
        for name in names:
            print(" ", name)

print("--- markers ---")
for path in Path(".").rglob("*"):
    if path.suffix.lower() not in {".md", ".toml", ".json"}:
        continue
    if any(part.startswith(".") or part in {"venv", ".git"} for part in path.parts):
        continue
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        continue
    if "<<<<<<<" in text:
        print("MARK", path)

print("--- s9r ---")
text = Path("docs/avcam-map/shards/S9R_residue.json").read_text(encoding="utf-8")
print("unmapped", text.count('"unmapped"'))

print("--- readme images ---")
readme = Path("README.md").read_text(encoding="utf-8")
print(readme.count("research-status.svg"))
