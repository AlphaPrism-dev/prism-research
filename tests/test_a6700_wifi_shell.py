"""Hermetic tests for the ILCE-6700 Wi-Fi diagnostic shell (plan PI-W, 2026-12-13).

No USB, no camera: the client tests run a fake daemon on 127.0.0.1 and the launch tests
monkeypatch run_job/wshd_token. Nothing here may print or read the real token.
"""
import argparse
import contextlib
import hashlib
import hmac
import io
import json
import os
import random
import re
import socket
import stat
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from tools.research import a6700_jiritsu_dump as dump

TOKEN = "ab" * 32  # 64 lowercase hex; a test value, never the real one
WD = "/tmp_wbshd/a6700-wshd-" + "0123456789abcdef0123456789abcdef"


def make_binary(size: int = 300, seed: int = 7) -> bytes:
    rng = random.Random(seed)
    data = bytearray(rng.randbytes(size))
    # The tricky bytes the octal printf path must survive.
    for index, byte in enumerate((0x00, 0x25, 0x27, 0x5C, 0x0A, 0xFF)):
        data[index * 7] = byte
    return bytes(data)


def elf_like(payload: bytes) -> bytes:
    """A minimal ELF-ish blob that passes the AArch64 header check."""
    return b"\x7fELF\x02\x01\x01\x00" + b"\x00" * 8 + b"\x02\x00\xb7\x00" + payload


class _Stdout:
    """Stands in for sys.stdout; the client writes reply bytes to .buffer."""

    def __init__(self):
        self.buffer = io.BytesIO()


def run_client(argv, token=TOKEN):
    """Call dump.wshd_client through main(); returns (rc, stdout bytes, stderr text)."""
    out = _Stdout()
    err = io.StringIO()
    with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err), \
            mock.patch.object(dump, "wshd_token", lambda root: token):
        rc = dump.main(argv)
    return rc, out.buffer.getvalue(), err.getvalue()


class GuardTests(unittest.TestCase):
    def refused(self, cmd):
        reason = dump.wshd_guard(cmd)
        self.assertIsNotNone(reason, f"guard allowed {cmd!r}")
        return reason

    def allowed(self, cmd):
        self.assertIsNone(dump.wshd_guard(cmd), f"guard refused {cmd!r}")

    def test_every_refusal_pattern_is_refused(self):
        for cmd in ("/dev/mem", "cat /dev/mem", "ls /dev/nflasha23", "cat /proc/mounts | grep nflasha23",
                    "cat /dev/stream", "busybox dd if=/dev/zero of=/tmp/x bs=1 count=1",
                    "echo x > /dev/null", "echo x >> /dev/kmsg",
                    "reboot", "busybox reboot", "poweroff", "halt",
                    "cat /proc/mtd", "busybox mtdinfo",
                    "flash_erase /dev/x", "flashcp a /dev/b", "nandwrite /dev/b",
                    "fw_setenv x y", "mkfs.vfat /dev/x", "mkfs /dev/x", "updater",
                    "busybox mount", "umount /tmp", "mount -o remount /",
                    "rm -rf /tmp/jiritsu", "rm -rf /", "busybox rm -r /usr",
                    "rm --recursive /etc",
                    "echo x > /setting/a", "echo x > /etc/passwd", "echo x >> /var/log/a",
                    "echo x > /tmp/foo", "echo x > /usr/data/a",
                    "busybox tee /etc/hosts", "cat a | busybox tee -a /var/log/b",
                    "cp a /etc/x", "cp a /tmp/x", "mv a /usr/bin/b", "busybox cp a /setting/x"):
            self.refused(cmd)

    def test_harmless_commands_are_allowed(self):
        for cmd in ("cat /proc/uptime", "ls /tmp_wbshd", "echo adc > /proc/udm/input",
                    "busybox cat /proc/meminfo", "busybox df /tmp_wbshd", "uptime",
                    f"rm -rf /tmp_wbshd/a6700-wshd-{'a' * 32}",
                    "ls -la /tmp_wbshd/a6700-wshd-abc", "busybox sha1sum /proc/uptime",
                    "cat /proc/mounts", "busybox cat /proc/udm/input"):
            self.allowed(cmd)

    def test_kernel_and_hardware_writes_refused(self):
        for cmd in ("echo b > /proc/sysrq-trigger", "echo 1 > /sys/class/gpio/export",
                    "echo 0 >> /sys/devices/x/enable",
                    "busybox kill -9 534", "killall im.elf", "insmod /tmp_wbshd/x.ko",
                    "rmmod input", "busybox tee /sys/x < y"):
            self.refused(cmd)

    def test_input_mode_write_still_allowed(self):
        self.allowed("echo adc > /proc/udm/input; busybox cat /proc/udm/input")
        self.allowed("busybox cat /proc/interrupts")

    def test_owner_override_path_is_allowed(self):
        self.assertIsNone(dump.wshd_check_exec("cat /dev/mem", True))
        self.assertIsNotNone(dump.wshd_check_exec("cat /dev/mem", False))
        # The protocol hygiene check still applies under override.
        self.assertIsNotNone(dump.wshd_check_exec("", True))

    def test_client_refuses_before_connecting(self):
        daemon = FakeDaemon(TOKEN, {})
        try:
            argv = ["--wshd-host", "127.0.0.1", "--wshd-port", str(daemon.port),
                    "--wshd-cmd", "cat /dev/mem"]
            with tempfile.TemporaryDirectory() as tmp:
                argv += ["--output-dir", tmp]
                rc, _, err = run_client(argv)
            self.assertEqual(rc, 2)
            self.assertIn("Refusing", err)
            self.assertEqual(daemon.connections, 0)
        finally:
            daemon.stop()


