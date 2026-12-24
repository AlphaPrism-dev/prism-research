"""Offline checks for the ILCE-6700 Jiritsu RAM-chunk acquisition tool (no USB, no camera)."""
import hashlib
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_jiritsu_dump as dump

RAM = "/tmp_wbshd/a6700-" + "0123456789abcdef" * 2


class FakeDevice:
    """Records Senser packets and replies with a scripted Jiritsu status and payload."""

    def __init__(self, replies):
        self.replies = list(replies)
        self.sent = []

    def sendSenserPacket(self, pfunc, body):
        self.sent.append((pfunc, bytes(body)))
        status, payload = self.replies.pop(0)
        return 0, struct.pack("<I", status) + payload


class WorkerScriptTests(unittest.TestCase):
    def test_script_stays_in_declared_ram_and_removes_its_own_files(self):
        script = dump.worker_script(RAM).decode("ascii")
        self.assertIn(f"R={RAM}", script)
        self.assertIn(f"busybox rm -f {dump.LOADER} {dump.RUN_SH}", script)
        for forbidden in ("/setting", "ld.so.preload", "nflasha23", "mount ", "mkfs", "dd of=/dev"):
            self.assertNotIn(forbidden, script)

    def test_ram_directory_must_be_a_fresh_nonce_below_tmp_wbshd(self):
        for bad in ("/tmp/a6700-" + "0" * 32, RAM + "/x", "/tmp_wbshd/a6700-xyz", "/tmp_network/a6700-" + "0" * 32):
            with self.assertRaises(ValueError):
                dump.worker_script(bad)


class ChunkJobTests(unittest.TestCase):
    def test_job_is_a_bounded_read_only_dd_with_pad(self):
        job = dump.chunk_job("nflasha2", RAM, 4096 * 3, 4096 * 2).decode("ascii")
        self.assertIn("if=/dev/nflasha2", job)
        self.assertIn(f"of={RAM}/chunk", job)
        self.assertIn("skip=3 count=2", job)
        self.assertIn(f"printf END >>{RAM}/chunk", job)
        self.assertNotIn("of=/dev", job)

    def test_rejects_excluded_unknown_unaligned_and_out_of_range(self):
        for args in (("nflasha23", RAM, 0, 4096), ("nflasha99", RAM, 0, 4096), ("nflasha2", RAM, 1, 4096),
                     ("nflasha2", RAM, 0, 4097), ("nflasha2", RAM, 0, dump.CHUNK_BYTES + 4096),
                     ("nflasha13", RAM, 4194304, 4096), ("nflasha2", RAM, -4096, 4096)):
            with self.assertRaises(ValueError):
                dump.chunk_job(*args)

    def test_default_partitions_are_every_nonzero_partition_except_nflasha23(self):
        selected = set(dump.expand_partitions(dump.DEFAULT_PARTITIONS))
        self.assertEqual(selected, set(dump.ALL_PARTITIONS))
        self.assertTrue({"nflasha3", "nflasha5", "nflasha8", "nflasha15", "nflasha30"} <= selected)
        self.assertNotIn("nflasha23", selected)
        self.assertNotIn("nflasha23", dump.PARTITIONS)
        with self.assertRaises(ValueError):
            dump.expand_partitions(["all", "nflasha15"])
        with self.assertRaises(ValueError):
            dump.expand_partitions(["nflasha23"])

    def test_partition_sizes_match_live_proc_partitions_blocks(self):
        live_kib = {"nflasha1": 24512, "nflasha2": 20480, "nflasha3": 76800,
                    "nflasha4": 12288, "nflasha5": 307200, "nflasha6": 25600,
                    "nflasha7": 16384, "nflasha8": 65536, "nflasha10": 12288,
                    "nflasha11": 307200, "nflasha12": 40960, "nflasha13": 4096,
                    "nflasha15": 732160, "nflasha18": 20480, "nflasha22": 66560,
                    "nflasha30": 22528}
        for name, kib in live_kib.items():
            self.assertEqual(dump.PARTITIONS[name], kib * 1024, name)


class ParseInfoTests(unittest.TestCase):
    def test_memfree_and_partition_sizes(self):
        text = ("MemFree:         15652 kB\nmajor minor  #blocks  name\n\n"
                " 252        1      24512 pnflasha1\n 252        7      16384 pnflasha7\n"
                "   1        0       8192 ram0\n")
        info = dump.parse_info(text)
        self.assertEqual(info["memfree_kib"], 15652)
        self.assertEqual(info["sizes"], {"nflasha1": 24512 * 1024, "nflasha7": 16384 * 1024})


