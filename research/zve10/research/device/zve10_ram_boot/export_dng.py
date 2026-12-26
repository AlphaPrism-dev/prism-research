"""Export a recorded ZV-E10 frames.raw + meta.json clip to a 12-bit CinemaDNG sequence."""
import argparse
import json
from pathlib import Path
import struct
import numpy as np


def pack_12bit_be(words12: np.ndarray) -> bytes:
    """Pack uint16 12-bit values (0..4095) into big-endian 12-bit DNG byte stream (2 px -> 3 bytes)."""
    flat = np.ascontiguousarray(words12, dtype=np.uint16).reshape(-1, 2)
    a = flat[:, 0]
    b = flat[:, 1]
    out = np.empty((flat.shape[0], 3), dtype=np.uint8)
    out[:, 0] = (a >> 4) & 0xFF
    out[:, 1] = ((a & 0x0F) << 4) | ((b >> 8) & 0x0F)
    out[:, 2] = b & 0xFF
    return out.tobytes()


def write_dng(path: Path, pixels: np.ndarray, width: int, height: int,
              bits: int, black: int, white: int, fps: float) -> None:
    """Write a single uncompressed RGGB CinemaDNG frame."""
    if bits == 12:
        payload = pack_12bit_be(pixels)
    elif bits == 16:
        payload = np.ascontiguousarray(pixels, dtype="<u2").tobytes()
    else:
        raise ValueError("bits must be 12 or 16")

    # Rational helper: exact NTSC 24000/1001 for ~23.976 fps, else integer/thousandths
    if abs(fps - 24000 / 1001) < 0.005:
        fps_num, fps_den = 24000, 1001
    else:
        fps_num, fps_den = round(fps * 1000), 1000
    # ColorMatrix1 (CIE XYZ D65 -> Camera RGB, calibrated so D65 ~ [0.38, 1.0, 0.47])
    cm1 = [
        (6800, 10000), (-2000, 10000), (-600, 10000),
        (-3500, 10000), (11500, 10000), (1800, 10000),
        (-400, 10000),  (1200, 10000),  (3600, 10000),
    ]
    neutral = [(3760, 10000), (10000, 10000), (4700, 10000)]

    # TIFF types: 1=BYTE, 2=ASCII, 3=SHORT, 4=LONG, 5=RATIONAL, 10=SRATIONAL
    entries = []
    extra = bytearray()

    def add_inline(tag, typ, count, val_bytes):
        entries.append((tag, typ, count, val_bytes.ljust(4, b"\x00")))

    def add_data(tag, typ, count, data_bytes):
        if len(data_bytes) <= 4:
            add_inline(tag, typ, count, data_bytes)
        else:
            entries.append((tag, typ, count, len(extra)))
            extra.extend(data_bytes)
            if len(extra) & 1:
                extra.append(0)

    # Standard TIFF + DNG 1.4 tags (must be sorted by tag ascending)
    add_inline(254, 4, 1, struct.pack("<I", 0))                 # NewSubfileType (full-res)
    add_inline(256, 4, 1, struct.pack("<I", width))             # ImageWidth
    add_inline(257, 4, 1, struct.pack("<I", height))            # ImageLength
    add_inline(258, 3, 1, struct.pack("<H", bits))              # BitsPerSample
    add_inline(259, 3, 1, struct.pack("<H", 1))                 # Compression = None
    add_inline(262, 3, 1, struct.pack("<H", 32803))             # PhotometricInterpretation = CFA
    add_data(271, 2, 5, b"Sony\x00")                            # Make
    add_data(272, 2, 7, b"ZV-E10\x00")                          # Model
    strip_offset_idx = len(entries)
    add_inline(273, 4, 1, b"\x00\x00\x00\x00")                  # StripOffsets (patched below)
    add_inline(274, 3, 1, struct.pack("<H", 1))                 # Orientation = TopLeft
    add_inline(277, 3, 1, struct.pack("<H", 1))                 # SamplesPerPixel = 1
    add_inline(278, 4, 1, struct.pack("<I", height))            # RowsPerStrip
    add_inline(279, 4, 1, struct.pack("<I", len(payload)))      # StripByteCounts
    add_inline(284, 3, 1, struct.pack("<H", 1))                 # PlanarConfiguration = Chunky
    add_inline(33421, 3, 2, struct.pack("<HH", 2, 2))           # CFARepeatPatternDim
    add_inline(33422, 1, 4, bytes([0, 1, 1, 2]))                # CFAPattern = RGGB
    add_inline(50706, 1, 4, bytes([1, 4, 0, 0]))                # DNGVersion = 1.4.0.0
    add_inline(50707, 1, 4, bytes([1, 1, 0, 0]))                # DNGBackwardVersion = 1.1.0.0
    add_data(50708, 2, 12, b"Sony ZV-E10\x00")                  # UniqueCameraModel
    add_inline(50710, 1, 3, bytes([0, 1, 2]))                   # CFAPlaneColor = RGB
    add_inline(50711, 3, 1, struct.pack("<H", 1))               # CFALayout = Rectangular
    add_inline(50714, 4, 1, struct.pack("<I", black))           # BlackLevel
    add_inline(50717, 4, 1, struct.pack("<I", white))           # WhiteLevel
    add_data(50721, 10, 9, b"".join(struct.pack("<ii", n, d) for n, d in cm1))      # ColorMatrix1
    add_data(50728, 5, 3, b"".join(struct.pack("<II", n, d) for n, d in neutral))   # AsShotNeutral
    add_inline(50778, 3, 1, struct.pack("<H", 21))              # CalibrationIlluminant1 = D65
    add_data(51044, 10, 1, struct.pack("<ii", fps_num, fps_den)) # FrameRate (SRATIONAL)

    ifd_offset = 8
    ifd_size = 2 + 12 * len(entries) + 4
    extra_offset = ifd_offset + ifd_size
    pixel_offset = (extra_offset + len(extra) + 15) & ~15

    # Patch StripOffsets
    entries[strip_offset_idx] = (273, 4, 1, struct.pack("<I", pixel_offset))

    ifd = bytearray(struct.pack("<H", len(entries)))
    for tag, typ, count, val in entries:
        if isinstance(val, int):
            val_bytes = struct.pack("<I", extra_offset + val)
        else:
            val_bytes = val
        ifd.extend(struct.pack("<HHII", tag, typ, count, struct.unpack("<I", val_bytes)[0]))
    ifd.extend(struct.pack("<I", 0))  # Next IFD = 0

    pad = bytes(pixel_offset - (extra_offset + len(extra)))
    header = struct.pack("<2sHI", b"II", 42, ifd_offset)
    with path.open("wb") as f:
        f.write(header)
        f.write(ifd)
        f.write(extra)
        f.write(pad)
        f.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("clip_dir", type=Path, help="Directory containing frames.raw and meta.json")
    parser.add_argument("--out", type=Path, default=None, help="Output DNG directory (default: <clip_dir>/dng)")
    parser.add_argument("--bits", type=int, choices=(12, 16), default=12, help="DNG bit depth (default: 12)")
    args = parser.parse_args()

    meta = json.loads((args.clip_dir / "meta.json").read_text())
    w, h = meta["width"], meta["height"]
    shift = meta.get("shift", 2)
    black = meta.get("black_level", 512) >> shift if args.bits == 12 else meta.get("black_level", 512)
    white = 4095 if args.bits == 12 else (4095 << shift)
    fps = float(meta.get("fps", 24000 / 1001))

    out_dir = args.out or (args.clip_dir / "dng")
    out_dir.mkdir(parents=True, exist_ok=True)
    frame_bytes = w * h * 2
    raw_path = args.clip_dir / "frames.raw"
    total = raw_path.stat().st_size // frame_bytes

    with raw_path.open("rb") as f:
        for i in range(total):
            buf = f.read(frame_bytes)
            if len(buf) < frame_bytes:
                break
            words = np.frombuffer(buf, dtype="<u2").reshape(h, w)
            if args.bits == 12 and shift:
                words = words >> shift
            write_dng(out_dir / f"frame_{i:06d}.dng", words, w, h, args.bits, black, white, fps)
            if (i + 1) % 24 == 0 or i + 1 == total:
                print(f"Exported {i + 1}/{total} DNGs -> {out_dir}", flush=True)


if __name__ == "__main__":
    main()