class FakeDaemon:
    """A fake a6700_wifi_shelld on 127.0.0.1: greeting, HMAC auth, D/E frames."""

    def __init__(self, token: str, scripts: dict, deny: bool = False):
        self.token = token
        self.scripts = scripts  # request line -> (frames: list[bytes], rc, word)
        self.deny = deny
        self.received: list[str] = []
        self.connections = 0
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.bind(("127.0.0.1", 0))
        self._sock.listen(1)
        self.port = self._sock.getsockname()[1]
        self._stop = False
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop = True
        try:
            self._sock.close()
        except OSError:
            pass

    def _serve(self):
        while not self._stop:
            try:
                conn, _ = self._sock.accept()
            except OSError:
                return
            self.connections += 1
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    @staticmethod
    def _readline(conn):
        buf = b""
        while b"\n" not in buf:
            chunk = conn.recv(4096)
            if not chunk:
                return None
            buf += chunk
        return buf.split(b"\n", 1)[0].decode("ascii", "replace")

    def _handle(self, conn):
        try:
            conn.settimeout(5)
            nonce = "ab" * 32
            conn.sendall(f"A6700-WSHD 1 CHALLENGE {nonce}\n".encode("ascii"))
            auth = self._readline(conn)
            expected = hmac.new(self.token.encode("ascii"), bytes.fromhex(nonce),
                                hashlib.sha256).hexdigest()
            if self.deny or not auth or not auth.startswith("AUTH ") or auth[5:] != expected:
                conn.sendall(b"DENIED\n")
                return
            conn.sendall(b"OK\n")
            while True:
                line = self._readline(conn)
                if line is None:
                    return
                self.received.append(line)
                if line == "quit":
                    conn.sendall(b"E 0 bye\n")
                    return
                frames, rc, word = self.scripts.get(line, ([], 0, "ok"))
                for frame in frames:
                    conn.sendall(b"D " + str(len(frame)).encode("ascii") + b"\n" + frame)
                conn.sendall(f"E {rc} {word}\n".encode("ascii"))
        except OSError:
            pass
        finally:
            conn.close()


