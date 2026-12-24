"""Replay a local stock ARW through the burst parser and writer, without a camera."""
import argparse
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

from capture_arw_usb3 import HEADER, MAGIC, READ_SIZE, ARW_FORMAT, save_burst


def replay(source, count, fps):
    payload = source.read_bytes()
    digest = hashlib.sha256(payload).digest()
    blocks = [payload[i:i+READ_SIZE] for i in range(0, len(payload), READ_SIZE)]

    def packets():
        for i in range(count):
            if fps:
                sleep(max(0, start + i / fps - perf_counter()))
            yield HEADER.pack(MAGIC, HEADER.size, i, 0, 0, len(payload), 6048, 4024,
                              ARW_FORMAT, 0, 1, 0, 1, len(payload), 0, 0)
            yield from blocks

    with TemporaryDirectory(dir=source.parent, prefix="replay-") as tmp:
        directory = Path(tmp)
        stream = packets()
        start = perf_counter()
        size = save_burst(lambda: next(stream, None), count, directory)
        elapsed = perf_counter() - start
        files = sorted(directory.glob("*.arw"))
        if len(files) != count or size != count * len(payload):
            raise RuntimeError("Frame count or size mismatch")
        for i, path in enumerate(files):
            if not path.name.endswith(f"-{i:06d}-{i:016x}.arw") or hashlib.sha256(path.read_bytes()).digest() != digest:
                raise RuntimeError(f"Bad frame {i}")
        print(f"{count} hashes verified, {size} bytes, {elapsed:.3f} s, "
              f"{size / elapsed / 1e6:.2f} MB/s, {count / elapsed:.2f} fps (buffered, excludes verification)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--count", type=int, default=46)
    parser.add_argument("--fps", type=float, default=0, help="0 for unpaced")
    args = parser.parse_args()
    replay(args.source, args.count, args.fps)