class ChannelTests(unittest.TestCase):
    def test_read_uses_the_traversal_framing_and_rejects_unsafe_paths(self):
        device = FakeDevice([(0, b"abc")])
        channel = dump.Channel(device, [])
        self.assertEqual(channel.read("/etc/hosts"), b"abc")
        pfunc, body = device.sent[0]
        self.assertEqual(pfunc, 0x40)
        self.assertEqual(body, struct.pack("<HH", 0x1001, 8) + b"\x01\x00\x00/../etc/hosts\0")
        for bad in ("etc/hosts", "/etc/../shadow", "/tmp/a b", "/etc/\n"):
            with self.assertRaises(ValueError):
                channel.read(bad)

    def test_only_read_and_upload_commands_exist(self):
        channel = dump.Channel(FakeDevice([]), [])
        for code in (1, 2, 3, 4, 5, 6, 9, 14, 18):  # mode, mount, format, start, debug, firmup, delete, factory
            with self.assertRaises(ValueError):
                channel.exchange(code, b"")

    def test_upload_is_limited_to_owned_files(self):
        channel = dump.Channel(FakeDevice([]), [])
        for path in ("/tmp/other", "/setting/x", "/tmp_wbshd/a6700-1/input", RAM + "/chunk", "/dev/nflasha1"):
            with self.assertRaises(ValueError):
                channel.write(path, b"x", RAM)
        with self.assertRaises(ValueError):
            channel.write(f"{RAM}/input", b"x", None)
        with self.assertRaises(ValueError):
            channel.write(dump.RUN_SH, b"", RAM)

    def test_ram_files_are_addressed_through_the_fixed_traversal_prefix(self):
        device = FakeDevice([(0, b""), (0, b"")])
        dump.Channel(device, []).write(f"{RAM}/input", b"job", RAM)
        self.assertEqual(device.sent[0][1][4:], b"\0/tmp/jiritsu/../.." + f"{RAM}/input".encode() + b"\0")
        self.assertEqual(device.sent[1][1][4:], b"\x00\xff\x00job")

    def test_status_is_surfaced_and_transient_reads_retry(self):
        device = FakeDevice([(0x10000006, b""), (0x10000008, b""), (0, b"ok")])
        with mock.patch.object(dump.time, "sleep"):
            self.assertEqual(dump.Channel(device, []).read_retry("/etc/hosts"), b"ok")
        with self.assertRaises(dump.JiritsuStatus):
            dump.Channel(FakeDevice([(0x10000001, b"")]), []).read_retry("/etc/hosts")


class JobPollingTests(unittest.TestCase):
    def run_with_reads(self, reads):
        class Channel:
            def __init__(self):
                self.reads = list(reads)

            def write(self, path, data, ram_dir):
                pass

            def read(self, path):
                item = self.reads.pop(0)
                if isinstance(item, Exception):
                    raise item
                return item

        with mock.patch.object(dump.time, "sleep"):
            return dump.run_job(Channel(), RAM, b"true\n")

    def test_output_poll_retries_transient_statuses(self):
        job_id = dump.JOB_COUNTER[0] + 1
        text = self.run_with_reads([dump.JiritsuStatus(0x10000006),
                                    dump.JiritsuStatus(0x10000008),
                                    dump.JiritsuStatus(0x1000000A),
                                    f"__JOB__:{job_id}\n".encode()])
        self.assertIn(f"__JOB__:{job_id}", text)

    def test_output_poll_still_fails_on_a_non_transient_status(self):
        with self.assertRaises(dump.JiritsuStatus):
            self.run_with_reads([dump.JiritsuStatus(0x10000001)])


class FakeChannel:
    """Camera stand-in: serves a partition image the way the worker and GET_FILE would."""

    def __init__(self, image, fail_reads=0):
        self.image = image
        self.fail_reads = fail_reads
        self.current = None

    def read_retry(self, path):
        assert path.endswith("/chunk")
        if self.fail_reads:
            self.fail_reads -= 1
            raise dump.JiritsuStatus(0x10000006)
        return self.current + b"END"


