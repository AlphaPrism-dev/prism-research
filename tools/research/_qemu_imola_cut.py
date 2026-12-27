"""Fixed QMP cuts for the ILCE-6400 closed result rings (E6400014).

Python joins the existing capture and timeline verifiers. Every guest read
uses a fixed emulated RAM range. A captured address is never followed.
"""

from __future__ import annotations

import struct
from pathlib import Path

from tools.research.libmpr_stock_media_files import require, sha256

BASE = 0x81D80000
WINDOWS = (
    ("imola-cursors.bin", 0x044951E7, 8),
    ("imola-phases.bin", 0x04370AE4, 32),
    ("imola-rings.bin", BASE, 0x10200),
)
SLOTS = 256
BLOCK = 64


def inputs(folder: Path) -> tuple[bytes, ...]:
    require(folder.is_dir() and not folder.is_symlink(), "Invalid IMOLA cut directory")
    chunks = []
    for name, _, size in WINDOWS:
        path = folder / name
        require(
            not path.is_symlink() and path.is_file() and path.stat().st_size == size,
            f"Bad {name} extent",
        )
        with path.open("rb") as file:
            data = file.read(size + 1)
        require(len(data) == size, f"Short or growing {name}")
        chunks.append(data)
    return tuple(chunks)


def sample(cmd, folder: Path) -> str:
    """Pause only this virtual machine and retain all three raw cuts privately."""
    require(folder.is_dir() and not folder.is_symlink(), "Invalid IMOLA cut directory")
    for name, _, _ in WINDOWS:
        target = folder / name
        require(not target.exists() and not target.is_symlink(), f"Duplicate {name}")
    cmd("stop")
    try:
        require(cmd("query-status")["running"] is False, "Unstable IMOLA cut")
        for name, base, size in WINDOWS:
            cmd("pmemsave", val=base, size=size, filename=str(folder / name))
        digest = sha256(b"".join(inputs(folder)))
        require(cmd("query-status")["running"] is False, "IMOLA cut crossed a resume")
        return digest
    finally:
        cmd("cont")


def expected_rows(channel, pictures):
    """Model packet order for an existing single closed report."""
    require(type(channel) is int and 0 <= channel < 4, "Unknown IMOLA channel")
    require(
        type(pictures) is int and 0 < pictures <= 300, "Unsupported IMOLA picture count"
    )
    rows = [[(14, None)], [], [], []]
    stream = rows[channel]
    stream.append((0, None))
    for number in range(pictures):
        stream.extend(((1, number), (2, number)))
    stream.append((3, None))
    return rows


def decode(folder, digest, channel, pictures):
    """Check all four cursors and only the live generation of every result."""
    positions, phases, area = inputs(Path(folder))
    require(sha256(positions + phases + area) == digest, "IMOLA cut digest differs")
    rows = expected_rows(channel, pictures)
    require(
        struct.unpack_from("<I", area, 0xD4)[0] == 0x01004004 and area[0xF8] == 1,
        "IMOLA layout",
    )
    require(area[256:258] == b"\x00\x11", "Missing END in control slot")
    check_cursor = bytes((len(items) - 1) % SLOTS for items in rows)
    check_phase = struct.pack(
        "<4I", *(((len(items) + 255) // SLOTS) & 1 for items in rows)
    )
    require(
        positions == check_cursor * 2 and phases == check_phase * 2,
        "Unmatched IMOLA cursors or phases",
    )
    retained = []
    for group, items in enumerate(rows):
        command = 0x100 + group * 0x4040
        ring = command + BLOCK
        pair = struct.unpack_from("<II", area, 0xD8 + group * 8)
        require(pair == (BASE + command, BASE + ring), f"Wrong group {group} layout")
        if group == channel:
            close = area[command : command + BLOCK]
            require(
                close[:2] == bytes((group, 16 if group else 17))
                and close[4] == group
                and struct.unpack_from("<H", close, 6)[0] == pictures - 1,
                "Stale IMOLA close",
            )
        start = max(0, len(items) - SLOTS)
        for i in range(start, len(items)):
            kind, number = items[i]
            address = ring + (i % SLOTS) * BLOCK
            record = area[address : address + BLOCK]
            header = bytes((group, 13 if kind == 14 else group, kind, 0, 0, 0))
            require(record[:6] == header, f"IMOLA result {group}/{i} header")
            if number is not None:
                require(
                    struct.unpack_from("<H", record, 10)[0] == number,
                    f"IMOLA picture {group}/{i}",
                )
            if kind == 2:
                require(
                    struct.unpack_from("<I", record, 28)[0] == number,
                    f"IMOLA output {group}/{i}",
                )
            retained.append(record)
    total = sum(map(len, rows))
    return {
        "sha256": digest,
        "channel": channel,
        "positions": list(check_cursor),
        "phase": list(check_phase[::4]),
        "published": total,
        "retained": len(retained),
        "overwritten": total - len(retained),
        "records_sha256": sha256(b"".join(retained)),
    }
