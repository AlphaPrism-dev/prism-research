"""E1300018. Input cases and expectations for the existing Python Unicorn replay."""
from __future__ import annotations

from dataclasses import dataclass
from itertools import product

HISTORICAL = (4, 4, 4)


@dataclass(frozen=True)
class Finder:
    """Keep the request words independent even when they move together in QEMU."""
    evf: int
    high: int
    mask: int
    status: int
    code: int

    def __post_init__(self):
        if self.mask not in (2, 8) or any(x not in (0, 1) for x in
                                          (self.evf, self.high, self.status, self.code)):
            raise ValueError("Unmeasured finder, DFS or secondary code")

    @property
    def blocked(self):
        return bool(self.mask & 7) and bool(self.status)

    @property
    def fast(self):
        return bool(self.evf and self.high and not self.blocked)

    def request(self, rate: int) -> tuple[bool, int]:
        if rate not in (0, 1):
            raise ValueError("Unmeasured still EE request")
        # 0x63927b70 tests EVF before the high-speed word. The second
        # EVF test at 0x63927bb4 decides whether the rate is read at all.
        if self.evf:
            return False, 4 if self.fast else 0
        return True, 0 if rate else 2

    def keys(self, quality: int) -> tuple[int, int]:
        if quality not in (0, 1):
            raise ValueError("Unmeasured quality")
        base = 1 + 2 * quality
        candidate = 0x12 if self.fast and self.code else base
        return candidate, 3 if self.fast else base


def finder_cases():
    for q, rate, evf, high in product(range(2), repeat=4):
        for mask, status in ((2, 1), (2, 0), (8, 1)):
            for triple, code in ((HISTORICAL, 0), ((1, 1, 1), 0), ((0, 4, 4), 0),
                                 ((0, 4, 4), 1), (HISTORICAL, 1)):
                yield q, rate, triple, Finder(evf, high, mask, status, code)


def retained_pair(flags: tuple[int, int, int], mode: int, code: int) -> tuple[int, int]:
    """Local oracle for the two measured sources and the E8146 scene state."""
    if len(flags) != 3 or any(v not in (0, 1) for v in (*flags, code)) or mode not in (0, 2, 4):
        raise ValueError("Unsupported retained control")
    return (0, code) if any(flags) and mode != 4 else (4, 0)


def counted(value: int) -> int:
    if not 0 <= value <= 129:
        raise ValueError("Unmeasured selector count")
    return min(128, (value + 1) & ~1) if value > 1 else 1


def phase_count(value: int, phase: int) -> int:
    if phase not in (0, 1):
        raise ValueError("Expected one parity bit")
    rounded = counted(value)
    return 1 if phase else rounded
