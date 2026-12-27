"""Constructed trace and descriptor controls. No firmware or WBI archive required."""

import csv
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


def picture_rows(nested, channel=1):
    rows = []
    hits = Counter()

    def add(site, *spans, **regs):
        hits[site] += 1
        rows.append({"type": "probe_hit", "id": site, "va": hex(opa.SITES[site]), "hit": hits[site],
                     "deref": [{"addr": hex(a), "hex": b.hex()} for a, b in spans],
                     "regs": {k: hex(v) for k, v in regs.items()}})

    slot, origin, node, aux = 0x81008000, 0x4000, 0x6000, 0x8000
    header = opa.patch_word(bytes(64), 24 + 8 * channel, slot)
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
    pkt = struct.pack("<13I12x", 0x1F00 | channel, 0x70000 | channel, flags, 0xABCDEF00, dest[0] - opa.ALIAS,
                      0, dest[2] - opa.ALIAS if nested else 0, 0, 0, *(a - opa.ALIAS for a in dest[7:]))
    add("packet", (slot + opa.ALIAS, pkt))
    bell = "doorbell" if channel else "system_door"
    add(bell, r0=channel, r1=slot + opa.ALIAS, r2=opa.DOOR, r3=0xF4004000)
    add("header", (opa.HEADER + opa.ALIAS, header))
    add(bell, r0=channel, r1=slot + opa.ALIAS, r2=opa.DOOR, r3=0xF4004000)
    return rows, (clip, previous, 7, pkt[:48])


def parse(rows, args, channel=1):
    profile = "".join(f"av {pc:x} {label}\n" for label, pc in opa.SITES.items())
    trace = opa.Trace(profile.encode(), "\n".join(map(json.dumps, rows)).encode())
    return opa.read_picture(trace, *args, channel=channel)


