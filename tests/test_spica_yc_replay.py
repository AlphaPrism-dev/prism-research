"""Constructed YC records and trace prefixes only. No firmware or board."""
import json
import struct
import unittest

from tools.research import spica_yc_replay as yc


class MoviePin(unittest.TestCase):
    def test_profile_pitch_valid_and_target_are_independent(self):
        row = bytearray(60)
        fields = (3840, 2160, 3264, 2164, 2, 4, 3240, 2160, 6, 8, 3200, 2100)
        struct.pack_into("<12H", row, 0x14, *fields)
        self.assertEqual(yc.geometry(row), fields)
        with self.assertRaises(yc.Mismatch):
            yc.geometry(row[:-1])

    def test_image_rotation_and_metadata_indices_have_different_periods(self):
        for i in range(13):
            addr = 0x27000000 + ((i+5) % 6)*0x7E9000
            sender = (i % 2, addr, 27, 0x6367AD61 if i else 0x6367B1A7)
            msg = bytearray(struct.pack("<3I4xQIB3xI", 0x1032103, 48, 0, i, addr, i == 12, i % 2))
            self.assertFalse(yc.match_picture(sender, msg, i, 13, 0x2978D000))
            for offset in range(36):
                changed = msg.copy()
                changed[offset] ^= 1
                if offset in (12, 13, 14, 15, 29, 30, 31):
                    self.assertTrue(yc.match_picture(sender, changed, i, 13, 0x2978D000))
                else:
                    with self.assertRaises(yc.Mismatch):
                        yc.match_picture(sender, changed, i, 13, 0x2978D000)
            with self.assertRaises(yc.Mismatch):
                yc.match_picture(sender, msg, i, 13, 0x27000000)

    def trace_fixture(self):
        def event(name, site, buf, handler, pointer=yc.MESSAGE):
            regs = {"r0": yc.INSTANCE, "r1": pointer, "r2": 0x5700F9, "r3": handler,
                        "sp": pointer-0x108, "lr": 0x6369FDEF, "cpsr": 0x33}
            return {"id": name, "va": hex(site), "regs": {k: hex(v) for k, v in regs.items()},
                        "deref": [{"addr": hex(pointer), "hex": buf.hex()}]}

        opened, started, selected = bytearray(36), bytearray(36), bytearray(128)
        struct.pack_into("<II8xHH", opened, 0, 0x01002103, 0x90, 3840, 2160)
        struct.pack_into("<II12xII", started, 0, 0x01022103, 0x7C, yc.META, 20)
        struct.pack_into("<IIII", selected, 16, 1, 1, 0x2D9, 17)
        struct.pack_into("<12H", selected, 40, *(3840, 2160)*2, *(0, 0, 3840, 2160)*2)
        row = selected[20:80]
        a = event("dispatch", 0x639E2DA4, opened, 0x639C7CED)
        b = event("dispatch", 0x639E2DA4, started, 0x639C7CED)
        c = event("select", 0x63C5763C, selected, 0x6369BFA1, 0x21000108)

        def read(events, pictures=0):
            data = "".join(json.dumps(e, separators=(",", ":"))+"\n" for e in events).encode()
            return yc.decode_trace(data, {"lines": len(events), "select": 3, "pictures": pictures,
                                              "first_base": "0x27000000", "setting": "24-60", "row_sha256": yc.sha256(row)})

        return [a, b, c], row, event, read

    def test_prefix_order_and_dereference_are_required_even_without_pictures(self):
        (a, b, c), row, _, read = self.trace_fixture()
        self.assertEqual(read([a, b, c]), (row, [], 0))
        for events in ([b, a, c], [a, b], [a, b, c, c]):
            with self.assertRaises(yc.Mismatch):
                read(events)
        c["deref"][0]["addr"] = "0x2100010c"
        with self.assertRaisesRegex(yc.Mismatch, "dereference"):
            read([a, b, c])

    def test_metadata_must_match_packet_reader_and_index(self):
        events, row, event, read = self.trace_fixture()
        base = 0x21000000

        def hit(kind, pc, **registers):
            regs = {"cpsr": 0x33, "r0": 0, "r1": 0, "r2": 0, "r3": 0, "sp": 0x4000}
            regs.update(registers)
            return {"id": kind, "va": hex(pc), "regs": {k: hex(v) for k, v in regs.items()}}

        for dst, offsets in ((yc.YC+0xD4, (64, 224, 1440)), (yc.META+0x3D0, (64, 160, 224, 832, 1440))):
            events.extend(hit("payload", 0x63D86C6E, r0=0x4000, r1=base+off, r6=base) for off in offsets)
            events.append(hit("arg10", 0x63C165B2, r1=base+0x5FC, r4=dst, r5=0x4010, r6=yc.META))
        events.append(hit("send", 0x63C3A61C, r0=yc.VIDEO-8, r2=0x27000000, r3=18, lr=0x6367B1A7))
        msg = struct.pack("<3I4xQIB3xI", 0x1032103, 48, 0, 0, 0x27000000, 1, 0)
        events.append(event("dispatch", 0x639E2DA4, msg, 0x639C7CED))
        self.assertEqual(read(events, 1), (row, [], 1))
        for which, reg, value in ((-2, "r3", 17), (-2, "r1", 1), (-3, "r5", 0x4020), (-4, "r6", base+4)):
            with self.subTest(which=which, reg=reg), self.assertRaises(yc.Mismatch):
                copy = list(events)
                item = copy[which]
                copy[which] = dict(item, regs={**item["regs"], reg: hex(value)})
                read(copy, 1)
