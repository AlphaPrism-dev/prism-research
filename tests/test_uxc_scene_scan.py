"""Tests for the #uxcscn scene-payload scanner (tools.research.uxc_scene_scan)."""
from __future__ import annotations

import struct
import tempfile
import unittest
from pathlib import Path

from tools.research import uxc_scene_scan as scan


def _container(records: list[bytes], *, mode: int = 0, threshold: int | None = None,
               sparse_index: int | None = None, extended_index: int | None = None) -> bytes:
    """A .uxc container holding ``records`` at 4-byte aligned offsets.

    ``mode`` 3 writes the threshold word before the table and can mark one entry
    sparse (``0xFFFF``) and one extended (``0x8000`` plus a low halfword).
    """
    header_size = 12 if mode == 3 else 8
    offsets = []
    payload = bytearray()
    for record in records:
        offsets.append(len(payload))
        payload += record
        while len(payload) % 4:
            payload.append(0)
    if mode == 0:
        table = b"".join(struct.pack("<H", off >> 2) for off in offsets)
    elif mode == 1:
        table = b"".join(struct.pack("<I", off) for off in offsets)
    elif mode == 3:
        slots: list[int] = []
        for index, off in enumerate(offsets):
            pos = index if index <= threshold else threshold + 2 * (index - threshold)
            slots.extend([0] * (pos + 2 - len(slots)))
            if index == sparse_index:
                slots[pos] = 0xFFFF
            elif index == extended_index:
                word = off >> 2
                slots[pos] = 0x8000 | (word >> 16)
                slots[pos + 1] = word & 0xFFFF
            else:
                slots[pos] = off >> 2
        table = b"".join(struct.pack("<H", slot) for slot in slots)
    else:
        raise ValueError(mode)
    data_offset = (len(table) + 3) & ~3
    table = table.ljust(data_offset, b"\x00")
    w1 = (data_offset << 11) | (len(records) & 0x1FFF)
    head = bytearray(8)
    head[0] = header_size | mode
    struct.pack_into("<H", head, 2, 0x0042)
    struct.pack_into("<I", head, 4, w1)
    prefix = b""
    if mode == 3:
        prefix = struct.pack("<H", threshold) + b"\x00\x00"
    return b"uxc\x07" + b"\x00" * 4 + bytes(head) + prefix + table + bytes(payload)


def _scene(res_id: int, body: bytes) -> bytes:
    header = bytearray(0x38)
    struct.pack_into("<I", header, 0, res_id)
    struct.pack_into("<I", header, 0x0C, 2)
    struct.pack_into("<I", header, 0x14, 9)
    struct.pack_into("<I", header, 0x1C, 0x38)
    return bytes(header) + body


