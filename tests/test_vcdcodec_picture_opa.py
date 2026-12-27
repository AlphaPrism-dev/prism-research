"""Constructed trace and descriptor controls. No firmware or WBI archive required."""

import hashlib
import json
import struct
import tempfile
import unittest
from collections import Counter
from dataclasses import replace
from pathlib import Path

from tools.research import vcdcodec_picture_opa as opa


def word(value):
    return struct.pack("<I", value)


def picture_rows(nested):
    rows = []
    hits = Counter()

    def add(site, *spans, **regs):
        hits[site] += 1
        rows.append({"type": "probe_hit", "id": site, "va": hex(opa.SITES[site]), "hit": hits[site],
                     "deref": [{"addr": hex(a), "hex": b.hex()} for a, b in spans],
                     "regs": {k: hex(v) for k, v in regs.items()}})

    slot, origin, node, aux = 0x81008000, 0x4000, 0x6000, 0x8000
    header = opa.patch_word(bytes(64), 32, slot)
    previous = opa.patch_word(bytes(64), 12, 0xABCDEFA5)
    clip = opa.Clip(0, header, b"", b"", b"", b"", ())
    args = bytearray((i * 3) % 256 for i in range(524))
    flags = int(nested) << 24
    struct.pack_into("<4I", args, 0, 7 << 16, flags, 0, 0x12345000)
    struct.pack_into("<I8xIB", args, 16, 0, 1, 1)
    struct.pack_into("<II", args, 336, aux if nested else 0, 0x10016 if nested else 0)
    extra = bytes(range(22))
    add("picnode", (node, struct.pack("<8xI4xI20x", 7, 0x12345000)), r2=node)
    add("param", *((origin + a, args[a:a + 128]) for a in range(0, 524, 128)),
        (aux, extra), r0=0x643778F4, r1=origin, r5=aux - 0x808)
    dest = [0xA1200000 + j * 1024 for j in range(11)]
    for j, (off, size) in enumerate(((12, 64), (76, 256), (332, 64), (None, 22 if nested else 0),
                                     (396, 64), (None, 0), (460, 64))):
        source = origin + off if off else aux if size else 0
        data = args[off:off + 64] if off else extra.ljust(64, b"_")
        add("opacopy", r0=dest[j], r1=source, r2=size)
        add("aftercopy", (dest[j], data), r8=dest[j])
    issue = struct.pack("<16x9I4x", *(dest[j] for j in (0, 1, 2, 4, 6, 7, 8, 9, 10)))
    add("issue", (origin - 128, issue), sp=origin - 128)
    add("header", (opa.HEADER + opa.ALIAS, header))
    add("slot", (slot + opa.ALIAS, previous))
    meta = opa.patch_word(bytes(args[332:396]), 4, dest[3])
    if nested:
        add("nested", (dest[2], meta))
        meta = opa.patch_word(meta, 4, dest[3] - opa.ALIAS)
        add("nested_done", (dest[2], meta))
    add("control", (dest[2], meta), (dest[0], args[12:76]), r8=dest[2], r9=dest[0])
    pkt = struct.pack("<13I12x", 0x1F01, 0x70001, flags, 0xABCDEF00, dest[0] - opa.ALIAS,
                      0, dest[2] - opa.ALIAS if nested else 0, 0, 0, *(a - opa.ALIAS for a in dest[7:]))
    add("packet", (slot + opa.ALIAS, pkt))
    add("doorbell", r0=1, r1=slot + opa.ALIAS, r2=opa.DOOR, r3=0xF4004000)
    add("header", (opa.HEADER + opa.ALIAS, header))
    add("doorbell", r0=1, r1=slot + opa.ALIAS, r2=opa.DOOR, r3=0xF4004000)
    return rows, (clip, previous, 7, pkt[:48])


def parse(rows, args):
    profile = "".join(f"av {pc:x} {label}\n" for label, pc in opa.SITES.items())
    trace = opa.Trace(profile.encode(), "\n".join(map(json.dumps, rows)).encode())
    return opa.read_picture(trace, *args)


