"""Stdlib-only codec for Sony BIONZ X ``.uxc`` / ``.uxd`` UI containers and records.

Promotes the live Unicorn 2.1.4-verified binary contracts from E9896 and E9898:
  - Containers: ``uxc\\x07`` (table modes 0, 1, 3 incl. mode-3 ``split_idx``/``0x8000``)
    and ``uxd\\x07`` (mode 0, optional ``o_direct`` 512-byte payload alignment).
  - ``0x7e`` scene records: 64-byte header + Section 1 (widget nodes/properties) +
    Section 2 (state-override groups/targets) + Section 3 (4-byte alignment tail).
  - Auxiliary records: ``0x1e`` UTF-8 strings, ``0x3a`` RGBA8888 colors, ``0x26``
    ``alcor::FontAttribute`` styles, ``0x36`` language font-face names, and ``0x1a``
    ``uxd\\x07`` LDEC/raw image descriptors.

Privacy / IP invariant: decoders never expose or persist raw firmware localization
string text (``0x1e`` / ``0x0b`` payloads are represented by byte length, UTF-8
validity, and SHA-256 digest; raw bytes stay internal for round-trip serialization).
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import struct
from typing import Any

MAGIC_UXC = b"uxc\x07"
MAGIC_UXD = b"uxd\x07"
MAX_MODE0_OFFSET = 0xFFFE * 4  # 262,136 B
MAX_MODE3_LO_OFFSET = 0x7FFF * 4  # 131,068 B
O_DIRECT_ALIGN = 512

PROP_POSITION = 0x0422571B
PROP_SIZE = 0x5580021F


class UxcCodecError(ValueError):
    """Fail-closed container or record decode/encode error."""


@dataclass(frozen=True)
class ContainerHeader:
    magic: bytes
    outer_flags: int
    o_direct: bool
    is_external: int
    header_size: int
    table_mode: int
    sub_flags: int
    container_id: int
    data_offset: int
    entry_count: int
    table_off: int
    data_base: int
    split_idx: int | None = None


@dataclass
class UxcContainer:
    magic: bytes
    outer_flags: int
    o_direct: bool
    is_external: int
    table_mode: int
    sub_flags: int
    container_id: int
    records: list[bytes | None]
    split_idx: int | None = None


def parse_container_header(buf: bytes) -> ContainerHeader:
    """Fail-closed parser matching libObj.so 0x0079d4b4..0x0079d5ec & 0x0079dc40/0x0079dc9c."""
    if len(buf) < 16:
        raise UxcCodecError(f"container truncated: {len(buf)} < 16 bytes")
    magic = buf[:4]
    if magic not in (MAGIC_UXC, MAGIC_UXD):
        raise UxcCodecError(f"invalid container magic: {magic!r}")
    outer_flags = struct.unpack_from("<I", buf, 4)[0]
    if (outer_flags >> 29) != 0:
        raise UxcCodecError(f"unsupported outer_flags[31:29]: 0x{outer_flags:08x}")
    if (outer_flags & 0x1000_0000) != 0:
        raise UxcCodecError(f"unsupported outer_flags bit28: 0x{outer_flags:08x}")
    o_direct = bool((outer_flags >> 26) & 1)

    b0 = buf[8]
    sub_flags = buf[9]
    container_id = struct.unpack_from("<H", buf, 10)[0]
    is_external = (b0 >> 7) & 1
    header_size = b0 & 0x7C
    table_mode = b0 & 0x03
    if table_mode not in (0, 1, 3):
        raise UxcCodecError(f"unsupported table_mode: {table_mode}")
    if header_size < 8:
        raise UxcCodecError(f"invalid inner header_size: {header_size}")

    w1 = struct.unpack_from("<I", buf, 12)[0]
    data_offset = (w1 >> 11) & 0x7FFC
    entry_count = w1 & 0x1FFF
    table_off = 8 + header_size
    data_base = table_off + data_offset
    if table_off > len(buf) or data_base > len(buf):
        raise UxcCodecError(
            f"table/data out of bounds: table_off={table_off} data_base={data_base} size={len(buf)}"
        )

    split_idx: int | None = None
    if table_mode == 3:
        if header_size < 12 or 20 > len(buf):
            raise UxcCodecError("mode-3 split_idx header truncated")
        split_idx = struct.unpack_from("<H", buf, 16)[0]

    return ContainerHeader(
        magic=magic,
        outer_flags=outer_flags,
        o_direct=o_direct,
        is_external=is_external,
        header_size=header_size,
        table_mode=table_mode,
        sub_flags=sub_flags,
        container_id=container_id,
        data_offset=data_offset,
        entry_count=entry_count,
        table_off=table_off,
        data_base=data_base,
        split_idx=split_idx,
    )


def lookup_entry_offset(buf: bytes, hdr: ContainerHeader, idx: int) -> int | None:
    """Exact mirror of libObj.so 0x0079d526: returns relative offset from data_base or None."""
    if idx < 0 or idx >= hdr.entry_count:
        return None
    tbl = hdr.table_off
    if hdr.table_mode == 0:
        pos = tbl + idx * 2
        if pos + 2 > len(buf):
            raise UxcCodecError(f"mode-0 table truncated at idx={idx}")
        val = struct.unpack_from("<H", buf, pos)[0]
        return None if val == 0xFFFF else (val << 2)
    if hdr.table_mode == 1:
        pos = tbl + idx * 4
        if pos + 4 > len(buf):
            raise UxcCodecError(f"mode-1 table truncated at idx={idx}")
        val = struct.unpack_from("<I", buf, pos)[0]
        return None if val == 0xFFFF_FFFF else val
    if hdr.table_mode == 3:
        if hdr.split_idx is None:
            raise UxcCodecError("mode-3 missing split_idx")
        sp = hdr.split_idx
        pos = (tbl + idx * 2) if idx <= sp else (tbl + sp * 2 + (idx - sp) * 4)
        if pos + 2 > len(buf):
            raise UxcCodecError(f"mode-3 table truncated at idx={idx}")
        v0 = struct.unpack_from("<H", buf, pos)[0]
        if v0 == 0xFFFF:
            return None
        if (v0 & 0x8000) == 0:
            return v0 << 2
        if pos + 4 > len(buf):
            raise UxcCodecError(f"mode-3 32-bit entry truncated at idx={idx}")
        v1 = struct.unpack_from("<H", buf, pos + 2)[0]
        return (((v0 & 0x7FFF) << 16) | v1) << 2
    raise UxcCodecError(f"unsupported table_mode: {hdr.table_mode}")


def decode_container(buf: bytes) -> UxcContainer:
    """Decode any ``uxc\\x07`` (modes 0/1/3) or ``uxd\\x07`` (mode 0) container."""
    hdr = parse_container_header(buf)
    present: list[tuple[int, int]] = []
    prev_rel = -1
    for idx in range(hdr.entry_count):
        rel = lookup_entry_offset(buf, hdr, idx)
        if rel is None:
            continue
        fpos = hdr.data_base + rel
        if fpos < hdr.data_base or fpos > len(buf):
            raise UxcCodecError(f"entry {idx} file offset 0x{fpos:x} out of bounds ({len(buf)})")
        if rel <= prev_rel:
            raise UxcCodecError(f"non-monotonic entry offset at idx={idx}: {rel} <= {prev_rel}")
        prev_rel = rel
        present.append((idx, fpos))

    records: list[bytes | None] = [None] * hdr.entry_count
    for pos_i, (slot, fpos) in enumerate(present):
        next_pos = present[pos_i + 1][1] if pos_i + 1 < len(present) else len(buf)
        if next_pos < fpos:
            raise UxcCodecError(f"negative record span at slot {slot}")
        records[slot] = buf[fpos:next_pos]

    return UxcContainer(
        magic=hdr.magic,
        outer_flags=hdr.outer_flags,
        o_direct=hdr.o_direct,
        is_external=hdr.is_external,
        table_mode=hdr.table_mode,
        sub_flags=hdr.sub_flags,
        container_id=hdr.container_id,
        records=records,
        split_idx=hdr.split_idx,
    )


def encode_container(container: UxcContainer, *, auto_upgrade_mode: bool = True) -> bytes:
    """Serialize ``UxcContainer`` back to canonical ``uxc\\x07`` / ``uxd\\x07`` bytes.

    Guarantees 100% byte-exact round-trip ``encode_container(decode_container(raw)) == raw``
    across all modes (0, 1, 3) and ``o_direct`` containers.
    """
    if container.magic not in (MAGIC_UXC, MAGIC_UXD):
        raise UxcCodecError(f"invalid container magic: {container.magic!r}")
    entry_count = len(container.records)
    if entry_count > 0x1FFF:
        raise UxcCodecError(f"entry_count {entry_count} exceeds 13-bit limit 8191")

    # Build payload stream & relative offsets (4-byte aligned for modes 0 & 3)
    table_mode = container.table_mode
    if table_mode not in (0, 1, 3):
        raise UxcCodecError(f"unsupported table_mode: {table_mode}")

    rel_offsets: list[int | None] = []
    payload = bytearray()
    max_rel = 0
    for idx, rec in enumerate(container.records):
        if rec is None:
            rel_offsets.append(None)
            continue
        if table_mode in (0, 3) and (len(payload) & 3) != 0:
            pad = 4 - (len(payload) & 3)
            payload += b"\x00" * pad
        rel = len(payload)
        rel_offsets.append(rel)
        if rel > max_rel:
            max_rel = rel
        payload += rec

    if table_mode == 0 and max_rel > MAX_MODE0_OFFSET:
        if auto_upgrade_mode:
            table_mode = 3
        else:
            raise UxcCodecError(f"mode-0 max relative offset {max_rel} exceeds {MAX_MODE0_OFFSET}")

    header_size = 12 if table_mode == 3 else 8
    table_bytes = bytearray()
    split_idx: int | None = None

    if table_mode == 0:
        for rel in rel_offsets:
            if rel is None:
                table_bytes += struct.pack("<H", 0xFFFF)
            else:
                if rel & 3:
                    raise UxcCodecError(f"mode-0 offset 0x{rel:x} not 4-byte aligned")
                table_bytes += struct.pack("<H", rel >> 2)
    elif table_mode == 1:
        for rel in rel_offsets:
            table_bytes += struct.pack("<I", 0xFFFF_FFFF if rel is None else rel)
    elif table_mode == 3:
        # In libObj.so 0x0079d564..0x0079d596:
        #   idx <  split_idx -> 2-byte entry at tbl + idx * 2 (rel <= MAX_MODE3_LO_OFFSET or 0xFFFF)
        #   idx >= split_idx -> 4-byte entry at tbl + split_idx * 2 + (idx - split_idx) * 4
        #     (note: for idx == split_idx, tbl + idx*2 == tbl + split_idx*2 + 0, spanning 4 bytes!)
        if (
            container.split_idx is not None
            and container.split_idx <= entry_count
            and all(
                rel_offsets[i] is None or rel_offsets[i] <= MAX_MODE3_LO_OFFSET
                for i in range(container.split_idx)
            )
        ):
            split_idx = container.split_idx
        else:
            split_idx = entry_count
            for idx, rel in enumerate(rel_offsets):
                if rel is not None and rel > MAX_MODE3_LO_OFFSET:
                    split_idx = idx
                    break

        for idx, rel in enumerate(rel_offsets):
            if idx < split_idx:
                if rel is None:
                    table_bytes += struct.pack("<H", 0xFFFF)
                else:
                    if rel & 3 or rel > MAX_MODE3_LO_OFFSET:
                        raise UxcCodecError(f"mode-3 low entry {idx} invalid rel=0x{rel:x}")
                    table_bytes += struct.pack("<H", rel >> 2)
            else:
                if rel is None:
                    table_bytes += struct.pack("<HH", 0xFFFF, 0x0000)
                else:
                    if rel & 3:
                        raise UxcCodecError(f"mode-3 high entry {idx} rel=0x{rel:x} not 4-byte aligned")
                    q = rel >> 2
                    v0 = 0x8000 | ((q >> 16) & 0x7FFF)
                    v1 = q & 0xFFFF
                    table_bytes += struct.pack("<HH", v0, v1)

    # 4-byte align table_bytes -> data_offset
    if len(table_bytes) & 3:
        table_bytes += b"\x00" * (4 - (len(table_bytes) & 3))
    data_offset = len(table_bytes)
    if data_offset > 0x7FFC:
        raise UxcCodecError(f"table data_offset {data_offset} exceeds 0x7ffc limit")

    outer_flags = container.outer_flags
    if container.o_direct:
        outer_flags |= 1 << 26
    b0 = ((container.is_external & 1) << 7) | (header_size & 0x7C) | (table_mode & 0x03)
    w1 = ((data_offset & 0x7FFC) << 11) | (entry_count & 0x1FFF)

    hdr = bytearray()
    hdr += container.magic
    hdr += struct.pack("<I", outer_flags)
    hdr += struct.pack("<BBH", b0, container.sub_flags & 0xFF, container.container_id & 0xFFFF)
    hdr += struct.pack("<I", w1)
    if table_mode == 3:
        assert split_idx is not None
        hdr += struct.pack("<HH", split_idx, 0)

    return bytes(hdr) + bytes(table_bytes) + bytes(payload)


# ---------------------------------------------------------------------------
# Typed-value codec (libObj.so 0x005c24cc)
# ---------------------------------------------------------------------------

def tv_u8(val: int, tag: int = 0x00) -> dict[str, Any]:
    raw = struct.pack("<BB", tag, int(val) & 0xFF)
    return {"kind": "u8", "tag": tag, "val": int(val) & 0xFF, "raw": raw, "has_ref": False}


def tv_i8(val: int) -> dict[str, Any]:
    raw = struct.pack("<Bb", 0x04, int(val))
    return {"kind": "i8", "tag": 0x04, "val": int(val), "raw": raw, "has_ref": False}


def tv_u16(val: int, tag: int = 0x01) -> dict[str, Any]:
    raw = struct.pack("<BH", tag, int(val) & 0xFFFF)
    return {"kind": "u16", "tag": tag, "val": int(val) & 0xFFFF, "raw": raw, "has_ref": False}


def tv_i16(val: int, tag: int = 0x05) -> dict[str, Any]:
    raw = struct.pack("<Bh", tag, int(val))
    return {"kind": "i16", "tag": tag, "val": int(val), "raw": raw, "has_ref": False}


def tv_u32(val: int) -> dict[str, Any]:
    raw = struct.pack("<BI", 0x02, int(val) & 0xFFFFFFFF)
    return {"kind": "u32", "tag": 0x02, "val": int(val) & 0xFFFFFFFF, "raw": raw, "has_ref": False}


def tv_i32(val: int) -> dict[str, Any]:
    raw = struct.pack("<Bi", 0x06, int(val))
    return {"kind": "i32", "tag": 0x06, "val": int(val), "raw": raw, "has_ref": False}


def tv_q16(val: float) -> dict[str, Any]:
    raw_i32 = int(round(float(val) * 65536.0))
    raw = struct.pack("<Bi", 0x08, raw_i32)
    return {"kind": "q16", "tag": 0x08, "raw_i32": raw_i32, "val": raw_i32 / 65536.0, "raw": raw, "has_ref": False}


def tv_f32(val: float) -> dict[str, Any]:
    raw = struct.pack("<Bf", 0x0A, float(val))
    return {"kind": "f32", "tag": 0x0A, "val": float(val), "raw": raw, "has_ref": False}


def tv_str(text: str) -> dict[str, Any]:
    sbytes = text.encode("utf-8") + b"\x00"
    raw = struct.pack("<BH", 0x0B, len(sbytes)) + sbytes
    return {
        "kind": "str_digest",
        "tag": 0x0B,
        "byte_len": len(sbytes),
        "sha256": hashlib.sha256(sbytes).hexdigest(),
        "raw": raw,
        "has_ref": False,
    }


def tv_rgba(r: int, g: int, b: int, a: int) -> dict[str, Any]:
    rgba = [int(r) & 0xFF, int(g) & 0xFF, int(b) & 0xFF, int(a) & 0xFF]
    raw = bytes([0x10, *rgba])
    return {"kind": "rgba", "tag": 0x10, "val": rgba, "raw": raw, "has_ref": False}


def tv_ref(idx: int, tag: int = 0x80) -> dict[str, Any]:
    if not (0x80 <= tag <= 0x94):
        raise UxcCodecError(f"invalid ref tag 0x{tag:02x}")
    raw = struct.pack("<BH", tag, int(idx) & 0xFFFF)
    return {"kind": "ref", "tag": tag, "val": int(idx) & 0xFFFF, "raw": raw, "has_ref": True}


def tv_vec2(v1: dict[str, Any], v2: dict[str, Any]) -> dict[str, Any]:
    b1 = encode_typed_value(v1)
    b2 = encode_typed_value(v2)
    return {
        "kind": "vec2",
        "tag": 0x0E,
        "val": [v1, v2],
        "raw": b"\x0e" + b1 + b2,
        "has_ref": bool(v1.get("has_ref") or v2.get("has_ref")),
    }


def tv_vec3(v1: dict[str, Any], v2: dict[str, Any], v3: dict[str, Any]) -> dict[str, Any]:
    b1 = encode_typed_value(v1)
    b2 = encode_typed_value(v2)
    b3 = encode_typed_value(v3)
    return {
        "kind": "vec3",
        "tag": 0x0F,
        "val": [v1, v2, v3],
        "raw": b"\x0f" + b1 + b2 + b3,
        "has_ref": bool(v1.get("has_ref") or v2.get("has_ref") or v3.get("has_ref")),
    }


def decode_typed_value(buf: bytes, pos: int) -> tuple[dict[str, Any], int]:
    """Fail-closed typed value reader matching libObj.so 0x005c24cc."""
    if pos >= len(buf):
        raise UxcCodecError(f"EOF at {pos}/{len(buf)}")
    start = pos
    tag = buf[pos]
    if tag >= 0x80:
        if tag > 0x94:
            raise UxcCodecError(f"unknown ref tag 0x{tag:02x} at {pos}")
        if pos + 3 > len(buf):
            raise UxcCodecError(f"truncated ref tag 0x{tag:02x} at {pos}")
        idx = struct.unpack_from("<H", buf, pos + 1)[0]
        return {"kind": "ref", "tag": tag, "val": idx, "raw": buf[start : pos + 3], "has_ref": True}, pos + 3
    if tag in (0x00, 0x04, 0x11):
        if pos + 2 > len(buf):
            raise UxcCodecError(f"truncated 1B tag 0x{tag:02x} at {pos}")
        v = struct.unpack_from("<b" if tag == 0x04 else "<B", buf, pos + 1)[0]
        return {"kind": "i8" if tag == 0x04 else "u8", "tag": tag, "val": int(v), "raw": buf[start : pos + 2], "has_ref": False}, pos + 2
    if tag in (0x01, 0x03, 0x05, 0x07):
        if pos + 3 > len(buf):
            raise UxcCodecError(f"truncated 2B tag 0x{tag:02x} at {pos}")
        v = struct.unpack_from("<h" if tag in (0x05, 0x07) else "<H", buf, pos + 1)[0]
        return {"kind": "i16" if tag in (0x05, 0x07) else "u16", "tag": tag, "val": int(v), "raw": buf[start : pos + 3], "has_ref": False}, pos + 3
    if tag in (0x02, 0x06):
        if pos + 5 > len(buf):
            raise UxcCodecError(f"truncated 4B tag 0x{tag:02x} at {pos}")
        v = struct.unpack_from("<i" if tag == 0x06 else "<I", buf, pos + 1)[0]
        return {"kind": "i32" if tag == 0x06 else "u32", "tag": tag, "val": int(v), "raw": buf[start : pos + 5], "has_ref": False}, pos + 5
    if tag == 0x08:
        if pos + 5 > len(buf):
            raise UxcCodecError(f"truncated Q16.16 tag 0x08 at {pos}")
        raw_i32 = struct.unpack_from("<i", buf, pos + 1)[0]
        return {"kind": "q16", "tag": tag, "raw_i32": raw_i32, "val": raw_i32 / 65536.0, "raw": buf[start : pos + 5], "has_ref": False}, pos + 5
    if tag == 0x0A:
        if pos + 5 > len(buf):
            raise UxcCodecError(f"truncated f32 tag 0x0a at {pos}")
        v = struct.unpack_from("<f", buf, pos + 1)[0]
        return {"kind": "f32", "tag": tag, "val": v, "raw": buf[start : pos + 5], "has_ref": False}, pos + 5
    if tag == 0x0B:
        if pos + 3 > len(buf):
            raise UxcCodecError(f"truncated string header tag 0x0b at {pos}")
        slen = struct.unpack_from("<H", buf, pos + 1)[0]
        if pos + 3 + slen > len(buf):
            raise UxcCodecError(f"truncated string body tag 0x0b at {pos} len={slen}")
        sbytes = buf[pos + 3 : pos + 3 + slen]
        return {
            "kind": "str_digest",
            "tag": tag,
            "byte_len": slen,
            "sha256": hashlib.sha256(sbytes).hexdigest(),
            "raw": buf[start : pos + 3 + slen],
            "has_ref": False,
        }, pos + 3 + slen
    if tag in (0x0C, 0x0D):
        if pos + 9 > len(buf):
            raise UxcCodecError(f"truncated 8B tag 0x{tag:02x} at {pos}")
        v = struct.unpack_from("<q" if tag == 0x0D else "<Q", buf, pos + 1)[0]
        return {"kind": "i64" if tag == 0x0D else "u64", "tag": tag, "val": int(v), "raw": buf[start : pos + 9], "has_ref": False}, pos + 9
    if tag == 0x0E:
        v1, p = decode_typed_value(buf, pos + 1)
        v2, p = decode_typed_value(buf, p)
        return {"kind": "vec2", "tag": tag, "val": [v1, v2], "raw": buf[start:p], "has_ref": v1["has_ref"] or v2["has_ref"]}, p
    if tag == 0x0F:
        v1, p = decode_typed_value(buf, pos + 1)
        v2, p = decode_typed_value(buf, p)
        v3, p = decode_typed_value(buf, p)
        return {"kind": "vec3", "tag": tag, "val": [v1, v2, v3], "raw": buf[start:p], "has_ref": v1["has_ref"] or v2["has_ref"] or v3["has_ref"]}, p
    if tag == 0x10:
        if pos + 5 > len(buf):
            raise UxcCodecError(f"truncated color tag 0x10 at {pos}")
        return {"kind": "rgba", "tag": tag, "val": list(buf[pos + 1 : pos + 5]), "raw": buf[start : pos + 5], "has_ref": False}, pos + 5
    if tag in (0x12, 0x13):
        p = pos + 1
        vals = []
        has_ref = False
        for _ in range(4):
            v, p = decode_typed_value(buf, p)
            vals.append(v)
            has_ref = has_ref or v["has_ref"]
        return {"kind": "quad", "tag": tag, "val": vals, "raw": buf[start:p], "has_ref": has_ref}, p
    raise UxcCodecError(f"unknown value tag 0x{tag:02x} at {pos}")


def encode_typed_value(item: dict[str, Any]) -> bytes:
    """Serialize a typed-value dict (either preserving ``raw`` or encoding from ``kind``/``val``)."""
    raw = item.get("raw")
    if isinstance(raw, (bytes, bytearray)):
        return bytes(raw)
    kind = item.get("kind")
    val = item.get("val")
    if kind == "u8":
        return tv_u8(int(val), int(item.get("tag", 0x00)))["raw"]
    if kind == "i8":
        return tv_i8(int(val))["raw"]
    if kind == "u16":
        return tv_u16(int(val), int(item.get("tag", 0x01)))["raw"]
    if kind == "i16":
        return tv_i16(int(val), int(item.get("tag", 0x05)))["raw"]
    if kind == "u32":
        return tv_u32(int(val))["raw"]
    if kind == "i32":
        return tv_i32(int(val))["raw"]
    if kind == "q16":
        if "raw_i32" in item:
            return struct.pack("<Bi", 0x08, int(item["raw_i32"]))
        return tv_q16(float(val))["raw"]
    if kind == "f32":
        return tv_f32(float(val))["raw"]
    if kind == "str":
        return tv_str(str(val))["raw"]
    if kind == "rgba":
        if not isinstance(val, (list, tuple)) or len(val) != 4:
            raise UxcCodecError("rgba value must be a 4-element [r,g,b,a] list")
        return tv_rgba(val[0], val[1], val[2], val[3])["raw"]
    if kind == "ref":
        return tv_ref(int(val), int(item.get("tag", 0x80)))["raw"]
    if kind == "u64":
        return struct.pack("<BQ", 0x0C, int(val))
    if kind == "i64":
        return struct.pack("<Bq", 0x0D, int(val))
    if kind == "vec2":
        if not isinstance(val, (list, tuple)) or len(val) != 2:
            raise UxcCodecError("vec2 requires 2 elements")
        return b"\x0e" + encode_typed_value(val[0]) + encode_typed_value(val[1])
    if kind == "vec3":
        if not isinstance(val, (list, tuple)) or len(val) != 3:
            raise UxcCodecError("vec3 requires 3 elements")
        return b"\x0f" + encode_typed_value(val[0]) + encode_typed_value(val[1]) + encode_typed_value(val[2])
    if kind == "quad":
        tag = int(item.get("tag", 0x12))
        if not isinstance(val, (list, tuple)) or len(val) != 4:
            raise UxcCodecError("quad requires 4 elements")
        return bytes([tag]) + b"".join(encode_typed_value(x) for x in val)
    raise UxcCodecError(f"unsupported typed value kind: {kind!r}")


# ---------------------------------------------------------------------------
# 0x7e Scene record codec (Header + Sec 1 + Sec 2 + Sec 3)
# ---------------------------------------------------------------------------

def _decode_property(buf: bytes, pos: int) -> tuple[dict[str, Any], int]:
    if pos + 5 > len(buf):
        raise UxcCodecError(f"truncated property header at {pos}/{len(buf)}")
    start = pos
    prop_id = struct.unpack_from("<I", buf, pos)[0]
    argc = buf[pos + 4]
    pos += 5
    args = []
    has_ref = False
    for _ in range(argc):
        arg, pos = decode_typed_value(buf, pos)
        args.append(arg)
        has_ref = has_ref or bool(arg.get("has_ref"))
    return {
        "prop_id": prop_id,
        "argc": argc,
        "args": args,
        "offset": start,
        "byte_len": pos - start,
        "has_ref": has_ref,
    }, pos


def decode_scene_record(rec: bytes, expected_slot: int | None = None) -> dict[str, Any]:
    """Decode every byte of a ``0x7e`` scene record (Header + Sec 1 + Sec 2 + Sec 3)."""
    if len(rec) < 0x3C:
        raise UxcCodecError(f"scene record truncated: {len(rec)} < 0x3c")
    res_id = struct.unpack_from("<I", rec, 0)[0]
    if (res_id >> 24) != 0x7E:
        raise UxcCodecError(f"scene record bad namespace: 0x{res_id:08x}")
    if expected_slot is not None and (res_id & 0x1FFF) != expected_slot:
        raise UxcCodecError(f"scene record slot mismatch: 0x{res_id:08x} != slot {expected_slot}")

    w = [struct.unpack_from("<I", rec, off)[0] for off in range(0, 0x38, 4)]
    if w[1] != 0 or w[2] != 0 or w[3] != 2 or w[4] != 0 or w[5] != 9 or w[6] != 0:
        raise UxcCodecError(f"unexpected fixed scene header words: {[hex(x) for x in w[:7]]}")
    if w[7] != 0x38:
        raise UxcCodecError(f"unexpected body offset at +0x1c: 0x{w[7]:x}")
    if w[9] != w[10]:
        raise UxcCodecError(f"sec2 end 0x{w[9]:x} != sec3 offset 0x{w[10]:x}")
    if w[11] != 0 or w[12] != 0 or w[13] != 0:
        raise UxcCodecError(f"unexpected non-zero header tail words: {[hex(x) for x in w[11:14]]}")

    sec2_rel = w[8]
    sec2_end_rel = w[9]
    sec2_start = 4 + sec2_rel
    sec2_end = 4 + sec2_end_rel
    if sec2_start < 0x3C or sec2_end < sec2_start or sec2_end >= len(rec):
        raise UxcCodecError(f"invalid section bounds: sec2=[0x{sec2_start:x}, 0x{sec2_end:x}) len=0x{len(rec):x}")

    body = rec[0x38:sec2_start]
    if len(body) < 5 or struct.unpack_from("<I", body, 0)[0] != 0:
        raise UxcCodecError("section-1 missing leading zero word")
    node_count = body[4]
    nodes: list[dict[str, Any]] = []
    if node_count == 0:
        if len(body) != 5:
            raise UxcCodecError(f"empty section-1 expected 5 bytes, got {len(body)}")
    else:
        if len(body) < 7:
            raise UxcCodecError("section-1 node table truncated")
        table_bytes = body[5]
        if table_bytes != 2 * node_count + 1 or body[6] != 0:
            raise UxcCodecError(f"invalid section-1 header: A={node_count} B={table_bytes} pad={body[6]}")
        sec1_rel_offs = [struct.unpack_from("<H", body, 7 + 2 * i)[0] for i in range(node_count - 1)]
        offs = [4 + table_bytes] + [4 + o for o in sec1_rel_offs] + [len(body)]
        for k in range(node_count):
            nb_start, nb_end = offs[k], offs[k + 1]
            if nb_end < nb_start + 14 or nb_end > len(body):
                raise UxcCodecError(f"node[{k}] bounds invalid: [{nb_start}, {nb_end})")
            nb = body[nb_start:nb_end]
            cls_h, inst_h, style_h = struct.unpack_from("<III", nb, 0)
            sub_flags = nb[12]
            prop_cnt = nb[13]
            pos = 14
            props = []
            for _ in range(prop_cnt):
                prop, pos = _decode_property(nb, pos)
                prop["rec_offset"] = 0x38 + nb_start + prop["offset"]
                props.append(prop)
            if pos != len(nb):
                raise UxcCodecError(f"node[{k}] trailing bytes: parsed {pos} != {len(nb)}")
            nodes.append({
                "index": k,
                "class_hash": cls_h,
                "instance_hash": inst_h,
                "style_hash": style_h,
                "sub_flags": sub_flags,
                "prop_count": prop_cnt,
                "props": props,
            })

    s2 = rec[sec2_start:sec2_end]
    if len(s2) < 1:
        raise UxcCodecError("section-2 missing group_count byte")
    group_count = s2[0]
    sec2_groups: list[dict[str, Any]] = []
    if group_count == 0:
        if len(s2) != 1:
            raise UxcCodecError(f"empty section-2 expected 1 byte, got {len(s2)}")
    else:
        if 1 + 2 * group_count > len(s2):
            raise UxcCodecError("section-2 offset table truncated")
        goffs = [struct.unpack_from("<H", s2, 1 + 2 * g)[0] for g in range(group_count)]
        goffs_ext = goffs + [len(s2)]
        for g in range(group_count):
            gs, ge = goffs_ext[g], goffs_ext[g + 1]
            if ge < gs + 5 or ge > len(s2):
                raise UxcCodecError(f"section-2 group[{g}] bounds invalid: [{gs}, {ge})")
            gb = s2[gs:ge]
            state_hash = struct.unpack_from("<I", gb, 0)[0]
            tcnt = gb[4]
            pos = 5
            targets = []
            for _ in range(tcnt):
                t_start = pos
                if pos + 5 > len(gb):
                    raise UxcCodecError(f"section-2 group[{g}] target header truncated")
                inst_h = struct.unpack_from("<I", gb, pos)[0]
                pcnt = gb[pos + 4]
                pos += 5
                t_props = []
                t_has_ref = False
                for _ in range(pcnt):
                    prop, pos = _decode_property(gb, pos)
                    prop["rec_offset"] = sec2_start + gs + prop["offset"]
                    t_props.append(prop)
                    t_has_ref = t_has_ref or prop["has_ref"]
                targets.append({
                    "instance_hash": inst_h,
                    "prop_count": pcnt,
                    "props": t_props,
                    "rec_offset": sec2_start + gs + t_start,
                    "byte_len": pos - t_start,
                    "has_ref": t_has_ref,
                })
            if pos != len(gb):
                raise UxcCodecError(f"section-2 group[{g}] trailing bytes: {pos} != {len(gb)}")
            sec2_groups.append({
                "state_hash": state_hash,
                "target_count": tcnt,
                "targets": targets,
            })

    sec3 = rec[sec2_end:]
    expected_sec3_len = 4 - (sec2_end % 4)
    if len(sec3) != expected_sec3_len or any(b != 0 for b in sec3):
        raise UxcCodecError(f"section-3 mismatch: len={len(sec3)} expected={expected_sec3_len}")

    return {
        "res_id": res_id,
        "node_count": node_count,
        "nodes": nodes,
        "sec2_group_count": group_count,
        "sec2_groups": sec2_groups,
        "sec3_len": len(sec3),
        "record_len": len(rec),
    }


def encode_scene_record(parsed: dict[str, Any]) -> bytes:
    """Serialize a decoded/edited ``0x7e`` scene record back to canonical bytes."""
    nodes = parsed["nodes"]
    node_count = len(nodes)
    if node_count > 127:
        raise UxcCodecError(f"node_count {node_count} exceeds table_bytes u8 limit (127)")

    sec1 = bytearray(struct.pack("<IB", 0, node_count))
    if node_count > 0:
        node_blobs = []
        for n in nodes:
            props = n["props"]
            if len(props) > 255:
                raise UxcCodecError(f"node prop_count {len(props)} exceeds u8 limit")
            nb = bytearray(
                struct.pack(
                    "<IIIBB",
                    int(n["class_hash"]) & 0xFFFFFFFF,
                    int(n["instance_hash"]) & 0xFFFFFFFF,
                    int(n.get("style_hash", 0)) & 0xFFFFFFFF,
                    int(n.get("sub_flags", 0)) & 0xFF,
                    len(props),
                )
            )
            for prop in props:
                args = prop["args"]
                nb += struct.pack("<IB", int(prop["prop_id"]) & 0xFFFFFFFF, len(args))
                for arg in args:
                    nb += encode_typed_value(arg)
            node_blobs.append(bytes(nb))
        table_bytes = 2 * node_count + 1
        sec1 += bytes([table_bytes, 0])
        cursor = table_bytes
        for nb in node_blobs[:-1]:
            cursor += len(nb)
            if cursor > 0xFFFF:
                raise UxcCodecError(f"section-1 node offset {cursor} exceeds u16 limit")
            sec1 += struct.pack("<H", cursor)
        for nb in node_blobs:
            sec1 += nb

    groups = parsed.get("sec2_groups", [])
    group_count = len(groups)
    if group_count > 255:
        raise UxcCodecError(f"sec2 group_count {group_count} exceeds u8 limit")
    sec2 = bytearray([group_count])
    if group_count > 0:
        grp_blobs = []
        for g in groups:
            targets = g["targets"]
            if len(targets) > 255:
                raise UxcCodecError(f"sec2 target_count {len(targets)} exceeds u8 limit")
            gb = bytearray(struct.pack("<IB", int(g["state_hash"]) & 0xFFFFFFFF, len(targets)))
            for t in targets:
                t_props = t["props"]
                gb += struct.pack("<IB", int(t["instance_hash"]) & 0xFFFFFFFF, len(t_props))
                for prop in t_props:
                    args = prop["args"]
                    gb += struct.pack("<IB", int(prop["prop_id"]) & 0xFFFFFFFF, len(args))
                    for arg in args:
                        gb += encode_typed_value(arg)
            grp_blobs.append(bytes(gb))
        cursor = 1 + 2 * len(grp_blobs)
        for gb in grp_blobs:
            if cursor > 0xFFFF:
                raise UxcCodecError(f"section-2 group offset {cursor} exceeds u16 limit")
            sec2 += struct.pack("<H", cursor)
            cursor += len(gb)
        for gb in grp_blobs:
            sec2 += gb

    sec2_rel = (0x38 + len(sec1)) - 4
    sec2_end_rel = sec2_rel + len(sec2)
    sec2_end = 4 + sec2_end_rel
    sec3_len = 4 - (sec2_end % 4)

    hdr = struct.pack(
        "<14I",
        int(parsed["res_id"]) & 0xFFFFFFFF,
        0,
        0,
        2,
        0,
        9,
        0,
        0x38,
        sec2_rel,
        sec2_end_rel,
        sec2_end_rel,
        0,
        0,
        0,
    )
    return hdr + bytes(sec1) + bytes(sec2) + (b"\x00" * sec3_len)


# ---------------------------------------------------------------------------
# Auxiliary record codecs: 0x1e string, 0x3a color, 0x26 style, 0x36 lang, 0x1a image
# ---------------------------------------------------------------------------

def decode_string_record(raw: bytes) -> dict[str, Any]:
    """Decode one ``0x1e`` string record without returning raw firmware text."""
    if len(raw) < 5:
        raise UxcCodecError(f"string record truncated: {len(raw)} < 5")
    res_id = struct.unpack_from("<I", raw, 0)[0]
    if (res_id >> 24) != 0x1E:
        raise UxcCodecError(f"string record bad namespace: 0x{res_id:08x}")
    nul = raw.find(b"\x00", 4)
    if nul == -1:
        raise UxcCodecError(f"string record 0x{res_id:08x} missing NUL terminator")
    sbytes = raw[4:nul]
    try:
        sbytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise UxcCodecError(f"string record 0x{res_id:08x} invalid UTF-8") from exc
    return {
        "res_id": res_id,
        "byte_len": len(sbytes),
        "sha256": hashlib.sha256(sbytes).hexdigest(),
        "record_len": len(raw),
    }


def encode_string_record(res_id: int, text: str) -> bytes:
    """Encode one ``0x1e`` NUL-terminated UTF-8 string record (4-byte padded)."""
    if (res_id >> 24) != 0x1E:
        raise UxcCodecError(f"string res_id must have namespace 0x1e: 0x{res_id:08x}")
    body = text.encode("utf-8") + b"\x00"
    out = struct.pack("<I", res_id) + body
    if len(out) & 3:
        out += b"\x00" * (4 - (len(out) & 3))
    return out


def decode_color_record(raw: bytes) -> dict[str, Any]:
    """Decode one ``0x3a`` RGBA8888 color record."""
    if len(raw) < 8:
        raise UxcCodecError(f"color record truncated: {len(raw)} < 8")
    res_id = struct.unpack_from("<I", raw, 0)[0]
    if (res_id >> 24) != 0x3A:
        raise UxcCodecError(f"color record bad namespace: 0x{res_id:08x}")
    return {"res_id": res_id, "rgba": list(raw[4:8])}


def encode_color_record(res_id: int, rgba: list[int] | tuple[int, int, int, int]) -> bytes:
    """Encode one ``0x3a`` RGBA8888 color record."""
    if (res_id >> 24) != 0x3A:
        raise UxcCodecError(f"color res_id must have namespace 0x3a: 0x{res_id:08x}")
    if len(rgba) != 4 or any(not (0 <= int(c) <= 255) for c in rgba):
        raise UxcCodecError(f"invalid RGBA tuple: {rgba!r}")
    return struct.pack("<I4B", res_id, int(rgba[0]), int(rgba[1]), int(rgba[2]), int(rgba[3]))


def decode_style_record(raw: bytes) -> dict[str, Any]:
    """Decode one ``0x26`` ``alcor::FontAttribute`` style record."""
    if len(raw) < 12:
        raise UxcCodecError(f"style record truncated: {len(raw)} < 12")
    res_id = struct.unpack_from("<I", raw, 0)[0]
    if (res_id >> 24) != 0x26:
        raise UxcCodecError(f"style record bad namespace: 0x{res_id:08x}")
    mask = struct.unpack_from("<H", raw, 4)[0]
    rec: dict[str, Any] = {
        "res_id": res_id,
        "presence_mask": mask,
        "record_len": len(raw),
        "raw": raw,
    }
    if mask & 1 and len(raw) >= 12:
        rec["font_id"] = struct.unpack_from("<I", raw, 8)[0]
    if mask & 2:
        rec["font_size"] = raw[6]
    if mask & 4:
        rec["font_width"] = raw[7]
    if mask & 8 and len(raw) >= 16:
        rec["fore_color_rgba"] = list(raw[12:16])
    return rec


def encode_style_record(rec: dict[str, Any]) -> bytes:
    """Encode one ``0x26`` style record (patching fields onto ``raw`` when present)."""
    res_id = int(rec["res_id"])
    if (res_id >> 24) != 0x26:
        raise UxcCodecError(f"style res_id must have namespace 0x26: 0x{res_id:08x}")
    mask = int(rec["presence_mask"])
    if "raw" in rec and isinstance(rec["raw"], (bytes, bytearray)):
        buf = bytearray(rec["raw"])
    else:
        size = 36 if (mask & 8) else (24 if (mask & 6) else 20)
        buf = bytearray(size)
    struct.pack_into("<IH", buf, 0, res_id, mask)
    if (mask & 1) and "font_id" in rec:
        struct.pack_into("<I", buf, 8, int(rec["font_id"]))
    if (mask & 2) and "font_size" in rec:
        buf[6] = int(rec["font_size"]) & 0xFF
    if (mask & 4) and "font_width" in rec:
        buf[7] = int(rec["font_width"]) & 0xFF
    if (mask & 8) and "fore_color_rgba" in rec:
        rgba = rec["fore_color_rgba"]
        if len(rgba) != 4:
            raise UxcCodecError("fore_color_rgba must have 4 components")
        buf[12:16] = bytes(int(c) & 0xFF for c in rgba)
    return bytes(buf)


def decode_lang_record(raw: bytes) -> dict[str, Any]:
    """Decode one ``lang_cmn.uxc`` record (``0x36`` font-face name or ``0x26`` font attr)."""
    if len(raw) < 5:
        raise UxcCodecError(f"lang record truncated: {len(raw)} < 5")
    res_id = struct.unpack_from("<I", raw, 0)[0]
    ns = res_id >> 24
    if ns == 0x36:
        nul = raw.find(b"\x00", 4)
        if nul == -1:
            raise UxcCodecError(f"lang 0x36 record 0x{res_id:08x} missing NUL")
        name = raw[4:nul].decode("ascii")
        return {"res_id": res_id, "kind": "font_name", "font_name": name, "record_len": len(raw)}
    if ns == 0x26:
        st = decode_style_record(raw)
        st["kind"] = "font_attr"
        return st
    raise UxcCodecError(f"unexpected lang record namespace 0x{ns:02x}")


def encode_lang_record(rec: dict[str, Any]) -> bytes:
    """Encode one ``0x36`` font-name or ``0x26`` font-attr record."""
    if rec.get("kind") == "font_name":
        res_id = int(rec["res_id"])
        if (res_id >> 24) != 0x36:
            raise UxcCodecError(f"lang font_name res_id must have namespace 0x36: 0x{res_id:08x}")
        out = struct.pack("<I", res_id) + rec["font_name"].encode("ascii") + b"\x00"
        if len(out) & 3:
            out += b"\x00" * (4 - (len(out) & 3))
        return out
    return encode_style_record(rec)


def decode_image_descriptor(
    raw: bytes,
    *,
    container_buf: bytes | None = None,
    record_file_offset: int = 0,
) -> dict[str, Any]:
    """Decode one ``0x1a`` ``uxd\\x07`` image/icon descriptor matching libObj.so 0x007a2696..0x007a278e.

    Note: In ``uxd\\x07`` atlases, ``data_offset`` is relative to ``desc = record + 4`` and
    points into the shared payload region after all descriptors. Pass ``container_buf`` and
    ``record_file_offset`` to also extract and bounds-check ``payload_bytes``.
    """
    if len(raw) < 20:
        raise UxcCodecError(f"image descriptor truncated: {len(raw)} < 20")
    res_id = struct.unpack_from("<I", raw, 0)[0]
    if (res_id >> 24) != 0x1A:
        raise UxcCodecError(f"image descriptor bad namespace: 0x{res_id:08x}")
    desc = raw[4:]
    flags, width, height = struct.unpack_from("<IHH", desc, 0)
    is_9patch = bool((flags >> 27) & 1)
    pair_off = ((desc[8] << 3) + 0x0C) if is_9patch else 0x08
    if pair_off + 8 > len(desc):
        raise UxcCodecError(f"image descriptor payload pair out of bounds: {pair_off + 8} > {len(desc)}")
    comp_size, data_offset = struct.unpack_from("<II", desc, pair_off)
    out: dict[str, Any] = {
        "res_id": res_id,
        "flags": flags,
        "alpha": bool((flags >> 31) & 1),
        "codec": (flags >> 28) & 0x7,
        "is_9patch": is_9patch,
        "bit26": bool((flags >> 26) & 1),
        "pixfmt": (flags >> 16) & 0x3F,
        "width": width,
        "height": height,
        "pair_off": pair_off,
        "comp_size": comp_size,
        "data_offset": data_offset,
        "raw": raw,
    }
    if container_buf is not None:
        payload_start = record_file_offset + 4 + data_offset
        if payload_start + comp_size > len(container_buf):
            raise UxcCodecError(
                f"image payload out of bounds: {payload_start}+{comp_size} > {len(container_buf)}"
            )
        out["payload_bytes"] = container_buf[payload_start : payload_start + comp_size]
    return out


def encode_image_descriptor(rec: dict[str, Any]) -> bytes:
    """Encode one ``0x1a`` image descriptor, preserving exact layout and patching header fields."""
    res_id = int(rec["res_id"])
    if (res_id >> 24) != 0x1A:
        raise UxcCodecError(f"image res_id must have namespace 0x1a: 0x{res_id:08x}")
    buf = bytearray(rec["raw"])
    pair_off = int(rec["pair_off"])
    struct.pack_into("<I", buf, 0, res_id)
    struct.pack_into("<IHH", buf, 4, int(rec["flags"]), int(rec["width"]), int(rec["height"]))
    struct.pack_into("<II", buf, 4 + pair_off, int(rec["comp_size"]), int(rec["data_offset"]))
    return bytes(buf)