class SceneScanTests(unittest.TestCase):
    def test_section_and_node(self) -> None:
        target = 0x7E000001
        body_a = bytearray(0x60)
        struct.pack_into("<I", body_a, 0, 0)          # leading zero word
        body_a[4] = 2                                 # A
        body_a[5] = 5                                 # B = 2A + 1
        struct.pack_into(">H", body_a, 6, 0x32)        # C
        struct.pack_into(">HHHH", body_a, 0x10, 100, 200, 300, 400)
        struct.pack_into("<I", body_a, 0x20, target)   # embedded resource id
        struct.pack_into("<IIII", body_a, 0x32, 0, 0x11223344, 0x55667788, 0)
        struct.pack_into(">H", body_a, 0x42, 3)        # child count
        body_b = bytes(8)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "scene.uxc").write_bytes(
                _container([_scene(0x7E000000, bytes(body_a)), _scene(target, body_b)])
            )
            report = scan.scan(Path(tmp), detail=True)

        self.assertEqual(report["corpus"]["containers"], 1)
        self.assertEqual(report["corpus"]["scene_records"], 2)
        section = report["section_header"]
        self.assertEqual(section["present"], 2)
        self.assertEqual(section["leading_zero"], 2)
        self.assertEqual(section["b_formula"], 1)
        self.assertEqual(section["c_formula"], 1)
        self.assertEqual(section["a_zero"], 1)
        self.assertEqual(section["a_other"], 1)
        node = report["node"]
        self.assertEqual(node["present"], 1)
        self.assertEqual(node["zero_word"], 1)
        self.assertEqual(node["child_count_bounded"], 1)
        self.assertEqual(node["distinct_type_ids"], 1)
        self.assertEqual(node["top_type_ids"][0]["id"], "0x11223344")
        refs = report["resource_refs"]
        self.assertEqual(refs["total"], 1)
        self.assertEqual(refs["by_namespace"]["scene"], 1)
        self.assertEqual(refs["targets"], {"0x7e000001": 1})
        self.assertGreaterEqual(report["rect_candidates"]["total"], 1)
        rects = report["records"][0]["rect_candidates"]
        self.assertIn({"offset": 0x10, "x": 100, "y": 200, "w": 300, "h": 400}, rects)

    def test_a1_does_not_claim_a_node(self) -> None:
        body = bytearray(0x50)
        body[4] = 1
        body[5] = 3
        struct.pack_into(">H", body, 6, 0x30)
        struct.pack_into("<IIII", body, 0x30, 1, 2, 3, 4)
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "one.uxc").write_bytes(_container([_scene(0x7E010000, bytes(body))]))
            report = scan.scan(Path(tmp))
        self.assertEqual(report["section_header"]["a_one"], 1)
        self.assertEqual(report["node"]["a1_c_in_bounds"], 1)
        self.assertEqual(report["node"]["present"], 0)

    def test_rect_rejects_out_of_bounds(self) -> None:
        body = struct.pack(">HHHH", 1000, 100, 100, 100)
        self.assertEqual(scan.rect_candidates(body), [])
        inside = struct.pack(">HHHH", 10, 20, 30, 40)
        self.assertEqual(scan.rect_candidates(inside)[0],
                         {"offset": 0, "x": 10, "y": 20, "w": 30, "h": 40})

    def test_mode1_table(self) -> None:
        records = [_scene(0x7E010000, bytes(8)), _scene(0x7E010001, bytes(8))]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "m1.uxc").write_bytes(_container(records, mode=1))
            report = scan.scan(Path(tmp))
        self.assertEqual(report["corpus"]["scene_records"], 2)

    def test_mode3_threshold_and_sparse_entry(self) -> None:
        records = [_scene(0x7E020000 + i, bytes(8)) for i in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "m3.uxc").write_bytes(
                _container(records, mode=3, threshold=1, sparse_index=2))
            report = scan.scan(Path(tmp))
        self.assertEqual(report["corpus"]["scene_records"], 2)

    def test_mode3_extended_entry(self) -> None:
        records = [_scene(0x7E030000 + i, bytes(8)) for i in range(3)]
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "m3x.uxc").write_bytes(
                _container(records, mode=3, threshold=1, extended_index=2))
            report = scan.scan(Path(tmp))
        self.assertEqual(report["corpus"]["scene_records"], 3)
        self.assertEqual(report["scene_header"]["body_offsets"], {"0x38": 3})

    def test_rejects_non_container(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "bad.uxc").write_bytes(b"not a container at all")
            with self.assertRaises(ValueError):
                scan.scan(Path(tmp))



