"""ROM-boot power-on launcher (tools/research/a6700.py): the pure parts only, no QEMU.

Covers the vmdk descriptor, the input labels and the start line, the ROM-path argv of each machine,
the step-record parser on a synthetic eSRAM blob, the loader-log ring (a slice of the eSRAM dump) and
its failure scan, and the ROM input set of tools/research/a6700_inputs.py on constructed files under a
temporary root.
"""

import hashlib
import struct
import tempfile
import unittest
from pathlib import Path

from tools.research import a6700, a6700_inputs


def _manifest(root: Path, payload: bytes) -> dict:
    """A constructed [boot] manifest whose one input is a file of ``payload`` under ``root``."""
    rel = "inputs/mira.bin"
    (root / "inputs").mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(payload)
    return {
        "schema": 1,
        "boot": {"path": "rom", "inputs": ["ap_bootrom"]},
        "input": {
            "ap_bootrom": {"group": "C", "label": "mira[W]", "path": rel, "size": len(payload),
                           "sha256": hashlib.sha256(payload).hexdigest(), "bootstrap": False},
        },
    }


def _record(fn: int, flags: int, name: bytes) -> bytes:
    return struct.pack("<QQ", fn, flags) + name.ljust(16, b"\0")


class VmdkDescriptorTest(unittest.TestCase):
    def test_extents_follow_sector_counts_and_order(self):
        text = a6700.vmdk_descriptor([("/x/boot0.bin", 8192), ("/x/boot1.bin", 8192), ("/x/user.img", 8388608)])
        extents = [ln for ln in text.splitlines() if ln.startswith("RW ")]
        self.assertEqual(extents, ['RW 8192 FLAT "/x/boot0.bin" 0',
                                   'RW 8192 FLAT "/x/boot1.bin" 0',
                                   'RW 8388608 FLAT "/x/user.img" 0'])
        self.assertIn('createType="monolithicFlat"', text)

    def test_user_extent_is_the_real_byte_count(self):
        # 4 GiB user area: 8388608 sectors; a shorter file must give its own count, not the 4 GiB constant.
        self.assertEqual(a6700.sectors_of(4294967296), 8388608)
        self.assertEqual(a6700.sectors_of(1024 * 512), 1024)
        with self.assertRaises(a6700.PowerOnError):
            a6700.sectors_of(1000)

    def test_composition_is_the_raw_dump_layout_by_default(self):
        # plan C: boot0 | boot1 | rpmb | user; the raw user area is 3817472 sectors (1954545664 bytes)
        total = a6700.check_emmc_composition(4194304, 4194304, a6700.RPMB_BYTES, a6700.USER_RAW_BYTES, True)
        self.assertEqual(total, 2 * 4194304 + 524288 + 1954545664)
        with self.assertRaises(a6700.PowerOnError):
            a6700.check_emmc_composition(4194304, 4194304, a6700.RPMB_BYTES, 4294967296, True)
        # an explicit developer override (4 GiB user area) is not the default layout: recorded, not refused
        a6700.check_emmc_composition(4194304, 4194304, a6700.RPMB_BYTES, 4294967296, False)
        with self.assertRaises(a6700.PowerOnError):
            a6700.check_emmc_composition(4194304, 4194304, a6700.RPMB_BYTES, 1000, False)

    def test_refuses_a_path_that_cannot_be_quoted(self):
        with self.assertRaises(a6700.PowerOnError):
            a6700.vmdk_descriptor([('/x/"bad".img', 8)])