class ClientTests(unittest.TestCase):
    def test_auth_ok_status_round_trip_and_session_log(self):
        scripts = {"status": ([b"version=1\npid=42\naddr=192.168.1.5\n"], 0, "ok")}
        daemon = FakeDaemon(TOKEN, scripts)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, data, err = run_client(["--wshd-host", "127.0.0.1",
                                            "--wshd-port", str(daemon.port),
                                            "--wshd-status", "--output-dir", tmp])
                self.assertEqual(rc, 0, err)
                self.assertIn(b"addr=192.168.1.5", data)
                log = (Path(tmp) / "wshd_session.jsonl").read_text(encoding="utf-8")
                self.assertNotIn(TOKEN, log)
                entries = [json.loads(line) for line in log.splitlines()]
                self.assertEqual([e["request"] for e in entries], ["AUTH", "status"])
                self.assertTrue(all({"t", "request", "rc", "word", "bytes"} <= set(e)
                                    for e in entries))
            self.assertEqual(daemon.received, ["status"])
        finally:
            daemon.stop()

    def test_denied_auth(self):
        daemon = FakeDaemon(TOKEN, {}, deny=True)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, _, err = run_client(["--wshd-host", "127.0.0.1",
                                         "--wshd-port", str(daemon.port),
                                         "--wshd-status", "--output-dir", tmp],
                                        token="cd" * 32)
            self.assertEqual(rc, 1)
            self.assertIn("refused the token", err)
        finally:
            daemon.stop()

    def test_exec_round_trip_and_multi_frame_data(self):
        payload = b"".join(f"line {i}\n".encode() for i in range(10))
        frames = [payload[i:i + 30] for i in range(0, len(payload), 30)]
        self.assertGreater(len(frames), 1)  # the reply really is multi-frame
        scripts = {"exec cat /proc/uptime": (frames, 0, "ok")}
        daemon = FakeDaemon(TOKEN, scripts)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, data, err = run_client(["--wshd-host", "127.0.0.1",
                                            "--wshd-port", str(daemon.port),
                                            "--wshd-cmd", "cat /proc/uptime",
                                            "--output-dir", tmp])
            self.assertEqual(rc, 0, err)
            self.assertEqual(data, payload)
            self.assertEqual(daemon.received, ["exec cat /proc/uptime", "quit"])
        finally:
            daemon.stop()

    def test_watch_then_input_table_restore(self):
        scripts = {"watch 2 500 table": ([b"@6625.37 table\n0x0000\n"], 0, "ok")}
        daemon = FakeDaemon(TOKEN, scripts)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, data, err = run_client(["--wshd-host", "127.0.0.1",
                                            "--wshd-port", str(daemon.port),
                                            "--wshd-watch", "2 500 table",
                                            "--output-dir", tmp])
            self.assertEqual(rc, 0, err)
            self.assertIn(b"@6625.37 table", data)
            self.assertEqual(daemon.received, ["watch 2 500 table", "input table", "quit"])
        finally:
            daemon.stop()

    def test_input_mode_then_restore(self):
        scripts = {"input adc": ([b"@6625.37 adc\n0x01\n"], 0, "ok")}
        daemon = FakeDaemon(TOKEN, scripts)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, _, err = run_client(["--wshd-host", "127.0.0.1",
                                         "--wshd-port", str(daemon.port),
                                         "--wshd-input", "adc", "--output-dir", tmp])
            self.assertEqual(rc, 0, err)
            self.assertEqual(daemon.received, ["input adc", "input table", "quit"])
        finally:
            daemon.stop()

    def test_owner_override_sends_a_guarded_command(self):
        scripts = {"exec cat /dev/mem": ([], 0, "ok")}
        daemon = FakeDaemon(TOKEN, scripts)
        try:
            with tempfile.TemporaryDirectory() as tmp:
                rc, _, err = run_client(["--wshd-host", "127.0.0.1",
                                         "--wshd-port", str(daemon.port),
                                         "--wshd-cmd", "cat /dev/mem",
                                         "--owner-override", "--output-dir", tmp])
            self.assertEqual(rc, 0, err)
            self.assertEqual(daemon.received, ["exec cat /dev/mem", "quit"])
        finally:
            daemon.stop()

    def test_exactly_one_action_required(self):
        rc, _, err = run_client(["--wshd-host", "127.0.0.1", "--wshd-status", "--wshd-shutdown"])
        self.assertEqual(rc, 2)
        self.assertIn("exactly one", err)