class SceneDecodeTests(unittest.TestCase):
    def test_decode_scene_body_and_compare(self) -> None:
        from tools.research import uxc_scene_decode as dec

        # Build a valid 1-node scene body with Position (10, 20) and Size (320, 240)
        node = bytearray()
        node += struct.pack("<III", 0x5F07F17D, 0x11223344, 0)
        node += bytes([0, 2])  # sub_flags=0, prop_count=2
        # Prop 1: Position (0x0422571b), argc=1, vec2(0x0e, q16(10), q16(20))
        node += struct.pack("<I", dec.PROP_POSITION) + bytes([1, 0x0E])
        node += bytes([0x08]) + struct.pack("<i", 10 << 16)
        node += bytes([0x08]) + struct.pack("<i", 20 << 16)
        # Prop 2: Size (0x5580021f), argc=2, q16(320), q16(240)
        node += struct.pack("<I", dec.PROP_SIZE) + bytes([2])
        node += bytes([0x08]) + struct.pack("<i", 320 << 16)
        node += bytes([0x08]) + struct.pack("<i", 240 << 16)

        body = bytes([0, 0, 0, 0, 1, 3, 0]) + bytes(node)
        out = dec.decode_scene_body(body)
        self.assertTrue(out["ok"])
        self.assertEqual(out["node_count"], 1)
        self.assertEqual(len(out["rects"]), 1)
        r = out["rects"][0]
        self.assertEqual((r["x"], r["y"], r["w"], r["h"]), (10.0, 20.0, 320.0, 240.0))

        with tempfile.TemporaryDirectory() as d1, tempfile.TemporaryDirectory() as d2:
            Path(d1, "menu.uxc").write_bytes(_container([_scene(0x7E000000, body)]))
            Path(d2, "menu.uxc").write_bytes(_container([_scene(0x7E000000, body)]))
            p1 = dec.decode_corpus(Path(d1))
            p2 = dec.decode_corpus(Path(d2))
            cmp = dec.compare_bodies(p1, p2)
            self.assertEqual(cmp["shared_scene_containers"], 1)
            self.assertEqual(cmp["byte_for_byte_decoded_identical_containers"], 1)

    def test_expand_scene_parent_and_layout_master(self) -> None:
        from tools.research import uxc_scene_decode as dec

        def q16(v: int) -> bytes:
            return bytes([0x08]) + struct.pack("<i", v << 16)

        def node(cls: int, inst: int, parent: int, x: int, y: int, extra: bytes = b"", nextra: int = 0) -> bytes:
            body = struct.pack("<III", cls, inst, parent) + bytes([0, 2 + nextra])
            body += struct.pack("<I", dec.PROP_POSITION) + bytes([1, 0x0E]) + q16(x) + q16(y)
            body += struct.pack("<I", dec.PROP_SIZE) + bytes([2]) + q16(10) + q16(5)
            return body + extra

        def scene(*nodes: bytes) -> bytes:
            offs, pos = [], 4 + 2 * len(nodes) + 1
            for n in nodes:
                offs.append(pos)
                pos += len(n)
            head = bytes([0, 0, 0, 0, len(nodes), 2 * len(nodes) + 1, 0])
            head += b"".join(struct.pack("<H", o - 4) for o in offs[1:])
            return head + b"".join(nodes)

        ref = struct.pack("<I", dec.PROP_LAYOUT_REF) + bytes([2, 0x02]) + struct.pack("<I", 0xAAAA0001)
        ref += bytes([0x02]) + struct.pack("<I", 0xBBBB0002)
        view = scene(node(0x11, 0x100, 0, 0, 0),
                     node(dec.CLASS_LAYOUT_MASTER, 0x101, 0, 100, 50, ref, 1))
        sub = scene(node(0x22, 0x200, 0, 5, 6), node(0x33, 0x201, 0x200, 1, 2))
        index = {0x7E000001: ("v.uxc", dec.decode_scene_body(view)["nodes"]),
                 0x7E000002: ("m.uxc", dec.decode_scene_body(sub)["nodes"])}
        rows = dec.expand_scene(index, 0x7E000001, {(0xAAAA0001, 0xBBBB0002): 0x7E000002},
                                {0x22: "ACT_Child", 0x33: "PAS_Leaf"})
        self.assertEqual(rows[1]["opens"], "0x7e000002")
        leaf = [r for r in rows if r["class"] == "PAS_Leaf"][0]
        self.assertEqual((leaf["x"], leaf["y"], leaf["depth"]), (106.0, 58.0, 1))
        self.assertEqual(leaf["parent"], "0x00000200")
        child = [r for r in rows if r["class"] == "ACT_Child"][0]
        self.assertEqual((child["x"], child["y"], child["parent"]), (105.0, 56.0, None))

    def test_converter_to_class(self) -> None:
        from tools.research.uxc_class_names import converter_to_class

        self.assertEqual(converter_to_class("21ACT_IconIrisConverter"), "ACT_IconIris")
        self.assertEqual(converter_to_class("N9ux_wgtlay21LayoutMasterConverterE"), "LayoutMaster")
        self.assertIsNone(converter_to_class(None))


if __name__ == "__main__":
    unittest.main()