class StartLineTest(unittest.TestCase):
    def test_labels_come_from_the_inputs_not_from_code(self):
        inputs = [{"label": "mira[W]"}, {"label": "cetus[W]"}, {"label": "boot0[O]"},
                  {"label": "boot1[O]"}, {"label": "user[A]"}, {"label": "darwin[O]"}]
        line = a6700.start_line("e4f3a2b1c0d9", "e4f3a2b1c0d9-1150c318", inputs, Path("/r/p-1"))
        self.assertEqual(line, "a6700 power-on: boot=rom emulators=e4f3a2b1c0d9 build=e4f3a2b1c0d9-1150c318 "
                               "inputs mira[W] cetus[W] boot0[O] boot1[O] user[A] darwin[O] run=/r/p-1")

    def test_developer_override_is_named_on_the_line(self):
        overrides = a6700.parse_input_overrides("emmc_user=emmc_user_xts")
        self.assertEqual(overrides, {"emmc_user": "emmc_user_xts"})
        line = a6700.start_line("c", "b", [{"label": "user[A]"}], Path("/r"), overrides)
        self.assertIn("inputs user[A] input-override=emmc_user=emmc_user_xts run=/r", line)
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_input_overrides("emmc_user")

    def test_relabelled_input_changes_the_line(self):
        line = a6700.start_line("c", "b", [{"label": "user[O]"}], Path("/r"))
        self.assertIn("inputs user[O] run=/r", line)


class RomArgvTest(unittest.TestCase):
    PATHS = {"ap_bootrom": "/i/mira.bin", "cp_bootrom": "/i/cetus.bin", "darwin_fw": "/i/darwin.bin"}

    def test_ap_carries_every_rom_value_explicitly(self):
        props = a6700.rom_props(self.PATHS)
        argv = a6700.machine_argv("/bin/qemu", "ap", Path("/r"), props["ap"])
        machine = argv[argv.index("-M") + 1]
        for token in ("ap-rom-boot=on", "ap-bootmode=0x171", "emmc-boot-op=on", "spacc-id=on",
                      "spacc-engine=on", "crypt-emmc-xts=on", "emmc-boot-size=0x400000",
                      "emmc-rpmb-size=0x80000", "emmc-live-regs=on",
                      "spi0-req=17.8", "spi0-ack=18.1", "spi0-link=spi0", "darwin-link=dw"):
            self.assertIn(token, machine.split(","))
        self.assertIn("-drive", argv)
        self.assertIn("socket,id=dw,path=/r/dw.sock", argv)  # the AP connects as a client (no server=on)

    def test_servers_use_server_on_wait_off(self):
        props = a6700.rom_props(self.PATHS)
        dw = a6700.machine_argv("/bin/qemu", "dw", Path("/r"), props["dw"])
        cp = a6700.machine_argv("/bin/qemu", "cp", Path("/r"), props["cp"])
        self.assertIn("socket,id=dw,path=/r/dw.sock,server=on,wait=off", dw)
        self.assertIn("socket,id=spi0,path=/r/spi0.sock,server=on,wait=off", cp)
        self.assertIn("-nodefaults", dw)
        self.assertNotIn("-rtc", dw)

    def test_every_machine_is_paused_with_qmp_and_is_in_the_barrier(self):
        props = a6700.rom_props(self.PATHS)
        self.assertEqual(a6700.LOCKSTEP, ("dw", "cp", "ap"))
        for name in a6700.MACHINES:
            argv = a6700.machine_argv("/bin/qemu", name, Path("/r"), props[name])
            self.assertIn("-S", argv)
            self.assertIn(f"unix:/r/qmp-{name}.sock,server=on,wait=off", argv)
            has_quantum = "timebase-quantum-ns=1000000" in argv[argv.index("-M") + 1].split(",")
            self.assertEqual(has_quantum, name in a6700.LOCKSTEP, name)

    def test_set_override_replaces_one_value_and_is_strict(self):
        overrides = a6700.parse_sets(["ap:ddr-phy=off"])
        self.assertEqual(overrides, [("ap", "ddr-phy", "off")])
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_sets(["xp:ddr-phy=off"])
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_sets(["ap:ddr-phy=off,cp-loader=on"])


