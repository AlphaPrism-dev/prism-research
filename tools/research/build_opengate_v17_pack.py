"""Build the experimental ILCE-7M3 4.04 Open Gate v17 RAM pack from a stock USB-to-RAM pack (v4 layout).

Input: a pack directory holding MLV2.TAR, libJit.so and manifest.json (for example packs/a7m3-fw404-ram-test-pack-v4-
alex). The input is only read. It must be self-consistent: both files match manifest.json, and the launcher inside
libJit.so pins the TAR digest exactly once ("set -- <sha256>").

Output (only under <repo>/build/): MLV2_OPENGATE.TAR = every member of the input TAR in its order, unchanged, plus
OpenGate7M3.mod and LiveViewDesqueeze.mod (USTAR, root:root, mtime 0, mode 0644, the same member style as
mods/ilce_7m3/pack_v4/build_pack_v4.py); libJit_opengate.so = the input libJit.so with the same-length pin swap to
the new TAR digest; manifest_opengate.json (SHA256SUMS is not written by this tool). The v4 launcher receives the
TAR over USB (not from an SD card) and the runner / phone app expect the names MLV2.TAR and libJit.so: copy and
rename both before use (see build/opengate-v17/COMPATIBILITY.md).

Refuses the host-test build of OpenGate7M3.mod (it carries the libmpr writer). Touches no camera, no USB.

    python -m tools.research.build_opengate_v17_pack --stock <pack dir> \
        [--mods build/opengate-v17/mods] [--out build/opengate-v17] [--version opengate-v20-experimental]
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ADD = {
    "OpenGate7M3.mod": "opengate_7m3/OpenGate7M3.mod",
    "LiveViewDesqueeze.mod": "liveview_desqueeze_7m3/LiveViewDesqueeze.mod",
}
PIN_RE = re.compile(rb"set -- ([0-9a-f]{64})")
WRITER_MARKER = b"og_test_build"   # log tag that exists only in the -DOG_HOST_SIM host-test build


def sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def load_stock(d: Path) -> tuple[bytes, bytes, dict]:
    tar, lj = (d / "MLV2.TAR").read_bytes(), (d / "libJit.so").read_bytes()
    man = json.loads((d / "manifest.json").read_text())
    files = man.get("files", {})
    if man.get("target") != "ILCE-7M3" or man.get("firmware") != "4.04":
        raise SystemExit("stock pack manifest is not ILCE-7M3 4.04")
    for name, data in (("MLV2.TAR", tar), ("libJit.so", lj)):
        if files.get(name, {}).get("sha256") != sha(data):
            raise SystemExit(f"stock {name} does not match its manifest.json")
    pins = PIN_RE.findall(lj)
    if pins != [sha(tar).encode()]:
        raise SystemExit("libJit.so does not pin the stock MLV2.TAR digest exactly once")
    return tar, lj, man


def check_mod(name: str, data: bytes) -> None:
    if data[:4] != b"SMOD" or int.from_bytes(data[4:8], "little") != 2:
        raise SystemExit(f"{name} is not an SMOD v2 file")
    if name == "OpenGate7M3.mod" and WRITER_MARKER in data:
        raise SystemExit("OpenGate7M3.mod is the host-test build; package the release build")


def build(stock: Path, mods: Path, out: Path, version: str = "opengate-v17-experimental") -> dict:
    out = out.resolve()
    if ROOT / "build" not in out.parents and out != ROOT / "build":
        raise SystemExit(f"--out must be under {ROOT / 'build'}")
    tar_in, lj_in, man_in = load_stock(stock)
    src = tarfile.open(fileobj=io.BytesIO(tar_in))
    buf = io.BytesIO()
    dst = tarfile.open(fileobj=buf, mode="w", format=tarfile.USTAR_FORMAT)
    members: dict[str, bytes] = {}

    def add(name: str, data: bytes, mode: int) -> None:
        if name in members:
            raise SystemExit(f"duplicate member {name}")
        ti = tarfile.TarInfo(name)
        ti.size, ti.mode, ti.uid, ti.gid, ti.uname, ti.gname, ti.mtime = len(data), mode, 0, 0, "root", "root", 0
        dst.addfile(ti, io.BytesIO(data))
        members[name] = data

    for m in src.getmembers():
        add(m.name, src.extractfile(m).read(), m.mode)
    added = {}
    for name, rel in ADD.items():
        data = (mods / rel).read_bytes()
        check_mod(name, data)
        add(name, data, 0o644)
        added[name] = {"bytes": len(data), "sha256": sha(data)}
    dst.close()
    tar_out = buf.getvalue()
    tsha = sha(tar_out)

    old = sha(tar_in).encode()
    lj_out = lj_in.replace(old, tsha.encode())
    assert len(lj_out) == len(lj_in) and PIN_RE.findall(lj_out) == [tsha.encode()]

    out.mkdir(parents=True, exist_ok=True)
    (out / "MLV2_OPENGATE.TAR").write_bytes(tar_out)
    (out / "libJit_opengate.so").write_bytes(lj_out)
    manifest = {
        "target": "ILCE-7M3", "firmware": "4.04", "version": version,
        "stock_pack": {"version": man_in.get("version"), "MLV2.TAR": sha(tar_in), "libJit.so": sha(lj_in)},
        "files": {"MLV2.TAR": {"bytes": len(tar_out), "sha256": tsha, "built_as": "MLV2_OPENGATE.TAR"},
                  "libJit.so": {"bytes": len(lj_out), "sha256": sha(lj_out), "built_as": "libJit_opengate.so"}},
        "members": {k: {"bytes": len(v), "sha256": sha(v)} for k, v in members.items()},
        "added": added,
    }
    (out / "manifest_opengate.json").write_text(json.dumps(manifest, indent=2) + "\n")

    check = tarfile.open(fileobj=io.BytesIO(tar_out))
    names = [m.name for m in check.getmembers()]
    assert names == list(members) and names[:len(src.getmembers())] == [m.name for m in src.getmembers()]
    for m in check.getmembers():
        assert check.extractfile(m).read() == members[m.name]
    return manifest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--stock", type=Path, required=True, help="stock pack dir (MLV2.TAR, libJit.so, manifest.json)")
    ap.add_argument("--mods", type=Path, default=ROOT / "build/opengate-v17/mods")
    ap.add_argument("--out", type=Path, default=ROOT / "build/opengate-v17")
    ap.add_argument("--version", default="opengate-v17-experimental", help="manifest version string")
    a = ap.parse_args()
    man = build(a.stock, a.mods, a.out, a.version)
    print(json.dumps(man, indent=1))
    print(f"\nPins: libJit_opengate.so {man['files']['libJit.so']['sha256']}  "
          f"MLV2_OPENGATE.TAR {man['files']['MLV2.TAR']['sha256']}")


if __name__ == "__main__":
    main()