class InstallJobsTests(unittest.TestCase):
    def test_octal_payloads_decode_back_to_the_binary(self):
        binary = make_binary(5000)
        jobs = dump.wshd_install_jobs(binary, TOKEN, WD)
        part_count = (len(binary) + dump.WSHD_INSTALL_PART - 1) // dump.WSHD_INSTALL_PART
        self.assertEqual(len(jobs), part_count + 4)
        rebuilt = b""
        pattern = re.compile(rb"printf '((?:\\[0-7]{3})+)' >> "
                             + re.escape(WD.encode("ascii")) + rb"/d\.part\n")
        for job in jobs[1:1 + part_count]:
            match = pattern.fullmatch(job)
            self.assertIsNotNone(match, "part job outside the printf shape")
            payload = match.group(1)  # backslash + 3 octal digits per byte
            rebuilt += bytes(int(payload[i + 1:i + 4], 8)
                             for i in range(0, len(payload), 4))
        self.assertEqual(rebuilt, binary)
        # The fullmatch above proves nothing but escapes sits between the quotes.

    def test_job_sizes_and_token_only_in_job_four(self):
        binary = make_binary(9000)
        jobs = dump.wshd_install_jobs(binary, TOKEN, WD)
        for job in jobs:
            self.assertLessEqual(len(job), 16000)
        part_count = (len(binary) + dump.WSHD_INSTALL_PART - 1) // dump.WSHD_INSTALL_PART
        # "Job 4" is the fourth kind: preflight, parts..., rename, key, launch.
        key_index = 2 + part_count
        token_bytes = TOKEN.encode("ascii")
        self.assertIn(token_bytes, jobs[key_index])
        for index, job in enumerate(jobs):
            if index != key_index:
                self.assertNotIn(token_bytes, job)
        self.assertIn(b"mkdir -m 700", jobs[0])
        self.assertIn(b"sha1sum", jobs[1 + part_count])
        self.assertIn(b"umask 077", jobs[key_index])
        last = jobs[-1]
        for flag in (b"--dir " + WD.encode(), b"--port 4641", b"--idle 0",
                     b"--lifetime 0", b"cat " + WD.encode() + b"/status"):
            self.assertIn(flag, last)

    def test_explicit_limits_and_range_validation(self):
        binary = make_binary(64)
        last = dump.wshd_install_jobs(binary, TOKEN, WD, idle=900, lifetime=7200)[-1]
        self.assertIn(b"--idle 900", last)
        self.assertIn(b"--lifetime 7200", last)
        dump.wshd_install_jobs(binary, TOKEN, WD, idle=86400, lifetime=86400)
        for kwargs in ({"idle": 59}, {"idle": 86401}, {"lifetime": 299}, {"lifetime": 86401}):
            with self.assertRaises(ValueError):
                dump.wshd_install_jobs(binary, TOKEN, WD, **kwargs)

    def test_launcher_defaults_are_unlimited(self):
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Path(tmp) / "daemon"
            daemon.write_bytes(elf_like(make_binary(400)))
            def dry(*extra):
                out = io.StringIO()
                with contextlib.redirect_stdout(out):
                    rc = dump.main(["--wifi-shell-launch", "--confirm-wifi-shell", "--dry-run",
                                    "--wifi-shell-daemon", str(daemon), *extra])
                return rc, out.getvalue()
            rc, text = dry()
            self.assertEqual(rc, 0)
            self.assertIn("--idle 0 --lifetime 0", text)
            rc, text = dry("--wifi-shell-idle", "900", "--wifi-shell-lifetime", "7200")
            self.assertIn("--idle 900 --lifetime 7200", text)
            err = io.StringIO()
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                rc, _ = dry("--wifi-shell-idle", "30")
            self.assertNotEqual(rc, 0)

    def test_bad_inputs_refused(self):
        binary = make_binary(64)
        with self.assertRaises(ValueError):
            dump.wshd_install_jobs(binary, "not-hex", WD)
        with self.assertRaises(ValueError):
            dump.wshd_install_jobs(binary, TOKEN, "/tmp_wbshd/a6700-wshd-XYZ")
        with self.assertRaises(ValueError):
            dump.wshd_install_jobs(b"", TOKEN, WD)

    def test_escape_helper_round_trip(self):
        data = bytes(range(256))
        escaped = dump.wshd_escape_octal(data)
        # Each byte becomes backslash + 3 octal digits.
        self.assertEqual(len(escaped), 4 * 256)
        self.assertEqual(bytes(int(escaped[i:i + 3], 8) for i in range(1, len(escaped), 4)),
                         data)


class TokenAndDirTests(unittest.TestCase):
    def test_wshd_dir_matches_the_daemon_rule(self):
        for _ in range(20):
            path = dump.wshd_dir()
            self.assertRegex(path, r"^/tmp_wbshd/a6700-wshd-[0-9a-f]{32}$")
        self.assertNotEqual(dump.wshd_dir(), dump.wshd_dir())

    def test_wshd_token_creates_0600_and_is_stable(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            token = dump.wshd_token(root)
            self.assertRegex(token, r"^[0-9a-f]{64}$")
            path = root / ".secrets" / "camera_a6700_shell.env"
            self.assertTrue(path.is_file())
            posix = os.name == "posix"  # Windows has no POSIX mode bits: os.chmod there only sets read-only
            if posix:
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE((root / ".secrets").stat().st_mode), 0o700)
            self.assertEqual(path.read_text(encoding="ascii"), f"TOKEN={token}\n")
            self.assertEqual(dump.wshd_token(root), token)
            if posix:
                self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)

    def test_wshd_token_rejects_a_bad_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".secrets").mkdir()
            path = root / ".secrets" / "camera_a6700_shell.env"
            path.write_text("TOKEN=xyz\n", encoding="ascii")
            with self.assertRaises(ValueError):
                dump.wshd_token(root)