class PowerOnGateTest(unittest.TestCase):
    """K.2 power-on order: phase 1 (Darwin alone until its power_gate reports Seton) and the phase-2 frame."""

    SETON = {"power_gate": {"state": 1, "seton": True}}
    INIT = {"power_gate": {"state": 0, "seton": False}}

    def test_phase_one_waits_on_darwin_only(self):
        self.assertEqual(a6700.running_members(False), ("dw",))
        self.assertEqual(a6700.running_members(True), ("dw", "cp", "ap"))

    def test_gate_verdicts(self):
        self.assertEqual(a6700.gate_decision(self.SETON, 3_000_000), "seton")
        self.assertIsNone(a6700.gate_decision(self.INIT, 3_000_000))
        self.assertIsNone(a6700.gate_decision(self.INIT, a6700.PRE_MAX_NS - 1))
        self.assertEqual(a6700.gate_decision(self.INIT, a6700.PRE_MAX_NS), "timeout")

    def test_a_binary_without_power_gate_stops_at_once(self):
        self.assertEqual(a6700.gate_decision({"vclock_ns": 1}, 1_000_000), "unavailable")
        self.assertEqual(a6700.gate_decision(None, 0), "unavailable")
        self.assertEqual(a6700.gate_decision({"power_gate": {"state": 1, "seton": 1}}, 0), "unavailable")

    def test_gate_window_brackets_the_nominal_darwin_time(self):
        self.assertEqual(a6700.gate_window_ns(7), [6_000_000, 7_000_000])

    def test_phase_two_counts_darwin_from_the_gate_and_the_ap_from_its_start(self):
        gate = {"darwin_epochs_phase1": 7, "darwin_ns_at_ap_power_on": 7_000_000}
        epochs, vclocks = a6700.power_on_offsets({"dw": 10, "ap": 3, "cp": 3},
                                                 {"dw": 10_000_010, "ap": 3_000_000, "cp": 3_000_000}, gate)
        self.assertEqual(epochs, {"dw": 3, "ap": 3, "cp": 3})
        self.assertEqual(vclocks, {"dw": 3_000_010, "ap": 3_000_000, "cp": 3_000_000})
        self.assertTrue(a6700.within_stop_grain(vclocks))   # Darwin overshoot 10 ns, inside its 32 ns grain

    def test_offset_clock_outside_the_grain_and_mismatched_epochs_are_skews(self):
        gate = {"darwin_epochs_phase1": 7, "darwin_ns_at_ap_power_on": 7_000_000}
        _, vclocks = a6700.power_on_offsets({"dw": 10, "ap": 3, "cp": 3},
                                            {"dw": 10_000_100, "ap": 3_000_000, "cp": 3_000_000}, gate)
        self.assertFalse(a6700.within_stop_grain(vclocks))
        epochs, _ = a6700.power_on_offsets({"dw": 9, "ap": 3, "cp": 3},
                                           {"dw": 9_000_000, "ap": 3_000_000, "cp": 3_000_000}, gate)
        self.assertEqual(len(set(epochs.values())), 2)


