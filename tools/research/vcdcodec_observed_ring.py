"""Replay P75 result publication and return with the ILCE-6400 v2.00 IMG1 routines.

Python joins the existing Unicorn RTOS harness to authenticated QEMU and ARM
observations. The model supplies the payloads. The original guest supplies the
acknowledgements. No successful INIT or native encoding is synthesized.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

import unicorn as uc

from tools.research import cxd_mips32_isa as cxd
from tools.research import vcdcodec_activation as va
from tools.research import vcdcodec_input_path as ip
from tools.research import vcdcodec_picture_opa as opa
from tools.research import vcdcodec_result_ring as ring
from tools.research.vcdcodec_input_path import Mismatch, check, word
from tools.research.vcdcodec_picture_opa import require

# Capture and ARM input digests independently established in E1300033.
ARCHIVES = {
    "m78-hd-base": (
        0,
        120,
        False,
        False,
        "25b8305ff03c8fe0cb930c9f1c5840e1fb7017499ef0b720e8e3cfa4292ad629",
        "564286fd53cc5e82e9d1b5e645f6132fa4cba74d37e79a50f99d71846fc4710e",
    ),
    "m78b-hd-boot": (
        0,
        120,
        True,
        False,
        "f748de5524df3cbc0f343681759263e25ed383d4a5764979a41b00a509f5b931",
        "564286fd53cc5e82e9d1b5e645f6132fa4cba74d37e79a50f99d71846fc4710e",
    ),
    "m78-hd-batch": (
        0,
        120,
        False,
        True,
        "2fbf0b877d4aed7fcda2e968800915b56548c72fa28015c9d0e59102e0b25e5a",
        "564286fd53cc5e82e9d1b5e645f6132fa4cba74d37e79a50f99d71846fc4710e",
    ),
    "m78-hd": (
        0,
        120,
        True,
        True,
        "4cedd03030952b37c039f92b08760fabe365c5e050eb5e2f6b4cb54f43f701e9",
        "564286fd53cc5e82e9d1b5e645f6132fa4cba74d37e79a50f99d71846fc4710e",
    ),
    "m76-hd-off": (
        1,
        150,
        True,
        True,
        "6cbe227157dd40d737c8b7afff448687fa5afb51985f032d4a108738ef88e522",
        "04f526eb0fb8bef46651b4be0d9b2871fa0b856f8eaa5630b38ae639e3f61d45",
    ),
    "m76-30": (
        0,
        90,
        True,
        True,
        "3b743439fc9003d97e866b19e782ce5ac3fabee4482a15f57d64aa86da2ef6ed",
        "478ac6f8a63caaa49e993412f9ac76d46d41fe14905556fe468557be153a2a27",
    ),
    "m76-30-off": (
        1,
        75,
        True,
        True,
        "eb850ae3fa8922b70eac7d06b40ef704df74535b8dbd1f9fd0c33c24b99841be",
        "7240c142b619bb2c82bc83a46bf876f8eef57831c78c718ca688522c2e50e61a",
    ),
    "m79-60": (
        0,
        60,
        True,
        True,
        "1d6448bf6d050b866696d095ede85e1181c84471fdb7fdd2e25775d6e98dcae3",
        "6d5fa8a42b801c0e85878618c92cefde697bc1bc82e643dc9ab5afb4d68f7215",
    ),
    "m79-100": (
        0,
        60,
        True,
        True,
        "47ab363dafb21d129f1284500148a929b4f1b3a91d5eeb3179cbb2f391271dcb",
        "6d5fa8a42b801c0e85878618c92cefde697bc1bc82e643dc9ab5afb4d68f7215",
    ),
}
ADDRESSES = {
    "bases": 0x639D35EC,
    "header": 0x63D5A828,
    "init_packet": 0x639D2608,
    "create_packet": 0x639D26C0,
    "start_packet": 0x639D2D42,
    "raw": 0x639D2932,
    "loaded": 0x639BAC22,
    "zero_ack": 0x639D3974,
    "one_ack": 0x639D3982,
}
LOG = b"cxd90045.imola: "
POST = re.compile(rb"res_done core=([01]) idx=(\d+) type=0x([0-9a-f]{2}) slot=0x([0-9a-f]{8})")
REPLY = re.compile(rb"result ack core=([01]) last=(\d+)")


def pinned(path, expected, limit):
    require(
        path.is_file() and not path.is_symlink(),
        f"Restore the original E1300033 archive under --captures. Missing file {path}",
    )
    require(0 < path.stat().st_size <= limit, "unexpected input length")
    with path.open("rb") as f:
        data = f.read(limit + 1)
    check(f"{path.name} SHA-256", hashlib.sha256(data).hexdigest(), expected)
    return data


@dataclass(frozen=True)
class Recording:
    clip: opa.Clip
    packets: tuple[bytes, ...]
    order: tuple[bool, ...]
    notices: tuple[tuple[int, int], ...]
    returns: tuple[tuple[int, int], ...]
    terminal: bytes


def schedule(log, header, packets, returns, batch):
    """True is a publication. Individual-policy traces have one ARM return per record."""
    order = []
    positions = [0, 0]
    posted = consumed = 0
    for line in log.splitlines():
        if not line.startswith(LOG):
            continue
        row = line[len(LOG) :]
        if row.startswith(b"res_done"):
            m = POST.fullmatch(row)
            require(m is not None and posted < len(packets), "unexpected publication")
            group, slot = map(int, (m[1], m[2]))
            packet = packets[posted]
            check("next position in group", slot, positions[group] % ring.CAPACITY)
            positions[group] += 1
            check("modeled record", (group, int(m[3], 16)), (packet[0], packet[2]))
            check("published address", int(m[4], 16), word(header, 28 + 8 * group) + 64 * slot)
            posted += 1
            order.append(True)
            if batch:
                continue
            pair = group, slot
        elif row.startswith(b"result ack"):
            m = REPLY.fullmatch(row)
            require(batch and m is not None, "unexpected batched return")
            pair = int(m[1]), int(m[2])
        else:
            continue
        require(consumed < len(returns) and consumed < posted, "return without a publication")
        require(pair[1] < ring.CAPACITY, "out-of-range return index")
        check("return log", returns[consumed], (pair[0], opa.DOOR | pair[1]))
        consumed += 1
        order.append(False)
    check("event totals", (posted, consumed), (len(packets), len(returns)))
    return tuple(order)


def load(folder: Path, identity):
    group, n, boot, batch, manifest_sha, raw_sha = identity
    doc = json.loads(pinned(folder / "capture.json", manifest_sha, 1 << 20))
    check(
        "P75 identity",
        (
            doc["args"]["profile"],
            doc["exit"],
            doc["cold_channel"],
            doc["boot_mailbox"],
            doc["result_batching"],
        ),
        ("p75", 0, not group, boot, batch),
    )

    def sample(tag, address):
        (cut,) = (s for s in doc["samples"] if s["tag"] == tag)
        return pinned(folder / f"{tag}-{address:x}.bin", cut["hashes"][hex(address)], 524288)

    def log(name, limit):
        return pinned(folder / name, doc["logs"][name], limit)

    active = sample("c1record", 0x81D80000)
    terminal = sample("c1after", 0x81D80000)
    header = active[192:256]
    check(
        "table",
        (len(active), len(terminal), terminal[192:256], word(header, 20)),
        (0xD000, 0xD000, header, 0x01004004),
    )
    for i in range(4):
        check(
            "group slots",
            struct.unpack_from("<II", header, 24 + 8 * i),
            (0x81D80100 + i * 0x4040, 0x81D80140 + i * 0x4040),
        )
    bank = opa.POOL - (1 - group) * 0x80000
    pool = sample("c1record", bank)
    check("pool length", len(pool), 0x80000)
    packets = []
    returns = []
    notices = []
    commands = {}
    hits = Counter()
    reads = [0, 0]
    for line in log("tcg.jsonl", 96 << 20).splitlines():
        row = json.loads(line)
        name = row["id"]
        if name not in ADDRESSES:
            continue
        hits[name] += 1
        check(
            "probe", (row["type"], int(row["va"], 16), row["hit"]), ("probe_hit", ADDRESSES[name], hits[name])
        )
        if name == "bases":
            check(
                "boot arguments",
                tuple(opa.reg(row, k) for k in (0, 1, 2, 6)),
                (0x81000000, 0x81D80000, 0x68, 256),
            )
        elif name == "loaded":
            notices.append((opa.reg(row, 4), opa.reg(row, 0)))
        elif name.endswith("_ack"):
            check("acknowledgement block", opa.reg(row, 3), 0xF4004000)
            returns.append((int(name == "one_ack"), opa.reg(row, 1)))
        elif name == "raw":
            packet = opa.block(row, 64, opa.reg(row, 0))
            require(packet[0] in (0, 1), "result belongs to a different group")
            expected = word(header, 28 + 8 * packet[0]) + 64 * (reads[packet[0]] % ring.CAPACITY)
            check("ARM uncached input", opa.reg(row, 0), expected + opa.ALIAS)
            reads[packet[0]] += 1
            packets.append(packet)
        elif name == "header":
            require(opa.block(row, 64, opa.HEADER + opa.ALIAS) == header, "changed header")
        else:
            lane = group if name == "start_packet" else 0
            address = word(header, 24 + 8 * lane) + opa.ALIAS
            check("sender slot", opa.reg(row, 1), address)
            commands[name] = opa.block(row, 64, address)
    check(
        "initial posts",
        tuple(hits[k] for k in ("bases", "init_packet", "create_packet", "start_packet", "header")),
        (1, 1, 1, 1, 2 * n + 2),
    )
    check("ARM input stream", ring.digest(packets), raw_sha)
    check(
        "types",
        [(x[0], x[2]) for x in packets],
        [(0, 14), (group, 0)] + [(group, k) for _ in range(n) for k in (1, 2)] + [(group, 3)],
    )
    check("boot observation", notices[0], (255, ring.BOOT) if boot else (0, opa.DOOR))
    check("notification count", (len(notices) - 1, len(returns)), (len(packets) - int(batch),) * 2)
    clip = opa.Clip(
        0x81000000,
        header,
        commands["init_packet"],
        commands["create_packet"],
        commands["start_packet"],
        pool,
        (),
    )
    check("START table", (clip.start[0], word(clip.start, 12)), (group, bank))
    order = schedule(log("unimp.log", 128 << 20), header, packets, returns, batch)
    return Recording(clip, tuple(packets), order, tuple(notices[1:]), tuple(returns), terminal)


def ensure_ready(vcd, captures):
    if not vcd.is_file():
        raise Mismatch(
            "Missing VCD. Run python -m tools.research.unpack_firmware firmware/ILCE6400V200.exe "
            "and supply --vcd from the resulting dev/nflasha15_unpacked/codec directory."
        )
    raw = ip._pinned(vcd, 5_445_340, ip.VCD_SHA256)
    return raw, {name: load(captures / name, identity) for name, identity in ARCHIVES.items()}


def descriptors(writer, produced, read):
    for group in range(4):
        actual = struct.unpack("<5I", writer.read(writer.bank + 28 + 20 * group, 20))
        check(
            "both result cursors", actual, ring.descriptor(writer.starts[group], produced[group], read[group])
        )


def replay(writer, capture, startup, origin):
    """Call the stock writer on observed bytes. No result or endpoint is written in the service by Python."""
    mask = 0x5A5A8000 if origin == capture.clip.base else 0xA5A54000
    writer.begin(capture.clip, startup, origin, mask)
    produced, read = [0] * 4, [0] * 4
    states = [0] * 4
    signals = []
    payloads = []
    transitions = Counter()
    outstanding = {}
    ack_number = 0
    peak = 0
    for post in capture.order:
        if post:
            # One ordinary function input outside the program, ring and RTOS objects.
            record = capture.packets[len(payloads)]
            g = ring.group_id(record[0])
            serial = produced[g]
            previous = states[g]
            writer.put(ip.PICTURE, record)
            writer.call(
                0x800E0F44,
                writer.bank,
                ip.PICTURE,
                via=(0x800E0FEC, 0x80119908, 0x800E1018, 0x800E1038),
                expected_io=[] if previous else [ring.notice_io(g, serial)],
            )
            states[g] = 2 if previous else 1
            require(writer.read(ip.PICTURE, 64) == record, "writer changed its argument")
            payload = writer.read(writer.starts[g] + 64 * (serial % 256), 64)
            require(payload == record, "writer output differs from input")
            payloads.append(payload)
            produced[g] += 1
            peak = max(peak, produced[g] - read[g])
        else:
            g, ack = capture.returns[ack_number]
            ack_number += 1
            previous = states[g]
            require(g in outstanding and previous in (1, 2), "unexpected return")
            endpoint = outstanding.pop(g)
            check("returned index", ack, opa.DOOR | (endpoint % 256))
            writer.mailbox_irq(4 + g, ack)
            read[g] = endpoint + 1
            more = read[g] < produced[g]
            check("pending follow-up", previous == 2, more)
            writer.call(
                0x800DAB90,
                writer.manager - 4,
                end=opa.RELEASED,
                via=(0x800DB540, 0x800E12D8, 0x800E1404 if more else 0x800E1414, 0x8011B9E4),
                expected_io=[ring.notice_io(g, produced[g] - 1)] if more else [],
            )
            states[g] = int(more)
        if writer.io:
            (event,) = writer.io
            signal = (g, writer.u32(event[1]))
            check("native output and ARM load", signal, capture.notices[len(signals)])
            require(g not in outstanding, "overwrote a notification")
            outstanding[g] = produced[g] - 1
            signals.append(signal)
        transitions[f"{previous}->{states[g]}"] += 1
        check("state of every group", struct.unpack("<4I", writer.read(writer.bank, 16)), tuple(states))
        descriptors(writer, produced, read)
        check(
            "unavailable encoder path",
            (writer.u32(writer.manager), writer.count(3), writer.count(6), writer.count(7), writer.count(21)),
            (1, 0, 0, 1, 1),
        )
    check(
        "all returns", (read, states, outstanding, ack_number), (produced, [0] * 4, {}, len(capture.returns))
    )
    check("complete notices", tuple(signals), capture.notices)
    require(tuple(payloads) == capture.packets, "incomplete publication")
    retained = []
    for group, count in enumerate(produced):
        if not count:
            continue
        size = 64 * min(count, 256)
        offset = word(capture.clip.header, 28 + 8 * group) - 0x81D80000
        last = writer.read(writer.starts[group], size)
        require(
            last == capture.terminal[offset : offset + size], "final generation and paused ARM memory differ"
        )
        retained.append(last)
    require(writer.read(cxd.IMAGE_BASE, 0x19DD00) == writer.raw[:0x19DD00], "IMG1 code and tables")
    return {
        "posted": produced,
        "transitions": dict(transitions),
        "max_unread": peak,
        "records": len(payloads),
        "notifications": len(signals),
        "returns": ack_number,
        "retained": sum(map(len, retained)) // 64,
        "terminal_sha256": ring.digest(retained),
        "writer_sha256": ring.digest(payloads),
        "signals_sha256": ring.digest(va.pack(*p) for p in signals),
        "returns_sha256": ring.digest(va.pack(*p) for p in capture.returns),
    }


def verify(raw, captures, reverse=False):
    writer = ring.ResultWriter(raw)
    startup = va.Mbp(raw).startup()
    receipts = {}
    order = reversed(captures) if reverse else captures
    for name in order:
        run = captures[name]
        outputs = [replay(writer, run, startup, origin) for origin in (run.clip.base, cxd.IMAGE_BASE)]
        check("conditional bus origins", *outputs)
        receipts[name] = outputs[0]
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vcd", type=Path, default=opa.VCD, help="stock ILCE-6400 v2.00 vcd_firmware.bin")
    parser.add_argument(
        "--captures", type=Path, required=True, help="parent of the nine archived P75 directories"
    )
    parser.add_argument("--reverse", action="store_true", help="visit the same recordings in reverse order")
    args = parser.parse_args()
    try:
        raw, captures = ensure_ready(args.vcd, args.captures)
        reports = verify(raw, captures, args.reverse)
    except (OSError, ValueError, TypeError, KeyError, IndexError, struct.error, uc.UcError) as error:
        parser.error(str(error))
    print(
        json.dumps(
            {
                "captures": reports,
                "vcd_sha256": ip.VCD_SHA256,
                "scope": "Captured HLE payloads at the independent MIPS result writer. INIT remains pending.",
            },
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