class PictureTests(unittest.TestCase):
    def test_missing_and_changed_inputs_fail_before_replay(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fixture"
            with self.assertRaisesRegex(opa.Mismatch, "unpack_firmware"):
                opa.ensure_ready(path, path.parent)
            with self.assertRaisesRegex(opa.Mismatch, "P62"):
                opa.pinned(path, "")
            path.write_bytes(b"fixture")
            with self.assertRaisesRegex(opa.Mismatch, "SHA-256"):
                opa.pinned(path, hashlib.sha256(b"original").hexdigest())
            self.assertEqual(path.read_bytes(), b"fixture")

    def test_prefix_rejects_lost_ordinal_and_repeated_word(self):
        line = (b"imola: cmd #1 core=1 op=0x1f pkt=[01 1f 00 00 11 22 33 44]" +
                b"".join(f" w{i}=0x{i + 16:08x}".encode() for i in range(10)))
        self.assertEqual(opa.prefixes(line)[0][8:], struct.pack("<10I", *range(16, 26)))
        for corrupted in (line + b"\n" + line, line.replace(b"w8=", b"w7="), line[:-13]):
            with self.assertRaises(opa.Mismatch):
                opa.prefixes(corrupted)

    def test_node_to_post_conversion_metadata(self):
        for nested in (False, True):
            pic = parse(*picture_rows(nested))
            self.assertEqual(pic.image, 0x12345000)
            self.assertEqual(opa.word(pic.packet, 12), 0xABCDEF00)
            self.assertEqual(opa.word(pic.packet, 16), 0x81200000)
            self.assertEqual(pic.payload, bytes(range(22)) if nested else b"")
            self.assertEqual(pic.meta[4:12], struct.pack("<2I", 0x81200C00, 0x10016) if nested else b"")

    def test_rejects_wrong_stage_missing_event_and_wrong_alias(self):
        for label, field, key in (("aftercopy", 0, "addr"), ("nested_done", 0, "hex"),
                                  ("control", 1, "hex"), ("packet", 0, "addr"),
                                  ("param", 3, "addr"), ("param", 5, "hex")):
            rows, args = picture_rows(True)
            part = next(row for row in rows if row["id"] == label)["deref"][field]
            part[key] = "ff" + part[key][2:] if key == "hex" else "0xdead"
            with self.subTest(label=label, field=field), self.assertRaises(opa.Mismatch):
                parse(rows, args)
        rows, args = picture_rows(True)
        rows.pop(4)
        with self.assertRaisesRegex(opa.Mismatch, "P62 site"):
            parse(rows, args)

    def test_image_cycle_and_late_sample_are_independent(self):
        late = bytearray(524288)
        late[0], late[72] = 1, 3
        late[1024], late[1049] = 1, 1
        struct.pack_into("<3I", late, 12, 1920, 1080, 1920)
        pictures = []
        for i in range(150):
            offset = 4096 + 1024 * i
            image = 0x27000000 + (i % 10) * (1920 * 1080)
            source = word(image) + bytes(60)
            if 30 <= i < 76:
                late[offset:offset + 64] = source
            pkt = struct.pack("<8xI4xI44x", i == 149, opa.POOL + offset)
            pictures.append(opa.Picture(pkt, source, b"x" if i % 30 == 2 else b""))
        clip = opa.Clip(0, b"", b"", b"", b"", bytes(late), tuple(pictures))
        self.assertEqual(opa.capture_metrics(clip)["late_first_id"], 30)
        pictures[1] = replace(pictures[1], source=word(0x27000000 + 1920 * 1088) + bytes(60))
        with self.assertRaisesRegex(opa.Mismatch, "image token cycle"):
            opa.capture_metrics(replace(clip, pictures=tuple(pictures)))

    def test_descriptor_separates_visible_coded_pitch_and_source_words(self):
        fields = opa.rx_fields((3240, 2160, 3264), (0x12345000, 33))
        self.assertEqual(struct.unpack_from("<4H", fields, 8), (3240, 2160, 3248, 2160))
        self.assertEqual(struct.unpack_from("<4I", fields, 16), (0x12345000, 3264, 33, 3264))
        self.assertEqual(struct.unpack_from("<2H", fields, 36), (3240, 2160))

    def test_irq_masks_retain_other_bits(self):
        writes = [value for _, addr, write, value in opa.init_io(0x5040) if write and addr == 0xBE0000C4]
        self.assertEqual(writes, [0x5140, 0x5340, 0x5740, 0x5F40])
