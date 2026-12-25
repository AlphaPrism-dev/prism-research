"""ROM-boot power-on launcher (tools/research/a6700.py): the pure parts only, no QEMU.

Covers the vmdk descriptor, the input labels and the start line, the ROM-path argv of each machine,
the step-record parser on a synthetic eSRAM blob, the loader-log ring (a slice of the eSRAM dump) and
its failure scan, the kernel klog ring (constructed AP DRAM blobs) and the stop dumps when a pmemsave fails,
and the ROM input set of tools/research/a6700_inputs.py on constructed files under a
temporary root. Plan Q.4 (staggered epochs) runs lockstep on fake members, with the order of every cont and run.
"""

import argparse
import contextlib
import hashlib
import io
import json
import struct
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700, a6700_inputs, a6700_trace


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


R = str(Path("/r"))  # the run directory as the host spells it (backslashes on Windows)


class StartLineTest(unittest.TestCase):
    def test_labels_come_from_the_inputs_not_from_code(self):
        inputs = [{"label": "mira[W]"}, {"label": "cetus[W]"}, {"label": "boot0[O]"},
                  {"label": "boot1[O]"}, {"label": "user[A]"}, {"label": "darwin[O]"}]
        line = a6700.start_line("e4f3a2b1c0d9", "e4f3a2b1c0d9-1150c318", inputs, Path("/r/p-1"))
        self.assertEqual(line, "a6700 power-on: boot=rom emulators=e4f3a2b1c0d9 build=e4f3a2b1c0d9-1150c318 "
                               "inputs mira[W] cetus[W] boot0[O] boot1[O] user[A] darwin[O] run=" + str(Path("/r/p-1")))

    def test_developer_override_is_named_on_the_line(self):
        overrides = a6700.parse_input_overrides("emmc_user=emmc_user_xts")
        self.assertEqual(overrides, {"emmc_user": "emmc_user_xts"})
        line = a6700.start_line("c", "b", [{"label": "user[A]"}], Path("/r"), overrides)
        self.assertIn(f"inputs user[A] input-override=emmc_user=emmc_user_xts run={R}", line)
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_input_overrides("emmc_user")

    def test_relabelled_input_changes_the_line(self):
        line = a6700.start_line("c", "b", [{"label": "user[O]"}], Path("/r"))
        self.assertIn(f"inputs user[O] run={R}", line)


class RomArgvTest(unittest.TestCase):
    PATHS = {"ap_bootrom": "/i/mira.bin", "cp_bootrom": "/i/cetus.bin", "darwin_fw": "/i/darwin.bin"}

    def test_ap_carries_every_rom_value_explicitly(self):
        props = a6700.rom_props(self.PATHS)
        argv = a6700.machine_argv("/bin/qemu", "ap", Path("/r"), props["ap"])
        machine = argv[argv.index("-M") + 1]
        for token in ("ap-rom-boot=on", "ap-bootmode=0x131", "emmc-boot-op=on", "spacc-id=on",
                      "spacc-engine=on", "crypt-emmc-xts=on", "emmc-boot-size=0x400000",
                      "emmc-rpmb-size=0x80000", "emmc-live-regs=on",
                      "spi0-req=17.8", "spi0-ack=18.1", "spi0-link=spi0", "darwin-link=dw"):
            self.assertIn(token, machine.split(","))
        self.assertIn("-drive", argv)
        self.assertIn(f"socket,id=dw,path={R}/dw.sock", argv)  # the AP connects as a client (no server=on)

    def test_darwin_board_inputs_come_from_the_machine_defaults(self):
        # plan T.1: the board state lives in sony-a6700-darwin, the launcher passes no darwin-adc/darwin-pins
        props = a6700.rom_props(self.PATHS)
        dw = a6700.machine_argv("/bin/qemu", "dw", Path("/r"), props["dw"])
        machine = dw[dw.index("-M") + 1]
        self.assertNotIn("darwin-adc", machine)
        self.assertNotIn("darwin-pins", machine)
        self.assertNotIn("board-power-on", machine)

    def test_sd_card_overlay_on_the_ap_and_the_card_present_pin_on_darwin(self):
        props = a6700.rom_props(self.PATHS)
        ap = a6700.machine_argv("/bin/qemu", "ap", Path("/r"), props["ap"])
        self.assertNotIn("sd.qcow2", " ".join(ap))                     # no option: the slot stays empty
        self.assertNotIn("darwin-pins", props["dw"])
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "card.img"
            image.write_bytes(bytes(512))
            record = a6700.sd_card_setup(str(image), Path(tmp), props)
            self.assertEqual(record, {"image": str(image.resolve()), "overlay": str(Path(tmp) / "sd.qcow2"),
                                      "darwin_pin": "P3E:0"})
            with self.assertRaises(a6700.PowerOnError):
                a6700.sd_card_setup(str(Path(tmp) / "none.img"), Path(tmp), props)
        self.assertEqual(props["dw"]["darwin-pins"], "P3E:0")
        self.assertIsNone(a6700.sd_card_setup(None, Path("/r"), props))
        ap = a6700.machine_argv("/bin/qemu", "ap", Path("/r"), props["ap"], sd_card=True)
        self.assertIn(f"if=sd,index=1,format=qcow2,file={R}/sd.qcow2", ap)
        dw = a6700.machine_argv("/bin/qemu", "dw", Path("/r"), props["dw"])
        self.assertIn("darwin-pins=P3E:0", dw[dw.index("-M") + 1].split(","))

    def test_servers_use_server_on_wait_off(self):
        props = a6700.rom_props(self.PATHS)
        dw = a6700.machine_argv("/bin/qemu", "dw", Path("/r"), props["dw"])
        cp = a6700.machine_argv("/bin/qemu", "cp", Path("/r"), props["cp"])
        self.assertIn(f"socket,id=dw,path={R}/dw.sock,server=on,wait=off", dw)
        self.assertIn(f"socket,id=spi0,path={R}/spi0.sock,server=on,wait=off", cp)
        self.assertIn("-nodefaults", dw)
        self.assertNotIn("-rtc", dw)

    def test_every_machine_is_paused_with_qmp_and_is_in_the_barrier(self):
        props = a6700.rom_props(self.PATHS)
        self.assertEqual(a6700.LOCKSTEP, ("dw", "cp", "ap"))
        for name in a6700.MACHINES:
            argv = a6700.machine_argv("/bin/qemu", name, Path("/r"), props[name])
            self.assertIn("-S", argv)
            self.assertIn(f"unix:{R}/qmp-{name}.sock,server=on,wait=off", argv)
            has_quantum = "timebase-quantum-ns=1000000" in argv[argv.index("-M") + 1].split(",")
            self.assertEqual(has_quantum, name in a6700.LOCKSTEP, name)

    def test_the_cp_link_has_a_second_socket_and_cp_sio_link_off_has_none(self):
        # plan AR: Darwin serves the CP's socket, the CP connects; the properties are the launcher's, never the user's
        props = a6700.rom_props(self.PATHS)
        dw = a6700.machine_argv("/bin/qemu", "dw", Path("/r"), props["dw"])
        cp = a6700.machine_argv("/bin/qemu", "cp", Path("/r"), props["cp"])
        self.assertIn(f"socket,id=dwcp,path={R}/dwcp.sock,server=on,wait=off", dw)
        self.assertIn(f"socket,id=dwcp,path={R}/dwcp.sock", cp)
        self.assertIn("darwin-link-cp=dwcp", dw[dw.index("-M") + 1].split(","))
        self.assertIn("cp-sio-link-chardev=dwcp", cp[cp.index("-M") + 1].split(","))
        for key in ("cp-sio-link-chardev", "darwin-link-cp"):
            self.assertIn(key, {**props["cp"], **props["dw"]})

    def test_set_override_replaces_one_value_and_is_strict(self):
        overrides = a6700.parse_sets(["ap:ddr-phy=off"])
        self.assertEqual(overrides, [("ap", "ddr-phy", "off")])
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_sets(["xp:ddr-phy=off"])
        with self.assertRaises(a6700.PowerOnError):
            a6700.parse_sets(["ap:ddr-phy=off,cp-loader=on"])


