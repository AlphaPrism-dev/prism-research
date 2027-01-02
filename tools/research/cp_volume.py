"""Read-only BK4 backup-volume parser for the ILCE-6700 CP (E9220).

The CP application expects a "backup" volume at physical address ``0x04000000``.
The captured file is one or more chained ``BK4`` blocks::

    +0x00 u32  declared load address (observed 0x04000000 in every block)
    +0x04 u32  observed 0xAAAAAAAA in every block, unread by cpapp
    +0x08 u32  flags/generation word (0x00000101, 0x00000100)
    +0x0C "BK4\\0" magic (validated by FUN_00551f48 / FUN_00551fc0)
    +0x10 u32  directory entry count (819 in both captured blocks)
    +0x14 u32  observed counter, unread by cpapp
    +0x18 u32  block size word 0 (read: chain arithmetic)
    +0x1C u32  block size word 1 (read: chain arithmetic)
    +0x20 u32  observed checksum (changes when a record is written)
    +0x24 u32  observed 0x30, unread by cpapp
    +0x28 u32  block-level write-protect test in the backup write API
    +0x2C u32  observed update counter (block 0 only)
    +0x100     819 x {u16 count; u32 first_index} directory entries
    +0x100+count*6  6-byte records {u16 tag; u24 data_offset; u8 type}

This module reads bytes only: no QEMU, no camera, no SD, no disassembly.  Every
parser is fail-closed - a magic, size or bounds mismatch raises :class:`VolumeError`
instead of returning partial data.

Commands::

  python -m tools.research.cp_volume summary   <Backup.bin>
  python -m tools.research.cp_volume header    <Backup.bin>
  python -m tools.research.cp_volume placement <Backup.bin>
  python -m tools.research.cp_volume lookup    <Backup.bin> 0xFA0182 [--block a|b]
  python -m tools.research.cp_volume mount     <Backup.bin> [--slot a|b]
  python -m tools.research.cp_volume slot      <Backup.bin> {a|b} [--out PATH]

The read commands (``summary``, ``header``, ``placement``, ``lookup``) follow the
BK4 chain from offset 0 by default.  Pass ``--block-offset OFFSET`` (repeatable,
ascending) to read blocks at explicit file offsets instead, so an overlay whose
block b moved to a different offset, or a single-block fragment, can be queried
without a one-off script.

Evidence: docs/evidence/9233-a6700-cp-backup-generation.md, E9218, E9219.
"""
from __future__ import annotations

import argparse
import hashlib
import struct
import sys
from dataclasses import dataclass
from pathlib import Path

BK4_MAGIC = b"BK4\x00"
HEADER_SIZE = 0x100
DIR_OFFSET = 0x100
DIR_ENTRY_SIZE = 6
RECORD_SIZE = 6
MAX_BLOCKS = 16

# FUN_00551f48 rejects a block whose +0x0c is not "BK4\0"; FUN_00bcd466 rejects a
# module index >= u32[base+0x10], so the directory count bounds the lookup.
TYPE_INDIRECT_ZERO = 0x00       # FUN_00bcd530: payload = base + off + 4
TYPE_INDIRECT_FF = 0xFF         # FUN_00bcd530: payload = base + off + 2
TYPE_8 = 0x08                   # the only type dmm_module_GetConfigData accepts

CP_BACKUP_BASE = 0x04000000     # PA the mount path hands to FUN_00551f48

# The four 32-byte window records at VA 0x00CD0960 (file 0x00BC8960 of
# cpapp-b.bin).  Static data: 230 xrefs, all reads (E9219 section 3.2).
# Fields: (src_lo, src_hi, dst_lo, dst_hi, len_lo, len_hi).
WINDOWS = (
    (0x00000000, 0x00000005, 0x80000000, 0x00000000, 0x7E000000, 0x00000000),
    (0x00000000, 0x00000008, 0x00000000, 0x00000000, 0x80000000, 0x00000000),
    (0xFE000000, 0x00000000, 0xFE000000, 0x00000000, 0x00500000, 0x00000000),
    (0xFE800000, 0x00000000, 0xFE800000, 0x00000000, 0x00500000, 0x00000000),
)

