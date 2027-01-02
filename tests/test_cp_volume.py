"""Tests for tools/research/cp_volume.py (a6700 CP BK4 backup volume, E9220).

Two layers, matching the repository pattern for evidence parsers:

* constructed fixtures pin the header/directory/record grammar, the chain
  arithmetic and the fail-closed checks without any firmware input;
* real-file checks are skipped when ``artifacts/a6700-boot/run/fat`` is absent and
  otherwise assert the exact bytes and offsets recorded in
  docs/evidence/9233-a6700-cp-backup-generation.md.

No QEMU, camera, USB, SD or /dev/mem access.
"""
from __future__ import annotations

import contextlib
import hashlib
import io
import struct
import tempfile
import unittest
from pathlib import Path

from tools.research.cp_volume import (
    BK4_MAGIC,
    CP_BACKUP_BASE,
    PLACEMENT_STRIDE,
    PLACEMENT_TABLE_OFFSET,
    Volume,
    VolumeError,
    main,
    mount_plan,
    resolve_value,
    round4k,
    slot_bytes,
    slot_padding,
)

# The parser's legacy manifest anchor is block-relative: stock file 0x14D2D8 minus
# stock block 1 at 0xE4000 (E9313 notes the full manifest starts one record earlier).
PLACEMENT_BLOCK_OFFSET = PLACEMENT_TABLE_OFFSET - 0xE4000

REPO = Path(__file__).resolve().parents[1]
FAT = REPO / "artifacts/a6700-boot/run/fat"
BACKUP = FAT / "Backup.bin"
BACKUP_BAK = FAT / "Backup.bak"
BACKUP_CHO = FAT / "Backup-cho.bin"

BACKUP_SHA256 = "63a1f044ff435c8cf8401233ec93828c19fd846676ec833b1a4c3215f8a25823"


# --------------------------------------------------------------------- fixtures


def build_block(
    *,
    dirs: list[tuple[int, int]],
    records: list[tuple[int, int, int]],
    payload: bytes = b"",
    word08: int = 0x100,
    word28: int = 0,
    word2c: int = 0,
    span: int | None = None,
) -> bytes:
    """Build one BK4 block whose declared span is exactly ``span`` bytes.

    ``dirs`` are ``(count, first_index)`` entries, ``records`` are
    ``(tag, data_offset, type)`` triples and ``payload`` is appended at
    ``0x100 + 6*len(dirs) + 6*len(records)``.  The +0x18 word carries the span so
    ``round4k(+0x18 + +0x1c)`` returns it unchanged (a 4 KiB multiple).
    """
    count = len(dirs)
    payload_offset = 0x100 + 6 * count + 6 * len(records)
    body_end = payload_offset + len(payload)
    block_span = round4k(body_end) if span is None else span
    if block_span < body_end:
        raise AssertionError("fixture span is smaller than its body")
    header = bytearray(0x100)
    struct.pack_into("<I", header, 0x00, 0x04000000)
    struct.pack_into("<I", header, 0x04, 0xAAAAAAAA)
    struct.pack_into("<I", header, 0x08, word08)
    header[0x0C:0x10] = BK4_MAGIC
    struct.pack_into("<I", header, 0x10, count)
    struct.pack_into("<I", header, 0x18, block_span)
    struct.pack_into("<I", header, 0x1C, 0)
    struct.pack_into("<I", header, 0x20, 0)
    struct.pack_into("<I", header, 0x24, 0x30)
    struct.pack_into("<I", header, 0x28, word28)
    struct.pack_into("<I", header, 0x2C, word2c)
    body = bytearray()
    for entry_count, first in dirs:
        body += struct.pack("<HI", entry_count, first)
    for tag, data_offset, type_ in records:
        body += struct.pack("<HI", tag, (type_ << 24) | (data_offset & 0xFFFFFF))
    image = bytes(header) + bytes(body) + payload
    return image.ljust(block_span, b"\x00")