class CaptureTests(unittest.TestCase):
    def capture(self, image, *, fail_reads=0, name="nflasha13"):
        fake = FakeChannel(image, fail_reads)

        def run_job(channel, ram_dir, job, **_):
            text = job.decode("ascii")
            skip = int(text.split("skip=")[1].split()[0])
            count = int(text.split("count=")[1].split()[0])
            fake.current = image[skip * 4096:(skip + count) * 4096]
            return (f"{count}+0 records in\n{count}+0 records out\n"
                    f"{hashlib.sha1(fake.current).hexdigest()}  {ram_dir}/chunk\n__RC__:0\n__JOB__:1\n")

        dump.STEP_STATE["bytes"] = dump.CHUNK_BYTES
        report = {"partitions": {}}
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(dump, "run_job", run_job), \
                mock.patch.dict(dump.PARTITIONS, {name: len(image)}):
            dump.capture_partition(fake, RAM, name, len(image), Path(directory), report, None)
            return report, (Path(directory) / f"{name}.bin").read_bytes()

    def test_chunks_are_verified_unpadded_and_reassembled(self):
        image = bytes(range(256)) * (16 * dump.CHUNK_BYTES // 256 // 4) + b"\x7f" * 8192
        report, data = self.capture(image[: 3 * dump.CHUNK_BYTES // 2])
        self.assertEqual(data, image[: 3 * dump.CHUNK_BYTES // 2])
        self.assertEqual(report["partitions"]["nflasha13"]["sha256"], hashlib.sha256(data).hexdigest())

    def test_zero_chunks_are_not_transferred(self):
        report, data = self.capture(bytes(dump.CHUNK_BYTES))
        self.assertEqual(data, bytes(dump.CHUNK_BYTES))
        self.assertEqual(report["partitions"]["nflasha13"]["zero_chunks"], 1)
        self.assertEqual(report["partitions"]["nflasha13"]["fetched_chunks"], 0)

    def test_persistent_read_failure_halves_the_chunk_then_stops_at_the_minimum(self):
        image = b"\x55" * dump.CHUNK_BYTES
        report, data = self.capture(image, fail_reads=2)
        self.assertEqual(data, image)
        self.assertEqual(len(report["step_reductions"]), 2)
        self.assertEqual(report["partitions"]["nflasha13"]["chunk_bytes_at_end"], dump.CHUNK_BYTES // 4)

    def test_missing_pad_is_refused(self):
        image = b"\x55" * 8192
        fake = FakeChannel(image)
        fake.read_retry = lambda path: image  # no END pad
        dump.STEP_STATE["bytes"] = dump.CHUNK_BYTES

        def run_job(channel, ram_dir, job, **_):
            return ("2+0 records in\n2+0 records out\n"
                    f"{hashlib.sha1(image).hexdigest()}  {ram_dir}/chunk\n__RC__:0\n__JOB__:1\n")

        with tempfile.TemporaryDirectory() as directory, mock.patch.object(dump, "run_job", run_job), \
                mock.patch.dict(dump.PARTITIONS, {"nflasha13": 8192}):
            with self.assertRaisesRegex(RuntimeError, "pad missing"):
                dump.capture_partition(fake, RAM, "nflasha13", 8192, Path(directory), {"partitions": {}}, None)


class StateModeTests(unittest.TestCase):
    def test_every_fixed_query_is_a_read_only_proc_or_sys_text_read(self):
        names = [name for name, _ in dump.STATE_QUERIES] + [dump.STATE_END_QUERY[0]]
        self.assertEqual(len(names), len(set(names)))
        for name, command in dump.STATE_QUERIES + (dump.STATE_END_QUERY,):
            self.assertEqual(dump.validate_state_command(command), command, name)
            for forbidden in ("/dev/", "nflasha", "kmsg", "dd ", ">", "dmesg -c", "rm "):
                self.assertNotIn(forbidden, command, name)
            self.assertNotRegex(command, r"/(mem|kmem)(\s|$)", name)
        self.assertEqual(names[0], "uptime_start")
        self.assertEqual(names[-1], "uptime_end")
        self.assertEqual([n for n in names if n.startswith("interrupts")],
                         ["interrupts_1", "interrupts_2"])

    def test_validator_refuses_writes_memory_and_device_reads(self):
        for bad in ("busybox dd if=/dev/nflasha2 of=/x", "busybox cat /dev/mem",
                    "busybox cat /proc/1/mem", "busybox cat /proc/kmsg", "busybox dmesg -c",
                    "busybox cat /proc/uptime > /tmp/x", "busybox cat /proc/uptime | busybox tee x",
                    "busybox rm -f /tmp/jiritsu/run.sh", "echo 1 > /proc/sysrq-trigger",
                    "busybox cat /etc/passwd", "busybox cat /setting/Backup.bin",
                    "busybox cat /proc/1/environ", "busybox cat /proc/kcore",
                    "busybox cat /proc/uptime\nbusybox reboot", "sh -c id",
                    "busybox cat $(busybox ls /dev)", "busybox ls /sys/class; busybox reboot"):
            with self.assertRaises(ValueError, msg=bad):
                dump.validate_state_command(bad)

    def test_pid_template_is_validated_and_bounded(self):
        self.assertEqual(dump.state_pid_command(506),
                         "busybox cat /proc/506/cmdline /proc/506/status /proc/506/maps")
        for bad in (0, -1, 1 << 22, "506", True, 5.0):
            with self.assertRaises(ValueError):
                dump.state_pid_command(bad)
        self.assertEqual(dump.state_pid_tasks_command(506), "busybox cat /proc/506/task/*/stat")
        for bad in (0, -1, 1 << 22, "506", True, 5.0, "1/../2"):
            with self.assertRaises(ValueError):
                dump.state_pid_tasks_command(bad)

    def test_user_pids_keep_nonzero_vsize_and_names_with_spaces(self):
        # Fields 4..21 (18 values), then starttime (22) and vsize (23).
        head = " ".join(["0"] * 18)
        text = (f"1 (init) S {head} 5 99\n"
                f"2 (kthreadd) S {head} 7 0\n"
                f"506 (im elf) S {head} 9 88000\n"
                # Real kernel-thread line (2026-12-06 receipt): starttime 5, vsize 0.
                "10 (migration/0) S 2 0 0 0 -1 69238848 0 0 0 0 0 120 0 0 -160 0 1 0 5 0 0 "
                "18446744073709551615 0 0 0 0 0 0 0 2147483647 0 1 0 0 17 0 159 1 0 0 0 0 0\n"
                # Real user-process line: starttime 170, vsize 6009442304.
                "534 (im.elf) S 1 0 0 0 -1 4210944 734579 4374023 2651 12 240055 133682 13898 "
                "2039 20 0 202 0 170 6009442304 948100 18446744073709551615 4194304 4229451\n"
                "garbage line\n__RC__:0\n")
        self.assertEqual(dump.user_pids(text), [(1, "init"), (506, "im elf"), (534, "im.elf")])

    def test_state_mode_refuses_without_confirmation_and_with_partition_options(self):
        base = ["--output-dir", "x", "--loader", "x", "--pmca-source", "x", "--state"]
        with mock.patch.object(dump, "acquire") as acquire:
            self.assertEqual(dump.main(base), 2)
            for extra in (["--partitions", "nflasha2"], ["--diagnose"], ["--diagnose-first"],
                          ["--max-chunks", "1"]):
                self.assertEqual(dump.main(base + extra + ["--confirm-helper-upload"]), 2, extra)
            acquire.assert_not_called()

    def test_capture_state_runs_the_list_reads_maps_and_records_uptime(self):
        tail = " ".join(["0"] * 17)
        sent = []

        def run_job(channel, ram_dir, job, **_):
            command = job.decode("ascii").strip()
            sent.append(command)
            if command == "busybox cat /proc/uptime":
                body = "10.00 5.00\n" if len(sent) == 1 else "40.50 20.00\n"
            elif command.startswith("for d in /proc/"):
                body = f"7 (appFw) S 1 {tail} 4096 1\n3 (kworker/0:1) S 2 {tail} 0 0\n"
            elif command == "busybox cat /proc/modules":
                raise TimeoutError("Camera job did not finish")
            else:
                body = "x\n"
            return body + "__RC__:0\n__JOB__:1\n"

        report = {}
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(dump, "run_job", run_job), \
                mock.patch.object(dump.time, "sleep") as sleep:
            dump.capture_state(object(), RAM, Path(directory), report)
            files = sorted(p.name for p in (Path(directory) / "state").iterdir())
        sleep.assert_called_once_with(dump.STATE_INTERRUPTS_GAP_S)
        self.assertIn(dump.state_pid_command(7), sent)
        self.assertIn(dump.state_pid_tasks_command(7), sent)
        self.assertFalse(any("/proc/3/" in command for command in sent))
        self.assertEqual(report["state"]["user_pids"], [{"pid": 7, "comm": "appFw"}])
        self.assertEqual(report["state"]["uptime"], {"uptime_start": 10.0, "uptime_end": 40.5})
        self.assertTrue(report["state"]["uptime_monotonic"])
        modules = [r for r in report["state"]["queries"] if r["name"] == "modules"][0]
        self.assertIn("TimeoutError", modules["error"])
        self.assertNotIn("modules.txt", files)
        self.assertIn("pid_7.txt", files)
        self.assertIn("pid_7_tasks.txt", files)

    def test_default_state_list_reads_udm_gpio_and_input_without_writing(self):
        commands = dict(dump.STATE_QUERIES)
        self.assertEqual(commands["udm_gpio"], "busybox cat /proc/udm/gpio")
        self.assertEqual(commands["udm_input"], "busybox cat /proc/udm/input")
        self.assertFalse(any("echo" in c or ">" in c for c in commands.values()))

    def test_input_mode_commands_are_exact_and_refused_by_the_read_only_validator(self):
        for name, command in dump.INPUT_MODE_QUERIES + (dump.INPUT_MODE_RESTORE,):
            self.assertEqual(dump.validate_input_mode_command(command), command, name)
            with self.assertRaises(ValueError):
                dump.validate_state_command(command)
        self.assertEqual(dump.INPUT_MODE_RESTORE[1].split(";")[0], "echo table >/proc/udm/input")
        for bad in ("echo adc >/proc/udm/gpio; busybox cat /proc/udm/gpio",
                    "echo multi_selector_soft 1 >/proc/udm/input",
                    "echo vgrip >/proc/udm/input; busybox cat /proc/udm/input",
                    "echo adc >/proc/udm/input; busybox reboot"):
            with self.assertRaises(ValueError):
                dump.validate_input_mode_command(bad)

    def test_input_modes_need_state_and_their_own_confirmation(self):
        base = ["--output-dir", "x", "--loader", "x", "--pmca-source", "x",
                "--confirm-helper-upload", "--state-input-modes"]
        with mock.patch.object(dump, "acquire") as acquire:
            self.assertEqual(dump.main(base + ["--state"]), 2)
            self.assertEqual(dump.main(base + ["--confirm-input-mode-write"]), 2)
            acquire.assert_not_called()
            dump.main(base + ["--state", "--confirm-input-mode-write"])
            acquire.assert_called_once()

    def test_input_modes_run_last_and_restore_table_after_a_failure(self):
        sent = []

        def run_job(channel, ram_dir, job, **_):
            command = job.decode("ascii").strip()
            sent.append(command)
            if command.startswith("echo gpio"):
                raise TimeoutError("Camera job did not finish")
            return "x\n__RC__:0\n__JOB__:1\n"

        report = {}
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(dump, "run_job", run_job), \
                mock.patch.object(dump.time, "sleep"):
            dump.capture_state(object(), RAM, Path(directory), report, input_modes=True)
        writes = [c for c in sent if c.startswith("echo ")]
        self.assertEqual([c.split()[1] for c in writes], ["adc", "gpio", "get", "front", "table"])
        self.assertEqual(sent[-1], dump.STATE_END_QUERY[1])
        self.assertEqual(sent[-2], dump.INPUT_MODE_RESTORE[1])
        first_write = sent.index(writes[0])
        self.assertTrue(all(not c.startswith("echo") for c in sent[:first_write]))
        self.assertTrue(report["state"]["input_modes"])

    def test_without_the_opt_in_nothing_is_written(self):
        sent = []

        def run_job(channel, ram_dir, job, **_):
            sent.append(job.decode("ascii"))
            return "x\n__RC__:0\n__JOB__:1\n"

        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(dump, "run_job", run_job), \
                mock.patch.object(dump.time, "sleep"):
            dump.capture_state(object(), RAM, Path(directory), {})
        self.assertFalse(any("echo" in c or ">" in c for c in sent))

    def test_provenance_records_argv_and_tool_hash(self):
        prov = dump.tool_provenance(["--state", "--confirm-helper-upload"])
        self.assertEqual(prov["argv"], ["--state", "--confirm-helper-upload"])
        source = Path(dump.__file__).read_bytes()
        self.assertEqual(prov["tool_sha256"], hashlib.sha256(source).hexdigest())
        self.assertIn("git_head", prov)
        self.assertIn("tool_dirty", prov)


class LoaderSourceTests(unittest.TestCase):
    def test_loader_source_is_freestanding_and_non_persistent(self):
        source = (Path(__file__).resolve().parents[1] / "tools" / "native_camera"
                  / "a6700_jiritsu_loader.S").read_text(encoding="utf-8")
        self.assertIn("__NR_clone", source)
        self.assertIn("exit_group", source)
        for forbidden in ("/setting", "ld.so.preload", "mount", "nflasha"):
            self.assertNotIn(forbidden, source.replace("Nothing is written to\n * /setting or /etc/ld.so.preload", ""))

    def test_cli_refuses_the_camera_without_confirmation(self):
        self.assertEqual(dump.main(["--output-dir", "x", "--loader", "x", "--pmca-source", "x"]), 2)


# Constructed info text in the layout of the live INFO_JOB output (E9324 info.txt format).
BOOT_INFO = (
    "39.85 121.65\nMemFree:           33208 kB\nmajor minor  #blocks  name\n\n"
    " 252        1      24512 pnflasha1\n"
    " 252      126       4096 nflashaB0\n"
    " 252      127       4096 nflashaB1\n"
    " 252      129      24512 cnflasha1\n"
    "nflashaB0 8192\nnflashaB1 8192\n"
    "lrwxrwxrwx    1 root     0               14 Jan  1 00:00 /dev/nflasha1 -> /dev/cnflasha1\n"
    "brw-------    1 root     0         252, 126 Jan  1 00:00 /dev/nflashaB0\n"
    "brw-------    1 root     0         252, 127 Jan  1 00:00 /dev/nflashaB1\n"
    "__RC__:127\n__JOB__:1\n"
)


def boot_image(seed: int) -> bytes:
    """4 MiB constructed boot area: a short non-zero head, then zeros (no firmware bytes)."""
    head = bytes((seed + i) % 251 for i in range(3 * 4096))
    return head + bytes(dump.BOOT_PARTITIONS["nflashaB0"] - len(head))


class BootPartitionTests(unittest.TestCase):
    def test_boot_jobs_are_read_only_dd_bounded_to_the_4_mib_area(self):
        job = dump.chunk_job("nflashaB0", RAM, 7 * dump.CHUNK_BYTES, dump.CHUNK_BYTES).decode("ascii")
        self.assertIn("busybox dd if=/dev/nflashaB0 ", job)
        self.assertIn("skip=896 count=128", job)
        self.assertNotIn("of=/dev", job)
        self.assertNotIn("force_ro", job)
        for args in (("nflashaB0", RAM, 8 * dump.CHUNK_BYTES, 4096),
                     ("nflashaB1", RAM, 4 * 1024 * 1024 - 4096, 8192), ("nflashaB2", RAM, 0, 4096)):
            with self.assertRaises(ValueError):
                dump.chunk_job(*args)

    def test_all_never_selects_boot_areas_but_explicit_names_do(self):
        self.assertFalse(set(dump.BOOT_PARTITIONS) & set(dump.expand_partitions(["all"])))
        self.assertEqual(dump.expand_partitions(["nflashaB1"]), ["nflashaB1"])
        for bad in (["nflashaB0", "nflashaB0"], ["nflashaB2"], ["mmcblk0boot0"]):
            with self.assertRaises(ValueError):
                dump.expand_partitions(bad)

    def test_parse_info_reads_proc_sysfs_and_node_for_boot_areas(self):
        info = dump.parse_info(BOOT_INFO)
        self.assertEqual(info["sizes"], {"nflasha1": 24512 * 1024})
        self.assertEqual(info["boot"]["nflashaB0"], {
            "proc_bytes": 4194304, "proc_dev": (252, 126), "sysfs_bytes": 4194304,
            "node": {"type": "b", "dev": (252, 126)}})
        for name in dump.BOOT_PARTITIONS:
            dump.check_boot_exposure(name, info)

    def test_exposure_check_fails_closed(self):
        variants = (
            BOOT_INFO.replace(" 252      126       4096 nflashaB0\n", ""),
            BOOT_INFO.replace("nflashaB0 8192", "nflashaB0 4096"),
            BOOT_INFO.replace(" 252      126       4096 nflashaB0", " 252      125       4096 nflashaB0"),
            BOOT_INFO.replace("brw-------    1 root     0         252, 126", "crw-------    1 root     0         252, 126"),
            BOOT_INFO.replace("252, 126 Jan", "252, 1 Jan"),
            BOOT_INFO.replace("/dev/nflashaB0\n", "/dev/other\n"),
        )
        for text in variants:
            with self.assertRaises(RuntimeError):
                dump.check_boot_exposure("nflashaB0", dump.parse_info(text))

    def fake_run_job(self, images):
        state = {}

        def run_job(channel, ram_dir, job, **_):
            text = job.decode("ascii")
            name = text.split("if=/dev/")[1].split()[0]
            skip = int(text.split("skip=")[1].split()[0])
            count = int(text.split("count=")[1].split()[0])
            image = images[name] if not callable(images[name]) else images[name]()
            chunk = image[skip * 4096:(skip + count) * 4096]
            state["chunk"] = chunk
            return (f"{count}+0 records in\n{count}+0 records out\n"
                    f"{hashlib.sha1(chunk).hexdigest()}  {ram_dir}/chunk\n__RC__:0\n__JOB__:1\n")

        channel = mock.Mock()
        channel.read_retry.side_effect = lambda path: state["chunk"] + b"END"
        return run_job, channel

    def test_two_passes_agree_and_write_separate_files(self):
        image = boot_image(3)
        run_job, channel = self.fake_run_job({"nflashaB0": image})
        report = {"partitions": {}}
        dump.STEP_STATE["bytes"] = dump.CHUNK_BYTES
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(dump, "run_job", run_job):
            out = Path(directory)
            agree = dump.capture_boot_partition(channel, RAM, "nflashaB0", dump.parse_info(BOOT_INFO),
                                                out, report)
            self.assertEqual((out / "nflashaB0.bin").read_bytes(), image)
            self.assertEqual((out / "nflashaB0.pass2.bin").read_bytes(), image)
        self.assertTrue(agree)
        digest = hashlib.sha256(image).hexdigest()
        self.assertEqual(report["boot"]["nflashaB0"]["sha256"], [digest, digest])
        self.assertEqual(report["partitions"]["nflashaB0"]["zero_chunks"], 7)
        self.assertEqual(report["partitions"]["nflashaB0"]["fetched_chunks"], 1)

    def test_pass_disagreement_is_reported(self):
        reads = iter([boot_image(1)] * 8 + [boot_image(2)] * 8)
        run_job, channel = self.fake_run_job({"nflashaB1": lambda: next(reads)})
        report = {"partitions": {}}
        dump.STEP_STATE["bytes"] = dump.CHUNK_BYTES
        with tempfile.TemporaryDirectory() as directory, mock.patch.object(dump, "run_job", run_job):
            agree = dump.capture_boot_partition(channel, RAM, "nflashaB1", dump.parse_info(BOOT_INFO),
                                                Path(directory), report)
        self.assertFalse(agree)
        self.assertFalse(report["boot"]["nflashaB1"]["agree"])


class ExecValidatorTests(unittest.TestCase):
    def test_accepts_the_read_only_grammar(self):
        for good in ("busybox cat /proc/version", "busybox cat /proc/partitions /proc/mounts",
                     "busybox ls -l /dev", "busybox ls /sys/class/block/nflashaB0",
                     "busybox cat /sys/class/block/nflashaB0/ro", "busybox sha1sum /dev/nflashaB0",
                     "busybox md5sum /dev/nflashaB1", "busybox dmesg", "busybox uname -a", "busybox id",
                     "busybox dd if=/dev/nflashaB0 bs=4096 skip=0 count=128 2>/dev/null | busybox sha1sum",
                     "busybox dd if=/dev/nflashaB1 bs=4096 skip=1023 count=1 2>/dev/null | busybox md5sum"):
            self.assertEqual(dump.validate_exec_command(good), good)

    def test_refuses_writes_redirection_chaining_and_unsafe_reads(self):
        for bad in (
                "busybox cat /proc/uptime > /tmp_bt/x", "busybox cat /proc/uptime >>/tmp/x",
                "echo 0 > /sys/block/nflashaB0/force_ro", "busybox echo 0",
                "busybox cat /proc/uptime; busybox reboot", "busybox cat /proc/uptime && busybox rm -f /x",
                "busybox cat $(busybox ls /dev)", "busybox cat `id`", "busybox cat '/proc/uptime'",
                "busybox rm -f /tmp/jiritsu/run.sh", "busybox mount", "busybox umount /setting",
                "busybox dd if=/dev/nflashaB0 of=/tmp_bt/b0 bs=4096 count=1",
                "busybox dd if=/dev/nflashaB0 bs=4096 skip=1020 count=8 2>/dev/null | busybox sha1sum",
                "busybox dd if=/dev/nflashaB0 bs=4096 skip=0 count=129 2>/dev/null | busybox sha1sum",
                "busybox dd if=/dev/nflasha23 bs=4096 skip=0 count=1 2>/dev/null | busybox sha1sum",
                "busybox dd if=/dev/nflashaB0 bs=4096 skip=0 count=1 | busybox tee /tmp_bt/x",
                "busybox cat /dev/mem", "busybox cat /dev/stream", "busybox sha1sum /dev/nflasha23",
                "busybox sha1sum /dev/nflasha2", "busybox cat /dev/nflashaB0",
                "busybox cat /proc/kcore", "busybox cat /proc/kmsg", "busybox cat /proc/534/mem",
                "busybox cat /proc/self/environ", "busybox cat /proc/1/task/2/pagemap",
                "busybox cat /sys/kernel/debug/x", "busybox cat /etc/passwd", "busybox cat /setting/Backup.bin",
                "busybox cat /proc/self/root/dev/mem", "busybox cat /proc/534/fd/29",
                "busybox cat /proc/1/cwd/x", "busybox cat /proc/udm/emmc", "busybox cat /proc/bus/pci/00/00.0",
                "busybox cat /sys/bus/pci/devices/0000:00:00.0/config",
                "busybox cat /sys/bus/pci/devices/0000:00:00.0/resource0", "busybox cat /sys/power/state",
                "busybox cat /proc/../etc/passwd", "busybox cat proc/uptime", "busybox cat",
                "busybox dmesg -c", "busybox dmesg -C", "busybox ls -R /", "busybox uname /x",
                "cat /proc/uptime", "sh -c id", "busybox  cat /proc/uptime", "busybox cat /proc/uptime\n",
                "busybox cat /proc/uptime\nbusybox reboot", "busybox insmod x.ko", "busybox kill 1"):
            with self.assertRaises(ValueError, msg=bad):
                dump.validate_exec_command(bad)

    def test_cli_refuses_a_bad_exec_before_any_usb(self):
        with mock.patch.object(dump, "enter_and_open") as enter:
            self.assertEqual(dump.main(["--dry-run", "--boot", "--exec", "busybox rm -rf /"]), 2)
            rc = dump.main(["--output-dir", "x-never-created", "--loader", "x", "--pmca-source", "x",
                            "--confirm-helper-upload", "--exec", "echo 0 >/sys/block/nflashaB0/force_ro"])
            self.assertEqual(rc, 2)
            enter.assert_not_called()
        self.assertFalse(Path("x-never-created").exists())


class DarwinTransportTests(unittest.TestCase):
    class Device:
        idProduct = 0x0E76

        def __init__(self, active):
            self.active = active
            self.detached = False

        def is_kernel_driver_active(self, interface):
            assert interface == 0
            return self.active

        def detach_kernel_driver(self, interface):
            self.detached = True

    def test_no_driver_means_no_detach(self):
        device, events = self.Device(False), []
        dump.darwin_release_interface(device, allow_detach=False, events=events, geteuid=lambda: 501)
        self.assertFalse(device.detached)

    def test_detach_needs_the_flag_root_and_no_mounted_volume(self):
        cases = ((False, 0, []), (True, 501, []), (True, 0, ["/dev/disk14s1 on /Volumes/Untitled"]))
        for allow, euid, mounted in cases:
            device = self.Device(True)
            with self.assertRaises(RuntimeError):
                dump.darwin_release_interface(device, allow_detach=allow, events=[],
                                              geteuid=lambda e=euid: e, mounts=lambda m=mounted: m)
            self.assertFalse(device.detached)
        device, events = self.Device(True), []
        dump.darwin_release_interface(device, allow_detach=True, events=events,
                                      geteuid=lambda: 0, mounts=lambda: [])
        self.assertTrue(device.detached)
        self.assertEqual(events[-1]["event"], "darwin kernel driver detached")

    def test_camera_mounts_come_from_the_camera_ioreg_subtree_only(self):
        def run(cmd, **_):
            if cmd[0] == "ioreg":
                out = ('  |   "BSD Name" = "disk14"\n  |   "BSD Name" = "disk14s1"\n'
                       '  |   "BSD Name" = "disk15"\n  |   "BSD Name" = "disk15s1"\n')
            else:
                out = ("/dev/disk3s1s1 on / (apfs, sealed, local, read-only, journaled)\n"
                       "/dev/disk15s1 on /Volumes/PMHOME (msdos, local, read-only)\n"
                       "/dev/disk14s1 on /Volumes/Untitled (exfat, local, nodev)\n"
                       "/dev/disk140s1 on /Volumes/Other (apfs, local)\n")
            return mock.Mock(returncode=0, stdout=out)

        self.assertEqual(dump.darwin_camera_mounts(run=run),
                         ["/dev/disk15s1 on /Volumes/PMHOME", "/dev/disk14s1 on /Volumes/Untitled"])
        with self.assertRaises(RuntimeError):
            dump.darwin_camera_mounts(run=lambda cmd, **_: mock.Mock(returncode=1, stdout=""))

    def test_libusb_resolution_order(self):
        with tempfile.NamedTemporaryFile() as lib, mock.patch.dict(dump.os.environ, {"PRISM_LIBUSB": lib.name}):
            self.assertEqual(dump.libusb_library(), (lib.name, "PRISM_LIBUSB"))
        with mock.patch.dict(dump.os.environ, {"PRISM_LIBUSB": "/nonexistent/libusb"}):
            self.assertEqual(dump.libusb_library()[0], None)
        with mock.patch.dict(dump.os.environ, {}, clear=False), \
                mock.patch.dict("sys.modules", {"libusb_package": None}):
            dump.os.environ.pop("PRISM_LIBUSB", None)
            self.assertEqual(dump.libusb_library(find=lambda name: "/x/libusb-1.0.dylib"),
                             ("/x/libusb-1.0.dylib", "system"))
            self.assertEqual(dump.libusb_library(find=lambda name: None), (None, "not found"))


class BootCliTests(unittest.TestCase):
    BASE = ["--output-dir", "x", "--loader", "x", "--pmca-source", "x", "--confirm-helper-upload"]

    def test_boot_refuses_other_selections(self):
        with mock.patch.object(dump, "acquire") as acquire:
            for extra in (["--partitions", "nflasha2"], ["--max-chunks", "1"], ["--diagnose"],
                          ["--state"]):
                self.assertEqual(dump.main(self.BASE + ["--boot"] + extra), 2, extra)
            self.assertEqual(dump.main(self.BASE + ["--boot-passes", "3"]), 2)
            acquire.assert_not_called()

    def test_dry_run_prints_only_validated_read_only_jobs_and_touches_no_usb(self):
        import contextlib
        import io
        buffer = io.StringIO()
        with mock.patch.object(dump, "enter_and_open") as enter, mock.patch.object(dump, "acquire") as acquire, \
                contextlib.redirect_stdout(buffer):
            rc = dump.main(["--dry-run", "--boot", "--exec", "busybox cat /proc/version"])
        self.assertEqual(rc, 0)
        enter.assert_not_called()
        acquire.assert_not_called()
        text = buffer.getvalue()
        jobs = [line[6:] for line in text.splitlines() if line.startswith("    | ")]
        script = dump.worker_script(dump.RAM_PARENT + "/a6700-" + "0" * 32).decode("ascii").rstrip("\n")
        jobs = jobs[len(script.split("\n")):]  # the run.sh body comes first
        chunk_reads = [j for j in jobs if "busybox dd if=/dev/" in j]
        self.assertEqual(len(chunk_reads), 2 * 2 * 8)  # two areas, two passes, 8 x 512 KiB
        self.assertTrue(all(" if=/dev/nflashaB" in j and "of=/dev" not in j for j in chunk_reads))
        self.assertIn("busybox cat /proc/version", jobs)
        self.assertEqual(jobs[-1], "busybox cat /proc/uptime")
        self.assertNotIn("nflasha23", text)
        self.assertNotRegex(text, r">\s*/sys|force_ro\s*=|echo [01]")


class BootAcquireTests(unittest.TestCase):
    """End to end through ``acquire`` with a fake camera; no USB, constructed images only."""

    def test_boot_run_writes_images_sums_coverage_uptime_and_cleans_up(self):
        images = {"nflashaB0": boot_image(9), "nflashaB1": bytes(4 * 1024 * 1024)}
        files, chunk = {}, {}

        class Camera:
            def __init__(self, senser, log):
                pass

            def exists(self, path):
                return path in files

            def write(self, path, data, ram_dir):
                files[path] = data
                if path.endswith("/stop"):
                    files.clear()

            def read(self, path):
                if path.endswith("/ready"):
                    return b"ready\n"
                return files[path]

            def read_retry(self, path):
                return chunk["data"] + b"END"

        uptimes = iter(["39.85 121.65\n", "61.20 130.00\n"])

        def run_job(channel, ram_dir, job, **_):
            text = job.decode("ascii")
            if text == dump.INFO_JOB.decode("ascii"):
                return BOOT_INFO.replace("39.85 121.65\n", next(uptimes))
            if text == dump.BOOT_PRECHECK_JOB.decode("ascii"):
                return "nflashaB0 ro 0\nnflashaB1 ro 0\n__RC__:0\n__JOB__:2\n"
            if text == dump.UPTIME_JOB.decode("ascii"):
                return next(uptimes) + "__RC__:0\n__JOB__:9\n"
            if text.startswith("busybox cat /proc/version"):
                return "Linux version 4.9.337-scel+\n__RC__:0\n__JOB__:8\n"
            name = text.split("if=/dev/")[1].split()[0]
            skip = int(text.split("skip=")[1].split()[0])
            count = int(text.split("count=")[1].split()[0])
            chunk["data"] = images[name][skip * 4096:(skip + count) * 4096]
            return (f"{count}+0 records in\n{count}+0 records out\n"
                    f"{hashlib.sha1(chunk['data']).hexdigest()}  {ram_dir}/chunk\n__RC__:0\n__JOB__:3\n")

        auth = mock.Mock()
        usb = mock.Mock()
        dump.STEP_STATE["bytes"] = dump.CHUNK_BYTES
        with tempfile.TemporaryDirectory() as directory, \
                mock.patch.object(dump, "enter_and_open",
                                  return_value=(usb, None, object(), auth, object())) as enter, \
                mock.patch.object(dump, "Channel", Camera), \
                mock.patch.object(dump, "run_job", run_job), \
                mock.patch.object(dump.time, "sleep"):
            loader = Path(directory) / "loader.so"  # closed before use: Windows cannot reopen an open temp file
            loader.write_bytes(b"\x7fELF" + bytes(14) + b"\xb7\x00" + bytes(40))
            out = Path(directory) / "run"
            rc = dump.main(["--output-dir", str(out), "--loader", str(loader), "--pmca-source", "x",
                            "--confirm-helper-upload", "--boot", "--macos-detach-msc",
                            "--exec", "busybox cat /proc/version"])
            import json
            report = json.loads((out / "report.json").read_text())
            coverage = json.loads((out / "coverage.json").read_text())
            sums = (out / "SHA256SUMS.txt").read_text().splitlines()
            names = sorted(p.name for p in out.iterdir())
            exec_text = (out / "exec" / "00.txt").read_text()
        self.assertEqual(rc, 0, report.get("failure"))
        self.assertTrue(enter.call_args.kwargs["macos_detach"])
        self.assertEqual(report["mode"], "boot")
        self.assertEqual(coverage["captured"], ["nflashaB0", "nflashaB1"])
        self.assertTrue(coverage["complete"])
        self.assertIn("nflashaB0", coverage["allowed"])
        self.assertEqual(len(sums), 4)
        self.assertIn(f"{hashlib.sha256(images['nflashaB0']).hexdigest()}  nflashaB0.pass2.bin", sums)
        self.assertTrue(report["boot"]["nflashaB0"]["agree"] and report["boot"]["nflashaB1"]["agree"])
        self.assertEqual(report["partitions"]["nflashaB1"]["fetched_chunks"], 0)
        self.assertEqual(report["uptime"], {"start": 39.85, "end": 61.2, "monotonic": True})
        self.assertFalse(report["boot_precheck"]["force_ro_present"])
        self.assertTrue(report["cleanup"]["verified"])
        self.assertIn("Linux version", exec_text)
        for name in ("boot_precheck.txt", "info.txt", "nflashaB0.bin", "nflashaB0.pass2.bin",
                     "nflashaB1.bin", "nflashaB1.pass2.bin", "exec"):
            self.assertIn(name, names)


if __name__ == "__main__":
    unittest.main()