class PlanAndDryRunTests(unittest.TestCase):
    def test_plan_selection_wifi_shell_mode(self):
        args = argparse.Namespace(wifi_shell_launch=True, exec=None, partitions=None,
                                  state=False, boot=False)
        self.assertEqual(dump.plan_selection(args), ("wifi-shell", [], []))

    def test_main_refuses_launch_combinations(self):
        base = ["--wifi-shell-launch", "--confirm-wifi-shell"]
        for extra in (["--state"], ["--boot"], ["--exec", "busybox cat /proc/uptime"],
                      ["--diagnose"], ["--partitions", "nflasha7"]):
            with self.subTest(extra=extra):
                err = io.StringIO()
                with mock.patch.object(sys, "stderr", err):
                    rc = dump.main(base + extra + ["--dry-run"])
                self.assertEqual(rc, 2)
                self.assertIn("Refusing", err.getvalue())

    def test_dry_run_redacts_the_token_and_never_reads_it(self):
        secrets_before = (Path.cwd() / ".secrets").exists()
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Path(tmp) / "daemon"
            payload = elf_like(make_binary(400))
            daemon.write_bytes(payload)
            out = io.StringIO()
            def refuse(*_args, **_kwargs):
                raise AssertionError("dry run must not read the token")
            with mock.patch.object(dump, "wshd_token", refuse), \
                    contextlib.redirect_stdout(out):
                rc = dump.main(["--wifi-shell-launch", "--confirm-wifi-shell", "--dry-run",
                                "--wifi-shell-daemon", str(daemon)])
            self.assertEqual(rc, 0)
            text = out.getvalue()
            self.assertIn("<token>", text)
            self.assertNotIn("0" * 64, text)
            self.assertIn(hashlib.sha256(payload).hexdigest(), text)
            self.assertIn("umask 077; printf '%s\\n' '<token>'", text)
            self.assertEqual((Path.cwd() / ".secrets").exists(), secrets_before)