def fa_block(value: int, payload: bytes = b"", span: int | None = None) -> bytes:
    """A block with a 0xFA page and a type-8 record for id 0x00FA0182.

    The directory entry must declare at least ``item + 1`` records because
    ``FUN_00bcd466`` rejects ``item >= count``; the record sits at that index and
    the filler records point at one scratch byte.
    """
    item = 0x182
    count = item + 1
    dirs = [(0, 0)] * 0x100
    dirs[0xFA] = (count, 0)
    records_end = 0x100 + 6 * len(dirs) + 6 * count
    value_offset = records_end
    scratch_offset = records_end + 8
    records = [(0, scratch_offset, 1)] * item
    records.append((0, value_offset, 8))
    data = struct.pack("<II", value & 0xFFFFFFFF, value >> 32) + b"\x00" + payload
    return build_block(dirs=dirs, records=records, payload=data, span=span)


def placement_record(name: str, address: int, limit: int) -> bytes:
    """One 0x90-byte placement-manifest record with the same space word in both halves."""
    record = bytearray(PLACEMENT_STRIDE)
    struct.pack_into("<IIII", record, 0, address & 0xFFFFFFFF, address >> 32,
                     limit & 0xFFFFFFFF, limit >> 32)
    struct.pack_into("<IBBBB", record, 0x10, 8, 0, 0, 0, 0x05)
    raw = name.encode("ascii")
    record[0x18:0x18 + len(raw)] = raw
    return bytes(record)


def two_block_volume(first: int, second: int) -> bytes:
    """A chained volume: block 0 from ``first``, block 1 from ``second``."""
    block0 = fa_block(first)
    block1 = fa_block(second)
    return block0 + block1


def diff_ranges(left: bytes, right: bytes) -> list[tuple[int, int]]:
    out = []
    index = 0
    limit = min(len(left), len(right))
    while index < limit:
        if left[index] != right[index]:
            end = index
            while end < limit and left[end] != right[end]:
                end += 1
            out.append((index, end))
            index = end
        else:
            index += 1
    return out


# ------------------------------------------------------------------ constructed