class WindowTraceArgvTest(unittest.TestCase):
    """--window-trace and --window-trace-{ap,cp,dw} (plan PO.0): the -plugin argv per machine, the per-machine
    precedence, the library lookup, and an unchanged argv without the flags. No QEMU and no real plugin."""
    PATHS = {"ap_bootrom": "/i/mira.bin", "cp_bootrom": "/i/cetus.bin", "darwin_fw": "/i/darwin.bin"}
    ROOT = Path(__file__).resolve().parents[1] / "artifacts" / "tests" / "a6700_power_on_window"
    LIB = ROOT / "libwindow_trace.so"
    RUN = Path("/r")
    SIDE = {"ap": "ap", "cp": "cp", "dw": "darwin"}

    @classmethod
    def setUpClass(cls):
        cls.ROOT.mkdir(parents=True, exist_ok=True)
        cls.LIB.write_bytes(b"")          # a stand-in: the launcher checks the file name and that the file exists

    def lib(self) -> Path:
        return Path("/i/libwindow_trace.so")

    def ns(self, **flags) -> argparse.Namespace:
        base = {"window_trace": None, "window_trace_ap": None, "window_trace_cp": None, "window_trace_dw": None,
                "window_trace_lib": None}
        base.update(flags)
        return argparse.Namespace(**base)

    def test_every_machine_gets_the_plugin_as_the_last_argv_pair(self):
        specs = {name: f"side={self.SIDE[name]},insn=0-1000" for name in a6700.MACHINES}
        plugins = a6700.window_trace_plugins(specs, self.lib(), self.RUN)
        props = a6700.rom_props(self.PATHS)
        for name in a6700.MACHINES:
            argv = a6700.machine_argv("/bin/qemu", name, self.RUN, props[name], plugins[name])
            self.assertEqual(argv[-2:], ["-plugin", plugins[name]], name)
            self.assertEqual(argv.count("-plugin"), 1, name)
            self.assertEqual(plugins[name], f"/i/libwindow_trace.so,side={self.SIDE[name]},insn=0-1000,"
                                            f"out=/r/window-trace/{name}")

    def test_side_is_added_per_machine_unless_given(self):
        specs = {name: "insn=0-1000" for name in a6700.MACHINES}
        specs["cp"] = "insn=0-1000,side=ap"                   # an explicit side= is kept as given
        plugins = a6700.window_trace_plugins(specs, self.lib(), self.RUN)
        self.assertEqual(plugins["ap"], "/i/libwindow_trace.so,side=ap,insn=0-1000,out=/r/window-trace/ap")
        self.assertEqual(plugins["dw"], "/i/libwindow_trace.so,side=darwin,insn=0-1000,out=/r/window-trace/dw")
        self.assertEqual(plugins["cp"], "/i/libwindow_trace.so,insn=0-1000,side=ap,out=/r/window-trace/cp")

    def test_per_machine_flag_replaces_the_common_one_for_that_machine(self):
        # --window-trace applies to all three machines; the AP flag replaces it for the AP only
        specs = a6700.window_trace_specs(self.ns(window_trace="side=cp,insn=0-10", window_trace_ap="side=ap,insn=0-20"))
        self.assertEqual(specs, {"ap": "side=ap,insn=0-20", "cp": "side=cp,insn=0-10", "dw": "side=cp,insn=0-10"})
        plugins = a6700.window_trace_plugins(specs, self.lib(), self.RUN)
        self.assertNotIn("insn=0-10", plugins["ap"])          # replaced, not merged
        self.assertIn("insn=0-10", plugins["cp"])
        only_dw = a6700.window_trace_specs(self.ns(window_trace_dw="side=darwin"))
        self.assertEqual(only_dw, {"dw": "side=darwin"})      # a per-machine flag alone traces that machine only
        self.assertEqual(a6700.window_trace_specs(self.ns(window_trace_cp="side=cp")), {"cp": "side=cp"})

    def test_a_trace_time_window_before_the_checkpoint_needs_the_real_boot(self):
        late = a6700.a6700_boot_ckpt.SAVE_NS + 1
        for text, early in (("cov", False), ("insn=0-10,insn_from_ns=1000", True), ("insn_to_ns=9000000000", True),
                            (f"insn_from_ns={late},insn_to_ns={late + 5}", False)):
            self.assertEqual(a6700.window_starts_early({"cp": text}), early, text)

    def test_absent_flags_leave_every_argv_unchanged(self):
        specs = a6700.window_trace_specs(self.ns())
        self.assertEqual(specs, {})
        self.assertEqual(a6700.window_trace_plugins(specs, self.lib(), self.RUN), {})
        props = a6700.rom_props(self.PATHS)
        for name in a6700.MACHINES:
            base = a6700.machine_argv("/bin/qemu", name, self.RUN, props[name])
            self.assertNotIn("-plugin", base, name)
            self.assertEqual(a6700.machine_argv("/bin/qemu", name, self.RUN, props[name], None), base, name)

    def test_explicit_out_is_kept_and_two_machines_may_not_share_it(self):
        plugins = a6700.window_trace_plugins({"ap": "side=ap,out=/x/ap"}, self.lib(), self.RUN)
        self.assertEqual(plugins, {"ap": "/i/libwindow_trace.so,side=ap,out=/x/ap"})
        with self.assertRaises(a6700.PowerOnError):
            a6700.window_trace_plugins({"ap": "side=ap,out=/x/t", "cp": "side=cp,out=/x/t"}, self.lib(), self.RUN)
        with self.assertRaises(a6700.PowerOnError):
            a6700.window_trace_plugins({"ap": "side=ap,out=/a,out=/b"}, self.lib(), self.RUN)
        with self.assertRaises(a6700.PowerOnError):
            a6700.window_trace_plugins({"ap": "side=ap,,insn=1"}, self.lib(), self.RUN)

    def test_library_flag_must_exist_and_be_the_window_trace_plugin(self):
        self.assertEqual(a6700.window_trace_lib(str(self.LIB)), self.LIB.resolve())
        with self.assertRaises(a6700.PowerOnError) as cm:
            a6700.window_trace_lib(str(self.ROOT / "missing" / "libwindow_trace.so"))
        self.assertIn("is not a file", str(cm.exception))
        other = self.ROOT / "libpc_gate_trace.so"
        other.write_bytes(b"")
        with self.assertRaises(a6700.PowerOnError):
            a6700.window_trace_lib(str(other))

    def test_default_library_is_the_a6700_trace_plugin_and_missing_is_named(self):
        with mock.patch.object(a6700_trace, "plugin_path", return_value=self.LIB):
            self.assertEqual(a6700.window_trace_lib(None), self.LIB.resolve())
        missing = self.ROOT / "trace-000000000000" / "libwindow_trace.so"
        with mock.patch.object(a6700_trace, "plugin_path", return_value=missing):
            with self.assertRaises(a6700.PowerOnError) as cm:
                a6700.window_trace_lib(None)
        self.assertIn("a6700_trace setup", str(cm.exception))
        with mock.patch.object(a6700_trace, "plugin_path", side_effect=a6700_trace.TraceError("no emulators")):
            with self.assertRaises(a6700.PowerOnError):
                a6700.window_trace_lib(None)

    def test_flags_parse_into_the_power_on_namespace(self):
        with mock.patch.object(a6700, "cmd_power_on", return_value=0) as cmd:
            a6700.main(["power-on", "--window-trace", "side=cp", "--window-trace-dw", "side=darwin",
                        "--window-trace-lib", str(self.LIB)])
        ns = cmd.call_args[0][0]
        self.assertEqual(a6700.window_trace_specs(ns), {"ap": "side=cp", "cp": "side=cp", "dw": "side=darwin"})
        self.assertEqual(ns.window_trace_lib, str(self.LIB))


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


def _klog_dump(text: bytes, length: int | None = None) -> bytes:
    """A constructed klog ring: "klog", the u32 text length, the reserved word, then the text and zeros."""
    blob = bytearray(a6700.KLOG_SIZE)
    blob[:4] = b"klog"
    struct.pack_into("<2I", blob, 4, len(text) if length is None else length, 0)
    blob[a6700.KLOG_HEADER_BYTES:a6700.KLOG_HEADER_BYTES + len(text)] = text
    return bytes(blob)