class StepRecordTest(unittest.TestCase):
    def test_reads_records_until_fn_zero_and_ignores_the_rest(self):
        blob = bytearray(a6700.STEP_TABLE_OFF + 8 * a6700.STEP_REC)
        records = [(0xFE040800, 0, b"DBG/UPD SW Read"), (0xFE040900, 0, b"Init InfSec"),
                   (0, 0, b""), (0xFE040A00, 7, b"after the end")]
        for i, (fn, flags, name) in enumerate(records):
            off = a6700.STEP_TABLE_OFF + i * a6700.STEP_REC
            blob[off:off + a6700.STEP_REC] = _record(fn, flags, name)
        parsed = a6700.parse_steps(bytes(blob))
        self.assertEqual(parsed["status"], "populated")
        self.assertEqual(parsed["stop"], "terminator")
        self.assertEqual([s["name"] for s in parsed["steps"]], ["DBG/UPD SW Read", "Init InfSec"])
        self.assertEqual(parsed["steps"][0]["step"], 1)
        self.assertEqual(parsed["steps"][1]["fn"], "0xfe040900")

    def test_unwritten_table_is_not_populated(self):
        parsed = a6700.parse_steps(bytes(a6700.STEP_TABLE_OFF + a6700.STEP_REC))
        self.assertEqual(parsed["status"], "step table not populated")
        self.assertEqual(parsed["steps"], [])

    def test_anchor_outside_the_loader_image_or_unprintable_name_is_not_a_table(self):
        # the anchor name with a pointer outside 0xFE040000..0xFE06FFFF: no table
        blob = bytearray(0x6A000 + 4 * a6700.STEP_REC)
        blob[0x6A000:0x6A000 + a6700.STEP_REC] = _record(0x20C000, 0, b"DBG/UPD SW Read")
        self.assertEqual(a6700.parse_steps(bytes(blob))["status"], "step table not populated")
        # the anchor name with an unprintable byte: no table
        blob = bytearray(0x6A000 + 4 * a6700.STEP_REC)
        blob[0x6A000:0x6A000 + a6700.STEP_REC] = _record(0xFE040800, 0, b"DBG/UPD\x01SW")
        self.assertEqual(a6700.parse_steps(bytes(blob))["status"], "step table not populated")

    def test_table_is_located_by_name_away_from_the_documented_address(self):
        # the dumped loader keeps the table at 0xFE06A000 (not 0xFE069428): found by its first name
        table = 0x6A000
        blob = bytearray(table + 3 * a6700.STEP_REC)
        blob[table:table + a6700.STEP_REC] = _record(0xFE0500D8, 0, b"DBG/UPD SW Read")
        blob[table + a6700.STEP_REC:table + 2 * a6700.STEP_REC] = _record(0xFE04E724, 0, b"Init InfSec    ")
        parsed = a6700.parse_steps(bytes(blob))
        self.assertEqual(parsed["status"], "populated")
        self.assertEqual(parsed["table_at"], "0xfe06a000")
        self.assertEqual([s["name"] for s in parsed["steps"]], ["DBG/UPD SW Read", "Init InfSec"])

    def test_invalid_record_after_valid_ones_stops_the_table(self):
        blob = bytearray(a6700.STEP_TABLE_OFF + 4 * a6700.STEP_REC)
        blob[a6700.STEP_TABLE_OFF:a6700.STEP_TABLE_OFF + a6700.STEP_REC] = _record(0xFE040800, 0, b"DBG/UPD SW Read")
        blob[a6700.STEP_TABLE_OFF + a6700.STEP_REC:a6700.STEP_TABLE_OFF + 2 * a6700.STEP_REC] = _record(0x20C000, 0, b"x")
        parsed = a6700.parse_steps(bytes(blob))
        self.assertEqual(parsed["status"], "populated")
        self.assertEqual(parsed["stop"], "invalid record at index 2")
        self.assertEqual(len(parsed["steps"]), 1)

    def test_failure_is_the_first_negative_code_after_the_step_name(self):
        steps = [{"name": "Wake DDR"}, {"name": "Init FAT"}]
        lines = ["Init eMMC ok", "Wake DDR start", "Wake DDR polling 0xF105E400", "Init FAT -402 eMMC"]
        failure = a6700.first_failure(lines, steps)
        self.assertEqual(failure["step"], "Init FAT")
        self.assertEqual(failure["code"], "-402")
        self.assertIsNone(a6700.first_failure(["Init eMMC ok", "DDR 0x20"], steps))

    def test_log_strings_keep_printable_runs_of_four_or_more(self):
        blob = b"\x00ab\x01DwnCom:InitCom\x00\xff Init\x00"
        self.assertEqual(a6700.log_strings(blob), ["DwnCom:InitCom", " Init"])


class LoaderLogRingTest(unittest.TestCase):
    def test_ring_is_the_esram_slice_at_0xfe20c000_with_its_header_words(self):
        start = a6700.LOG_WINDOW[0] - a6700.ESRAM_BASE
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            dump = bytearray(start + a6700.LOG_WINDOW[1])
            dump[0x100:0x100 + 12] = b"Outside ring"              # before the ring: must not be read
            struct.pack_into("<10I", dump, start, 1, 2, 1, 0, 0, 0, 0, 0, 0, 0)  # [+8] = 1: suppressed ring
            dump[start + 0x100:start + 0x100 + 14] = b"DwnCom:InitCom"
            (run / "ap-esram-end.bin").write_bytes(bytes(dump))
            report = a6700.loader_report(run)
            self.assertEqual(report["log_lines"], 1)
            self.assertEqual(report["log_tail"], ["DwnCom:InitCom"])
            self.assertEqual((run / "ap-log-window.bin").read_bytes(), bytes(dump[start:]))
            self.assertEqual(report["ring_at"], "0xfe20c000")
            self.assertEqual(report["ring_header"][2], "0x00000001")
            self.assertEqual(len(report["ring_header"]), 10)