class LaunchReportTests(unittest.TestCase):
    def _args(self, daemon: Path, **kwargs):
        base = {"wifi_shell_daemon": str(daemon), "wifi_shell_port": 4641,
                "wifi_shell_idle": 0, "wifi_shell_lifetime": 0}
        base.update(kwargs)
        return argparse.Namespace(**base)

    def _fake_run_job(self, binary, sha1=None, memfree="20000", ready=True):
        sha1 = sha1 if sha1 is not None else hashlib.sha1(binary).hexdigest()
        calls: list[bytes] = []

        def fake(channel, ram_dir, job, **kwargs):
            calls.append(job)
            if b"/proc/meminfo" in job:
                return (f"MemFree: {memfree} kB\nMemAvailable: {memfree} kB\n"
                        f"__RC__:0\n__JOB__:1\n")
            if b"sha1sum" in job:
                return (f"{sha1}  /tmp_wbshd/a6700-wshd-x/a6700_wifi_shelld\n"
                        f"__RC__:0\n__JOB__:2\n")
            if b"umask 077" in job:
                return "__RC__:0\n__JOB__:3\n"
            if b"--lifetime" in job:
                status = ("READY 192.168.1.5 4641 4321 6625.37\n" if ready
                          else "FAIL bind\n")
                return f"{status}__RC__:0\n__JOB__:4\n"
            return "__RC__:0\n__JOB__:5\n"

        return fake, calls

    def _launch(self, tmp, binary, sha1=None, memfree="20000", ready=True, daemon_path=None):
        daemon = Path(daemon_path) if daemon_path else Path(tmp) / "daemon"
        if daemon_path is None:
            daemon.write_bytes(binary)
        fake, calls = self._fake_run_job(binary, sha1=sha1, memfree=memfree, ready=ready)
        out = Path(tmp) / "out"
        out.mkdir()
        report = {"events": []}
        with mock.patch.object(dump, "run_job", fake), \
                mock.patch.object(dump, "wshd_token", lambda root: TOKEN):
            dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                   self._args(daemon))
        return report, calls, out

    def test_successful_launch_report_has_no_token(self):
        binary = elf_like(make_binary(5000))
        with tempfile.TemporaryDirectory() as tmp:
            report, calls, out = self._launch(tmp, binary)
            shell = report["wifi_shell"]
            self.assertEqual(shell["addr"], "192.168.1.5")
            self.assertEqual(shell["pid"], 4321)
            self.assertEqual(shell["uptime"], "6625.37")
            self.assertEqual(shell["binary_bytes"], len(binary))
            self.assertEqual(shell["binary_sha256"], hashlib.sha256(binary).hexdigest())
            self.assertEqual(shell["memfree_kib"], 20000)
            text = json.dumps(report)
            self.assertNotIn(TOKEN, text)
            self.assertNotIn(TOKEN, (out / "wshd_status.txt").read_text())
            self.assertNotIn(TOKEN, (out / "wshd_preflight.txt").read_text())
            for event in report["events"]:
                self.assertNotIn(TOKEN, json.dumps(event))
            # Job order: preflight, parts, rename, key, launch. The key job legitimately
            # carries the token (it must reach the camera); no recorded output may.
            self.assertIn(b"mkdir -m 700", calls[0])
            self.assertIn(b"umask 077", calls[-2])
            self.assertIn(TOKEN.encode(), calls[-2])
            self.assertIn(b"--lifetime 0", calls[-1])
            self.assertNotIn(TOKEN.encode(), calls[0])
            self.assertNotIn(TOKEN.encode(), calls[-1])

    def test_sha1_mismatch_removes_the_directory_and_raises(self):
        binary = elf_like(make_binary(3000))
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Path(tmp) / "daemon"
            daemon.write_bytes(binary)
            fake, calls = self._fake_run_job(binary, sha1="0" * 40)
            out = Path(tmp) / "out"
            out.mkdir()
            report = {"events": []}
            with mock.patch.object(dump, "run_job", fake), \
                    mock.patch.object(dump, "wshd_token", lambda root: TOKEN):
                with self.assertRaises(RuntimeError) as caught:
                    dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                           self._args(daemon))
            self.assertIn("camera SHA-1", str(caught.exception))
            rm_jobs = [job for job in calls if job.startswith(b"busybox rm -rf")]
            self.assertEqual(len(rm_jobs), 1)
            self.assertIn(report["wifi_shell"]["wdir"].encode(), rm_jobs[0])

    def test_memfree_guard_and_daemon_file_checks(self):
        binary = elf_like(make_binary(500))
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Path(tmp) / "daemon"
            daemon.write_bytes(binary)
            fake, _ = self._fake_run_job(binary, memfree="100")
            out = Path(tmp) / "out"
            out.mkdir()
            report = {"events": []}
            with mock.patch.object(dump, "run_job", fake), \
                    mock.patch.object(dump, "wshd_token", lambda root: TOKEN):
                with self.assertRaises(RuntimeError) as caught:
                    dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                           self._args(daemon))
            self.assertIn("MemFree below guard", str(caught.exception))
            # Missing daemon file.
            with self.assertRaises(RuntimeError):
                dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                       self._args(Path(tmp) / "missing"))
            # Not an AArch64 ELF.
            junk = Path(tmp) / "junk"
            junk.write_bytes(b"MZ" + b"\x00" * 100)
            with self.assertRaises(ValueError):
                dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                       self._args(junk))
            # Too large.
            big = Path(tmp) / "big"
            big.write_bytes(elf_like(b"\x00" * (dump.WSHD_MAX_BYTES + 1)))
            with self.assertRaises(ValueError):
                dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                       self._args(big))

    def test_daemon_not_ready_raises(self):
        binary = elf_like(make_binary(500))
        with tempfile.TemporaryDirectory() as tmp:
            daemon = Path(tmp) / "daemon"
            daemon.write_bytes(binary)
            fake, _ = self._fake_run_job(binary, ready=False)
            out = Path(tmp) / "out"
            out.mkdir()
            report = {"events": []}
            with mock.patch.object(dump, "run_job", fake), \
                    mock.patch.object(dump, "wshd_token", lambda root: TOKEN):
                with self.assertRaises(RuntimeError) as caught:
                    dump.launch_wifi_shell(dump.Channel.__new__(dump.Channel), WD, out, report,
                                           self._args(daemon))
            self.assertIn("READY", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
