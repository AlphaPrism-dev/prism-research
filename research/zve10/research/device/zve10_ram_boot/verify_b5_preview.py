"""Offline regression for the full-envelope and active-row 4K preview. Takes a b5-frame capture folder."""
from pathlib import Path
import struct
import sys

import numpy as np

import preview_rawusb as preview
from extract_b5 import SHAPE, display_copy, extract

sys.path.insert(0, str(preview.raw.DWC3_DIR))
import host_winusb_bench as winusb


def verify(folder):
    envelope = (folder / "b5.raw").read_bytes()
    plane = np.frombuffer(envelope, "<u2").reshape(SHAPE)
    expected = extract(plane)
    assert expected.shape == (2160, 3840)
    assert expected.tobytes() == (folder / "uhd_rggb.raw").read_bytes()
    np.testing.assert_array_equal(expected[:, :1920], plane[1:2161, 4160:])
    np.testing.assert_array_equal(expected[:, 1920:], plane[2:, :1920])
    half = len(envelope)//2

    class Replay:
        parse_wire_hdr = staticmethod(winusb.parse_wire_hdr)

        def __init__(self, sequence):
            self.sequence = iter(sequence)

        def read_one_sg_frame(self, dev, buf, size, timeout_ms):
            uid = next(self.sequence)
            frame, part = divmod(uid-1, 2)
            struct.pack_into("<IIQQIIHHHHII", buf, 0, preview.raw.WIRE_MAGIC, 64, uid, 0,
                             frame, half, 6080, 1081, preview.raw.FORMAT_BAYER12_W0, part*2, 1, 0)
            buf[64:half+64] = memoryview(envelope)[part*half:(part+1)*half]
            return 64 + half

    buf = bytearray(16 << 20)
    stream = preview.movie_frames(Replay([1,2,3,4]), None, buf, memoryview(buf))
    for _ in range(2):
        frame = next(stream)
        assert bytes(frame) == expected.tobytes()
        image, _ = preview.render(frame, None)
        assert image.shape == (540,960,3)
        assert bytes(frame) == expected.tobytes()
    for sequence in ([2,1], [1,1], [1,4]):
        try:
            next(preview.movie_frames(Replay(sequence), None, buf, memoryview(buf)))
        except RuntimeError as exc:
            assert "Out of sequence" in str(exc)
        else:
            raise AssertionError(sequence)
    class Strips(Replay):
        def read_one_sg_frame(self, dev, buf, size, timeout_ms):
            uid = next(self.sequence)
            frame, part = divmod(uid-1, parts)
            length = rows*7680
            struct.pack_into("<IIQQIIHHHHII", buf, 0, preview.raw.WIRE_MAGIC, 64, uid, 0,
                             frame, length, 3840, rows, preview.raw.FORMAT_BAYER12_W0, part*2, rows, 0)
            for j in range(rows):
                offset = (1+min(2159,part*rows+j))*12160+4160*2
                buf[64+j*7680:64+(j+1)*7680] = envelope[offset:offset+7680]
            return 64+length

    for rows, parts in [(7,309),(15,144),(24,90)]:
        stream = preview.movie_frames(Strips(range(1,2*parts+1)), None, buf, memoryview(buf))
        for _ in range(2):
            assert bytes(next(stream)) == expected.tobytes()
    try:
        next(preview.movie_frames(Strips([1,3]), None, buf, memoryview(buf)))
    except RuntimeError as exc:
        assert "Out of sequence" in str(exc)
    else:
        raise AssertionError("missing strip accepted")
    repaired, missing = display_copy(expected)
    assert np.all(repaired[expected != 0] == expected[expected != 0])
    print("Verified B5 strips and halves, sequence rejection, RGGB extraction and preview isolation.",
          int(missing.sum()), "blue rows flagged.")


if __name__ == "__main__":
    verify(Path(sys.argv[1]))