class ConstructedVolumeTest(unittest.TestCase):
    def test_round4k(self) -> None:
        self.assertEqual(round4k(0), 0)
        self.assertEqual(round4k(0x37B60 + 0xABEE5), 0xE4000)
        self.assertEqual(round4k(0x31360 + 0x128C79), 0x15A000)
        self.assertEqual(round4k(0x23DFD9), 0x23E000)

    def test_two_blocks_and_chain(self) -> None:
        volume = Volume(two_block_volume(0x00000004_110C4000, 0x00000008_09A08E00))
        self.assertEqual(len(volume.blocks), 2)
        self.assertEqual(volume.blocks[0].offset, 0)
        self.assertEqual(volume.blocks[1].offset, volume.blocks[0].header.span)
        self.assertEqual(volume.blocks[0].header.base, CP_BACKUP_BASE)
        self.assertEqual(volume.blocks[0].lookup(0x00FA0182).value, 0x00000004_110C4000)
        self.assertEqual(volume.blocks[1].lookup(0x00FA0182).value, 0x00000008_09A08E00)

    def test_mount_slot_a_and_b(self) -> None:
        volume = Volume(two_block_volume(0x00000004_110C4000, 0x00000008_09A08E00))
        stock = mount_plan(volume, "a")
        self.assertEqual(stock.map_a.address, CP_BACKUP_BASE)
        self.assertEqual(stock.map_a.block_offset, 0)
        self.assertIsNotNone(stock.map_b)
        self.assertEqual(stock.map_b.address, CP_BACKUP_BASE + volume.blocks[0].header.span)
        self.assertIsNone(stock.resolve_fa0182())
        moved = mount_plan(volume, "b")
        self.assertEqual(moved.map_a.block_offset, volume.blocks[1].offset)
        self.assertIsNone(moved.map_b)
        self.assertEqual(moved.resolve_fa0182(), 0x09A08E00)

    def test_slot_bytes_are_byte_preserving(self) -> None:
        volume = Volume(two_block_volume(0x00000004_110C4000, 0x00000008_09A08E00))
        span0 = volume.blocks[0].header.span
        span1 = volume.blocks[1].header.span
        self.assertEqual(slot_bytes(volume, "a"), volume.data)
        self.assertEqual(slot_bytes(volume, "b"), volume.data[span0:span0 + span1])
        ring = slot_bytes(volume, "ring")
        self.assertEqual(ring[:span1], volume.data[span0:span0 + span1])
        self.assertEqual(ring[span1:], volume.data[:span0])
        self.assertEqual(slot_padding(volume, "ring"), 0)

    def test_bad_magic_is_rejected(self) -> None:
        data = bytearray(fa_block(0))
        data[0x0C:0x10] = b"BK3\x00"
        with self.assertRaises(VolumeError):
            Volume(bytes(data))

    def test_zero_directory_count_is_rejected(self) -> None:
        data = bytearray(fa_block(0))
        struct.pack_into("<I", data, 0x10, 0)
        with self.assertRaises(VolumeError):
            Volume(bytes(data))

    def test_truncated_header_is_rejected(self) -> None:
        with self.assertRaises(VolumeError):
            Volume(b"BK4\x00" + b"\x00" * 32)

    def test_directory_past_file_is_rejected(self) -> None:
        data = bytearray(fa_block(0))
        struct.pack_into("<I", data, 0x10, 0x10000)
        with self.assertRaises(VolumeError):
            Volume(bytes(data)[:0x200])

    def test_record_payload_overlap_is_rejected(self) -> None:
        dirs = [(1, 0)]
        # A record that points at itself: data_offset 0 lands inside the record array.
        with self.assertRaises(VolumeError):
            Volume(build_block(dirs=dirs, records=[(0, 0, 8)], payload=b"\x00" * 8))

    def test_record_index_out_of_range_is_rejected(self) -> None:
        volume = Volume(two_block_volume(0, 0))
        with self.assertRaises(VolumeError):
            volume.blocks[0].record(volume.blocks[0].record_count)

    def test_indirect_type_is_resolved(self) -> None:
        # type 0xFF at base+off holds the real type (8) as a u16; the payload
        # starts two bytes later (FUN_00bcd4fc / FUN_00bcd530).
        item = 0x182
        count = item + 1
        dirs = [(0, 0)] * 0x100
        dirs[0xFA] = (count, 0)
        records_end = 0x100 + 6 * len(dirs) + 6 * count
        indirect_offset = records_end
        records = [(0, records_end + 0x10, 1)] * item
        records.append((0, indirect_offset, 0xFF))
        payload = struct.pack("<H", 8) + struct.pack("<II", 0x09A08E00, 8)
        data = build_block(dirs=dirs, records=records, payload=payload)
        volume = Volume(data)
        result = volume.blocks[0].lookup(0x00FA0182)
        self.assertEqual(result.resolved_type, 8)
        self.assertEqual(result.value, 0x00000008_09A08E00)
        self.assertEqual(result.payload_offset, indirect_offset + 2)

    def test_missing_module_and_item_are_not_errors(self) -> None:
        volume = Volume(fa_block(0))
        module_missing = volume.blocks[0].lookup(0x00FB0182)
        self.assertFalse(module_missing.found)
        item_missing = volume.blocks[0].lookup(0x00FA0183)
        self.assertFalse(item_missing.found)

    def test_resolve_value_windows(self) -> None:
        self.assertEqual(resolve_value(0x00000008_09A08E00), 0x09A08E00)
        self.assertEqual(resolve_value(0x00000005_00000100), 0x80000100)
        self.assertEqual(resolve_value(0x00000000_FE030000), 0xFE030000)
        self.assertIsNone(resolve_value(0x00000004_110C4000))
        self.assertIsNone(resolve_value(0x00000009_00000000))

    def test_placement_manifest_follows_a_moved_block_b(self) -> None:
        # Block 0 grown to 0x3000 moves block 1; its placement table is block-relative.
        moved_offset = 0x3000
        span = 0x6A000
        block1 = bytearray(fa_block(0x00000008_09A08E00, span=span))
        record = placement_record("\\test.bin", 0x00000008_09A08E00, 0x00000008_09A21DFF)
        block1[PLACEMENT_BLOCK_OFFSET:PLACEMENT_BLOCK_OFFSET + PLACEMENT_STRIDE] = record
        volume = Volume(fa_block(0x00000004_110C4000, span=moved_offset) + bytes(block1))
        self.assertEqual(volume.blocks[1].offset, moved_offset)
        self.assertEqual(volume.blocks[1].lookup(0x00FA0182).value, 0x00000008_09A08E00)
        records = volume.placement_records()
        self.assertEqual(len(records), 1)
        self.assertEqual(records[0].name, "\\test.bin")
        self.assertEqual(records[0].offset, moved_offset + PLACEMENT_BLOCK_OFFSET)

    def test_explicit_block_offsets_parse_a_fragment(self) -> None:
        # A single BK4 block stored at 0x3000 in a larger file is not reachable from
        # offset 0; explicit offsets parse only the blocks named.
        data = b"\x00" * 0x3000 + fa_block(0x00000008_09A08E00)
        with self.assertRaises(VolumeError):
            Volume(data)
        volume = Volume(data, offsets=(0x3000,))
        self.assertEqual(len(volume.blocks), 1)
        self.assertEqual(volume.blocks[0].offset, 0x3000)
        self.assertEqual(volume.blocks[0].lookup(0x00FA0182).value, 0x00000008_09A08E00)
        self.assertIn("explicit", volume.chain_end)

    def test_explicit_block_offsets_reject_bad_lists(self) -> None:
        data = fa_block(0)
        with self.assertRaises(VolumeError):
            Volume(data, offsets=())
        with self.assertRaises(VolumeError):
            Volume(data, offsets=(-1,))
        with self.assertRaises(VolumeError):
            Volume(data, offsets=(0x1000, 0x0))
        with self.assertRaises(VolumeError):
            Volume(data, offsets=(0, 0))
        with self.assertRaises(VolumeError):
            Volume(data, offsets=(0x100000,))
        with self.assertRaises(VolumeError):
            Volume(data, offsets=[0] * 17)

    def test_cli_lookup_with_explicit_block_offset(self) -> None:
        data = b"\x00" * 0x3000 + fa_block(0x00000008_09A08E00)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fragment.bin"
            path.write_bytes(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = main(["lookup", str(path), "0x00FA0182", "--block-offset", "0x3000"])
        self.assertEqual(status, 0)
        self.assertIn("0x00000008_09a08e00", out.getvalue())
        self.assertIn("block @0x3000", out.getvalue())
        self.assertNotIn("map a", out.getvalue())

    def test_cli_lookup_grown_block0_with_only_block_b_offset(self) -> None:
        moved_offset = 0x3000
        data = (fa_block(0x00000004_110C4000, span=moved_offset) +
                fa_block(0x00000008_09A08E00))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "overlay.bin"
            path.write_bytes(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = main(["lookup", str(path), "0x00FA0182",
                               "--block-offset", f"{moved_offset:#x}"])
        self.assertEqual(status, 0)
        text = out.getvalue()
        self.assertIn("block @0x3000", text)
        self.assertIn("0x00000008_09a08e00", text)
        self.assertNotIn("0x00000004_110c4000", text)
        self.assertNotIn("map a", text)

    def test_cli_lookup_rejects_block_choice_with_explicit_offsets(self) -> None:
        data = b"\x00" * 0x3000 + fa_block(0x00000008_09A08E00)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fragment.bin"
            path.write_bytes(data)
            out = io.StringIO()
            err = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                status = main(["lookup", str(path), "0x00FA0182",
                               "--block", "b", "--block-offset", "0x3000"])
        self.assertEqual(status, 2)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("--block-offset", err.getvalue())

    def test_cli_summary_and_header_explicit_labels(self) -> None:
        data = b"\x00" * 0x3000 + fa_block(0x00000008_09A08E00)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fragment.bin"
            path.write_bytes(data)
            for command in ("summary", "header"):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    status = main([command, str(path), "--block-offset", "0x3000"])
                text = out.getvalue()
                self.assertEqual(status, 0)
                self.assertIn("@0x3000", text)
                self.assertNotIn("block a", text)
                self.assertNotIn("map a", text)

    def test_cli_placement_with_explicit_block_offset(self) -> None:
        span = 0x6A000
        block = bytearray(fa_block(0x00000008_09A08E00, span=span))
        block[PLACEMENT_BLOCK_OFFSET:PLACEMENT_BLOCK_OFFSET + PLACEMENT_STRIDE] = (
            placement_record("\\test.bin", 0x00000008_09A08E00, 0x00000008_09A21DFF))
        data = b"\x00" * 0x1000 + bytes(block)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fragment.bin"
            path.write_bytes(data)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                status = main(["placement", str(path), "--block-offset", "0x1000"])
        self.assertEqual(status, 0)
        self.assertIn("\\test.bin", out.getvalue())
        self.assertIn("block @0x1000", out.getvalue())
        self.assertIn(f"{0x1000 + PLACEMENT_BLOCK_OFFSET:#x}", out.getvalue())


# ------------------------------------------------------------------- real files


@unittest.skipUnless(BACKUP.is_file(), "artifacts/a6700-boot/run/fat/Backup.bin not present")
class CapturedVolumeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.volume = Volume.load(BACKUP)

    def test_identity_and_block_count(self) -> None:
        digest = hashlib.sha256(BACKUP.read_bytes()).hexdigest()
        self.assertEqual(digest, BACKUP_SHA256)
        self.assertEqual(len(self.volume.data), 0x23DFD9)
        self.assertEqual(len(self.volume.blocks), 2)

    def test_header_words(self) -> None:
        first, second = (block.header for block in self.volume.blocks)
        self.assertEqual(first.base, 0x04000000)
        self.assertEqual(second.base, 0x04000000)
        self.assertEqual((first.word04, second.word04), (0xAAAAAAAA, 0xAAAAAAAA))
        self.assertEqual((first.word08, second.word08), (0x101, 0x100))
        self.assertEqual((first.magic, second.magic), (BK4_MAGIC, BK4_MAGIC))
        self.assertEqual((first.count, second.count), (0x333, 0x333))
        self.assertEqual((first.word14, second.word14), (0x9131, 0x7FDA))
        self.assertEqual((first.size_lo, second.size_lo), (0x37B60, 0x31360))
        self.assertEqual((first.size_hi, second.size_hi), (0xABEE5, 0x128C79))
        self.assertEqual((first.checksum, second.checksum), (0x1EFABC2, 0x948E0B6))
        self.assertEqual((first.word24, second.word24), (0x30, 0x30))
        self.assertEqual((first.word28, second.word28), (1, 0))
        self.assertEqual((first.word2c, second.word2c), (0x10F4, 0))
        self.assertEqual((first.word38, second.word38), (0x180507E9, 0x180507E9))
        self.assertEqual((first.word3c, second.word3c), (0x371B03, 0x330004))

    def test_chain_arithmetic(self) -> None:
        first, second = self.volume.blocks
        self.assertEqual(first.header.span, 0xE4000)
        self.assertEqual(second.offset, 0xE4000)
        self.assertEqual(second.header.span, 0x15A000)
        self.assertEqual(0xE4000 + 0x15A000, 0x23E000)
        # The capture ends exactly at the last payload byte, 0x27 bytes before the
        # 4 KiB-rounded end of block 1.
        self.assertEqual(len(self.volume.data), 0xE4000 + 0x159FD9)
        self.assertEqual(self.volume.chain_end, "next block 0x23e000 runs past the file end")

    def test_directory_and_record_bytes(self) -> None:
        first, second = self.volume.blocks
        self.assertEqual(self.volume.data[0x6DC:0x6DC + 6], bytes.fromhex("54 02 06 51 00 00"))
        self.assertEqual(self.volume.data[0xE46DC:0xE46DC + 6], bytes.fromhex("5a 02 4e 71 00 00"))
        entry_a = first.directory()[0xFA]
        entry_b = second.directory()[0xFA]
        self.assertEqual((entry_a.count, entry_a.first_index), (596, 20742))
        self.assertEqual((entry_b.count, entry_b.first_index), (602, 29006))
        self.assertEqual(self.volume.data[0x20362:0x20362 + 6],
                         bytes.fromhex("00 00 64 03 07 08"))
        self.assertEqual(self.volume.data[0x110512:0x110512 + 6],
                         bytes.fromhex("00 00 34 bc 06 08"))
        self.assertEqual(self.volume.data[0x70364:0x70364 + 8],
                         bytes.fromhex("00 40 0c 11 04 00 00 00"))
        self.assertEqual(self.volume.data[0x14FC34:0x14FC34 + 8],
                         bytes.fromhex("00 8e a0 09 08 00 00 00"))
        self.assertEqual(first.record_count, 37169)
        self.assertEqual(second.record_count, 32730)

    def test_fa0182_values_and_window_resolution(self) -> None:
        first, second = self.volume.blocks
        lookup_a = first.lookup(0x00FA0182)
        lookup_b = second.lookup(0x00FA0182)
        self.assertEqual(lookup_a.value, 0x00000004_110C4000)
        self.assertEqual(lookup_b.value, 0x00000008_09A08E00)
        self.assertEqual(lookup_a.payload_offset, 0x70364)
        self.assertEqual(lookup_b.payload_offset, 0x14FC34)
        self.assertIsNone(resolve_value(lookup_a.value))
        self.assertEqual(resolve_value(lookup_b.value), 0x09A08E00)

    def test_fa0191_matches_the_placement_manifest(self) -> None:
        placement = {record.name: record for record in self.volume.placement_records()}
        value_b = self.volume.blocks[1].lookup(0x00FA0191).value
        self.assertEqual(value_b, 0x00000008_09179000)
        self.assertEqual(value_b & 0xFFFFFFFF, placement["\\cpImg.dat"].address & 0xFFFFFFFF)
        # Block 0 answers the same id with a segment-4 value.
        self.assertEqual(self.volume.blocks[0].lookup(0x00FA0191).value,
                         0x00000004_10524000)
        self.assertEqual(self.volume.blocks[0].lookup(0x00FA0183).value,
                         self.volume.blocks[1].lookup(0x00FA0183).value)

    def test_group_0x76_differs(self) -> None:
        first, second = self.volume.blocks
        self.assertEqual(first.directory()[0x76].count, 0)
        self.assertEqual(second.directory()[0x76].count, 1)
        self.assertFalse(first.lookup(0x00760000).found)
        entry = second.lookup(0x00760000)
        self.assertTrue(entry.found)
        self.assertEqual((entry.resolved_type, entry.record.data_offset), (1, 0x5FC50))

    def test_placement_manifest(self) -> None:
        self.assertEqual(self.volume.blocks[0].placement_records(), ())
        records = self.volume.placement_records()
        self.assertEqual(len(records), 10)
        self.assertEqual([record.name for record in records], [
            "\\bonobo.bin", "\\tomco.txt", "\\DmmCfg.bin", "\\OldAmtCL.bin",
            "\\SysSound.bin", "\\cpapp-b.bin", "\\defdet.bin", "\\cpImg.dat",
            "\\psd.bin", "\\lensfile.bin"])
        dmm = records[2]
        self.assertEqual(dmm.offset, 0x14D3F8)
        self.assertEqual(self.volume.data[dmm.offset:dmm.offset + 0x18],
                         bytes.fromhex("00 8e a0 09 08 00 00 00 ff 1d a2 09 08 00 00 00"
                                       " 08 00 00 00 00 00 00 05"))
        self.assertEqual(dmm.address, 0x00000008_09A08E00)
        self.assertEqual(dmm.limit, 0x00000008_09A21DFF)
        self.assertEqual((dmm.field10, dmm.byte17), (8, 0x05))
        self.assertEqual(records[1].offset, 0x14D368)      # \tomco.txt
        self.assertEqual(records[5].offset, 0x14D5A8)      # \cpapp-b.bin
        self.assertEqual(records[7].offset, 0x14D6C8)      # \cpImg.dat
        self.assertEqual(records[-1].offset, PLACEMENT_TABLE_OFFSET + 9 * 0x90)

    def test_documented_offsets_0e14d630_and_0e14d6f0_are_not_record_starts(self) -> None:
        # E9219 quoted 0x14D630 for \cpapp-b.bin and 0x14D6F0 for \cpImg.dat.
        # The records start at 0x14D5A8 and 0x14D6C8; the quoted bytes are inside
        # the 0x78-byte name slots.
        cpapp = self.volume.placement_records()[5]
        cpimg = self.volume.placement_records()[7]
        self.assertEqual(cpapp.offset + 0x88, 0x14D630)
        self.assertEqual(cpimg.offset + 0x28, 0x14D6F0)
        self.assertEqual(self.volume.data[0x14D630:0x14D638], b"\x00" * 8)
        self.assertEqual(self.volume.data[0x14D6F0:0x14D700], b"\x00" * 16)
        self.assertEqual(self.volume.data[0x14D5C0:0x14D5CC], b"\\cpapp-b.bin")
        self.assertEqual(self.volume.data[0x14D6E0:0x14D6EA], b"\\cpImg.dat")

    def test_mount_plan_for_every_slot(self) -> None:
        stock = mount_plan(self.volume, "a")
        self.assertEqual(stock.map_a.block_offset, 0)
        self.assertIsNotNone(stock.map_b)
        self.assertEqual(stock.map_b.address, CP_BACKUP_BASE + 0xE4000)
        self.assertEqual(stock.map_b.block_offset, 0xE4000)
        self.assertIsNone(stock.resolve_fa0182())

        second = mount_plan(self.volume, "b")
        self.assertEqual(second.map_a.block_offset, 0xE4000)
        self.assertIsNone(second.map_b)
        self.assertEqual(second.resolve_fa0182(), 0x09A08E00)
        self.assertEqual(second.placed_end, CP_BACKUP_BASE + 0x15A000)

        ring = mount_plan(self.volume, "ring")
        self.assertEqual(ring.map_a.block_offset, 0xE4000)
        self.assertIsNotNone(ring.map_b)
        self.assertEqual(ring.map_b.address, CP_BACKUP_BASE + 0x15A000)
        self.assertEqual(ring.map_b.block_offset, 0)
        self.assertEqual(ring.resolve_fa0182(), 0x09A08E00)
        self.assertEqual(ring.placed_end, CP_BACKUP_BASE + 0x23E000)

    def test_slot_identities(self) -> None:
        self.assertEqual(len(slot_bytes(self.volume, "a")), 0x23DFD9)
        moved = slot_bytes(self.volume, "b")
        self.assertEqual(len(moved), 0x15A000)
        self.assertEqual(slot_padding(self.volume, "b"), 0x27)
        self.assertEqual(hashlib.sha256(moved).hexdigest(),
                         "c9887f456c511b9a3ed3e2008316aff091d7106250f479dba7471739d140d14a")
        ring = slot_bytes(self.volume, "ring")
        self.assertEqual(len(ring), 0x23E000)
        self.assertEqual(ring[:0x15A000], moved)
        self.assertEqual(ring[0x15A000:], self.volume.data[:0xE4000])
        self.assertEqual(hashlib.sha256(ring).hexdigest(),
                         "e78c7cce1cbd4b8861c65ebf14987182ffa08a88c012e52aff02cafe84ac6fd6")

    def test_unknown_slot_is_rejected(self) -> None:
        with self.assertRaises(VolumeError):
            slot_bytes(self.volume, "c")


@unittest.skipUnless(BACKUP.is_file() and BACKUP_BAK.is_file() and BACKUP_CHO.is_file(),
                     "the three Backup captures are not present")
class BackupVariantTest(unittest.TestCase):
    """The three captures are one live write cycle of block 0 (E9220 section 3)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.bin = Volume.load(BACKUP)
        cls.bak = Volume.load(BACKUP_BAK)
        cls.cho = Volume.load(BACKUP_CHO)

    def test_update_counter_and_checksum(self) -> None:
        self.assertEqual(self.bak.blocks[0].header.word2c, 0x10F3)
        self.assertEqual(self.bin.blocks[0].header.word2c, 0x10F4)
        self.assertEqual(self.cho.blocks[0].header.word2c, 0x10F4)
        self.assertEqual(self.bak.blocks[0].header.checksum, 0x1EFABCB)
        self.assertEqual(self.cho.blocks[0].header.checksum, 0x1EFABBC)
        self.assertEqual(self.bin.blocks[0].header.checksum, 0x1EFABC2)
        self.assertEqual(self.bin.blocks[1].header.checksum, self.bak.blocks[1].header.checksum)

    def test_the_write_only_changes_two_records(self) -> None:
        self.assertEqual(diff_ranges(self.bin.data, self.cho.data),
                         [(0x20, 0x21), (0x4CE13, 0x4CE14)])
        self.assertEqual(diff_ranges(self.bin.data, self.bak.data),
                         [(0x20, 0x21), (0x2C, 0x2D), (0xA7C3C, 0xA7C3E)])

    def test_fa0182_payload_is_identical_in_all_three(self) -> None:
        for volume in (self.bin, self.bak, self.cho):
            self.assertEqual(volume.data[0x70364:0x70364 + 8],
                             bytes.fromhex("00 40 0c 11 04 00 00 00"))
            self.assertEqual(volume.data[0x14FC34:0x14FC34 + 8],
                             bytes.fromhex("00 8e a0 09 08 00 00 00"))


if __name__ == "__main__":
    unittest.main()
