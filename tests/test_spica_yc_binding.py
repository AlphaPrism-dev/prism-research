"""Constructed trace fields and list events only. No firmware, service replies or device."""
import struct
import unittest
from dataclasses import replace

from tools.research import spica_yc_binding as yc


def hit(line, name, data=(), **values):
    return yc.Hit(line, name, tuple(values.get(key, 0) for key in yc.REGISTERS), data)


def offer(n, handle):
    """Two offers can share an image address while referring to different records."""
    line = 3*n+1
    owner = struct.pack("<HBBIII24x", handle, 1, 1, 0x295, 0x24000000, 1920*1080)
    record, row, timing = bytearray(64), bytearray(60), bytearray(28)
    struct.pack_into("<III", row, 0, 1, 0x295, handle)
    struct.pack_into("<12H", row, 20, *(1920, 1080)*2, *(0, 0, 1920, 1080)*2)
    struct.pack_into("<I", record, 16, 0x101C)
    struct.pack_into("<II", timing, 8, 24+n, 1)
    record[20:28] = timing[8:16]
    record[32:56] = row[20:44]
    return (hit(line, "offerhd", (owner, bytes(record)), r0=1, r1=0x304C, r4=0x1000, sp=0x3000),
            hit(line+1, "pack", (bytes(row),), r1=yc.ROW, r5=1),
            hit(line+2, "packtime", (bytes(timing),), r1=yc.TIME, r5=1))


class Binding(unittest.TestCase):
    def test_repeated_node_must_preserve_consecutive_clock_samples(self):
        hits = [hit(i, "time", r1=tick, r10=yc.META)
                for i, tick in enumerate((0xFFFFFE, 0xFFFFFF, 0, 1))]
        yc.continuous_clock(hits)
        for damaged in (hits[:1]+hits[2:], hits[:2]+hits[1:]):
            with self.assertRaisesRegex(yc.Mismatch, "clock sample"):
                yc.continuous_clock(damaged)

    def test_trace_operand_must_match_thumb_base_and_size(self):
        regs = dict.fromkeys(yc.REGISTERS, "0")
        regs.update(sp="0x5000", cpsr="0x33")
        raw = {"id": "test", "regs": regs, "deref": [{"addr": "0x5088", "hex": "aabb"}]}
        self.assertEqual(yc.decode(raw, 1, ["sp+0x88:2"]).data, (b"\xAA\xBB",))
        for spec in (["sp:2"], ["sp+0x88:4"], [], ["sp+0x88:2"]*2):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                yc.decode(raw, 1, spec)
        regs["cpsr"] = "0x13"
        with self.assertRaisesRegex(yc.Mismatch, "Thumb"):
            yc.decode(raw, 1, ["sp+0x88:2"])

    def test_identical_addresses_are_not_a_join_key(self):
        first, second = offer(0, 7), offer(1, 9)
        events = {a.name: [a, b] for a, b in zip(first, second, strict=True)}
        rows = list(yc.producers(events, True, False).values())
        self.assertEqual([x.handle for x in rows], [7, 9])
        self.assertEqual(rows[0].address, rows[1].address)
        other = offer(1, 7)
        with self.assertRaisesRegex(yc.Mismatch, "ambiguous"):
            yc.producers({a.name: [a, b] for a, b in zip(first, other, strict=True)}, True, False)

    def test_producer_checks_each_key_and_preserves_record_order(self):
        item, packed, timing = offer(0, 23)
        for offset in (4, 8, 16, 17, 20, 24, 32, 42, 47):
            row = bytearray(packed.data[0])
            row[offset] ^= 1
            changed = replace(packed, data=(bytes(row),))
            with self.subTest(offset=offset), self.assertRaises(yc.Mismatch):
                yc.producers({"offerhd": [item], "pack": [changed], "packtime": [timing]}, True, False)
        for line in (1, 2):
            with self.subTest(line=line), self.assertRaisesRegex(yc.Mismatch, "order"):
                yc.ordered(item, packed, replace(timing, line=line))

    def test_release_checks_both_marks_and_the_metadata_reference(self):
        base, idx, node = yc.META+2*yc.STRIDE, 2, 0x3000

        def word(n):
            return struct.pack("<I", n)

        def ticket(mark4, mark5):
            return struct.pack("<IBB2x", idx, mark4, mark5)

        payload = (bytes(64), bytes(28))
        flow = [
            hit(1, "alloc", r1=0x580, r2=0x57C), hit(2, "assigned", (word(idx), word(base)), r5=0x580, r7=0x57C),
            hit(3, "queue", (ticket(0, 0),)), hit(4, "metadata", r3=base),
            hit(5, "firstmeta", payload), hit(6, "send", r1=idx),
            hit(7, "output", (word(0)+word(idx),)), hit(8, "output", (word(1)+word(idx),)),
            hit(9, "head", payload, r0=base), hit(10, "usemeta", payload, r1=base),
            hit(11, "ack", r1=idx), hit(12, "mark5", (ticket(1, 0),), r0=node),
            hit(13, "retire"), hit(14, "both", (ticket(1, 1),), r1=idx, r3=node),
            hit(15, "release", (ticket(1, 0),)), hit(16, "remove", (word(node),)),
        ]
        groups = {x.name: [x] for x in flow}
        groups.update(nextmeta=[], output=flow[6:8])
        yc.check_return(groups)
        for item, data in (("both", ticket(0, 1)), ("both", ticket(1, 0)),
                           ("release", ticket(0, 0)), ("remove", word(node+16))):
            changed = replace(groups[item][0], data=(data,))
            with self.subTest(item=item), self.assertRaises(yc.Mismatch):
                yc.check_return({**groups, item: [changed]})
