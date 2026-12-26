"""Read-only checks of the E1600003 private QEMU observations.

Set PRISM_SUMMAP_RUNS to the directory containing s2, m1, f1 and c1.
The profile check needs no images, private files, compiler or emulator.
"""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import struct
import unittest

from tests import idt_summap_fragments as fragments
from tests.idt_summap_fragments import PINS

RUNS = os.environ.get("PRISM_SUMMAP_RUNS")
SUM = 0x1679A390
RAW = (0xFE413E80, 0xFE442E80)
SHAPES = {1: (352, 240, 44, 30), 2: (384, 208, 48, 26)}


class Profiles(unittest.TestCase):
    def test_instruction_sites_and_watched_ranges(self):
        for name in ("s2", "m1", "f1"):
            spec = PINS["runs"][name]
            pc = [PINS["pc"][key] for key in spec["sites"]]
            self.assertEqual(len(pc), 64)
            self.assertEqual(len(set(pc)), 64)
            self.assertTrue(all(0x635C7000 <= p < 0x63DD6000 and p % 2 == 0 for p in pc))
            tsv = "".join(f"{key}\t{PINS['pc'][key]:08x}\n" for key in spec["sites"])
            self.assertEqual(hashlib.sha256(tsv.encode()).hexdigest(), spec["profile"])
        ranges = [tuple(int(v, 0) for v in x.split(":")) for x in PINS["runs"]["m1"]["mem"]]
        self.assertEqual(ranges, [(SUM - 16, SUM + 0xB48)] + [
            (a, a + 4) for a in (0x1679DED8, 0x1679E058, 0x1679E108, 0x1679E188, 0x167A1D90)
        ])