class InputsTest(unittest.TestCase):
    def test_boot_inputs_carries_labels_and_identity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = _manifest(root, b"synthetic rom " * 4)
            found = a6700_inputs.boot_inputs(root=root, verify=True, manifest=manifest)
            self.assertEqual([i["label"] for i in found], ["mira[W]"])
            self.assertEqual(found[0]["bytes"], len(b"synthetic rom " * 4))
            self.assertEqual(found[0]["abs"], root / "inputs/mira.bin")
            self.assertTrue(found[0]["verified"])

    def test_wrong_bytes_name_the_input_and_refuse(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = _manifest(root, b"expected")
            (root / "inputs/mira.bin").write_bytes(b"EXPECTED")  # same size, other content
            with self.assertRaises(a6700_inputs.InputError) as ctx:
                a6700_inputs.boot_inputs(root=root, verify=True, manifest=manifest)
            self.assertIn("ap_bootrom", str(ctx.exception))

    def test_override_replaces_a_role_and_keeps_its_own_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = _manifest(root, b"expected")
            (root / "inputs/alt.bin").write_bytes(b"alternative")
            manifest["input"]["alt_rom"] = {"group": "A", "label": "alt[A]", "path": "inputs/alt.bin",
                                            "size": 11, "sha256": hashlib.sha256(b"alternative").hexdigest()}
            manifest["boot"]["inputs"] = ["ap_bootrom"]
            manifest["input"]["ap_bootrom"]["path"] = "inputs/mira.bin"
            found = a6700_inputs.boot_inputs(root=root, verify=True, manifest=manifest,
                                             overrides={"ap_bootrom": "alt_rom"})
            self.assertEqual(found[0]["name"], "ap_bootrom")
            self.assertEqual(found[0]["input"], "alt_rom")
            self.assertEqual(found[0]["label"], "alt[A]")
            with self.assertRaises(a6700_inputs.InputError):
                a6700_inputs.boot_inputs(root=root, verify=True, manifest=manifest,
                                         overrides={"emmc_user": "alt_rom"})

    def test_refuses_a_manifest_that_is_not_the_rom_path(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = _manifest(root, b"x")
            manifest["boot"]["path"] = "preload"
            with self.assertRaises(a6700_inputs.InputError):
                a6700_inputs.boot_inputs(root=root, verify=True, manifest=manifest)


class DriftGuardTest(unittest.TestCase):
    """The lockstep quantum schedule (next_quantum_ns) and the SPI0 counter reads it depends on."""

    LO, HI = a6700.QUANTUM_NS, a6700.Q_MAX_NS

    def test_traffic_returns_the_quantum_to_the_minimum(self):
        self.assertEqual(a6700.next_quantum_ns(self.HI, True, self.LO, self.HI), self.LO)
        self.assertEqual(a6700.next_quantum_ns(self.LO, True, self.LO, self.HI), self.LO)

    def test_quiet_epochs_double_the_quantum_up_to_the_maximum(self):
        quantum, seen = self.LO, []
        for _ in range(8):
            quantum = a6700.next_quantum_ns(quantum, False, self.LO, self.HI)
            seen.append(quantum)
        self.assertEqual(seen, [2_000_000, 4_000_000, 8_000_000, 16_000_000, 32_000_000, 64_000_000,
                                self.HI, self.HI])

    @staticmethod
    def _counts(dw_sio=(0, 0), ap_sio=(0, 0), cp_sio=(0, 0), spi0=(0, 0, 0, 0)):
        """Frame counters of the three members: {machine: {"spi0": {tx, rx}, "sio": {tx, rx}}}."""
        ap_spi0 = {"tx": spi0[0], "rx": spi0[1]}
        cp_spi0 = {"tx": spi0[2], "rx": spi0[3]}
        return {
            "dw": {"spi0": {"tx": 0, "rx": 0}, "sio": {"tx": dw_sio[0], "rx": dw_sio[1]}},
            "cp": {"spi0": cp_spi0, "sio": {"tx": cp_sio[0], "rx": cp_sio[1]}},
            "ap": {"spi0": ap_spi0, "sio": {"tx": ap_sio[0], "rx": ap_sio[1]}},
        }

    def test_a_frame_on_any_member_or_link_is_traffic(self):
        quiet = self._counts(dw_sio=(3, 3), ap_sio=(3, 3), spi0=(4, 2, 2, 4))
        self.assertFalse(a6700.link_crossed(quiet, dict(quiet)))
        self.assertTrue(a6700.link_crossed(quiet, self._counts(dw_sio=(3, 3), ap_sio=(3, 3), spi0=(5, 2, 2, 4))))
        self.assertTrue(a6700.link_crossed(quiet, self._counts(dw_sio=(3, 3), ap_sio=(3, 3), spi0=(4, 2, 2, 5))))

    def test_sio_frames_on_darwin_or_the_ap_are_traffic_without_spi0(self):
        quiet = self._counts(dw_sio=(3, 3), ap_sio=(3, 3), spi0=(4, 2, 2, 4))
        xfer_sent = self._counts(dw_sio=(3, 3), ap_sio=(4, 3), spi0=(4, 2, 2, 4))  # AP XFER sent
        resp_sent = self._counts(dw_sio=(4, 4), ap_sio=(3, 3), spi0=(4, 2, 2, 4))  # Darwin answered
        self.assertTrue(a6700.link_crossed(quiet, xfer_sent))
        self.assertTrue(a6700.link_crossed(quiet, resp_sent))
        # the predicate drives the quantum schedule: traffic returns it to the minimum, a quiet epoch doubles it
        self.assertEqual(a6700.next_quantum_ns(a6700.Q_MAX_NS, a6700.link_crossed(quiet, xfer_sent),
                                               self.LO, self.HI), self.LO)
        self.assertEqual(a6700.next_quantum_ns(self.LO, a6700.link_crossed(quiet, dict(quiet)),
                                               self.LO, self.HI), 2 * self.LO)

    def test_boundary_sample_reads_the_spi0_and_sio_counters_or_reports_none(self):
        sample = ('{"status":"paused","vclock_ns":0,"icount":0,"link":null,"spi0":{"tx":3,"rx":7},'
                  '"sio":{"tx":2,"rx":1}}')
        self.assertEqual(a6700.frame_counts_from_boundary(sample),
                         {"spi0": {"tx": 3, "rx": 7}, "sio": {"tx": 2, "rx": 1}})
        older = '{"status":"paused","vclock_ns":0,"icount":0,"link":null,"spi0":{"tx":3,"rx":7}}'
        self.assertIsNone(a6700.frame_counts_from_boundary(older))

    def test_an_sio_link_stop_is_named_and_a_clean_log_is_not(self):
        log = ("a6700-sio: AP SIO ch0 at 0xf1005000 on chardev 'dw', IRQ SPI 0xe5\n"
               "a6700-sio ch0: XFER #3 128 bytes: AP byte0 0x11, Darwin byte0 0x10\n"
               "a6700-sio: SIO-TIMEOUT: Darwin did not answer XFER #4 within 10 s (host-side safety, not a "
               "hardware behaviour); BUSY stays set, the VM is stopped\n")
        self.assertEqual(a6700.sio_stop_line(log), log.splitlines()[2])
        peer = "a6700-sio: SIO-PEER-CLOSED: the Darwin side closed the link (or its socket failed) during XFER #1\n"
        self.assertEqual(a6700.sio_stop_line(peer), peer.rstrip("\n"))
        refuse = "a6700-sio ch0: LINK-REFUSE bad frame magic or length from the Darwin side; BUSY stays set\n"
        self.assertEqual(a6700.sio_stop_line(refuse), refuse.rstrip("\n"))
        self.assertIsNone(a6700.sio_stop_line(log.splitlines()[0] + "\n" + log.splitlines()[1] + "\n"))


if __name__ == "__main__":
    unittest.main()
