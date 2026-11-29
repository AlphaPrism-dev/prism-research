from pathlib import Path

for name in (
    "docs/map/sources/imaging-pipeline.toml",
    "docs/map/sources/qemu-a6400.toml",
):
    lines = Path(name).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line == "[[claim]]" and (i + 1 >= len(lines) or not lines[i + 1].startswith("id = ")):
            print(name, i + 1, lines[i : i + 6])