@unittest.skipUnless(RUNS, "set PRISM_SUMMAP_RUNS to check private captures")
class Captures(unittest.TestCase):
    def pinned(self, path, digest):
        data = path.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), digest, path.name)
        return data

    def samples(self, run):
        path = Path(RUNS) / run
        jobs, geometry = [], {}
        spec = PINS["runs"][run]
        capture = json.loads(self.pinned(path / "receipt.json", spec["capture"]))
        launch = json.loads(self.pinned(path / "env.json", spec["launch"]))
        self.assertEqual(capture["qemu"], PINS["inputs"]["qemu-system-arm"])
        self.assertEqual(capture["manifest"], PINS["inputs"]["manifest"])
        self.assertEqual(capture["boot"]["sequencer"]["step"], 42)
        self.assertEqual(launch["STILL_CAPTURE"], "1")
        self.assertEqual(launch["SD_SHA256"], PINS["inputs"]["card"])
        self.assertEqual(launch["SUBMICRO_FRAMES_SHA"], PINS["boot"]["submicro-frames-powered.bin"])
        self.assertEqual(launch["LIVEVIEW_SOURCE"], "bars")
        self.assertIn("-net none", launch["QEMU_EXTRA"])
        self.assertEqual("-plugin " in launch["QEMU_EXTRA"], run != "c1")
        if run != "c1":
            self.assertEqual(capture["profile"], spec["profile"])
            self.assertEqual(capture["observer"], PINS["inputs"]["plugin"])
            args = launch["QEMU_EXTRA"].split(" -plugin ")[1].split(",")[2:]
            sites = [f"probe={k}:{PINS['pc'][k]:#x}" for k in spec["sites"]]
            watches = ["mem=" + interval for interval in spec.get("mem", [])]
            self.assertEqual(args, ["ring=0", f"max_events={spec['max_events']}", *sites, *watches])
        else:
            self.assertFalse((path / "tcg.jsonl").exists())
        self.assertEqual(capture.get("trace"), spec.get("trace"))
        if run != "m1":
            regions = [s.strip() for s in capture["memory_regions"]]
            if run == "f1":
                self.assertEqual(regions.pop(1),
                                 "00000000f3020500-00000000f3020fff (prio -200, i/o): cxd90045.fopd")
            self.assertEqual(regions, [
                "00000000f3020000-00000000f30204ff (prio -300, i/o): cxd90045.aif",
                "00000000f3030000-00000000f303ffff (prio -450, i/o): cxd90045.rcraw-idt-active",
                "00000000fe100000-00000000fe7fffff (prio 0, ram): sony_a6400.esram",
            ])
        self.assertEqual([x["cut"] for x in capture["samples"]], spec.get("cuts", [None] * 5))
        roles = ["booted", "preview", "previewB", "movie", "movieB"]
        self.assertEqual([x["tag"] for x in capture["samples"]], roles)
        for sample in capture["samples"]:
            tag = sample["tag"]
            chunks = {key: self.pinned(path / f"{tag}-{key}.bin", digest)
                      for key, digest in sample["pins"].items()}
            if tag == "booted":
                self.assertEqual(len(chunks["code"]), 0x810000)
                self.assertEqual(hashlib.sha256(chunks["code"][0x1000:]).hexdigest(),
                                 PINS["inputs"]["avcam_code_1000_810000"])
            mode = 2 if tag.startswith("movie") else 1
            w, h, cols, rows = SHAPES[mode]
            shape = cols | (rows << 16)
            ctx, buf = chunks["ctx"], chunks["buf"]
            h_in, y, nx, ny = ((570, 2, 5, 2) if tag == "booted" else
                               (800, 2, 5, 3) if mode == 1 else (1122, 6, 4, 4))
            self.assertEqual(chunks["sw"][0x9E1], 1)
            for base in (0x152C, 0x18D0, 0x16F4):
                self.assertEqual(ctx[base + 0xA:base + 0xD], b"\x01\x01\x01")
                self.assertEqual(struct.unpack_from("<I4H", ctx, base + 0x64), (0, 1996, h_in, 4, y))
                self.assertEqual(struct.unpack_from("<I", ctx, base + 0xB0), (2 - mode,))
            self.assertEqual(struct.unpack_from("<I", ctx, 0x1438 + 0x50), (7,))
            self.assertEqual(struct.unpack_from("<HHBBHH", chunks["src"], 0x62C),
                             (w, h, nx, ny, nx * ny, 2))
            self.assertEqual(hashlib.sha256(chunks["idx"][0xD34:0xD60]).hexdigest(),
                             PINS["geometry"][str(h_in)])
            geometry[h_in] = chunks["idx"][0xD34:0xD60]
            self.assertEqual(struct.unpack_from("<3I", ctx, 0x16D0), (0x20600, 0x16796000, 0x25800))
            self.assertEqual(struct.unpack_from("<3I", ctx, 0x1028), (0x80020500, RAW[0], 0x5E000))
            self.assertEqual(struct.unpack_from("<II", chunks["idx"], 0xE7C), (0x7679E100, 0x7679E180))
            self.assertIn((chunks["idx"][0xE84], chunks["idx"][0xEA4]), ((1, 0), (0, 1)))
            self.assertIn((chunks["sw"][0x9EF], chunks["sw"][0x9F4], ctx[0x4EC]),
                          ((1, 0, 0), (0, 1, 1)))
            for off in (0x19B4, 0x19E4, 0x1B58):
                self.assertEqual(struct.unpack_from("<3I", ctx, off), (SUM, shape, shape))
            self.assertEqual(struct.unpack_from("<3I", chunks["g"], 0x54), (SUM, 0x1E002C, 0x1E002C))
            self.assertEqual(struct.unpack_from("<5I", chunks["map"]),
                             (shape, shape, 0x16796000, 0x16798D08, SUM))
            self.assertEqual(buf[0x4390:0x4ED8], bytes(0xB48))
            self.assertEqual(buf[0x5000:0x5B40], b"\x80\x00" * (48 * 30))
            for off in (0x7D80, 0x7F00):
                jobs.append((0x16796000 + off, buf[off:off + 0x16C]))
                self.assertIn(struct.unpack_from("<I", buf, off + 0x120)[0], RAW)
                self.assertEqual(struct.unpack_from("<IHH", buf, off + 0x124), (w, w, h))
                self.assertEqual(struct.unpack_from("<H", buf, off + 0x12E), (mode,))
                self.assertEqual(buf[off + 0x13C:off + 0x13E], bytes([cols, rows]))
                self.assertEqual(struct.unpack_from("<I", buf, off + 0x14C), (0x1679B000,))
                self.assertEqual(struct.unpack_from("<5I", buf, off + 0x150),
                                 (0x16796000, 0x16798D08, SUM, 0x1679AED8, 0x1679AF28))
                self.assertEqual(struct.unpack_from("<I", buf, off + 0x164)[0], 0)
            for off in (0x8100, 0x8180):
                self.assertEqual(struct.unpack_from("<4I", buf, off), (mode, 0x16796000, SUM, 0x16798D08))
            if run != "m1":
                self.assertEqual(chunks["mini"], bytes(0x5E000))
        return jobs, geometry

    @unittest.skipUnless(os.environ.get("PRISM_SUMMAP_UPDATER"), "also set PRISM_SUMMAP_UPDATER")
    def test_controller_slices_on_sampled_cpu_uploads(self):
        image, _ = fragments.read_controller(Path(os.environ["PRISM_SUMMAP_UPDATER"]))
        for run in PINS["runs"]:
            jobs, _ = self.samples(run)
            self.assertEqual(len(jobs), 10)
            for bank, record in jobs:
                check = fragments.Slice(image, 0x9750, 0xAE10)
                self.assertEqual(fragments.check_fields(check, record), 0)
                p = fragments.Slice(image, 0x9750, 0xAE10)
                fragments.import_job(p, bank)
                fragments.bind(p, record)
                self.assertEqual(p.get(0x49E7C), struct.unpack_from("<I", record, 0x120)[0])
                w, h = record[0x13C:0x13E]
                fragments.row(p, h, 0)
                last = p.get(0x49E9C) + (p.get(0xF7E0) - 0x4A000000)
                self.assertEqual(last + 2 * w, SUM + 2 * w * h)

    def events(self, run):
        spec = PINS["runs"][run]
        raw = self.pinned(Path(RUNS) / run / "tcg.jsonl", spec["trace"])
        self.assertTrue(raw.endswith(b"\n"))
        for cut in spec["cuts"]:
            self.assertEqual(raw[cut - 1:cut], b"\n")
        hits, memory, events = Counter(), Counter(), []
        registers = [f"r{i}" for i in range(13)] + ["sp", "lr"]
        for line in raw.splitlines():
            item = json.loads(line)
            if item["type"] == "mem":
                pa = int(item["pa"], 0)
                self.assertEqual((item["dev"], int(item["va"], 0)), ("RAM", pa + 0x60000000))
                memory[item["rw"], item["size"], int(item["pc"], 0), pa, int(item["val"], 0)] += item["repeat"]
                continue
            key = item["id"]
            self.assertIn(key, spec["sites"])
            hits[key] += 1
            self.assertEqual((item["type"], item["hit"], int(item["va"], 0)),
                             ("probe_hit", hits[key], PINS["pc"][key]))
            r = [int(item["regs"][name], 0) for name in registers]
            if key == "reg":
                self.assertEqual(r[3], 0xF3031000)
                key = f"reg{r[0]:x}"
            if key in ("sz", "pa", "ctl") and r[5] != 0xF3020280:
                continue
            if key in ("enable", "skip", "lines") and r[2] != 0xF3020280:
                continue
            if key in ("r10", "r20") and r[0] != 0xF3020D00:
                continue
            if key in ("r40", "r44", "r48", "r50", "r54", "r58", "r5c",
                       "r60", "r64", "r68", "r6c", "r70") and r[0] != 0xF3020D40:
                continue
            events.append((key, r))
        self.assertLess(hits.total() + memory.total(), spec["max_events"])
        self.assertEqual(hits["load"], 1)
        for key in ("alloc", "grant", "base", "layout"):
            self.assertEqual(hits[key], 2)
        if run != "f1":
            self.assertEqual((hits["mapreg"], hits["mapcell"], hits["send2"]), (2, 2, 0))
        if run == "m1":
            self.assertEqual(hits["send3"] + hits["send4"], 0)
            for key in ("ccreg", "ecreg", "xcheck", "ycheck"):
                self.assertEqual(hits[key], hits["send1"])
        else:
            self.assertEqual((hits["rawAlloc"], hits["rawBase"], hits["rawSecond"]), (2, 2, 2))
        if run == "s2":
            self.assertEqual((hits["picked"], hits["direct"], hits["delay"]), (529, 529, 0))
        if run == "f1":
            self.assertEqual((hits["geomIn"], hits["scaled"], hits["alt"]), (1, 0, 0))
        self.assertEqual(hits["msg"], hits["send1"])
        self.assertEqual(hits["pub"], hits["send1"] - hits["grant"])
        return events, memory

    def check_posts(self, events, modes, reads, skips, before_reallocation):
        counts, decisions = Counter(), Counter()
        start = "msg param verify verified upload ptr post reg23 copy msa mode width height grid slot".split()
        finish = "status seq next reg26 reg27 wflip rflip".split()
        stages = set(start + ["pub", "pub2"] + finish)
        reader = []
        changes = 0
        previous = None
        packet = {}
        mode = index = None
        # 0x63769118 reuses the current MSA selector at each allocation.
        # The input job selector restarts at zero. Track the two separately.
        msa_index = 0
        initial = []
        for key, r in events:
            if key == "load":
                self.assertEqual((r[0], r[3]), (0x20152000, 0xF3030030))
            elif key == "alloc":
                self.assertEqual(r[:4], [0x643D16CC, 0x20600, 1, 0])
            elif key == "grant":
                self.assertFalse(packet)
                self.assertEqual((r[0], r[3]), (0x16796000, 0xF30317C4))
                previous = None
                index = 0
                mode = None
            elif key == "base":
                self.assertEqual((r[0], r[3]), (0x16796000, 0x643D17D8))
            elif key == "initW":
                self.assertEqual(r[1:3], [1, 0x6449A9EF])
            elif key == "initR":
                self.assertEqual(r[2:4], [0x6449A9F4, 0])
            elif key == "reg26" and not packet:
                self.assertEqual((r[1], r[14]), (0x1679E100 + 0x80 * (1 - msa_index), 0x63B2E3C9))
                initial.append((counts.total(), r[1]))
            elif key == "layout":
                self.assertEqual(r[3:5], [SUM, 0x643D1438])
            elif key == "mapreg":
                self.assertEqual((r[0], r[3]), (0x167A1D80, 0xF30310B0))
            elif key == "mapcell":
                self.assertEqual((r[0], r[9]), (SUM, 0x767A1D80))
            elif key == "msg":
                self.assertFalse(packet)
                self.assertEqual(r[:2], [0x643D1438, 0])
                packet = {"msg": r}
            elif key == "decision":
                self.assertEqual((r[0], r[6]), (mode - 1, 0x643F0F38))
                self.assertFalse(reader)
                decisions[r[0]] += 1
                if not r[0]:
                    reader = ["use", "fetch", "fetch2", "read", "end"]
            elif key == "before":
                self.assertEqual(r[0], 0x643F0F38)
            elif key == "convert":
                self.assertEqual(r[:3], [SUM, 16, 3])
            elif key in ("use", "fetch", "fetch2", "read", "end"):
                self.assertTrue(reader)
                self.assertEqual(key, reader.pop(0))
                if key == "fetch":
                    self.assertEqual(r[:3], [SUM, 0x1E002C, 0x1E002C])
                    self.assertEqual(r[5:7], [0x643F5054, 0x643D1B68])
                if key in ("read", "end"):
                    self.assertEqual((mode, r[10], r[11]), (1, 1320, SUM + 0x60000000))
                    self.assertEqual(r[6:9], [5, 0x643EA174, 0x6449D481])
                if key == "end":
                    self.assertEqual(r[4], 1320)
            elif key == "send1":
                self.assertEqual((r[2], r[14]), (0xF3030000, 0x63B3F1DF))
                middle = [] if previous is None else ["pub", "pub2"]
                self.assertEqual(list(packet), start + middle + finish)
                self.assertIn(r[3], (3, 0x10003))
                stage = 0x643D0890 + 0x16C * index
                wire = 0x1679DD80 + 0x180 * index
                mode = packet["mode"][4]
                _, _, cols, rows = SHAPES[mode]
                shape = cols | (rows << 16)
                counts[mode] += 1
                self.assertEqual((packet["param"][1], packet["param"][7]), (SUM, stage))
                self.assertEqual((packet["grid"][0], packet["grid"][2]), (0x6443E112, SUM))
                self.assertEqual(packet["post"][0], wire)
                self.assertEqual(packet["status"][0], 0)
                self.assertEqual(packet["verify"][:2], [stage + 0x114, stage + 0x150])
                self.assertEqual(packet["verified"][0], 0)
                self.assertEqual(packet["upload"][:3], [wire + 0x60000000, stage, 0x16C])
                self.assertEqual((packet["ptr"][0], packet["ptr"][6]), (SUM, wire + 0x60000000))
                self.assertEqual(packet["reg23"][1], wire)
                self.assertEqual(packet["copy"][:4], [mode, 0x16796000, SUM, 0x16798D08])
                self.assertEqual(packet["seq"][2:4], [1 - msa_index, 0x641E2E84])
                self.assertEqual(packet["next"][:2], [0x26, 0x1679E100 + 0x80 * msa_index])
                self.assertEqual(packet["msa"][:5], [mode, 0x16796000, SUM, 0x16798D08,
                                                     packet["reg26"][1] + 0x60000000])
                self.assertEqual(packet["reg26"][1], packet["next"][1])
                self.assertEqual(packet["reg27"][1], 0x1679E280)
                self.assertEqual((packet["width"][10], packet["height"][5]), (cols, rows))
                self.assertEqual(packet["slot"][5:8], [0x643D19B4, (1 - index) * 0x30, SUM])
                self.assertEqual(packet["wflip"][2:4], [index, 0x6449A9EF])
                self.assertEqual(packet["rflip"][2:4], [1 - index, 0x6449A9F4])
                if previous is None:
                    self.assertNotIn("pub", packet)
                else:
                    pub = packet["pub"]
                    self.assertEqual(pub[:3], [SUM, previous, previous])
                    self.assertEqual(pub[6:8], [0x643D1B58, 0x643D19C4 + index * 0x30])
                    changes += previous != shape
                index ^= 1
                msa_index ^= 1
                previous, packet = shape, {}
            elif key in stages and packet:
                self.assertNotIn(key, packet)
                packet[key] = r
        self.assertFalse(packet or reader)
        self.assertEqual(initial, [(0, 0x1679E180), (before_reallocation, 0x1679E100)])
        self.assertEqual((counts, changes), (modes, 1))
        self.assertEqual(decisions, {0: reads, 1: skips})
        self.assertEqual(Counter(k for k, r in events if k in ("use", "read", "end")),
                         dict(use=reads, read=reads, end=reads))

    def test_memory(self):
        self.samples("m1")
        events, memory = self.events("m1")
        self.check_posts(events, {1: 117, 2: 52}, 29, 23, before_reallocation=33)
        self.assertEqual(Counter((r[10], r[7]) for k, r in events if k == "xcheck"),
                         {(352, 236): 117, (384, 256): 52})
        self.assertEqual(Counter((r[5], r[3]) for k, r in events if k == "ycheck"),
                         {(240, 160): 117, (208, 140): 52})
        for k, r in events:
            if k == "ecreg":
                self.assertEqual(r[1:3], [0xF30317D4, 0x1679AF28])
            elif k == "ccreg":
                self.assertEqual(r[2:4], [0xF30317D8, 0x1679AED8])
        # One pending memory record per vCPU can be flushed much later.
        expected = Counter({("R", 2, 0x63BABE12, SUM + 2 * i, 0): 29 for i in range(1320)})
        for index, n in enumerate((85, 84)):
            for pc in (0x63AB80D4, 0x63B33F82):
                expected["W", 4, pc, 0x1679DED8 + index * 0x180, SUM] = n
            expected["W", 4, 0x637691DE, 0x1679E108 + index * 0x80, SUM] = n
        expected["W", 4, 0x63B3A8FC, 0x167A1D90, SUM] = 2
        self.assertEqual(memory, expected)

    def test_banks(self):
        self.samples("s2")
        events, memory = self.events("s2")
        self.assertFalse(memory)
        self.check_posts(events, {1: 467, 2: 60}, 116, 27, before_reallocation=35)
        self.assertEqual([k for k, _ in events if k in ("inPA", "inWH", "rawEntry", "rawWire")],
                         ["inPA", "inWH", "rawEntry", "rawWire"] * 527)
        self.check_banks(events, {0x29400: 124, 0x27000: 29}, 151, (141, 134, 123, 129))

    def check_banks(self, events, expected_sizes, different_count, bank_counts):
        order = "select raw dims preB prepare ch sz pa ctl enable ret stage".split()
        self.assertEqual([k for k, _ in events if k in order], order * sum(expected_sizes.values()))
        sizes, banks = Counter(), Counter()
        staged = selected = staged_dims = dims = size = None
        different = 0
        for key, r in events:
            if key == "grant":
                staged = selected = None
            elif key == "rawAlloc":
                self.assertEqual(r[:4], [0x643D1024, 0x80020500, 1, 0])
            elif key == "rawBase":
                self.assertEqual((r[0], r[2], r[3]), (0x2F000, RAW[0], 0xF30317C0))
            elif key == "rawSecond":
                self.assertEqual(r[1:4], [0x2F000, RAW[1], 0x643D1A50])
            elif key == "select":
                self.assertEqual((r[0], r[14]), (1, 0x63B3B6F7))
            elif key == "raw":
                selected = r[1]
                self.assertEqual((selected, r[3]), (RAW[r[2]], 0x643D152C))
            elif key == "dims":
                self.assertEqual(r[3], 0xF30317C8)
                dims = r[2]
            elif key == "preB":
                self.assertEqual(r[:2], [0x6441262C, selected])
            elif key == "prepare":
                self.assertEqual((r[1], r[3]), (selected, 2 * (dims >> 16) * (dims & 65535)))
            elif key == "ch":
                self.assertEqual(r[0], 18)
            elif key == "ctl":
                self.assertEqual(r[2], 2)
            elif key == "sz":
                size = r[2]
            elif key == "pa":
                self.assertEqual(r[2], selected)
                self.assertEqual(size, 2 * (dims >> 16) * (dims & 65535))
                sizes[size] += 1
            elif key == "enable":
                self.assertEqual(r[:3], [18, 3, 0xF3020280])
            elif key == "ret":
                self.assertEqual(r[0], 0)
            elif key == "stage":
                self.assertEqual(r[:3], [0x643D18D0, 0x643D152C, 0xE4])
                staged, staged_dims = selected, dims
            elif key == "picked":
                self.assertEqual((r[2], r[4]), (0, 0x6449A9E8))
            elif key == "direct":
                self.assertEqual(r[:3], [0x643D16F4, 0x643D18D0, 0xE4])
            elif key == "inPA":
                self.assertEqual(r[3], staged)
                different += selected != staged
            elif key == "inWH":
                self.assertEqual((r[12], r[14]), (staged_dims & 65535, staged_dims >> 16))
            elif key == "dimsAgain":
                self.assertEqual(r[2:4], [staged_dims, 0xF30317C8])
            elif key == "rawEntry":
                self.assertEqual(r[3], staged)
            elif key == "rawWire":
                self.assertEqual(r[0], staged)
                banks[r[0], r[6] - 0x60000000] += 1
        self.assertEqual((sizes, different), (expected_sizes, different_count))
        pairs = [(pa, wire) for pa in RAW for wire in (0x1679DD80, 0x1679DF00)]
        self.assertEqual(banks, dict(zip(pairs, bank_counts, strict=True)))

    def test_fopd_programming(self):
        _, geometry = self.samples("f1")
        events, memory = self.events("f1")
        self.assertFalse(memory)
        self.check_banks(events, {0x29400: 50, 0x27000: 24}, 72, (64, 57, 47, 53))
        self.assertEqual([(r[0], r[3], r[14]) for k, r in events if k == "geomIn"],
                         [(1, 0x6449A9E1, 0x63B8CB65)])
        self.assertEqual(Counter(r[4] for k, r in events if k == "mode"), {1: 171, 2: 50})
        order = "inPA inWH dimsAgain msg ptr rawWire post reg23 mode send1".split()
        self.assertEqual([k for k, _ in events if k in order], order * 221)
        for k, r in events:
            if k == "ptr":
                self.assertEqual(r[0], SUM)
            elif k == "send1":
                self.assertEqual((r[2], r[14]), (0xF3030000, 0x63B3F1DF))
                self.assertIn(r[3], (3, 0x10003))

        order = ("fopd rate rateStore compare original heightIn aligned ddl calc aspect smallW smallH "
                 "dims w0 r40 r44 r48 r50 r54 r58 r5c r60 r64 r68 r6c r70 r20 preB prepare ch sz pa ctl "
                 "skip lines skip lines enable ret r10 startW0 stage").split()
        sequence = [(k, r) for k, r in events if k in order]
        self.assertEqual([k for k, r in sequence], order * 74)
        heights = Counter()
        for pos in range(0, len(sequence), len(order)):
            part = sequence[pos:pos + len(order)]
            self.assertTrue(all(r[0] == 0 for k, r in part if k in ("skip", "lines")))
            job = dict(part)
            self.assertEqual(job["fopd"][14], 0x63903E8B)
            h = job["heightIn"][3]
            heights[h] += 1
            mode = 2 if h == 1122 else 1
            w, y, _, _ = SHAPES[mode]
            self.assertEqual(job["rate"][0], 1)
            self.assertEqual(job["rateStore"][1:4], [0, 0x63E3BF60, 0x643D152C])
            self.assertEqual(job["compare"][6:8], [2, 1])
            self.assertEqual(job["original"][2:4], [1996, 0x643D152C])
            self.assertEqual(job["aligned"][3:5], [1996, 0x643D1594])
            self.assertEqual(job["ddl"][:2], [0x643D152C, 0])
            self.assertEqual(job["calc"][:4], [0, 0x643D1594, mode, 0])
            self.assertEqual(job["aspect"][1:5], [0x63E467D6, 4, 0x641E2D34, 0x6441262C])
            self.assertEqual(job["aspect"][7], mode)
            self.assertEqual(job["smallW"][2:5], [y, w, 0x6441262C])
            self.assertEqual(job["dims"][2:4], [w << 16 | y, 0xF30317C8])
            self.assertEqual(job["w0"][0], 0)
            # Compare the live store operands to the saved calculator block.
            params = geometry[h]
            direct = ("r40", "r50", "r54", "r58", "r5c", "r60", "r64")
            self.assertEqual(tuple(job[k][1] for k in direct), struct.unpack_from("<7I", params))
            x0, y0, x1, y1, end, nx, ny, sx, sy = struct.unpack_from("<5H4B", params, 28)
            self.assertEqual((job["r44"][3], job["r48"][3]), (nx | ny << 16, sx | sy << 8))
            self.assertEqual((job["r68"][3], job["r6c"][3], job["r70"][1]),
                             (x0 << 16 | y0, x1 << 16 | y1, end))
            self.assertEqual(job["r20"][3], (1003 << 16) | (h + 2 * y0))
            self.assertEqual(job["r10"][1], 1)
            self.assertEqual(job["startW0"][:2], [0xF3020514, 1])
        self.assertEqual(heights, {570: 13, 800: 37, 1122: 24})

    def test_no_observer(self):
        self.samples("c1")
