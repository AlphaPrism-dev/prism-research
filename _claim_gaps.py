from pathlib import Path

for name in (
    "docs/map/sources/imaging-pipeline.toml",
    "docs/map/sources/qemu-a6400.toml",
):
    lines = Path(name).read_text(encoding="utf-8").splitlines()
    for i, line in enumerate(lines):
        if line.strip() != "[[claim]]":
            continue
        window = lines[i + 1 : i + 8]
        if not any(item.startswith("id = ") for item in window):
            print(name, i + 1, window[:6])