class PictureTests(unittest.TestCase):
    def test_published_register_and_decision_streams(self):
        path = opa.PROJECT_ROOT / "docs/evidence/manifests/3600033-vcdcodec-command-results.tsv"
        with path.open(encoding="ascii", newline="") as stream:
            rows = list(csv.DictReader(stream, delimiter="\t"))
        self.assertCountEqual([row["capture"] for row in rows], opa.COLD_PINS)
        for row in rows:
            mode, group, n, _, _ = opa.CHANNEL_INPUTS[row["capture"]]
            self.assertEqual((row["mode"], int(row["channel"]), int(row["pictures"])), (mode, group, n))
            data, decoded = hashlib.sha256(), hashlib.sha256()
            commands = [0x0D, 0x0F, 0x1E] + [0x1F, 0x23] * n + [0x10, 0x11]
            for op in commands:
                slot = 0 if op in (0x0D, 0x0F, 0x11) else group
                first, second = 0x10000, 0x80000000
                observed, native = 0, 0
                if op == 0x0F:
                    first, second = 0x10000 if group else 0x80000000, 0x80FF2000
                    observed, native = group, 0xFF
                elif op in (0x23, 0x10, 0x11):
                    second, native = 0x80002000, 0x10002000
                data.update(struct.pack("<BBII", op, slot, first, second))
                decoded.update(struct.pack("<BBII", op, slot, observed, native))
            self.assertEqual(data.hexdigest(), row["registers_sha256"])
            self.assertEqual(decoded.hexdigest(), row["decisions_sha256"])
            self.assertEqual(int(row["same_word"]), 0)
            self.assertEqual(int(row["same_decision"]), n + 2)
            self.assertEqual(int(row["error_word"]), n + 3)
            self.assertEqual(int(row["late_diagnostic"]), n + 1)

    def test_result_decoder_rejects_idle_and_invalid_group_before_any_cpu_access(self):
        reader = object.__new__(opa.ArmResults)
        for op, group, value in ((15, 0, 0), (15, 1, opa.DOOR), (31, 2, 1), (31, True, 1),
                                 (16, 1, -1), (17, 0, 1 << 32)):
            with self.assertRaises(opa.Mismatch):
                reader.decode(op, group, value)

    def test_group_zero_uses_the_control_slot_for_both_posts(self):
        for nested in (False, True):
            rows, args = picture_rows(nested, 0)
            actual = parse(rows, args, 0)
            self.assertEqual((actual.packet[0], actual.packet[4]), (0, 0))
            self.assertEqual(actual.image, 0x12345000)
            self.assertEqual(actual.payload, bytes(range(22)) if nested else b"")
            for wrong in (True, 1, 2):
                with self.assertRaises(opa.Mismatch):
                    parse(rows, args, wrong)
            rows[-1]["regs"]["r0"] = "0x1"
            with self.assertRaisesRegex(opa.Mismatch, "doorbell inputs"):
                parse(rows, args, 0)

    def test_notification_and_readback_must_use_the_same_register(self):
        def raw(rows):
            return b"\n".join(json.dumps(row).encode() for row in rows) + b"\n"

        rows = [
            {
                "id": label,
                "type": "probe_hit",
                "va": hex(pc),
                "hit": 1,
                "regs": {"r3": "0xf4004000", "r6": "0x80000000"},
            }
            for label, pc in (
                ("system_door", 0x639D3746),
                ("system_read", 0x639D37EE),
                ("system_value", 0x639D37F0),
            )
        ]
        self.assertEqual(opa.channel_samples(raw(rows)), ((0, opa.DOOR),))
        for bad in (
            rows[:-1],
            rows + rows,
            rows[::-1],
            [rows[0], rows[2], rows[1]],
            [*rows[:2], dict(rows[2], id="channel_value", va="0x639d37fa")],
            [rows[0], dict(rows[1], regs={"r3": "0xf4004004"}), rows[2]],
        ):
            with self.assertRaises(opa.Mismatch):
                opa.channel_samples(raw(bad))

    def test_end_inherits_the_last_user_of_group_zero(self):
        def command(group, op, marker):
            return bytes((group, op, 0, 0, group)) + bytes([marker]) * 59

        for index in (0, 1):
            create = command(0, 15, 17)
            pic = command(index, 31, 51)
            clip = opa.Clip(0, b"", b"", create, command(index, 30, 0), b"", (opa.Picture(pic, bytes(64)),))
            release = command(index, 35, 51)
            closed = command(index, 16, 51)
            end = command(0, 17, 17 if index else 51)
            final = bytearray(0x4180)
            final[256:320] = end
            if index:
                final[0x4140:0x4180] = closed
            commands = (closed[:48], end[:48])
            self.assertEqual(opa.retirement(clip, commands, final), (release, closed, end))
            final[319] ^= 1
            with self.assertRaisesRegex(opa.Mismatch, "END"):
                opa.retirement(clip, commands, final)

    def test_paired_snapshot_needs_a_complete_probe_boundary(self):
        pool = bytes([5]) * 524288
        banks = {"c1before": bytes(524288), "c1a": bytes(524288), "c1after": pool}
        ctx = bytearray(128)
        struct.pack_into("<I", ctx, 20, 0x64370B14)
        trace = b"".join(
            json.dumps(
                {
                    "id": key,
                    "type": "probe_hit",
                    "regs": {"r0": hex(r0), "r4": hex(r4)},
                    "va": hex(pc),
                    "hit": 1,
                }
            ).encode()
            + b"\n"
            for key, pc, r0, r4 in (
                ("create_packet", 0x639D26C0, 0, 0),
                ("create_ack", 0x639D26CA, opa.DOOR, 0),
                ("chosen", 0x639D26E4, opa.DOOR, 0),
                ("create_return", 0x639D26DE, 0, 0),
                ("start_packet", 0x639D2D42, 0, 0),
                ("end", 0, 0, 0),
            )
        )
        cuts = [i + 1 for i, c in enumerate(trace) if c == 10]

        def verify(boundary):
            doc = {
                "qemu": opa.COLD_SYSTEM,
                "args": {"profile": "p73", "cold": True},
                "cold_channel": True,
                "ccnr_stripes": True,
                "imola_static_luma": True,
                "samples": [{"tag": "c1a", "trace": boundary}],
            }
            return opa.verify_cut(doc, trace, 0, ctx, pool, lambda tag, _: banks[tag])

        self.assertIs(verify(cuts[3]), False)
        for bad in (cuts[3] - 1, 0, len(trace), cuts[4]):
            with self.assertRaises(opa.Mismatch):
                verify(bad)
        banks["c1a"] = pool
        self.assertIs(verify(cuts[4]), True)
        with self.assertRaises(opa.Mismatch):
            verify(cuts[3])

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