def _fill(pattern: bytes, size: int) -> bytes:
    """``pattern`` repeated and cut to exactly ``size`` bytes (a text that fills the data area)."""
    return (pattern * (size // len(pattern) + 1))[:size]


class _FakeClient:
    """A QMP client stand-in for collect_stop: pmemsave of the klog ring can be made to fail."""

    def __init__(self, fail_klog: bool = False):
        self.fail_klog = fail_klog
        self.calls: list[tuple[str, dict]] = []

    def status(self) -> dict:
        return {"status": "paused"}

    def icount(self) -> int:
        return 0

    def command(self, command: str, args: dict) -> str:
        self.calls.append((command, args))
        if command == "pmemsave" and args["val"] == a6700.KLOG_RING and self.fail_klog:
            raise OSError("pmemsave: address unmapped")
        return ""


class KernelLogTest(unittest.TestCase):
    TEXT = (b"[    0.000000] Linux version 4.9.186-scel\n"
            b"[    0.094996] Booting Linux on physical CPU 0x0\n"
            b"[    0.210000] Brought up 4 CPUs\n")
    DATA = a6700.KLOG_SIZE - a6700.KLOG_HEADER_BYTES

    def _report(self, blob: bytes | None) -> tuple[Path, dict]:
        """The report of a run dir whose ap-klog.bin is ``blob`` (no file when None)."""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        run = Path(tmp.name)
        if blob is not None:
            (run / "ap-klog.bin").write_bytes(blob)
        return run, a6700.kernel_log_report(run)

    def test_header_text_and_zeros(self):
        run, report = self._report(_klog_dump(self.TEXT))
        self.assertEqual(report["status"], "ok")
        self.assertEqual(report["ring_at"], "0x400040000")
        self.assertEqual(report["header"], ["0x676f6c6b", "0x%08x" % len(self.TEXT), "0x00000000"])
        self.assertEqual(report["lines"], 3)
        self.assertEqual(report["bytes"], len(self.TEXT))
        self.assertEqual(report["last_timestamp_s"], 0.21)
        self.assertEqual(report["tail"], self.TEXT.decode("latin-1").splitlines())
        self.assertFalse(report["wrapped"])
        self.assertEqual(report["length_field"], len(self.TEXT))
        self.assertEqual(report["text_to_first_nul"], len(self.TEXT))
        self.assertEqual((run / "ap-klog.txt").read_bytes(), self.TEXT)

    def test_text_that_fills_the_data_area_is_not_wrapped(self):
        text = _fill(b"[    2.500000] tick\n", self.DATA)
        run, report = self._report(_klog_dump(text))
        self.assertEqual(report["status"], "ok")
        self.assertFalse(report["wrapped"])
        self.assertEqual(report["bytes"], self.DATA)
        self.assertEqual(report["length_field"], self.DATA)
        self.assertEqual(report["text_to_first_nul"], self.DATA)   # no NUL inside the data area
        self.assertEqual((run / "ap-klog.txt").read_bytes(), text)

    def test_length_past_the_data_area_is_wrapped(self):
        text = _fill(b"[    2.500000] tick\n", self.DATA)
        run, report = self._report(_klog_dump(text, length=self.DATA + 1))
        self.assertEqual(report["status"], "ok")
        self.assertTrue(report["wrapped"])
        self.assertEqual(report["length_field"], self.DATA + 1)
        self.assertEqual(report["bytes"], self.DATA)               # the whole data area, as-is
        self.assertEqual(report["text_to_first_nul"], self.DATA)
        self.assertEqual((run / "ap-klog.txt").read_bytes(), text)

    def test_all_zero_ring_is_empty_all_zero(self):
        _, report = self._report(bytes(a6700.KLOG_SIZE))
        self.assertEqual(report, {"status": "empty", "reason": "all-zero", "ring_at": "0x400040000",
                                  "header": ["0x00000000"] * 3})

    def test_other_bytes_without_the_magic_are_no_klog_magic(self):
        # a wrong ring address reads other memory: it must not be reported as an empty log
        blob = bytearray(a6700.KLOG_SIZE)
        blob[0x1000:0x100E] = b"Booting Linux\n"
        _, report = self._report(bytes(blob))
        self.assertEqual(report["status"], "empty")
        self.assertEqual(report["reason"], "no-klog-magic")
        self.assertEqual(report["header"], ["0x00000000"] * 3)

    def test_zero_length_is_empty_no_text(self):
        _, report = self._report(_klog_dump(b""))
        self.assertEqual(report["status"], "empty")
        self.assertEqual(report["reason"], "no-text")

    def test_missing_or_short_dump_is_its_own_reason(self):
        _, report = self._report(None)
        self.assertEqual(report, {"status": "empty", "reason": "no-dump", "ring_at": "0x400040000"})
        _, report = self._report(b"klog" * 2)
        self.assertEqual(report["reason"], "bad-dump")
        self.assertEqual(report["bytes_read"], 8)

    def test_collect_stop_requests_the_klog_ring_from_the_ap(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            clients = {name: _FakeClient() for name in a6700.MACHINES}
            errors: list[str] = []
            a6700.collect_stop(clients, run, errors)
            self.assertEqual(errors, [])
            self.assertIn(("pmemsave", {"val": 0x400040000, "size": 0x20000,
                                        "filename": str(run / "ap-klog.bin")}), clients["ap"].calls)

    def test_failing_pmemsave_is_an_errors_entry_and_the_run_goes_on(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            clients = {name: _FakeClient(fail_klog=(name == "ap")) for name in a6700.MACHINES}
            errors: list[str] = []
            state = a6700.collect_stop(clients, run, errors)
            self.assertEqual(len(errors), 1)
            self.assertIn("ap pmemsave", errors[0])
            self.assertEqual(set(state), set(a6700.MACHINES))
            # the other dumps of the AP and the Darwin SRAM were still requested after the failure
            self.assertIn(("pmemsave", {"val": a6700.ESRAM_BASE, "size": a6700.ESRAM_SIZE,
                                        "filename": str(run / "ap-esram-end.bin")}), clients["ap"].calls)
            self.assertIn(("pmemsave", {"val": a6700.DW_SRAM[0], "size": a6700.DW_SRAM[1],
                                        "filename": str(run / "dw-sram.bin")}), clients["dw"].calls)
            self.assertTrue((run / "ap-regs.txt").is_file())
            self.assertEqual(a6700.kernel_log_report(run)["reason"], "no-dump")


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
        self.assertEqual(seen, [2_000_000, 4_000_000, 8_000_000, 16_000_000] + [self.HI] * 4)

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

    def test_pcie_mem_traffic_counts_like_sio_and_never_selects_the_spi0_quantum(self):
        """Plan AC.2: MEM_WR or MEM_RD movement returns the quantum to the floor of its link, never Q_SPI_NS."""
        quiet = {"wr_tx": 4, "rd": 2}
        self.assertTrue(a6700.mem_crossed(quiet, {"wr_tx": 5, "rd": 2}))
        self.assertTrue(a6700.mem_crossed(quiet, {"wr_tx": 4, "rd": 3}))
        self.assertFalse(a6700.mem_crossed(quiet, dict(quiet)))
        self.assertFalse(a6700.mem_crossed(quiet, None))
        # plan AM: a reverse store or a doorbell pulse of the CP crosses the link too (the quantum drops to the floor)
        both = {"ap.wr_tx": 4, "ap.rd": 2, "cp.wr_rx": 4, "cp.rev_wr_tx": 0}
        self.assertTrue(a6700.mem_crossed(both, {**both, "cp.rev_wr_tx": 1}))
        self.assertFalse(a6700.mem_crossed(both, dict(both)))
        self.assertEqual(a6700.spi0_quantum_ns(self.HI, False, False, self.LO, self.HI, True), self.LO)
        self.assertEqual(a6700.sio_quantum_ns(self.HI, False, False, self.HI, True), a6700.Q_SIO_NS)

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


class FakeSpi0End:
    """One SPI0 end under the apply loop (plan P.2), as its boundary sample and spi0-apply write report it. A frame in
    ``wire`` was sent by the peer and reaches ``queued`` on this end's next boundary read (``stuck``: never). A
    spi0-apply takes the whole queue into rx; every taken frame sends ``answer`` replies to the peer."""

    def __init__(self, tx=0, rx=0, queued=0, wire=0, answer=0, stuck=False):
        self.tx, self.rx, self.queued, self.wire = tx, rx, queued, wire
        self.answer, self.stuck = answer, stuck
        self.peer = None
        self.applies = 0

    def command(self, name, args=None):
        if name == "qom-get":
            if not self.stuck:
                self.queued, self.wire = self.queued + self.wire, 0
            pair = {"tx": self.tx, "rx": self.rx, "queued": self.queued, "pending": 0}
            return json.dumps({"status": "paused", "spi0": pair, "sio": {"tx": 0, "rx": 0}})
        if name == "qom-set" and args == {"path": "/machine", "property": "spi0-apply", "value": True}:
            self.applies += 1
            taken, self.queued = self.queued, 0
            self.rx += taken
            self.tx += taken * self.answer
            if self.peer is not None:
                self.peer.wire += taken * self.answer
            return {}
        raise AssertionError(f"unexpected command {name} {args}")


class SpiBoundaryApplyTest(unittest.TestCase):
    """Plan P.2: the apply loop at a boundary, the drain predicate, the SPI0 policy and quantum (fake ends, no QEMU)."""

    @staticmethod
    def _sample(tx, rx, queued=None):
        """A timebase-boundary sample; the spi0 pair carries "queued" only when the binary has the boundary apply."""
        pair = {"tx": tx, "rx": rx}
        if queued is not None:
            pair.update({"queued": queued, "pending": 0})
        return json.dumps({"status": "paused", "spi0": pair, "sio": {"tx": 0, "rx": 0}})

    @staticmethod
    def _counts(spi0=(0, 0), sio=(0, 0)):
        return {n: {"spi0": {"tx": spi0[0], "rx": spi0[1]}, "sio": {"tx": sio[0], "rx": sio[1]}}
                for n in ("dw", "cp", "ap")}

    def test_the_sample_reads_the_queued_counter_or_reports_none(self):
        self.assertEqual(a6700.spi0_drain_counts(self._sample(3, 7, 2)), {"tx": 3, "rx": 7, "queued": 2})
        self.assertIsNone(a6700.spi0_drain_counts(self._sample(3, 7)))

    def test_the_policy_is_the_binary_option_and_a_half_pair_is_a_fault(self):
        new, old = self._sample(0, 0, 0), self._sample(0, 0)
        self.assertEqual(a6700.spi0_policy({"ap": new, "cp": new}), "boundary-apply")
        self.assertEqual(a6700.spi0_policy({"ap": old, "cp": old}), "on-arrival")
        with self.assertRaises(a6700.TimebaseError):
            a6700.spi0_policy({"ap": new, "cp": old})

    def test_the_drain_runs_only_while_both_spi0_ends_run(self):
        self.assertFalse(a6700.spi0_drain_due(a6700.running_members(False)))   # phase 1: Darwin alone
        self.assertTrue(a6700.spi0_drain_due(a6700.running_members(True)))

    def test_drain_predicate_needs_every_frame_arrived_and_no_queue(self):
        def counts(ap, cp):
            return {"ap": dict(zip(("tx", "rx", "queued"), ap)), "cp": dict(zip(("tx", "rx", "queued"), cp))}
        self.assertTrue(a6700.link_drained(counts((2, 2, 0), (2, 2, 0))))
        self.assertFalse(a6700.link_drained(counts((2, 1, 0), (2, 1, 1))))   # one frame queued, not taken
        self.assertFalse(a6700.link_drained(counts((2, 1, 0), (2, 1, 0))))   # one frame still on the socket
        self.assertFalse(a6700.link_drained(counts((2, 2, 0), (3, 2, 0))))   # the CP-to-AP direction is short

    def test_a_round_trip_completes_inside_one_boundary(self):
        ap, cp = FakeSpi0End(tx=1), FakeSpi0End(wire=1, answer=1)   # AP sent one word; CP answers it
        ap.peer, cp.peer = cp, ap
        drained = a6700.drain_spi0({"ap": ap, "cp": cp}, budget_s=5)
        self.assertFalse(drained["timed_out"])
        self.assertEqual(drained["iterations"], 2)                  # CP applies the word, AP applies the reply
        self.assertEqual((ap.applies, cp.applies), (1, 1))
        self.assertEqual(drained["counts"], {"ap": {"tx": 1, "rx": 1, "queued": 0},
                                             "cp": {"tx": 1, "rx": 1, "queued": 0}})

    def test_nothing_queued_writes_no_apply(self):
        ap, cp = FakeSpi0End(tx=2, rx=2), FakeSpi0End(tx=2, rx=2)
        drained = a6700.drain_spi0({"ap": ap, "cp": cp}, budget_s=5)
        self.assertEqual((drained["iterations"], drained["timed_out"]), (0, False))
        self.assertEqual((ap.applies, cp.applies), (0, 0))

    def test_apply_is_written_only_to_the_end_with_queued_frames(self):
        ap, cp = FakeSpi0End(queued=1), FakeSpi0End(tx=1)
        drained = a6700.drain_spi0({"ap": ap, "cp": cp}, budget_s=5)
        self.assertEqual(drained["iterations"], 1)
        self.assertEqual((ap.applies, cp.applies), (1, 0))

    def test_a_frame_that_never_arrives_is_a_drain_timeout(self):
        ap, cp = FakeSpi0End(tx=1), FakeSpi0End(wire=1, stuck=True)
        drained = a6700.drain_spi0({"ap": ap, "cp": cp}, budget_s=0.02)
        self.assertTrue(drained["timed_out"])
        self.assertEqual((drained["iterations"], ap.applies, cp.applies), (0, 0, 0))
        self.assertGreaterEqual(drained["host_s"], 0.02)

    def test_spi0_traffic_sets_the_short_quantum_and_sio_traffic_the_millisecond_one(self):
        lo, hi = a6700.QUANTUM_NS, a6700.Q_MAX_NS
        self.assertEqual(a6700.Q_SPI_NS, 1_000)
        self.assertEqual(a6700.spi0_quantum_ns(hi, True, False, lo, hi), a6700.Q_SPI_NS)
        self.assertEqual(a6700.spi0_quantum_ns(hi, False, True, lo, hi), lo)
        self.assertEqual(a6700.spi0_quantum_ns(lo, True, True, lo, hi), a6700.Q_SPI_NS)   # SPI0 wins over SIO
        quantum, seen = a6700.Q_SPI_NS, []
        for _ in range(3):                       # a quiet stretch doubles from the current quantum
            quantum = a6700.spi0_quantum_ns(quantum, False, False, lo, hi)
            seen.append(quantum)
        self.assertEqual(seen, [2_000, 4_000, 8_000])
        for _ in range(20):
            quantum = a6700.spi0_quantum_ns(quantum, False, False, lo, hi)
        self.assertEqual(quantum, hi)

    def test_the_counters_say_which_link_moved(self):
        quiet = self._counts()
        self.assertEqual(a6700.link_kinds_crossed(quiet, self._counts()), (False, False))
        self.assertEqual(a6700.link_kinds_crossed(quiet, self._counts(spi0=(1, 0))), (True, False))
        self.assertEqual(a6700.link_kinds_crossed(quiet, self._counts(sio=(0, 1))), (False, True))


    def test_the_cps_sio_frames_do_not_hold_the_sio_quantum(self):
        # plan AR: one CP frame every 33 ms would keep the short quantum for the whole run
        quiet = self._counts()
        moved = {**quiet, "cp": {**quiet["cp"], "sio": {"tx": 2, "rx": 2}}, "dw": {**quiet["dw"], "sio": {"tx": 2, "rx": 2}}}
        self.assertEqual(a6700.link_kinds_crossed(quiet, moved), (False, False))


def _boundary_json(**extra) -> str:
    return json.dumps({"status": "paused", **extra})


#: plan AM: the PCIe MEM counters of each end as the boundary JSON reports them (both pairs, every key on both ends)
_AP_PCIE = {"wr_tx": 0, "wr_rx": 0, "wr_applied": 0, "wr_pending": 0, "rd": 0,
            "rev_wr_tx": 0, "rev_wr_rx": 0, "rev_applied": 0, "rev_pending": 0, "rev_rd": 0}
_CP_PCIE = {"wr_tx": 0, "wr_rx": 0, "wr_applied": 0, "wr_pending": 0, "rd": 0,
            "rev_wr_tx": 0, "rev_wr_rx": 0, "rev_applied": 0, "rev_pending": 0, "rev_rd": 0}


class PcieMemHelpersTest(unittest.TestCase):
    """Plan Q.4 pure helpers: the boundary's PRSNT level and MEM counters, the switch, the drain predicate, stop lines."""

    @staticmethod
    def _boundary(tx, rx, prsnt=0):
        return {"prsnt": prsnt, "ap": {"wr_tx": tx, "rd": 0, "rev_wr_rx": 0, "rev_pending": 0, "rev_rd": 0},
                "cp": {"wr_rx": rx, "wr_applied": 0, "wr_pending": 0, "rd": 0, "rev_wr_tx": 0, "rev_rd": 0},
                "mem_window": True}

    def test_boundary_reads_prsnt_and_the_counters_of_both_ends_or_none(self):
        ap = _boundary_json(mem_window=True, pcie_mem={"wr_tx": 4, "rd": 1})
        cp = _boundary_json(prsnt=1, pcie_mem={"wr_rx": 4, "wr_applied": 3, "wr_pending": 1, "rd": 1})
        self.assertEqual(a6700.pcie_boundary(ap, cp), {
            "prsnt": 1, "ap": {"wr_tx": 4, "rd": 1},
            "cp": {"wr_rx": 4, "wr_applied": 3, "wr_pending": 1, "rd": 1}, "mem_window": True})
        older = a6700.pcie_boundary(_boundary_json(), _boundary_json(prsnt=True))   # a bool is not a level
        self.assertEqual(older, {"prsnt": None, "ap": None, "cp": None, "mem_window": None})

    def test_staggering_needs_a_driven_prsnt_and_both_counter_sets(self):
        self.assertTrue(a6700.stagger_due(self._boundary(0, 0, prsnt=1)))       # CP drives P0.21 high: endpoint ready
        self.assertFalse(a6700.stagger_due(self._boundary(0, 0, prsnt=0)))      # pulled down: parallel
        self.assertFalse(a6700.stagger_due({**self._boundary(0, 0), "prsnt": None}))   # no prsnt: today
        self.assertFalse(a6700.stagger_due({**self._boundary(0, 0), "ap": None}))     # pcie-mem-link off on the AP
        self.assertFalse(a6700.stagger_due({**self._boundary(0, 0), "cp": None}))

    def test_drained_means_every_posted_write_has_arrived(self):
        self.assertTrue(a6700.pcie_drained(self._boundary(2, 2)))
        self.assertFalse(a6700.pcie_drained(self._boundary(2, 1)))   # one write still on the link
        # plan AM: a reverse store or pulse the CP sent is part of the drain too
        reverse = self._boundary(2, 2)
        reverse["cp"]["rev_wr_tx"] = 1
        self.assertFalse(a6700.pcie_drained(reverse))
        reverse["ap"]["rev_wr_rx"] = 1
        self.assertTrue(a6700.pcie_drained(reverse))

    def test_reverse_applied_means_nothing_pending_at_the_ap(self):
        boundary = self._boundary(0, 0)
        boundary["cp"]["rev_wr_tx"], boundary["ap"]["rev_wr_rx"], boundary["ap"]["rev_pending"] = 2, 2, 2
        self.assertFalse(a6700.reverse_applied(boundary))
        boundary["ap"]["rev_pending"] = 0
        self.assertTrue(a6700.reverse_applied(boundary))
        boundary["ap"]["rev_wr_rx"] = 1                               # one CP record has not arrived yet
        self.assertFalse(a6700.reverse_applied(boundary))

    def test_mem_counts_flatten_both_ends_and_both_pairs(self):
        boundary = a6700.pcie_boundary(
            _boundary_json(pcie_mem={"wr_tx": 3, "wr_rx": 0, "rd": 1, "rev_wr_tx": 0, "rev_wr_rx": 2, "rev_rd": 0,
                                     "wr_applied": 0, "wr_pending": 0, "rev_applied": 1, "rev_pending": 0}),
            _boundary_json(prsnt=1, pcie_mem={"wr_tx": 0, "wr_rx": 3, "rd": 0, "rev_wr_tx": 2, "rev_wr_rx": 0,
                                              "rev_rd": 1, "wr_applied": 3, "wr_pending": 0, "rev_applied": 0,
                                              "rev_pending": 0}))
        counts = a6700.mem_counts(boundary)
        self.assertEqual(counts["ap.wr_tx"], 3)
        self.assertEqual(counts["cp.rev_wr_tx"], 2)
        self.assertEqual(counts["ap.rev_wr_rx"], 2)
        self.assertNotIn("ap.rev_applied", counts)                     # applied and pending are not traffic
        self.assertIsNone(a6700.mem_counts({"ap": None, "cp": None}))

    def test_stop_lines_name_the_two_fail_stops_and_nothing_else(self):
        timeout = ("a6700-spi0 (AP master): pcie-mem-timeout: the CP did not answer a load within 10 s "
                   "(host safety); the VM is stopped")
        unstaggered = ("a6700-spi0 (CP slave): pcie-mem-unstaggered: posted store arrived while the CP runs "
                       "(plan Q.4); the VM is stopped")
        completion = "pcie-mem: MEM load at 0xb0fe0a000 to a CP MMIO address: completion UR (all ones), logged"
        reverse = ("a6700-spi0 (AP master): pcie-mem-reverse-address: store of 4 byte(s) at 0x100000000 from CP pc "
                   "0x1234: bus high word is not 0x8; the VM is stopped")
        self.assertEqual(a6700.pcie_mem_stop(timeout), ("pcie-mem-timeout", timeout))
        self.assertEqual(a6700.pcie_mem_stop(reverse), ("pcie-mem-reverse-address", reverse))   # plan AM: named reverse stop
        self.assertEqual(a6700.pcie_mem_stop("boot\n" + unstaggered + "\n"), ("pcie-mem-unstaggered", unstaggered))
        self.assertIsNone(a6700.pcie_mem_stop(completion + "\n"))
        self.assertIsNone(a6700.pcie_mem_stop("a6700-sio: SIO-TIMEOUT: Darwin did not answer XFER #4\n"))


class _FakeProc:
    """A machine process stand-in that never exits."""

    def poll(self):
        return None


class _Member:
    """A QMP client stand-in for lockstep. A member runs one epoch of its clock (one quantum) when it is pumped after a
    cont, then reports STOP at that boundary. Every cont and run is appended to ``trace``. The AP posts ``writes`` MEM
    writes per epoch from epoch ``writes_from`` on; they reach the CP's received counter one per CP boundary read
    (``stuck``: never)."""

    def __init__(self, name, trace, *, pcie=None, prsnt_from=None, power_gate=False, mem_window=None, sio=False):
        self.name, self.trace = name, trace
        self.pcie, self.prsnt_from, self.power_gate, self.mem_window = pcie, prsnt_from, power_gate, mem_window
        self.peer = None
        self.writes, self.writes_from = 0, 0
        self.in_flight, self.stuck = 0, False
        self.rev_in_flight, self.rev_stuck = 0, False      # plan AM: the CP's reverse writes on the link (to the AP)
        self.cont_with_writes_in_flight = []
        self.quantum = a6700.QUANTUM_NS
        self._epoch, self._vclock, self._stops, self._running = 0, 0, 0, False
        # plan U: SIO cut stops and the stamped link's counters (fake): the AP cuts cut_budget stops per epoch; Darwin
        # (follow = the AP) runs the same cut stops; sio=True reports the queue keys of the stamped link.
        self.cut_budget, self.cut_left, self.last_cut = 0, 0, False
        self.follow, self.sio_peer, self.sio = None, None, sio
        self.sio_tx = self.sio_rx = self.sio_queued = self.sio_applied = 0
        self.runs, self.exit_on_run, self.offset = 0, None, None
        # a cut advances the clock inside the epoch; the full stop then lands on the boundary (start + quantum)
        self._cut_adv, self.fixed_quantum, self.requested_quantum = 0, False, None

    def epoch(self):
        return self._epoch

    def vclock_ns(self):
        return self._vclock

    def status(self):
        return "running" if self._running else "paused"

    def pump(self):
        if not self._running:
            return
        self._running = False
        self.runs += 1
        if self.exit_on_run == self.runs:
            raise a6700.MachineExit(f"{self.name} exited (fake) on its run {self.runs}")
        self._stops += 1
        if self.follow is not None:
            cut = self.follow.last_cut               # Darwin runs the same cut stops as the AP (plan U.2)
        else:
            cut = self.cut_left > 0 and self.quantum > a6700.Q_SIO_NS
            self.cut_left -= 1 if cut else 0
        self.last_cut = cut
        if cut:
            self._vclock += a6700.Q_SIO_NS
            self._cut_adv += a6700.Q_SIO_NS
            self.trace.append(("cut", self.name))
            if self.sio_peer is not None:            # the AP's XFER: received and answered by Darwin at once
                self.sio_tx += 1
                self.sio_rx += 1
                self.sio_applied += 1
                self.sio_peer.sio_rx += 1
                self.sio_peer.sio_tx += 1
                self.sio_peer.sio_queued += 1
            elif self.follow is not None:            # Darwin applies that frame at its stamp
                self.sio_queued -= 1
                self.sio_applied += 1
            return
        self._epoch += 1
        self._vclock += self.quantum - self._cut_adv
        self._cut_adv = 0
        self.trace.append(("run", self.name))
        if self.name == "ap":
            self.cut_left = self.cut_budget
        if self.writes and self._epoch >= self.writes_from:
            self.pcie["wr_tx"] += self.writes
            self.peer.in_flight += self.writes

    def take_events(self, name):
        if name != "STOP":
            return 0
        self._stops, hits = 0, self._stops
        return hits

    def send_requests(self, cmds, expect_reply=True):
        assert cmds == [("cont", None)] and not expect_reply, cmds
        self._cont()

    def command(self, name, args=None):
        if name == "cont":
            self._cont()
            return {}
        if name == "query-status":
            return {"status": self.status()}
        if name == "qom-set" and args["property"] == "sio-vclock-offset-ns":
            self.offset = args["value"]
            return {}
        if name == "qom-set" and args["property"] == "spi0-apply":      # plan AM: the AP applies at its boundary
            self.pcie["rev_applied"] += self.pcie["rev_pending"]
            self.pcie["rev_pending"] = 0
            return {}
        if name == "qom-set" and args["property"] == "timebase-quantum-ns":
            if self.fixed_quantum:                   # the cut tests keep the epoch length and record the request
                self.requested_quantum = args["value"]
            else:
                self.quantum = args["value"]
            return {}
        if name == "qom-get" and args == a6700.BOUNDARY_GET:
            return self._sample()
        raise AssertionError(f"{self.name}: unexpected {name} {args}")

    def _cont(self):
        self.trace.append(("cont", self.name))
        if self.name == "cp" and self.in_flight:
            self.cont_with_writes_in_flight.append(self._epoch)
        self._running = True

    def _sio_sample(self):
        if not self.sio:
            return {"tx": 0, "rx": 0}
        return {"tx": self.sio_tx, "rx": self.sio_rx, "queued": self.sio_queued, "applied": self.sio_applied, "due": 0}

    def _sample(self):
        if self.name == "cp" and self.in_flight and not self.stuck:
            self.in_flight -= 1
            self.pcie["wr_rx"] += 1
        if self.name == "ap" and self.rev_in_flight and not self.rev_stuck:     # plan AM: one reverse write arrives
            self.rev_in_flight -= 1
            self.pcie["rev_wr_rx"] += 1
            self.pcie["rev_pending"] += 1
        sample = {"status": self.status(), "vclock_ns": self._vclock, "icount": 0, "link": None,
                  "spi0": {"tx": 0, "rx": 0, "queued": 0, "pending": 0},
                  "sio": self._sio_sample()}
        if self.power_gate:
            sample["power_gate"] = {"state": 1, "seton": True}
        if self.pcie is not None:
            sample["pcie_mem"] = dict(self.pcie)
        if self.mem_window is not None:
            sample["mem_window"] = self.mem_window
        if self.prsnt_from is not None:
            sample["prsnt"] = 1 if self._epoch >= self.prsnt_from else 0   # pulled down until the CP drives it (R.1)
        return json.dumps(sample)


class ReverseDrainTest(unittest.TestCase):
    """Plan AM: the AP applies the CP's reverse records at its boundary; drain_rev polls until they have all arrived and
    issues spi0-apply on the AP (fake ends, no QEMU)."""

    @staticmethod
    def _ends(rev_writes=0, stuck=False):
        trace = []
        ap = _Member("ap", trace, pcie=dict(_AP_PCIE))
        cp = _Member("cp", trace, pcie=dict(_CP_PCIE))
        cp.pcie["rev_wr_tx"] = rev_writes          # the CP sent them in its epoch; the AP's chardev receives them
        ap.rev_in_flight, ap.rev_stuck = rev_writes, stuck
        return {"ap": ap, "cp": cp}

    def test_the_drain_applies_every_reverse_record_at_the_ap_boundary(self):
        clients = self._ends(rev_writes=2)
        drained = a6700.drain_rev(clients, budget_s=5)
        self.assertFalse(drained["timed_out"])
        self.assertEqual(drained["counts"]["ap"]["rev_wr_rx"], 2)
        self.assertEqual(drained["counts"]["ap"]["rev_pending"], 0)
        self.assertEqual(drained["counts"]["ap"]["rev_applied"], 2)

    def test_nothing_to_apply_returns_at_once(self):
        drained = a6700.drain_rev(self._ends(rev_writes=0), budget_s=5)
        self.assertFalse(drained["timed_out"])
        self.assertEqual(drained["polls"], 1)

    def test_reverse_records_that_never_arrive_are_a_drain_timeout(self):
        drained = a6700.drain_rev(self._ends(rev_writes=1, stuck=True), budget_s=0.02)
        self.assertTrue(drained["timed_out"])
        self.assertEqual(drained["counts"]["ap"]["rev_wr_rx"], 0)


class PcieDrainTest(unittest.TestCase):
    """Plan Q.4.1 (b): the drain polls the AP's and the CP's MEM counters while the CP is paused (fake ends)."""

    @staticmethod
    def _ends(in_flight=0, stuck=False, cp_counters=True):
        trace = []
        ap = _Member("ap", trace, pcie={**_AP_PCIE, "wr_tx": in_flight})
        cp = _Member("cp", trace, pcie=dict(_CP_PCIE) if cp_counters else None)
        cp.in_flight, cp.stuck = in_flight, stuck
        return {"ap": ap, "cp": cp}

    def test_the_drain_returns_once_every_posted_write_has_arrived(self):
        drained = a6700.drain_pcie(self._ends(in_flight=2), budget_s=5)
        self.assertFalse(drained["timed_out"])
        self.assertEqual(drained["polls"], 2)     # one write arrives per CP read: the second read sees both
        self.assertEqual(drained["counts"]["cp"]["wr_rx"], 2)
        self.assertEqual(drained["counts"]["ap"]["wr_tx"], 2)

    def test_writes_that_never_arrive_are_a_drain_timeout(self):
        drained = a6700.drain_pcie(self._ends(in_flight=1, stuck=True), budget_s=0.02)
        self.assertTrue(drained["timed_out"])
        self.assertEqual(drained["counts"]["cp"]["wr_rx"], 0)
        self.assertGreaterEqual(drained["host_s"], 0.02)

    def test_a_binary_without_the_mem_counters_is_an_error(self):
        with self.assertRaises(a6700.TimebaseError):
            a6700.drain_pcie(self._ends(cp_counters=False), budget_s=5)


class StaggeredLockstepTest(unittest.TestCase):
    """Plan Q.4 on fake members (no QEMU): parallel epochs, the switch at the CP's PRSNT, the staggered order (AP and
    Darwin, drain, CP), the drain timeout, the AP's stop lines. Each member runs one quantum per pump."""

    SWITCH = 2     # the CP reports prsnt 1 from its epoch 2 on; the AP's MEM writes start in the next epoch

    def _lockstep(self, *, prsnt_from=None, pcie=True, budget_ns=20_000_000, ap_log=""):
        trace = []
        cp_pcie = dict(_CP_PCIE) if pcie else None
        ap_pcie = dict(_AP_PCIE) if pcie else None
        dw = _Member("dw", trace, power_gate=True)
        cp = _Member("cp", trace, pcie=cp_pcie, prsnt_from=prsnt_from)
        ap = _Member("ap", trace, pcie=ap_pcie, mem_window=True if pcie else None)
        ap.peer = cp
        if pcie and prsnt_from is not None:
            ap.writes, ap.writes_from = 2, prsnt_from + 1
        clients = {"dw": dw, "cp": cp, "ap": ap}
        procs = {name: _FakeProc() for name in clients}
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "ap.log").write_text(ap_log, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                result = a6700.lockstep(clients, procs, budget_ns, time.monotonic() + 60, {"signal": False}, run)
        return result, trace, clients

    @staticmethod
    def _expected(boundaries: int, switch) -> list:
        """The cont and run order of the whole run without SIO cuts (plan U.2): the phase-1 gate, then per epoch the AP
        first; before the switch the CP runs alongside the AP; from the switch on the CP runs after the AP (the drain);
        Darwin runs to the boundary last (plan AR: after the CP, whose SIO cut stops it follows)."""
        out = [("cont", "dw"), ("run", "dw")]
        for epoch in range(1, boundaries + 1):
            if switch is not None and epoch > switch:
                out += [("cont", "ap"), ("run", "ap"), ("cont", "cp"), ("run", "cp"), ("cont", "dw"), ("run", "dw")]
            else:
                out += [("cont", "ap"), ("cont", "cp"), ("run", "ap"), ("run", "cp"), ("cont", "dw"), ("run", "dw")]
        return out

    def test_a_binary_without_the_keys_keeps_the_parallel_epochs(self):
        result, trace, _ = self._lockstep(pcie=False)
        self.assertEqual(result["reason"], "budget")
        self.assertEqual(result["stagger"], None)
        self.assertEqual(result["pcie_mem"], {"prsnt": None, "ap": None, "cp": None, "mem_window": None})
        self.assertEqual(trace, self._expected(result["boundaries"], None))

    def test_the_prsnt_net_without_the_mem_link_stays_parallel(self):
        result, trace, _ = self._lockstep(prsnt_from=self.SWITCH, pcie=False)
        self.assertEqual(result["reason"], "budget")
        self.assertEqual(result["stagger"], None)
        self.assertEqual(trace, self._expected(result["boundaries"], None))

    def test_staggered_epochs_run_the_ap_then_drain_then_the_cp_then_darwin(self):
        result, trace, clients = self._lockstep(prsnt_from=self.SWITCH)
        boundaries = result["boundaries"]
        self.assertEqual(result["reason"], "budget")
        self.assertGreater(boundaries, self.SWITCH + 1)
        self.assertEqual(result["stagger"], {"from_epoch": self.SWITCH, "epochs": boundaries - self.SWITCH})
        self.assertEqual(trace, self._expected(boundaries, self.SWITCH))
        self.assertEqual(clients["cp"].cont_with_writes_in_flight, [])     # every AP write had arrived before a CP cont
        ap, cp = result["pcie_mem"]["ap"], result["pcie_mem"]["cp"]
        self.assertEqual((result["pcie_mem"]["prsnt"], ap["wr_tx"]), (1, cp["wr_rx"]))
        self.assertGreater(ap["wr_tx"], 0)

    def test_a_drain_timeout_stops_the_run_as_link_drain_timeout(self):
        timed_out = {"polls": 1, "host_s": 10.0, "timed_out": True, "counts": {}}
        with mock.patch.object(a6700, "drain_pcie", return_value=timed_out):
            result, trace, _ = self._lockstep(prsnt_from=self.SWITCH)
        self.assertEqual(result["reason"], "link-drain-timeout")
        self.assertIn("not drained", result["detail"])
        self.assertEqual(result["boundaries"], self.SWITCH)
        self.assertEqual(trace[-1], ("run", "ap"))     # the AP reached the boundary; neither the CP nor Darwin was continued

    def test_a_pcie_mem_stop_line_in_the_ap_log_names_the_stop(self):
        timeout = ("a6700-spi0 (AP master): pcie-mem-timeout: the CP did not answer a load within 10 s "
                   "(host safety); the VM is stopped")
        unstaggered = ("a6700-spi0 (AP master): pcie-mem-unstaggered: a load while the CP runs: the epochs are not "
                       "staggered (plan Q.4); the VM is stopped")
        for line, reason in ((timeout, "pcie-mem-timeout"), (unstaggered, "pcie-mem-unstaggered")):
            with self.subTest(reason=reason):
                result, _, _ = self._lockstep(pcie=False, ap_log="boot\n" + line + "\n")
                self.assertEqual((result["reason"], result["detail"]), (reason, line))


class _SioEnd:
    """A fake end whose boundary sample carries one fixed sio pair (plan U.1 counters)."""

    def __init__(self, pair):
        self.pair = pair

    def command(self, name, args=None):
        assert name == "qom-get", name
        return json.dumps({"sio": dict(self.pair)})


class SioDrainTest(unittest.TestCase):
    """Plan U.1/U.2: the sio counters, the policy from them, the pre and post drain predicates (fake ends)."""

    @staticmethod
    def _pair(tx=0, rx=0, queued=0, applied=0, due=0):
        return {"tx": tx, "rx": rx, "queued": queued, "applied": applied, "due": due}

    def test_the_sample_reads_the_queue_keys_or_reports_none(self):
        full = json.dumps({"sio": self._pair(1, 1, 0, 1)})
        self.assertEqual(a6700.sio_counts(full), self._pair(1, 1, 0, 1))
        self.assertIsNone(a6700.sio_counts(json.dumps({"sio": {"tx": 1, "rx": 1}})))
        # plan Y follow-up: a sample without the due counter (an older binary) is not a drain sample
        self.assertIsNone(a6700.sio_counts(json.dumps({"sio": {"tx": 1, "rx": 1, "queued": 0, "applied": 1}})))

    def test_the_policy_is_the_binary_option_and_a_half_pair_is_a_fault(self):
        on = json.dumps({"sio": self._pair()})
        off = json.dumps({"sio": {"tx": 0, "rx": 0}})
        self.assertEqual(a6700.sio_policy({"ap": on, "dw": on}), "boundary-apply")
        self.assertEqual(a6700.sio_policy({"ap": off, "dw": off}), "on-arrival")
        with self.assertRaises(a6700.TimebaseError):
            a6700.sio_policy({"ap": on, "dw": off})
        # plan Y follow-up: queue counters without "due" (a binary before the follow-up) are refused, not on-arrival
        before = json.dumps({"sio": {"tx": 0, "rx": 0, "queued": 0, "applied": 0}})
        with self.assertRaises(a6700.TimebaseError):
            a6700.sio_policy({"ap": before, "dw": before})

    def test_the_pre_drain_needs_every_xfer_received_and_the_post_drain_no_due_event(self):
        received = {"ap": self._pair(tx=2), "dw": self._pair(rx=2, queued=1, due=1)}
        self.assertTrue(a6700.sio_received(received))
        self.assertFalse(a6700.sio_drained(received))                    # Darwin has a frame event due before its clock
        self.assertFalse(a6700.sio_received({"ap": self._pair(tx=2), "dw": self._pair(rx=1)}))
        self.assertTrue(a6700.sio_drained({"ap": self._pair(tx=2), "dw": self._pair(rx=2, queued=0)}))
        # plan Y follow-up: a frame in flight across a full boundary (queued 1, its later events not due) is drained
        spanning = {"ap": self._pair(tx=2), "dw": self._pair(rx=2, queued=1, due=0)}
        self.assertTrue(a6700.sio_drained(spanning))

    def test_storage_from_refuses_an_emmc_input_override(self):
        with self.assertRaises(a6700.PowerOnError) as cm:
            a6700.earlier_storage("earlier-run", {"emmc_user": "other"})
        self.assertIn("emmc_user", str(cm.exception))

    def test_the_cps_frames_count_with_the_aps_at_darwin_and_its_answer_is_sent_at_the_end(self):
        # plan AR: dw.rx = ap.tx + cp.tx; after Darwin's part of a CP cut stop every received XFER is answered
        counts = {"ap": self._pair(tx=2), "cp": self._pair(tx=2), "dw": self._pair(rx=4, tx=3)}
        self.assertTrue(a6700.sio_received(counts))
        self.assertFalse(a6700.sio_received({**counts, "dw": self._pair(rx=3)}))
        self.assertFalse(a6700.sio_answered(counts))
        self.assertTrue(a6700.sio_answered({**counts, "dw": self._pair(rx=4, tx=4)}))
        ends = {"ap": _SioEnd(self._pair(tx=2)), "cp": _SioEnd(self._pair(tx=2)), "dw": _SioEnd(self._pair(rx=4, tx=3))}
        self.assertTrue(a6700.drain_sio(ends, pre=False, budget_s=0.02, answered=True)["timed_out"])
        self.assertFalse(a6700.drain_sio(ends, pre=False, budget_s=0.02)["timed_out"])   # a boundary needs no answer

    def test_a_frame_in_flight_across_a_full_boundary_passes_the_boundary_drain(self):
        # plan Y follow-up: the boundary falls inside the frame's T (174 us for a 128-byte frame). Darwin fired the
        # events due before the boundary and holds the rest (queued 1, due 0): the boundary drain passes at once and the
        # frame keeps its later stamps. A due event that did not fire is still the timeout the drain exists for.
        ends = {"ap": _SioEnd(self._pair(tx=2)), "dw": _SioEnd(self._pair(rx=2, queued=1, due=0))}
        at_boundary = a6700.drain_sio(ends, pre=False, budget_s=0.02)
        self.assertFalse(at_boundary["timed_out"])
        self.assertEqual(at_boundary["polls"], 1)
        self.assertEqual(at_boundary["counts"]["dw"]["queued"], 1)
        ends["dw"] = _SioEnd(self._pair(rx=2, queued=1, due=1))
        self.assertTrue(a6700.drain_sio(ends, pre=False, budget_s=0.02)["timed_out"])

    def test_pre_drain_passes_at_once_and_the_post_drain_waits_for_the_apply(self):
        ends = {"ap": _SioEnd(self._pair(tx=1, rx=1)), "dw": _SioEnd(self._pair(rx=1, queued=1, due=1))}
        pre = a6700.drain_sio(ends, pre=True, budget_s=5)
        self.assertFalse(pre["timed_out"])
        self.assertEqual(pre["polls"], 1)
        post = a6700.drain_sio(ends, pre=False, budget_s=0.02)
        self.assertTrue(post["timed_out"])
        self.assertEqual(post["counts"]["dw"]["due"], 1)

    def test_a_frame_that_never_arrives_is_a_drain_timeout_at_the_pre_drain(self):
        ends = {"ap": _SioEnd(self._pair(tx=1)), "dw": _SioEnd(self._pair(rx=0))}
        self.assertTrue(a6700.drain_sio(ends, pre=True, budget_s=0.02)["timed_out"])

    def test_a_per_character_frame_counts_as_applied_only_after_its_last_event(self):
        # plan Y.2: Darwin keeps the frame queued, with events due, through its character events and reports it applied
        # after the last one; the post drain waits for due == 0 (the fake fires the last event at poll 6)
        class _CharEvents(_SioEnd):
            def __init__(self, events):
                self.left = events

            def command(self, name, args=None):
                assert name == "qom-get", name
                if self.left:
                    self.left -= 1
                    return json.dumps({"sio": {"tx": 0, "rx": 1, "queued": 1, "applied": 0, "due": 1}})
                return json.dumps({"sio": {"tx": 0, "rx": 1, "queued": 0, "applied": 1, "due": 0}})

        ends = {"ap": _SioEnd(self._pair(tx=1)), "dw": _CharEvents(events=5)}
        post = a6700.drain_sio(ends, pre=False, budget_s=5)
        self.assertFalse(post["timed_out"])
        self.assertEqual(post["polls"], 6)
        self.assertEqual(post["counts"]["dw"], self._pair(rx=1, applied=1))
        self.assertFalse(a6700.sio_drained({"ap": self._pair(tx=1), "dw": self._pair(rx=1, queued=1, due=1)}))


class SioQuantumTest(unittest.TestCase):
    """Plan U.2.2: SPI0 traffic wins (Q_SPI_NS); SIO traffic within SIO_RECENT_NS holds Q_SIO_NS; otherwise the quantum
    doubles up to the maximum."""

    def test_spi0_traffic_wins_over_sio(self):
        self.assertEqual(a6700.sio_quantum_ns(a6700.Q_SIO_NS, True, True, a6700.Q_MAX_NS), a6700.Q_SPI_NS)

    def test_sio_recent_holds_the_fixed_sio_quantum_without_doubling(self):
        self.assertEqual(a6700.sio_quantum_ns(a6700.QUANTUM_NS, False, True, a6700.Q_MAX_NS), a6700.Q_SIO_NS)
        self.assertEqual(a6700.sio_quantum_ns(a6700.Q_SIO_NS, False, True, a6700.Q_MAX_NS), a6700.Q_SIO_NS)

    def test_quiet_epochs_double_from_the_sio_quantum_up_to_the_maximum(self):
        quantum, seen = a6700.Q_SIO_NS, []
        for _ in range(12):
            quantum = a6700.sio_quantum_ns(quantum, False, False, a6700.Q_MAX_NS)
            seen.append(quantum)
        self.assertEqual(seen[:3], [500_000, 1_000_000, 2_000_000])
        self.assertEqual(seen[-1], a6700.Q_MAX_NS)


class LineBoundaryTest(unittest.TestCase):
    """While the CP's link is live the epochs stay short, so Darwin's P09 line reaches the CP in time."""

    def test_epochs_are_capped_only_while_cp_frames_are_recent(self):
        long, frame = a6700.Q_MAX_NS, 1_000_000_000
        self.assertEqual(a6700.line_quantum_ns(long, frame, frame + 16_000_000), a6700.Q_CP_LINK_NS)
        self.assertEqual(a6700.line_quantum_ns(1_000, frame, frame), 1_000)
        self.assertEqual(a6700.line_quantum_ns(long, frame, frame + a6700.CP_LINK_RECENT_NS + 1), long)
        self.assertEqual(a6700.line_quantum_ns(long, None, frame), long)

    def test_a_boundary_falls_before_the_line_limit_when_no_newer_cp_frame_came(self):
        frame, step = 1_000_000_000, a6700.Q_CP_LINK_NS
        limit = frame + a6700.CP_LINE_TICK_NS
        near = limit - a6700.CP_LINE_MARGIN_NS - 123_000
        self.assertEqual(a6700.line_quantum_ns(step, frame, near), 123_000)
        self.assertEqual(a6700.line_quantum_ns(step, frame, limit - a6700.CP_LINE_MARGIN_NS - 1), a6700.Q_SPI_NS)
        # elsewhere the epochs are the old ones, before and after the limit
        self.assertEqual(a6700.line_quantum_ns(step, frame, near - step), step)
        self.assertEqual(a6700.line_quantum_ns(step, frame, limit), step)


class SioBoundaryStopTest(unittest.TestCase):
    """Plan U.1.2 / U.2: Darwin's named fail-stops in dw.log; other Darwin refusals and the AP's lines are not these."""

    def test_names_the_darwin_sio_stops_and_nothing_else(self):
        stale = ("sony-a6700-darwin: REFUSE sio-stale-answer: XFER seq 7 (stamp 1 ns) answered 00, the TX FIFO shifted "
                 "01 at its stamp (the answer and the applied bytes differ) (icount 3); stopping the run")
        other = "sony-a6700-darwin: REFUSE mfs0: UART transmit data 0x41 is not modelled (icount 3); stopping the run"
        ap = "a6700-sio: SIO-PEER-CLOSED: the Darwin side closed the link"
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            self.assertIsNone(a6700.sio_boundary_stop(run))            # no dw.log yet
            (run / "dw.log").write_text("boot\n" + other + "\n" + ap + "\n", encoding="utf-8")
            self.assertIsNone(a6700.sio_boundary_stop(run))
            (run / "dw.log").write_text("boot\n" + other + "\n" + stale + "\n", encoding="utf-8")
            self.assertEqual(a6700.sio_boundary_stop(run), ("sio-stale-answer", stale))

    def test_a_frame_that_reaches_the_sio_cut_is_named(self):
        # plan Y.1: T at or past A6700_SIO_CUT_NS is refused by Darwin (the AP refuses it as LINK-REFUSE)
        cut = ("sony-a6700-darwin: REFUSE sio-frame-past-cut: XFER seq 3 duration 250000 ns reaches the SIO cut "
               "(plan Y.1) (icount 9); stopping the run")
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "dw.log").write_text("boot\n" + cut + "\n", encoding="utf-8")
            self.assertEqual(a6700.sio_boundary_stop(run), ("sio-frame-past-cut", cut))


class SioCutLockstepTest(unittest.TestCase):
    """Plan U.2 on fake members: the AP's SIO cut stops, each followed by Darwin to the same stop, the sub-epochs, the
    drains, the offset set while paused, and the fail-stops named by Darwin's log."""

    CUTS = 1

    def _lockstep(self, *, cuts=CUTS, budget_ns=3_000_000, exit_on_dw_run=None, dw_log=""):
        trace = []
        dw = _Member("dw", trace, power_gate=True, sio=True)
        cp = _Member("cp", trace)
        ap = _Member("ap", trace, sio=True)
        ap.cut_budget, ap.cut_left = cuts, cuts
        ap.sio_peer, dw.follow = dw, ap
        for member in (dw, cp, ap):                # the fake keeps the epoch length; the launcher's request is recorded
            member.fixed_quantum = True
        dw.exit_on_run = exit_on_dw_run
        clients = {"dw": dw, "cp": cp, "ap": ap}
        procs = {name: _FakeProc() for name in clients}
        with tempfile.TemporaryDirectory() as tmp:
            run = Path(tmp)
            (run / "dw.log").write_text(dw_log, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                result = a6700.lockstep(clients, procs, budget_ns, time.monotonic() + 60, {"signal": False}, run)
        return result, trace, clients

    @staticmethod
    def _expected(boundaries: int) -> list:
        """One cut in every epoch: the AP runs to its cut, Darwin runs to the same stop, the AP runs on to the boundary,
        the CP runs, then Darwin runs to the boundary."""
        out = [("cont", "dw"), ("run", "dw")]
        for _ in range(boundaries):
            out += [("cont", "ap"), ("cont", "cp"), ("cut", "ap"), ("cont", "dw"), ("cut", "dw"),
                    ("cont", "ap"), ("run", "ap"), ("run", "cp"), ("cont", "dw"), ("run", "dw")]
        return out

    def test_each_ap_cut_is_followed_by_darwin_to_the_same_stop_before_the_ap_goes_on(self):
        result, trace, clients = self._lockstep()
        self.assertEqual(result["reason"], "budget")
        self.assertEqual(result["sio_policy"], "boundary-apply")
        self.assertEqual(clients["dw"].offset, a6700.QUANTUM_NS)          # the phase-1 offset, set while paused
        self.assertEqual(trace, self._expected(result["boundaries"]))
        self.assertEqual(result["sio_cuts"], result["boundaries"])        # one frame per epoch, one cut each
        self.assertEqual(result["quantum_ns"], a6700.Q_SIO_NS)            # SIO traffic holds the SIO quantum
        self.assertEqual(clients["ap"].requested_quantum, a6700.Q_SIO_NS)  # and the members are set to it
        self.assertEqual(result["sio_counters"]["dw"]["queued"], 0)

    def test_a_darwin_refusal_in_its_log_is_the_stop_reason(self):
        line = ("sony-a6700-darwin: REFUSE sio-unstaggered: XFER seq 1 arrived while Darwin runs (the epoch is not "
                "staggered, plan U.2) (icount 9); stopping the run")
        result, _, _ = self._lockstep(exit_on_dw_run=2, dw_log="boot\n" + line + "\n")
        self.assertEqual((result["reason"], result["detail"]), ("sio-unstaggered", line))

    def test_an_undrained_cut_is_a_drain_timeout_and_nothing_follows_it(self):
        timed_out = {"polls": 1, "host_s": 10.0, "timed_out": True, "counts": {}}
        with mock.patch.object(a6700, "drain_sio", return_value=timed_out):
            result, trace, _ = self._lockstep()
        self.assertEqual(result["reason"], "link-drain-timeout")
        self.assertEqual(trace[-1], ("cut", "ap"))                        # Darwin was not run to the cut

    def test_the_stamped_link_without_cuts_is_the_epoch_order_of_the_parallel_runs(self):
        result, trace, _ = self._lockstep(cuts=0)
        self.assertEqual(result["sio_cuts"], 0)
        self.assertEqual(trace, StaggeredLockstepTest._expected(result["boundaries"], None))


class HostTimeTest(unittest.TestCase):
    def test_epochs_go_to_their_size_class_and_guest_100ms(self):
        host = a6700.HostTime()
        host.boundary(None, 0, now=10.0)
        host.boundary(1_000, 1_000, now=11.0)
        host.boundary(20_000_000, 120_000_000, now=13.0)     # starts in the first 100 ms of guest time
        host.boundary(250_000, 120_250_000, now=13.5)
        report = host.report()
        self.assertEqual({k: (v["epochs"], v["host_s"]) for k, v in report["epoch_classes"].items()},
                         {"<=1us": (1, 1.0), ">1ms": (1, 2.0), "<=250us": (1, 0.5)})
        self.assertEqual(report["host_s_per_guest_100ms"], [3.0, 0.5])


class CpSioCutTest(unittest.TestCase):
    """Plan AR: the CP's stop that does not end its epoch is the cut at the end of its SIO frame; Darwin follows it and
    the CP goes on, once per frame block (two per 256-byte request), until the CP reaches the boundary."""

    def test_each_cut_stop_of_the_cp_is_followed_by_darwin_before_the_cp_goes_on(self):
        trace = []

        class Cp:
            def send_requests(self, cmds, expect_reply=True):
                trace.append("cont cp")

        def follow(clients, procs, gate, result, master="ap"):
            trace.append(f"follow {master}")
            return True

        with mock.patch.object(a6700, "stop_epoch", side_effect=[4, 4, 5]), \
                mock.patch.object(a6700, "wait_stop", side_effect=lambda *a, **k: trace.append("wait cp")), \
                mock.patch.object(a6700, "sio_follow", side_effect=follow):
            ok = a6700.cp_sio_cuts({"cp": Cp()}, {"cp": _FakeProc()}, {}, {}, 4)
        self.assertTrue(ok)
        self.assertEqual(trace, ["follow cp", "cont cp", "wait cp", "follow cp", "cont cp", "wait cp"])

    def test_a_cp_cut_just_before_the_boundary_leaves_darwin_at_the_boundary(self):
        """cn-bon8: epochs cp 32540, dw 32541 (gate frame) at an SIO cut. Last boundary 11438553644 ns, quantum 250000;
        the frame's end (not recorded in the run) lies less than SIO_SETTLE_NS before the next boundary."""
        gate = {"darwin_epochs_phase1": 54, "darwin_ns_at_ap_power_on": 54_000_000}
        boundary = 11_438_553_643 + 250_000
        conts = []

        class Member:
            def __init__(self, epoch, vclock):
                self.at = (epoch, vclock)

            def epoch(self):
                return self.at[0]

            def vclock_ns(self):
                return self.at[1]

            def status(self):
                return "paused"

            def send_requests(self, cmds, expect_reply=True):
                conts.append(cmds)

        cp = Member(32540, boundary - 40 + 1)
        dw = Member(32541 + 54, boundary + 54_000_000 + 12)
        clients = {"cp": cp, "dw": dw}
        drained = {"host_s": 0.0, "timed_out": False, "counts": {}}
        result = {"sio_drain_host_s_max": 0.0, "sio_cuts": 0, "reason": None}
        with mock.patch.object(a6700, "drain_sio", return_value=drained), \
                mock.patch.object(a6700, "wait_stop"):
            self.assertTrue(a6700.sio_follow(clients, {"dw": None}, gate, result, master="cp"), result.get("detail"))
            self.assertEqual(result["sio_cuts"], 1)
            conts.clear()
            cp.at = (32541, boundary + 1)
            a6700.darwin_boundary(clients, {"dw": None}, gate)
        self.assertEqual(conts, [])                                       # Darwin is not run a second epoch

    def test_darwin_runs_to_the_boundary_only_after_every_frame_has_arrived(self):
        """fast-11 (host load 50): the CP's frame 148 ended in the next epoch, so no cut followed it, and it reached Darwin
        after the continue (sio-unstaggered)."""
        order = []

        class Member:
            def __init__(self, epoch, sio):
                self.at, self.sio = epoch, sio

            def epoch(self):
                return self.at

            def send_requests(self, cmds, expect_reply=True):
                order.append("cont")
                self.at += 1

        def drain(clients, *, pre):
            order.append("drain")
            return {"timed_out": False}

        for cp_sent, want in ((148, ["drain", "cont"]), (147, ["cont"])):
            order.clear()
            clients = {"ap": Member(8, (22, 22)), "cp": Member(8, (cp_sent, 147)), "dw": Member(61, (169, 169))}
            with mock.patch.object(a6700, "drain_sio", side_effect=drain), mock.patch.object(a6700, "wait_stop"):
                a6700.darwin_boundary(clients, {"dw": None}, {"darwin_epochs_phase1": 54})
            self.assertEqual(order, want)

    def test_a_cp_stop_at_the_end_of_its_round_is_not_a_skew(self):
        """df-19: the frame ended at 13502959966 ns, the CP's parallel-time round at 13502960102; Darwin stops at the
        frame's end plus SIO_SETTLE_NS. More than a round late is still a skew."""
        gate = {"darwin_epochs_phase1": 54, "darwin_ns_at_ap_power_on": 54_000_000}
        end = 13_502_959_966

        class Member:
            def __init__(self, epoch, vclock):
                self.at = (epoch, vclock)

            def epoch(self):
                return self.at[0]

            def vclock_ns(self):
                return self.at[1]

            def status(self):
                return "paused"

            def send_requests(self, cmds, expect_reply=True):
                pass

        drained = {"host_s": 0.0, "timed_out": False, "counts": {}}
        for late, ok in ((136, True), (a6700.CP_CUT_LATE_NS + 100, False)):
            clients = {"cp": Member(7, end + late), "dw": Member(7 + 54, end + 64 + 54_000_000)}
            result = {"sio_drain_host_s_max": 0.0, "sio_cuts": 0, "reason": None}
            with mock.patch.object(a6700, "drain_sio", return_value=drained), mock.patch.object(a6700, "wait_stop"):
                self.assertEqual(a6700.sio_follow(clients, {"dw": None}, gate, result, master="cp"), ok, late)

    def test_darwin_stopped_at_a_stale_cut_is_continued_once_more(self):
        gate = {"darwin_epochs_phase1": 54, "darwin_ns_at_ap_power_on": 54_000_000}
        start, cut = 1_000_000, 1_500_000
        stops = [start + 54_000_000 + 20, cut + 54_000_000]      # the stale cut, then the frame's
        dw_ns = [0]

        class Member:
            def __init__(self, epoch, vclock):
                self.at, self.vclock = epoch, vclock

            def epoch(self):
                return self.at

            def vclock_ns(self):
                return self.vclock()

            def status(self):
                return "paused"

            def send_requests(self, cmds, expect_reply=True):
                dw_ns[0] = stops.pop(0)

        clients = {"ap": Member(10, lambda: cut), "dw": Member(64, lambda: dw_ns[0])}
        drained = {"host_s": 0.0, "timed_out": False, "counts": {}}
        result = {"sio_drain_host_s_max": 0.0, "sio_cuts": 0, "reason": None,
                  "vclock_ns": {"dw": start + 54_000_000}}
        with mock.patch.object(a6700, "drain_sio", return_value=drained), mock.patch.object(a6700, "wait_stop"):
            self.assertTrue(a6700.sio_follow(clients, {"dw": None}, gate, result), result.get("detail"))
        self.assertEqual(stops, [])

    def test_darwin_short_of_the_epoch_is_continued_at_most_twice(self):
        conts = []

        class Member:
            def epoch(self):
                return 5

            def send_requests(self, cmds, expect_reply=True):
                conts.append(cmds)

        with mock.patch.object(a6700, "wait_stop"):
            a6700.darwin_boundary({"cp": Member(), "dw": Member()}, {"dw": None}, {"darwin_epochs_phase1": 54})
        self.assertEqual(len(conts), 2)

    def test_a_failed_follow_ends_the_epoch_without_continuing_the_cp(self):
        with mock.patch.object(a6700, "stop_epoch", return_value=4), \
                mock.patch.object(a6700, "sio_follow", return_value=False):
            self.assertFalse(a6700.cp_sio_cuts({"cp": object()}, {}, {}, {}, 4))


if __name__ == "__main__":
    unittest.main()