# File-placement manifest: 0x90-byte records inside block 1, anchored relative to
# the block so they follow a grown block 0.  This parser's legacy start is +0x692D8
# (file 0x14D2D8 when block 1 sits at its stock offset 0xE4000), which walks the 10
# records from \bonobo.bin.  E9313 corrected the full manifest to 11 records starting
# at block +0x69248 (file 0x14D248, first record \sabin\idt_cam.bin); this parser
# still omits that first record (pre-existing, left unchanged here).
STOCK_BLOCK1_OFFSET = 0xE4000
PLACEMENT_BLOCK_OFFSET = 0x692D8
PLACEMENT_TABLE_OFFSET = STOCK_BLOCK1_OFFSET + PLACEMENT_BLOCK_OFFSET
PLACEMENT_STRIDE = 0x90
PLACEMENT_HEADER_SIZE = 0x18
PLACEMENT_NAME_SIZE = 0x78
PLACEMENT_LIMIT = 64


class VolumeError(ValueError):
    """A BK4 volume did not match the layout the CP mount path requires."""


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def round4k(value: int) -> int:
    return (value + 0xFFF) & ~0xFFF


def _u16(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 2 > len(data):
        raise VolumeError(f"u16 read at {offset:#x} is outside the file")
    return struct.unpack_from("<H", data, offset)[0]


def _u32(data: bytes, offset: int) -> int:
    if offset < 0 or offset + 4 > len(data):
        raise VolumeError(f"u32 read at {offset:#x} is outside the file")
    return struct.unpack_from("<I", data, offset)[0]


# ------------------------------------------------------------------------ header


@dataclass(frozen=True)
class BlockHeader:
    """One ``BK4`` block header, exactly the words the CP reads plus the observed rest.

    ``word04``, ``word14``, ``word20``, ``word24``, ``word2c``, ``word38`` and
    ``word3c`` have no reader in cpapp (E9220 section 2); they are reported so a
    second capture can be compared field by field.
    """

    base: int
    word04: int
    word08: int
    magic: bytes
    count: int
    word14: int
    size_lo: int
    size_hi: int
    checksum: int
    word24: int
    word28: int
    word2c: int
    word30: int
    word34: int
    word38: int
    word3c: int
    banner: bytes

    @property
    def span(self) -> int:
        """Bytes claimed by this block: ``round4k(+0x18 + +0x1c)``.

        ``FUN_00bcd774`` (mode 0) and ``FUN_00bcd804`` compute exactly this and add
        it to the block base to reach the chained block.
        """
        return round4k(self.size_lo + self.size_hi)


@dataclass(frozen=True)
class DirectoryEntry:
    index: int
    offset: int
    count: int
    first_index: int


@dataclass(frozen=True)
class Record:
    """One 6-byte directory record: ``{u16 tag; u24 data_offset; u8 type}``."""

    index: int
    offset: int        # file offset of the 6-byte record
    tag: int
    data_offset: int   # 24-bit offset from the block base
    type: int          # byte length, or 0/0xFF for the u16 indirection


@dataclass(frozen=True)
class Lookup:
    """Result of a resource-id lookup through one block (``FUN_00bcd466`` chain)."""

    id: int
    module: int
    item: int
    directory: DirectoryEntry | None
    record: Record | None
    record_index: int | None
    resolved_type: int | None
    payload_offset: int | None
    value: int | None          # 64-bit (hi<<32)|lo, only when resolved_type == 8
    words: tuple[int, int] | None

    @property
    def found(self) -> bool:
        return self.record is not None


@dataclass(frozen=True)
class PlacementRecord:
    """One record of the volume's own file-placement manifest (0x90 bytes).

    ``address``/``limit`` are the two 64-bit ``space:offset`` values; for
    ``\\DmmCfg.bin`` that is ``0x00000008_09A08E00``..``0x00000008_09A21DFF``.
    ``field10`` and the trailing byte at +0x17 are per-record values with unknown
    meaning ([U] in docs/evidence/9233-a6700-cp-backup-generation.md).
    """

    index: int
    offset: int
    name: str
    address: int
    limit: int
    field10: int
    byte14: int
    byte15: int
    byte16: int
    byte17: int


def parse_header(data: bytes, offset: int) -> BlockHeader:
    """Parse one ``BK4`` header at a file offset (fail-closed)."""
    if offset < 0 or offset + HEADER_SIZE > len(data):
        raise VolumeError(f"block header at {offset:#x} runs past the file end")
    magic = data[offset + 0x0C: offset + 0x10]
    if magic != BK4_MAGIC:
        raise VolumeError(f"not a BK4 block at {offset:#x} (magic {magic!r})")
    base, word04, word08 = (_u32(data, offset + 0x00), _u32(data, offset + 0x04),
                            _u32(data, offset + 0x08))
    count = _u32(data, offset + 0x10)
    if count == 0 or count > 0x10000:
        raise VolumeError(f"implausible BK4 directory count {count} at {offset:#x}")
    if offset + DIR_OFFSET + count * DIR_ENTRY_SIZE > len(data):
        raise VolumeError(f"BK4 directory at {offset:#x} runs past the file end")
    return BlockHeader(
        base=base,
        word04=word04,
        word08=word08,
        magic=magic,
        count=count,
        word14=_u32(data, offset + 0x14),
        size_lo=_u32(data, offset + 0x18),
        size_hi=_u32(data, offset + 0x1C),
        checksum=_u32(data, offset + 0x20),
        word24=_u32(data, offset + 0x24),
        word28=_u32(data, offset + 0x28),
        word2c=_u32(data, offset + 0x2C),
        word30=_u32(data, offset + 0x30),
        word34=_u32(data, offset + 0x34),
        word38=_u32(data, offset + 0x38),
        word3c=_u32(data, offset + 0x3C),
        banner=bytes(data[offset + 0x40: offset + 0x60]),
    )


class Block:
    """One parsed ``BK4`` block inside a captured volume.

    The record array has no stored length.  Its extent is derived from the
    directory instead of guessed: the highest index any lookup can request is
    ``max(first_index + count) - 1``, and no record may point at a payload that
    starts inside that array.  Both conditions are checked, so a damaged directory
    raises instead of yielding records read out of payload bytes.
    """

    def __init__(self, volume: "Volume", offset: int) -> None:
        self.volume = volume
        self.offset = offset
        self.header = parse_header(volume.data, offset)
        self.records_offset = offset + DIR_OFFSET + self.header.count * DIR_ENTRY_SIZE
        self._directory = self._read_directory()
        self._record_count = max(
            (entry.first_index + entry.count for entry in self._directory), default=0)
        if self._record_count == 0:
            raise VolumeError(f"BK4 block at {offset:#x} references no records")
        end = self.records_offset + self._record_count * RECORD_SIZE
        if end > self._block_end():
            raise VolumeError(f"BK4 record array at {offset:#x} runs past the block")
        self._records_end = end
        lowest = min((self.record(i).data_offset for i in range(self._record_count)),
                     default=0xFFFFFF)
        if lowest != 0xFFFFFF and lowest < end - offset:
            raise VolumeError(
                f"BK4 record payload at {offset + lowest:#x} overlaps the record array")

    def _block_end(self) -> int:
        end = self.offset + self.header.span
        return min(end, len(self.volume.data))

    def _read_directory(self) -> tuple[DirectoryEntry, ...]:
        data = self.volume.data
        entries = []
        for index in range(self.header.count):
            pos = self.offset + DIR_OFFSET + index * DIR_ENTRY_SIZE
            count, first = struct.unpack_from("<HI", data, pos)
            entries.append(DirectoryEntry(index, pos, count, first))
        return tuple(entries)

    @property
    def record_count(self) -> int:
        return self._record_count

    def directory(self) -> tuple[DirectoryEntry, ...]:
        return self._directory

    def record(self, index: int) -> Record:
        if index < 0 or index >= self._record_count:
            raise VolumeError(f"record index {index} outside block {self.offset:#x}")
        pos = self.records_offset + index * RECORD_SIZE
        tag, value = struct.unpack_from("<HI", self.volume.data, pos)
        return Record(index, pos, tag, value & 0xFFFFFF, value >> 24)

    def lookup(self, resource_id: int) -> Lookup:
        """Resolve a 24-bit resource id the way ``FUN_00bcceda`` does."""
        module = (resource_id & 0xFFFFFF) >> 16
        item = resource_id & 0xFFFF
        if module >= self.header.count:
            return Lookup(resource_id, module, item, None, None, None, None, None, None, None)
        entry = self.directory()[module]
        if item >= entry.count:
            return Lookup(resource_id, module, item, entry, None, None, None, None, None, None)
        index = entry.first_index + item
        if index >= self._record_count:
            raise VolumeError(
                f"directory entry {module:#x} points past the record array "
                f"(index {index} >= {self._record_count})"
            )
        rec = self.record(index)
        processed = _u32(self.volume.data, rec.offset + 2)
        resolved_type = rec.type
        extra = 0
        if resolved_type in (TYPE_INDIRECT_ZERO, TYPE_INDIRECT_FF):
            # FUN_00bcd4fc: the real type is a u16 at base + (value & 0xffffff).
            resolved_type = _u16(self.volume.data, self.offset + (processed & 0xFFFFFF))
            extra = 2 if rec.type == TYPE_INDIRECT_FF else 4
        payload = self.offset + (processed & 0xFFFFFF) + extra
        value = None
        words = None
        if resolved_type == TYPE_8:
            lo = _u32(self.volume.data, payload)
            hi = _u32(self.volume.data, payload + 4)
            words = (lo, hi)
            value = (hi << 32) | lo
        return Lookup(resource_id, module, item, entry, rec, index, resolved_type,
                      payload, value, words)

    def placement_records(self) -> tuple[PlacementRecord, ...]:
        """Parse the file-placement manifest, if this block contains it.

        The table is anchored relative to the block at this parser's legacy start
        +0x692D8 (file 0x14D2D8 for the stock block 1 at 0xE4000) and only exists
        inside block 1.  E9313 corrected the full manifest to 11 records starting at
        block +0x69248 (file 0x14D248, first record ``\\sabin\\idt_cam.bin``); this
        parser still starts at +0x692D8 and omits that first record (pre-existing).
        A record is accepted only when both 64-bit halves carry the same non-zero
        space word and the name slot starts with a backslash; the walk stops at the
        first record that does not, so a different layout yields fewer records
        rather than invented ones.
        """
        data = self.volume.data
        start = PLACEMENT_BLOCK_OFFSET
        if start < HEADER_SIZE or start >= self.header.span:
            return ()
        block_end = self._block_end()
        records = []
        for index in range(PLACEMENT_LIMIT):
            pos = self.offset + PLACEMENT_BLOCK_OFFSET + index * PLACEMENT_STRIDE
            if pos + PLACEMENT_STRIDE > block_end:
                break
            addr_lo, addr_hi, limit_lo, limit_hi = struct.unpack_from("<IIII", data, pos)
            field10, byte14, byte15, byte16, byte17 = struct.unpack_from(
                "<IBBBB", data, pos + 0x10)
            raw = data[pos + 0x18: pos + 0x18 + PLACEMENT_NAME_SIZE]
            name_end = raw.find(b"\x00")
            if name_end <= 0:
                break
            if addr_hi == 0 or addr_hi != limit_hi:
                break
            if not 0x20 <= raw[0] < 0x7F:
                break
            if data[pos + 0x18] != 0x5C:              # '\\'
                break
            name = raw[:name_end].decode("ascii")
            records.append(PlacementRecord(
                index, pos, name,
                (addr_hi << 32) | addr_lo, (limit_hi << 32) | limit_lo,
                field10, byte14, byte15, byte16, byte17))
        return tuple(records)


class Volume:
    """A captured backup file: one or more chained ``BK4`` blocks."""

    def __init__(self, data: bytes, offsets: tuple[int, ...] | list[int] | None = None) -> None:
        if len(data) < HEADER_SIZE:
            raise VolumeError("file is shorter than one BK4 header")
        self.data = data
        self.blocks: list[Block] = []
        self.explicit_offsets = offsets is not None
        if offsets is not None:
            self._load_offsets(offsets)
            return
        chain_end = ""
        offset = 0
        while len(self.blocks) < MAX_BLOCKS:
            block = Block(self, offset)
            self.blocks.append(block)
            span = block.header.span
            if block.header.size_lo + block.header.size_hi == 0xFFFFFFFF:
                chain_end = "size words are the -1 sentinel (FUN_00bcd804 returns 0)"
                break
            nxt = offset + span
            if nxt <= offset:
                chain_end = "chain does not advance"
                break
            if nxt + HEADER_SIZE > len(data):
                chain_end = f"next block {nxt:#x} runs past the file end"
                break
            if data[nxt + 0x0C: nxt + 0x10] != BK4_MAGIC:
                chain_end = f"next block at {nxt:#x} is not BK4"
                break
            offset = nxt
        else:
            chain_end = f"stopped after {MAX_BLOCKS} blocks"
        self.chain_end = chain_end

    def _load_offsets(self, offsets: tuple[int, ...] | list[int]) -> None:
        """Parse blocks exactly at explicit file offsets (fail-closed)."""
        values = list(offsets)
        if not values:
            raise VolumeError("at least one explicit block offset is required")
        if len(values) > MAX_BLOCKS:
            raise VolumeError(f"too many explicit block offsets ({len(values)} > {MAX_BLOCKS})")
        for value in values:
            if not isinstance(value, int) or isinstance(value, bool) or value < 0:
                raise VolumeError(f"invalid block offset {value!r}")
        if values != sorted(set(values)):
            raise VolumeError("explicit block offsets must be unique and ascending")
        for value in values:
            self.blocks.append(Block(self, value))
        self.chain_end = "blocks given explicitly at " + ", ".join(f"{v:#x}" for v in values)

    @classmethod
    def load(cls, path: str | Path,
             offsets: tuple[int, ...] | list[int] | None = None) -> "Volume":
        return cls(Path(path).read_bytes(), offsets=offsets)

    def placement_records(self) -> tuple[PlacementRecord, ...]:
        for block in self.blocks:
            records = block.placement_records()
            if records:
                return records
        return ()


# ------------------------------------------------------------------- mount model


def resolve_value(value: int, windows=WINDOWS) -> int | None:
    """Translate a 64-bit ``space:offset`` value through the four window records.

    Mirrors ``FUN_00591f04``: unsigned ``src <= value < src + len`` and the result
    must fit in 32 bits.  Returns the physical address, or ``None`` when no window
    covers the value (the stock segment-4 case).
    """
    for src_lo, src_hi, dst_lo, dst_hi, len_lo, len_hi in windows:
        src = (src_hi << 32) | src_lo
        dst = (dst_hi << 32) | dst_lo
        length = (len_hi << 32) | len_lo
        if src <= value < src + length:
            mapped = (value - src + dst) & 0xFFFFFFFFFFFFFFFF
            if mapped >> 32:
                return None
            return mapped
    return None


class PlacedImage:
    """The segments a declared boot option places in physical memory.

    ``read`` returns ``None`` outside every segment, which is how the model
    reproduces "the next chained block is not present in RAM" without guessing at
    RAM contents.  ``file_at`` maps an address back to the captured file so a
    chained block can be identified by its file offset.
    """

    def __init__(self, segments: list[tuple[int, int, bytes]]) -> None:
        self.segments = segments

    @property
    def start(self) -> int:
        return min(pa for pa, _, _ in self.segments)

    @property
    def end(self) -> int:
        return max(pa + len(blob) for pa, _, blob in self.segments)

    def _find(self, pa: int, size: int) -> tuple[int, int, bytes] | None:
        for segment in self.segments:
            start, _, blob = segment
            if start <= pa and pa + size <= start + len(blob):
                return segment
        return None

    def read(self, pa: int, size: int) -> bytes | None:
        segment = self._find(pa, size)
        if segment is None:
            return None
        start, _, blob = segment
        offset = pa - start
        return blob[offset:offset + size]

    def file_at(self, pa: int) -> int | None:
        segment = self._find(pa, 1)
        if segment is None:
            return None
        start, file_offset, _ = segment
        return file_offset + (pa - start)

    def contains(self, pa: int, size: int = 1) -> bool:
        return self._find(pa, size) is not None


@dataclass(frozen=True)
class MapInstall:
    address: int
    block_offset: int | None
    note: str


@dataclass(frozen=True)
class MountPlan:
    """What ``FUN_00551c50`` installs for one declared block placement.

    ``map_a`` is always the block found at ``CP_BACKUP_BASE``; ``map_b`` is the
    chained block and is ``None`` when ``FUN_00bcd774`` rejects it (the mount then
    skips the second ``FUN_00551fc0`` call and only logs).
    """

    slot: str
    placed_pa: int
    placed_end: int
    map_a: MapInstall
    map_b: MapInstall | None
    map_a_lookup: Lookup | None

    def resolve_fa0182(self) -> int | None:
        if self.map_a_lookup is None or self.map_a_lookup.value is None:
            return None
        return resolve_value(self.map_a_lookup.value)


SLOTS = ("a", "b", "ring")
"""Declared placements of the captured volume at PA ``0x04000000``.

``a``
    The whole capture, i.e. block 0 first and block 1 at +0xE4000.  This is the
    stock placement and the control: map A resolves ``0x4_110C4000``, which no
    shipped window covers.
``b``
    Block 1 alone.  Map A then resolves ``0x8_09A08E00`` with no byte invented;
    the chained block at +0x15A000 falls outside the placement, so
    ``FUN_00bcd774`` rejects it and map B is not installed.
``ring``
    Block 1 at the base and block 0 at +0x15A000 (the span block 1's own
    +0x18/+0x1c words declare).  Both maps register, the total size stays
    ``0x23E000``, and no byte is invented.
"""


def slot_parts(volume: Volume, slot: str) -> list[tuple[int, int, bytes]]:
    """``(pa, file_offset, bytes)`` segments for one declared slot."""
    if slot not in SLOTS:
        raise VolumeError(f"unknown slot {slot!r} (expected one of {', '.join(SLOTS)})")
    if slot == "a":
        return [(CP_BACKUP_BASE, 0, volume.data)]
    if len(volume.blocks) < 2:
        raise VolumeError("the volume has no second BK4 block")
    block = volume.blocks[1]
    span = block.header.span
    available = max(0, min(len(volume.data) - block.offset, span))
    # The volume's own 4 KiB rounding allows at most 0xFFF bytes of page padding;
    # anything more means the capture is truncated and must not be padded silently.
    if span - available > 0xFFF:
        raise VolumeError(
            f"block 1 span {span:#x} is {span - available:#x} bytes longer than the "
            "capture (more than the 4 KiB page padding)")
    # The capture is exactly as long as block 1's last payload byte, so the span's
    # final 4 KiB page is not in the file; zero-fill it (no record can reach it).
    image = volume.data[block.offset: block.offset + span].ljust(span, b"\x00")
    parts = [(CP_BACKUP_BASE, block.offset, image)]
    if slot == "ring":
        head = volume.blocks[0]
        parts.append((CP_BACKUP_BASE + span, head.offset,
                      volume.data[head.offset: head.offset + head.header.span]))
    return parts


def slot_bytes(volume: Volume, slot: str) -> bytes:
    """The exact bytes a declared slot places, in address order."""
    return b"".join(blob for _, _, blob in slot_parts(volume, slot))


def slot_padding(volume: Volume, slot: str) -> int:
    """Bytes of the declared placement that the captured file does not supply."""
    supplied = sum(min(len(blob), max(0, len(volume.data) - offset))
                   for _, offset, blob in slot_parts(volume, slot))
    return len(slot_bytes(volume, slot)) - supplied


def mount_plan(volume: Volume, slot: str = "a") -> MountPlan:
    """Model the cpapp mount for one declared placement (no guest memory reads).

    Mirrors ``FUN_00551c50``: the block found at ``0x04000000`` becomes map A; the
    block at ``0x04000000 + round4k(+0x18 + +0x1c)`` becomes map B only if its
    ``+0x0c`` word is ``BK4\\0`` (``FUN_00bcd774`` accepts it).  Everything else the
    mount does is counters and logging.
    """
    placed = PlacedImage(slot_parts(volume, slot))
    block = volume.blocks[0 if slot == "a" else 1]
    map_a = MapInstall(CP_BACKUP_BASE, block.offset, "FUN_00551f48 installed map A")
    nxt = CP_BACKUP_BASE + block.header.span
    map_b = None
    head = placed.read(nxt, HEADER_SIZE)
    if head is not None and head[0x0C:0x10] == BK4_MAGIC:
        file_at = placed.file_at(nxt)
        twin = next((b for b in volume.blocks if b.offset == file_at), None)
        map_b = MapInstall(nxt, twin.offset if twin else None,
                           "FUN_00551fc0 installed map B")
    return MountPlan(slot, placed.start, placed.end,
                     map_a, map_b, block.lookup(0x00FA0182))


# ---------------------------------------------------------------------------- CLI


def _block_label(volume: Volume, block: Block) -> str:
    if volume.explicit_offsets:
        return f"@{block.offset:#x}"
    return "a" if block is volume.blocks[0] else chr(ord("a") + volume.blocks.index(block))


def _format64(value: int) -> str:
    return f"0x{value >> 32:08x}_{value & 0xFFFFFFFF:08x}"


def _cmd_summary(path: Path, block_offsets: list[int] | None = None) -> int:
    volume = Volume.load(path, offsets=block_offsets)
    print(f"{path.name}: {len(volume.data)} bytes, {len(volume.blocks)} BK4 blocks, "
          f"sha256 {sha256_file(path)}")
    for block in volume.blocks:
        header = block.header
        label = _block_label(volume, block)
        position = label if volume.explicit_offsets else f"{label} @{block.offset:#08x}"
        print(f"  block {position}: "
              f"base {header.base:#010x} span {header.span:#08x} "
              f"count {header.count} records {block.record_count} "
              f"+08 {header.word08:#010x} +28 {header.word28} +2c {header.word2c:#x} "
              f"checksum {header.checksum:#010x}")
    print(f"  chain ends: {volume.chain_end}")
    return 0


def _cmd_header(path: Path, block_offsets: list[int] | None = None) -> int:
    volume = Volume.load(path, offsets=block_offsets)
    fields = (
        ("+0x00 base", "base"), ("+0x04 word04", "word04"), ("+0x08 word08", "word08"),
        ("+0x10 count", "count"), ("+0x14 word14", "word14"), ("+0x18 size_lo", "size_lo"),
        ("+0x1C size_hi", "size_hi"), ("+0x20 checksum", "checksum"),
        ("+0x24 word24", "word24"), ("+0x28 word28", "word28"), ("+0x2C word2c", "word2c"),
        ("+0x30 word30", "word30"), ("+0x34 word34", "word34"),
        ("+0x38 word38", "word38"), ("+0x3C word3c", "word3c"),
    )
    labels = [_block_label(volume, b) for b in volume.blocks]
    print(f"{path.name}: {len(volume.blocks)} blocks")
    print("  field            " + "".join(f"{name:>14s}" for name in labels) + "  differs")
    for text, attr in fields:
        values = [getattr(block.header, attr) for block in volume.blocks]
        cells = "".join(f"{value:#14x}" for value in values)
        differs = "yes" if len(set(values)) > 1 else ""
        print(f"  {text:16s}{cells}  {differs}")
    spans = [b.header.span for b in volume.blocks]
    print(f"  {'span':16s}" + "".join(f"{value:#14x}" for value in spans) +
          ("  yes" if len(set(spans)) > 1 else ""))
    for block, span in zip(volume.blocks, spans):
        nxt = block.offset + span
        print(f"  block {_block_label(volume, block)} next = {nxt:#010x} "
              f"({nxt:#x} in file: {nxt + 0x100 <= len(volume.data)})")
    return 0


def _cmd_placement(path: Path, block_offsets: list[int] | None = None) -> int:
    volume = Volume.load(path, offsets=block_offsets)
    records = volume.placement_records()
    if not records:
        print(f"{path.name}: no placement manifest")
        return 1
    block = next(b for b in volume.blocks if b.placement_records())
    print(f"{path.name}: {len(records)} placement records from "
          f"{records[0].offset:#x} (block {_block_label(volume, block)} "
          f"+{PLACEMENT_BLOCK_OFFSET:#x}), stride {PLACEMENT_STRIDE:#x}")
    for rec in records:
        print(f"  [{rec.index}] {rec.name:16s} rec {rec.offset:#08x} "
              f"name {rec.offset + PLACEMENT_HEADER_SIZE:#08x} "
              f"{_format64(rec.address)} .. {_format64(rec.limit)} "
              f"span {rec.limit - rec.address + 1:#x} f10 {rec.field10} "
              f"tail {rec.byte14:02x} {rec.byte15:02x} {rec.byte16:02x} {rec.byte17:02x}")
    return 0


def _cmd_lookup(path: Path, resource_id: int, block_label: str | None,
                block_offsets: list[int] | None = None) -> int:
    volume = Volume.load(path, offsets=block_offsets)
    blocks = volume.blocks
    if block_label:
        if volume.explicit_offsets:
            raise VolumeError(
                "--block a|b selects by chain position and cannot be combined with "
                "--block-offset; select the offset itself instead")
        index = ord(block_label) - ord("a")
        if index < 0 or index >= len(blocks):
            raise VolumeError(f"no block {block_label!r} in this file")
        blocks = [blocks[index]]
    status = 0
    for block in blocks:
        label = _block_label(volume, block)
        prefix = f"block {label}" if volume.explicit_offsets else f"map {label}"
        result = block.lookup(resource_id)
        if not result.found:
            print(f"  {prefix}: id {resource_id:#08x} not present")
            status = 1
            continue
        rec = result.record
        assert rec is not None
        text = (f"  {prefix}: id {resource_id:#08x} module {result.module:#x} "
                f"item {result.item:#x} dir[{result.module:#x}]=({result.directory.count},"
                f"{result.directory.first_index}) slot {result.record_index} "
                f"record {rec.offset:#08x} tag {rec.tag:#x} off {rec.data_offset:#x} "
                f"type {result.resolved_type}")
        if result.value is not None:
            mapped = resolve_value(result.value)
            text += (f" value {_format64(result.value)} "
                     f"window -> {mapped:#x}" if mapped is not None
                     else f" value {_format64(result.value)} window -> none")
        print(text)
    return status


def _cmd_mount(path: Path, slot: str) -> int:
    volume = Volume.load(path)
    plan = mount_plan(volume, slot)
    print(f"{path.name}: slot {slot}, placed {plan.placed_pa:#010x}..{plan.placed_end:#010x}")
    print(f"  map A {plan.map_a.address:#010x} "
          f"(block at file {plan.map_a.block_offset:#x}) {plan.map_a.note}")
    if plan.map_b is None:
        span = volume.blocks[0 if slot == "a" else 1].header.span
        print(f"  map B: not installed. The chained block at {plan.placed_pa + span:#010x} "
              "is absent from the placed image or is not BK4, so FUN_00bcd774 returns -1 "
              "and FUN_00551c50 skips FUN_00551fc0")
    else:
        print(f"  map B {plan.map_b.address:#010x} "
              f"(block at file {plan.map_b.block_offset:#x}) {plan.map_b.note}")
    lookup = plan.map_a_lookup
    if lookup is not None and lookup.value is not None:
        mapped = plan.resolve_fa0182()
        print(f"  0xFA0182 -> {_format64(lookup.value)} "
              + (f"window -> {mapped:#010x}" if mapped is not None
                 else "matches no window (dmm_module_GetConfigData returns -1)"))
    else:
        print("  0xFA0182 -> not present in map A")
    return 0


def _cmd_slot(path: Path, slot: str, out: Path | None) -> int:
    volume = Volume.load(path)
    data = slot_bytes(volume, slot)
    digest = hashlib.sha256(data).hexdigest()
    if out is None:
        print(f"slot {slot}: {len(data)} bytes from {path.name}, sha256 {digest}")
        return 0
    out.write_bytes(data)
    print(f"wrote {out} ({len(data)} bytes, sha256 {digest})")
    return 0


def _add_block_offset_option(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--block-offset", type=lambda s: int(s, 0), action="append", dest="block_offsets",
        metavar="OFFSET",
        help="read BK4 blocks at these file offsets instead of following the block chain "
             "(repeatable, ascending)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("summary")
    p.add_argument("path", type=Path)
    _add_block_offset_option(p)
    p = sub.add_parser("header")
    p.add_argument("path", type=Path)
    _add_block_offset_option(p)
    p = sub.add_parser("placement")
    p.add_argument("path", type=Path)
    _add_block_offset_option(p)
    p = sub.add_parser("lookup")
    p.add_argument("path", type=Path)
    p.add_argument("resource_id", type=lambda s: int(s, 0))
    p.add_argument("--block", choices=("a", "b"))
    _add_block_offset_option(p)
    p = sub.add_parser("mount")
    p.add_argument("path", type=Path)
    p.add_argument("--slot", choices=SLOTS, default="a")
    p = sub.add_parser("slot")
    p.add_argument("path", type=Path)
    p.add_argument("slot", choices=SLOTS)
    p.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "summary":
            return _cmd_summary(args.path, args.block_offsets)
        if args.command == "header":
            return _cmd_header(args.path, args.block_offsets)
        if args.command == "placement":
            return _cmd_placement(args.path, args.block_offsets)
        if args.command == "lookup":
            return _cmd_lookup(args.path, args.resource_id, args.block, args.block_offsets)
        if args.command == "mount":
            return _cmd_mount(args.path, args.slot)
        return _cmd_slot(args.path, args.slot, args.out)
    except VolumeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
