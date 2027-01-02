"""Capture the stock ILCE-6400 v2.00 movie path for E3000003 and E3000004.

Python is QMP harness glue for the existing WBI session, logging-input reader
and TCG plugin builder. The independent spica-wbi reader checks the trace.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from functools import cache
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import signal
import struct
import tempfile
import time
from unittest.mock import patch

from project_paths import PROJECT_ROOT
from tools.research import qemu_tcg_trace as tcg, qemu_wbi_media_flows as flow
from tools.research import wbi_logging_trace as wbi
from tools.research.inventory import digest
from tools.research.qemu_runtime import check_qemu_abi, require_qemu_run_script

SITES = PROJECT_ROOT / "tools/native/spica-wbi/sites.tsv"
TABLES = {p: SITES.with_name(p + ".tsv") for p in ("files", "late", "origin", "refresh", "stripe")}
TABLE_HASHES = {
    SITES: "e08ba614ff245202247ca507e03ac5816f44d2e5d751fe296b30661bbbf084eb",
    TABLES["files"]: "0d4d9ab7c0b3895f4b718d8b34eb53ffac1d527ea1a06434afd7114cdbf8d853",
    TABLES["late"]: "6a56bf0e8df623abb2c125bc950dad11984a008caadbf585dc2e85a143fce8c0",
    TABLES["origin"]: "c609db5a72c0d65cc7cb4adfc3f07dfac4cbb1bc030f7c8d6b5e886840c2a366",
    TABLES["refresh"]: "ad1107df5a03b0f41cbcc8c6de670e3443ae10840a3bdd64db480a76c061e113",
    TABLES["stripe"]: "8a26176e7790f40169feb75b3fe3170bee42de40f2222891f6e749f4684cd27e",
}
SCHEMA = "A6SPW003"
PROFILES = {"plain": ("-", 0), "flow": ("f", 64), "tasks": ("t", 64),
            "ram": ("m", 54), "files": ("l", 23), "late": ("r", 64),
            "origin": ("o", 64), "refresh": ("g", 64), "stripe": ("s", 64)}
KERNEL_PCS = (0x601BF0C4, 0x601BF0C8)
MAX_EVENTS = 85_000
SD = "8f3436af3c8e8b61270096f4efe4129a27ced2d44f07b3f98fab0e01bab6d0b2"
ORIL = "90d515cfec8b936f1ba9a69dcac462816b880297752a652474d67c4bba39125e"
MANIFEST = "bd3f4e92010450e0c491a6f637e9750ebc886f97702186f53500dec6eaf9e148"
PLUGIN = "e9cddff7f9f5b407a5d4d1b463ff1aea7156681dbc10abe5d822d36132dc4075"
BACKUP = "241c8521035bc9ff1edbe66cf3d42d81879a4bef8ff9e21cbfb84530a1446154"
BASES = (0x11E28C00, 0x11E3E400)
RECORD = [BASES[0], 88000, BASES[1], 88000]
# All non-code QMP reads are fixed RAM0 addresses, independent of guest data.
SAMPLES = {
    (0x0433060C, 12), (0x0435184C, 4), (0x0434C880, 8),
    (0x0434C400, 0x4B4), (0x0434CB50, 0x40), (0x04351898, 0xD0),
    (0x04351E44, 16), (0x04351ECC, 4), (0x041E395C, 12), (0x041E3A7C, 12),
    (0x0434DCE4, 16), (0x04355F20, 20), (0x04393AB8, 16), (0x04393B6C, 16),
    (0x0434CA5C, 4), (0x0434C9A0, 4), (0x0434CC44, 4), (0x0435FE90, 8), (0x0441F928, 1),
    *((base + off, min(4096, 88000 - off)) for base in BASES for off in range(0, 88000, 4096)),
}
# PA ranges, exclusive ends. The extra 16 bytes cover starts before the snapshot.
WATCH = (
    "0x04355f14:0x04355f34", "0x04351e44:0x04351e54", "0x0434dce4:0x0434dcf4",
    "0x04393ab8:0x04393ac8", "0x04393b6c:0x04393b7c", "0x0434c880:0x0434c888",
    "0x0434c898:0x0434c8a0", "0x0434c8b0:0x0434c8b4", "0x0434cb74:0x0434cb78",
    "0x04350ec4:0x04350ec8", "0x04351965:0x04351966",
    # Callback words of the six observed 0x40-byte task slots.
    "0x0431d7ec:0x0431d7f0", "0x0431d82c:0x0431d830", "0x0431d86c:0x0431d870",
    "0x0431d8ac:0x0431d8b0", "0x0431d8ec:0x0431d8f0", "0x0431d92c:0x0431d930",
)
FILE_WATCH = (
    # First and last eight bytes of each Y and C file, plus both owners.
    "0x11e28c00:0x11e28c08", "0x11e34778:0x11e34788", "0x11e3e3b8:0x11e3e3c0",
    "0x11e3e400:0x11e3e408", "0x11e49f78:0x11e49f88", "0x11e53bb8:0x11e53bc0",
    "0x0434c424:0x0434c428", "0x0434c45c:0x0434c460",
)
# The six concrete parameter addresses seen at the staging probes in the
# separate task traces. Only the two ratio words are watched in each.
ORIGIN_WATCH = (
    "0x04340eec:0x04340ef4", "0x04341d94:0x04341d9c", "0x04342c3c:0x04342c44",
    "0x04343ae4:0x04343aec", "0x0434498c:0x04344994", "0x04345834:0x0434583c",
)
# 0x63921f5c returns 0x64351898. 0x63921fbc returns 0x6435416c,
# also seen in r5 at both input loads before enabling that watch.
WINDOWS = {"ram": WATCH, "files": FILE_WATCH, "origin": ORIGIN_WATCH,
           "refresh": ORIGIN_WATCH + ("0x04351f2c:0x04351f34", "0x04354280:0x04354288")}
KEYS = dict(m="m", u="up", d="down", r="right", l="left", c="ret", v="r")
MENU = {
    "hd": "73bab2ded8d9243b106c34550b38785be423d735893594e69c83b16e6eb044ed",
    "4k24": "9024ffbb8775aea84a42fe3a5ba88503dbc8c13052357a577d9ce93eb3a16f9b",
    "4k30": "9ec9527c506a17175bd79e0ebd9f85c1a6ff6f8fabd6240a3797478a0f80bd12",
}
HIGHLIGHT = "310647aff3eaf543acdbf18ffed339d930913179b5ee9cdc4c12f978b7bddce6"
ZOOM_PAGE = {
    1: "3c93cc12f97d12ca7034dde053083f022507e2858e0d04a10ff919ada2c96da2",
    3: "98f4690cdd231f8262dc86bc81b56d48bad5541f5cfb73d6149dde5d26990f9c",
    4: "6d3afa8a5d9f18dd3f77f4c2da9463780aa682a438e7a7c436cf6f558802b1bc",
}
CUSTOM_KEY = {
    5: "984f979727d3ac31b7d72a79b7917eff93136111fc7e867d0abc01ee906ec49e",
    8: "320f651cb0e2ecc0ea7b2d657803190408eca50aa0f3458fe8465eb0ba096731",
    11: "6a879bab7ff448632a7e6ef7227461d3ca123e731d872c2060bd2e6d1532a8ad",
    12: "aba11fa52a06da6601e6e7b4549b8f3ed552648446fffaf771ba60f3cda9ac16",
}
# The same x2.0 step overlay appears on bars or on a black preview.
# Both complete screens are pinned. The reader also checks the ratio in RAM.
ZOOM_2X = (
    "e30136fea26740cc468fdf56b623a89bb02f9d6a240be4ed45f1bbe89e81db95",
    "eda80cbd41e2fff4b8f18db4ed546496446e8d4e08c5d9800964ea5b89910ec9",
)


def menu_checks(mode, zoom):
    """Check stock screens before applying choices, including the Custom Key assignment."""
    at = 10 if mode == "4k30" else 6
    expected = {5: HIGHLIGHT, at: MENU[mode]}
    if zoom != "off":
        expected.update({at + offset: value for offset, value in ZOOM_PAGE.items()})
    if zoom == "sweep":
        expected.update({at + offset: value for offset, value in CUSTOM_KEY.items()})
    checks = {i: (value,) for i, value in expected.items()}
    if zoom == "2x":
        checks[at + 6] = ZOOM_2X
    return checks


def require(ok, why):
    if not ok:
        raise ValueError(why)


def verify(path: Path, expected: str):
    ok = (
        not path.is_symlink()
        and path.is_file()
        and (
            digest(path) == expected
            or sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest() == expected
        )
    )
    require(ok, f"Missing or mismatched {path}. See E3000003, Inputs and setup.")


def sites(profile):
    flag, count = PROFILES[profile]
    table = TABLES.get(profile, SITES)
    verify(table, TABLE_HASHES[table])
    magic, *rows = table.read_text(encoding="ascii").splitlines()
    require(magic == SCHEMA, "Unknown SPICA profile")
    result = {}
    for row in rows:
        key, address, flags = row.split("\t")
        if flag in flags:
            pc = int(address, 16)
            allowed = 0x635C6000 <= pc < 0x63DD6000 or (profile == "files" and pc in KERNEL_PCS)
            require(re.fullmatch(r"[a-zA-Z0-9]+", key) and key not in result and pc not in result.values()
                    and allowed and not pc & 1, f"Bad probe {row}")
            result[key] = pc
    require(len(result) == count, f"Incomplete {profile} profile")
    return result


def sequence(mode, profile, zoom="off"):
    # Both routes first highlight 4K. MENU cancels the highlight in the HD control.
    groups = "m3 urd2 dd1 c2 u1" if profile in WINDOWS else "m2 urd2 dd1 c1 u1"
    groups += " m4" if mode == "hd" else " c4"
    if mode == "4k30":
        groups += " d1 c2 uuu1 c4"
    if zoom == "sweep":
        # Camera 2, Digital Zoom. In P, the stills Custom Key assignment for
        # Center opens Zoom during MOVIE. Each assignment is overlay-local.
        groups += " rrrr2 dc1 dd1 c2 rrr2 c1 r1 c1 llllll0 llllll1 l1 c1 m1 m2"
        return groups.split() + ["v11", "c2", "in", "out", "c1", "v3"]
    if zoom == "2x":
        groups += " rrrr2 dc1 dd1 c2 uc2 uu1 c2"
    else:
        groups += " m4" if profile in WINDOWS else " m3"
    return groups.split() + ["v12", "3", "2", "v3"]


def check_packaged(data, updater):
    require(not (data / "boot-manifest.json").exists(), "Expected an updater build")
    verify(data / "manifest.json", MANIFEST)
    manifest = json.loads((data / "manifest.json").read_text(encoding="utf-8"))
    for root, field in ((data, "outputs"), (updater, "inputs")):
        for record in manifest[field]:
            verify(root / record["path"], record["sha256"])


def ensure_ready(args, tmp):
    """Authenticate the inputs and stage only the packaged logger and optional observer."""
    launcher = require_qemu_run_script()
    require(launcher.is_relative_to(PROJECT_ROOT), 'Set ALPHAPRISM_EMULATORS to this research root')
    verify(launcher, "75bcac5470dc3344acb7b133bb75f3f25e7d74476bb2aea53bb023f0d2fc0446")
    verify(launcher.parent / "tools/rear_panel.py",
           "a78ae667bde200636d9ab270bf02ebb173aa1d01c59f84f19789acae4dab959c")
    verify(launcher.parent / "tools/tcg_trace.c",
           "3798d07451d23dd295f162db94b97f211373290871a92cfaadb2e79543f2cc51")
    abi = check_qemu_abi(args.qemu_dir, "11.1.3")
    require(abi["ok"], f"Build QEMU 11.1.3 under {args.qemu_dir} with {launcher.parent}/setup-qemu.sh")
    check_packaged(args.data_dir, args.updater)
    memory = wbi.PackageMemory((args.updater / "0700_part_image/dev/nflasha5").read_bytes())
    ptr, length, name = struct.unpack("<III", memory.read(wbi.STATE_PHYSICAL, 12))
    require(length == 3772 and memory.read(wbi.cached_physical(name), 20) == b"/setting/ulogio.bin\0",
            "Wrong logging descriptor in WBI")
    logger = tmp / "ulogio.bin"
    logger.write_bytes(memory.read(wbi.cached_physical(ptr), length))
    verify(logger, "a7b1aa1919c3f3273baa1e4a9ece71c620e0d755b9d9c197e49be74c4a790a44")
    plugin = None
    if args.profile != "plain":
        if args.plugin:
            verify(args.plugin, PLUGIN)
            plugin = args.plugin
        else:
            plugin = tcg.build_plugin(tmp / "trace.so", args.qemu_dir)
    sd = tmp / "sd.img"
    flow.create_sdhc_fat32_image(sd, size_gib=4)
    verify(sd, SD)
    return logger, plugin, sd


@cache
def code_samples():
    return frozenset((pc - 0x60000000, 4) for profile in PROFILES for pc in sites(profile).values())


def read_ram(qmp, dest, pa, size):
    """One bounded private RAM sample. All request addresses come from the fixed profile."""
    require((pa, size) in SAMPLES or (pa, size) in code_samples(),
            "Sample outside the verified RAM windows")
    require(not dest.exists(), "Stale QMP sample")
    qmp.command("pmemsave", val=pa, size=size, filename=str(dest))
    raw = dest.read_bytes()
    dest.unlink()
    require(len(raw) == size, "Short QMP sample")
    return raw


def words(b, offset=0, n=1):
    return list(struct.unpack_from(f"<{n}I", b, offset))


def fields(read):
    b = read(0x0434C400, 0x4B4)
    descriptor = read(0x0434CB50, 0x40)
    sub = read(0x04351898, 0xD0)
    primary = words(read(0x04351E44, 16), n=4)
    entries = []
    for off in range(0x88, 0x468, 0xF8):
        name = b[off + 16:off + 112].split(b"\0")[0].decode("ascii", "replace")
        entries.append([name, *words(b, off + 4, 3), *words(b, off + 0xDC, 2)])
    owners = [words(b, off)[0] for off in (0x24, 0x5C)]
    payloads = []
    # Never turn a guest value into a host read address. Both buffers are in RAM0.
    if primary == RECORD and owners == list(BASES):
        for base in BASES:
            h = sha256()
            for off in range(0, 88000, 4096):
                h.update(read(base + off, min(4096, 88000 - off)))
            payloads.append(h.hexdigest())
    return dict(counter=words(read(0x0435184C, 4))[0],
                active=[words(descriptor, o)[0] for o in (0, 12, 0x14, 0x24, 0x3C)],
                fmt=[words(sub, o)[0] for o in (0x28, 0x74, 0xB0)] + [sub[0xCD]],
                geometry=struct.unpack("<2H", read(0x04351ECC, 4)),
                resources=[words(read(a, 12), n=3) for a in (0x041E395C, 0x041E3A7C)],
                owners=owners, entries=entries, primary=primary, payloads=payloads,
                hs=words(read(0x0434DCE4, 16), n=4), vd=words(read(0x04355F20, 20), n=5),
                controls=[words(read(a, 16), n=4) for a in (0x04393AB8, 0x04393B6C)],
                vectors=[words(read(a, 4))[0] for a in (0x0434CA5C, 0x0434C9A0, 0x0434CC44)],
                sizes=struct.unpack("<4H", read(0x0435FE90, 8)), threshold=read(0x0441F928, 1)[0],
                ratios=[words(b, off, 2) for off in (0x468, 0x480, 0x498)], key=words(b, 0x4B0)[0])


@contextmanager
def paused(qmp):
    qmp.command("stop")
    try:
        require(not qmp.command("query-status")["running"], "Guest did not pause")
        yield
        require(not qmp.command("query-status")["running"], "Guest resumed during observation")
    finally:
        qmp.command("cont")


def complete_boundary(tail, profile, mode):
    """Only time the final QMP pause. The Rust reader validates every call."""
    if profile in ("tasks", "origin", "refresh"):
        return tail.rfind(b'"id":"done"') > tail.rfind(b'"id":"job"')
    start = tail.rfind(b'"id":"movie"')
    post = b'"id":"singlepost"' if mode == "hd" else b'"id":"splitpost"'
    if profile == "stripe":
        # APL runs after SPICA returns. Wait for the output descriptor too.
        post = b'"id":"endHd"' if mode == "hd" else b'"id":"end4"'
    end = tail.rfind(post)
    if start < 0 or end <= start:
        return False
    if profile == "stripe":
        # A new job can already own a DMM record before its first movie call.
        lr = b'"lr":"0x6391513f"' if mode == "hd" else b'"lr":"0x63918dd7"'
        if any(b'"id":"share"' in row and lr in row for row in tail[end:].splitlines()):
            return False
    # Stopping after the first stripe's return still cuts a split submission.
    entry = tail[start:tail.find(b"\n", start)]
    return mode == "hd" or b'"r1":"0x1' in entry


def finish_dispatch(qmp, trace, profile="tasks", mode="hd"):
    """Quit paused after a dispatcher or final stripe return."""
    for _ in range(24):
        qmp.command("stop")
        require(not qmp.command("query-status")["running"], "Guest did not pause for shutdown")
        # A v7 instruction hit flushes its whole JSON line. Only use the
        # final markers to time QMP shutdown. The native reader checks all
        # call boundaries in the complete file, including the final one.
        with trace.open("rb") as f:
            f.seek(max(0, trace.stat().st_size - 128 * 1024))
            tail = f.read(128 * 1024)
        if complete_boundary(tail, profile, mode):
            return
        qmp.command("cont")
        time.sleep(0.035)
    raise TimeoutError("No complete return in the shutdown window")


def pace(read, ticks, timeout):
    """Require the requested frame progress before sending the next key."""
    at = words(read(0x0435184C, 4))[0]
    until = time.monotonic() + timeout
    seen = 0
    while time.monotonic() < until:
        time.sleep(0.10)
        current = words(read(0x0435184C, 4))[0]
        seen = (current - at) & 0xFFFFFFFF
        require(seen < 0x80000000, f"Frame counter reversed from {at} to {current}")
        if seen >= ticks:
            return
    raise TimeoutError(f"Only {seen} of {ticks} requested frame intervals within {timeout}s")


def observe(session, args, probes, receipt):
    from PIL import Image

    qmp = session.qmp
    trace = args.out / "trace.jsonl"
    start = time.monotonic()
    screens = menu_checks(args.mode, args.zoom)

    def read(pa, size):
        return read_ram(qmp, session.out_dir / "read.tmp", pa, size)

    def mark():
        return trace.stat().st_size if trace.exists() else 0

    def edge(i, key, down):
        receipt["edges"].append([i, KEYS[key], down, mark(), round(time.monotonic()-start, 4)])
        event = dict(type="key", data=dict(key=dict(type="qcode", data=KEYS[key]), down=down))
        qmp.command("input-send-event", events=[event])

    def zoom_hold(i, inward):
        key = "r" if inward else "l"
        edge(i, key, True)
        try:
            # Only the release time depends on this read. No guest value is supplied.
            until = time.monotonic() + (75 if args.profile in WINDOWS else 18)
            while time.monotonic() < until:
                time.sleep(0.10)
                n, d = words(read(0x0434C880, 8), n=2)
                if d == 16 and (n >= 26 if inward else 16 <= n <= 22):
                    return
            raise TimeoutError("Zoom did not reach the requested side of the threshold")
        finally:
            edge(i, key, False)

    def sample(index, group):
        expected = screens.get(index)
        if expected:
            # A menu can still be repainting. Wait only for this exact
            # screen. Never compensate for a different page with more keys.
            for _ in range(10):
                check, _ = session.screendump("settling")
                matched = digest(check) in expected
                check.unlink()
                if matched:
                    break
                time.sleep(0.35 if args.profile not in WINDOWS else 0.8)
        with paused(qmp):
            frame = fields(read)
            ppm, nonblack = session.screendump(f"{index:02d}")
            with Image.open(ppm) as image:
                image.save(args.out / f"{index:02d}.png")
            frame.update(keys=group, trace_bytes=mark(), nonblack=nonblack, ppm=digest(ppm))
            ppm.unlink()
            receipt["samples"].append(frame)
            print(index, group, frame["geometry"], frame["trace_bytes"], frame["ppm"], flush=True)
            require(not expected or frame["ppm"] in expected,
                    f"Unexpected menu screen at {index:02d}.png before the next key group")

    for _ in range(185):
        time.sleep(2)
        session._assert_alive("startup")
        if words(read(0x0433060C, 12), n=3) == [0x63E80F18, 43, 42]:
            time.sleep(5)
            if words(read(0x0433060C, 12), n=3) == [0x63E80F18, 43, 42]:
                break
    else:
        raise TimeoutError("Boot did not reach step 42 within the observation window")

    image = (args.data_dir / "av-cam.bin").read_bytes()
    kernel = (args.data_dir / "nflasha3-Image").read_bytes() if args.profile == "files" else b""
    with paused(qmp):
        for pc in probes.values():
            source, base = (kernel, 0x60108000) if pc in KERNEL_PCS else (image, 0x635C6000)
            off = pc - base
            require(read(pc - 0x60000000, 4) == source[off:off+4], f"Wrong code at {pc:#x}")
    memory = args.profile in WINDOWS
    require(session.insert_sd(settle_s=0, wait_mount_s=70), "No virtual SD mount witness")
    receipt["repair"] = session.wait_model_repair(timeout_s=220, step_s=2.5 if memory else 1.5)
    time.sleep(8)
    if memory:
        pace(read, 46, 45)
    sample(0, "ready")
    groups = sequence(args.mode, args.profile, args.zoom)
    movie_start = groups.index("v11" if args.zoom == "sweep" else "v12")
    for i, group in enumerate(groups, 1):
        selected = 10 if args.mode == "4k30" else 6
        navigating = ((args.zoom == "sweep" or (memory and args.zoom == "2x"))
                      and 1 < i < movie_start and i not in (selected, selected + 1))
        if group in ("in", "out"):
            zoom_hold(i, group == "in")
            time.sleep(1.40)
            sample(i, group)
            continue
        keys, extra = re.fullmatch(r"([mudrlcv]*)(\d+)", group).groups()
        for key in keys:
            for down in (True, False):
                edge(i, key, down)
                if memory:
                    pace(read, 5 if down else (7 if navigating else 13), 15)
                else:
                    time.sleep(0.42 if down else (0.65 if navigating else 1.10))
        # Bound pre-REC traffic from the longer Custom Key menu traversal.
        delay = int(extra) * (0.35 if navigating else 1)
        if memory:
            pace(read, min(110, delay * 9), 75)
        else:
            time.sleep(delay)
        sample(i, group)
    if args.profile not in ("plain", "files"):
        finish_dispatch(qmp, trace, args.profile, args.mode)


def limit(*_):
    raise TimeoutError("WBI wall limit reached")


def capture(args):
    for p in (args.out, args.updater, args.data_dir, args.qemu_dir, args.plugin):
        if p:
            require(re.fullmatch(r"[/a-zA-Z0-9._+-]+", str(p)), f"Unsafe path for launcher: {p}")
    require(args.out.is_relative_to((PROJECT_ROOT / "artifacts/analysis").resolve()),
            "Use a fresh directory under artifacts/analysis")
    args.out.mkdir(mode=0o700, parents=True, exist_ok=False)
    probes = sites(args.profile)
    trace = args.out / "trace.jsonl"
    receipt = dict(schema=SCHEMA, profile=args.profile, mode=args.mode, zoom=args.zoom, manifest=MANIFEST,
                   sites=digest(TABLES.get(args.profile, SITES)),
                   oril=ORIL, sd=SD, samples=[], edges=[])
    sabin = args.updater / "0700_part_image/dev/nflasha15_unpacked/sabin"
    receipt["tables"] = {}
    for kind in ("mov", "mov_4k"):
        hashes = []
        for step in (1, 2):
            pair = sha256()
            for plane, length in (("y", 48000), ("c", 40000)):
                p = sabin / f"spica_musashi_{kind}_{plane}_tap_step{step}.bin"
                require(p.is_file() and p.stat().st_size == length,
                        f"Expected {length} bytes at {p}. Extract the v2.00 updater as in E3000003.")
                pair.update(p.read_bytes())
            hashes.append(pair.hexdigest())
        receipt["tables"][kind] = hashes
    with tempfile.TemporaryDirectory(dir=args.out) as temp:
        tmp = Path(temp)
        logger, plugin, sd = ensure_ready(args, tmp)
        receipt["qemu"] = {name: digest(args.qemu_dir / "build" / name)
                           for name in ("qemu-system-arm", "qemu-img", "qemu-io")}
        extra = " -net none -global cxd90045-campig.iif1-model=on"
        if plugin:
            receipt["plugin"] = digest(plugin)
            extra += " -plugin " + tcg.format_plugin_arg(
                plugin, out_jsonl=trace, ring=0, max_events=MAX_EVENTS,
                probes=[f"{label}:{pc:#x}" for label, pc in probes.items()],
                mem_ranges=WINDOWS.get(args.profile, ()))
        build = flow.build_wbi_env

        def profile(**kw):
            env = build(**kw)
            env["QEMU_EXTRA"] += extra
            return env

        clean = {k: os.environ[k] for k in ("PATH", "HOME") if k in os.environ}
        clean.update(A6400_QEMU_DIR=str(args.qemu_dir), ALPHAPRISM_EMULATORS=str(PROJECT_ROOT),
                     LC_ALL="C", TMPDIR="/tmp", PYTHONDONTWRITEBYTECODE="1")
        session = flow.WbiQemuSession(tmp, sd, SD, logger, data_dir=args.data_dir)
        with patch.dict(os.environ, clean, clear=True), patch.object(flow, "build_wbi_env", profile):
            with session:
                verify(tmp / "qemu-run/av-cam.bin", ORIL)
                verify(tmp / "qemu-run/Backup.bin", BACKUP)
                observe(session, args, probes, receipt)
        require(session.proc.returncode == 0, f"Unexpected QEMU exit {session.proc.returncode}")
        verify(tmp / "qemu-run/av-cam.bin", ORIL)
    check_packaged(args.data_dir, args.updater)
    if probes:
        with trace.open("rb") as f:
            receipt["events"] = sum(1 for _ in f)
        require(0 < receipt["events"] < MAX_EVENTS, "Empty or capped trace")
        receipt["trace_sha256"] = digest(trace)
    with (args.out / "capture.json").open("x", encoding="utf-8") as f:
        json.dump(receipt, f, indent=2)
        f.write("\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("updater", "data-dir", "qemu-dir", "out", "plugin"):
        parser.add_argument("--" + name, type=lambda s: Path(s).resolve(), required=name != "plugin")
    parser.add_argument("--mode", choices=MENU, required=True)
    parser.add_argument("--profile", choices=PROFILES, required=True)
    parser.add_argument("--zoom", choices=("off", "2x", "sweep"), default="off")
    args = parser.parse_args(argv)
    if not hasattr(signal, "SIGALRM"):
        parser.error("Use a POSIX host with QEMU plugin support")
    import fcntl
    work = PROJECT_ROOT / "artifacts/analysis"
    work.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (work / ".spica-wbi.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            parser.error("Another SPICA capture is running in this checkout. Finish it before starting a new run.")
        previous = {}
        mask = os.umask(0o077)
        try:
            for sig in (signal.SIGALRM, signal.SIGTERM, signal.SIGINT):
                previous[sig] = signal.signal(sig, limit)
            signal.alarm(960 if args.profile in WINDOWS else 370)
            capture(args)
        finally:
            signal.alarm(0)
            for sig, handler in previous.items():
                signal.signal(sig, handler)
            os.umask(mask)


if __name__ == "__main__":
    main()
