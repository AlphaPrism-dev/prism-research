#!/usr/bin/env python3
"""Host tests for ro_words.c.

Builds two readers into loop/tools/capture/build/:

  * ro_words_test   - compiled with -DRO_HOST_TEST; accepts --mem and prints
                      "HOST TEST BUILD" to stderr.
  * ro_words_normal - the camera build; it must reject --mem as unknown.

The test binary is pointed at large sparse regular files with --mem.  Nothing
here touches the host's /dev/mem, a camera, USB or the network.
"""

import hashlib
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "ro_words.c"
BUILD = HERE / "build"

CC = os.environ.get("CC", "gcc")
CFLAGS = ["-std=c99", "-D_GNU_SOURCE", "-Wall", "-Wextra", "-Werror", "-O2"]

EXE = None
EXE_NORMAL = None
TMPDIRS = []


def compile_binary(exe, extra):
    subprocess.run([CC, *CFLAGS, *extra, str(SRC), "-o", exe], check=True)


def setUpModule():
    global EXE, EXE_NORMAL
    BUILD.mkdir(parents=True, exist_ok=True)
    d = tempfile.mkdtemp(prefix="ro_words_", dir=str(BUILD))
    TMPDIRS.append(d)
    EXE = os.path.join(d, "ro_words_test")
    EXE_NORMAL = os.path.join(d, "ro_words_normal")
    compile_binary(EXE, ["-DRO_HOST_TEST"])
    compile_binary(EXE_NORMAL, [])


def tearDownModule():
    for d in TMPDIRS:
        shutil.rmtree(d, ignore_errors=True)


def run(*args):
    return subprocess.run([EXE, *args], capture_output=True, text=True,
                          timeout=180)


def run_normal(*args):
    return subprocess.run([EXE_NORMAL, *args], capture_output=True, text=True,
                          timeout=60)


def make_sparse(path, size):
    with open(path, "wb") as f:
        f.truncate(size)


def poke(path, offset, data):
    fd = os.open(path, os.O_WRONLY)
    try:
        os.pwrite(fd, data, offset)
    finally:
        os.close(fd)


def file_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(8 * 1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def readme_capture_commands():
    """Return one argv list per ./ro_words command in README "Capture commands".

    Shell line continuations are joined, the A-group args loop is expanded to
    its 17 byte reads, redirections are dropped and <MODEL> is replaced by a
    test value.  --mem is appended by the caller.
    """
    text = (HERE / "README.md").read_text(encoding="utf-8")
    start = text.index("## Capture commands")
    end = text.index("## Safety rules", start)
    section = text[start:end]
    commands = []
    for block in re.findall(r"```sh\n(.*?)```", section, re.S):
        joined = block.replace("\\\n", " ")
        for line in joined.splitlines():
            line = line.strip()
            if "./ro_words" not in line:
                continue
            line = line.replace(">> reads.jsonl", "")
            tokens = shlex.split(line)
            if not tokens or tokens[0] != "./ro_words":
                continue
            argv = []
            for tok in tokens[1:]:
                if tok == "$args":
                    argv.extend(
                        "0x%08X:1" % (0xF6000000 + i) for i in range(17)
                    )
                else:
                    argv.append(tok.replace("<MODEL>", "test"))
            commands.append(argv)
    return commands


class RoWordsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="mem_", dir=str(BUILD))
        TMPDIRS.append(cls.tmp)

    def memfile(self, name, size):
        path = os.path.join(self.tmp, name)
        make_sparse(path, size)
        return path

    def test_host_test_build_banner(self):
        path = self.memfile("banner.bin", 0xF6001000)
        r = run("--go", "0xF6000000", "--mem", path, "0xF6000000:4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("HOST TEST BUILD", r.stderr)

    def test_values_for_widths(self):
        path = self.memfile("values.bin", 0xF6001000)
        poke(path, 0xF6000000, struct.pack("=I", 0x11223344))
        poke(path, 0xF2404010, struct.pack("=H", 0xBEEF))
        poke(path, 0xF6000010, struct.pack("=B", 0x5A))
        before = file_hash(path)

        r = run("--go", "0xF6000000", "--go", "0xF2404000", "--mem", path,
                "0xF6000000:4", "0xF2404010:2", "0xF6000010:1")

        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(lines[0]["pa"], "0xF6000000")
        self.assertEqual(lines[0]["width"], 4)
        self.assertEqual(int(lines[0]["value"], 16), 0x11223344)
        self.assertEqual(lines[1]["width"], 2)
        self.assertEqual(int(lines[1]["value"], 16), 0xBEEF)
        self.assertEqual(lines[2]["width"], 1)
        self.assertEqual(int(lines[2]["value"], 16), 0x5A)
        for line in lines:
            self.assertEqual(line["sample"], 0)
            self.assertIn("uptime_s", line)
            self.assertEqual(line["state"], "")
        self.assertEqual(file_hash(path), before)

    def test_page_without_go_is_refused(self):
        path = self.memfile("nogo.bin", 0xF6001000)
        r = run("--mem", path, "0xF6000000:4")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_page_outside_allowlist_is_refused(self):
        path = self.memfile("notallowed.bin", 0xF6002000)
        # A --go page that is itself outside the allowlist is invalid.
        r = run("--go", "0xF6001000", "--mem", path, "0xF6000000:4")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        # An address on a page outside the allowlist is also refused.
        r = run("--go", "0xF6000000", "--mem", path, "0xF6001000:4")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")

    def test_unlisted_in_page_address_is_refused(self):
        path = self.memfile("unlisted.bin", 0xF6001000)
        before = file_hash(path)
        cases = (
            ("0xF0304000", "0xF0304104:4"),  # D1 repro: in-page, not listed
            ("0xF6000000", "0xF6000011:1"),  # optional byte without the flag
            ("0xF6000000", "0xF6000010:4"),  # word at an approved byte offset
            ("0xF2404000", "0xF2404010:4"),  # wrong width at approved address
        )
        for go, spec in cases:
            r = run("--go", go, "--mem", path, spec)
            self.assertEqual(r.returncode, 2, spec)
            self.assertEqual(r.stdout, "", spec)
            self.assertNotIn("attempting", r.stderr, spec)
        self.assertEqual(file_hash(path), before)

    def test_lens_extended_gates_optional_bytes(self):
        path = self.memfile("lens.bin", 0xF6001000)
        poke(path, 0xF6000011, struct.pack("=B", 0x77))
        poke(path, 0xF60000FF, struct.pack("=B", 0x88))

        for spec in ("0xF6000011:1", "0xF60000FF:1"):
            r = run("--go", "0xF6000000", "--mem", path, spec)
            self.assertEqual(r.returncode, 2, spec)
            self.assertEqual(r.stdout, "", spec)

        r = run("--go", "0xF6000000", "--lens-extended", "--mem", path,
                "0xF6000011:1", "0xF60000FF:1")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual([int(x["value"], 16) for x in lines], [0x77, 0x88])

        for spec in ("0xF6000010:4", "0xF6000100:1", "0xF6000011:2"):
            r = run("--go", "0xF6000000", "--lens-extended", "--mem", path,
                    spec)
            self.assertEqual(r.returncode, 2, spec)
            self.assertEqual(r.stdout, "", spec)

    def test_normal_build_rejects_mem(self):
        # Pass no valid address, so even an accidental acceptance cannot open
        # /dev/mem.  The normal build must call --mem an unknown option.
        path = self.memfile("normal.bin", 0x1000)
        r = run_normal("--mem", path)
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertIn("unknown option: --mem", r.stderr)
        self.assertNotIn("HOST TEST BUILD", r.stderr)

    def test_readme_capture_commands_parse_and_run(self):
        path = self.memfile("readme.bin", 0xF6001000)
        commands = readme_capture_commands()
        self.assertEqual(len(commands), 12)
        for argv in commands:
            r = run(*argv, "--mem", path)
            self.assertEqual(r.returncode, 0, (argv, r.stderr))
            self.assertNotIn("error", r.stdout, argv)
            samples = 1
            if "--samples" in argv:
                samples = int(argv[argv.index("--samples") + 1])
            naddr = sum(
                1 for tok in argv
                if re.fullmatch(r"0x[0-9A-Fa-f]+:[124]", tok)
            )
            lines = r.stdout.splitlines()
            self.assertEqual(len(lines), samples * naddr, argv)
            for line in lines:
                self.assertIn("value", json.loads(line))

    def test_misaligned_address_is_refused(self):
        path = self.memfile("misaligned.bin", 0xF6001000)
        for spec in ("0xF6000001:2", "0xF6000003:4", "0xF6000002:4"):
            r = run("--go", "0xF6000000", "--mem", path, spec)
            self.assertEqual(r.returncode, 2, spec)
            self.assertEqual(r.stdout, "")

    def test_bad_width_is_refused(self):
        path = self.memfile("badwidth.bin", 0xF6001000)
        for spec in ("0xF6000000:0", "0xF6000000:3", "0xF6000000:8"):
            r = run("--go", "0xF6000000", "--mem", path, spec)
            self.assertEqual(r.returncode, 2, spec)
            self.assertEqual(r.stdout, "")

    def test_no_read_when_any_argument_invalid(self):
        path = self.memfile("invalid_mix.bin", 0xF6001000)
        before = file_hash(path)
        r = run("--go", "0xF6000000", "--mem", path,
                "0xF6000000:4", "0xF6000000:3")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("attempting", r.stderr)
        self.assertEqual(file_hash(path), before)

        r = run("--go", "0xF6000000", "--samples", "1001", "--mem", path,
                "0xF6000000:4")
        self.assertEqual(r.returncode, 2)
        self.assertEqual(r.stdout, "")
        self.assertNotIn("attempting", r.stderr)

    def test_bus_error_is_caught_and_scan_continues(self):
        # File spans exactly the 0xF2400000 page; the next page starts at EOF,
        # so mapping and touching it raises SIGBUS.
        path = self.memfile("bus.bin", 0xF2401000)
        poke(path, 0xF2400000, struct.pack("=I", 0xCAFEBABE))

        r = run("--go", "0xF2400000", "--go", "0xF2401000", "--mem", path,
                "0xF2400000:4", "0xF2401000:2", "0xF2400000:4")

        self.assertEqual(r.returncode, 3, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual(len(lines), 3)
        self.assertEqual(int(lines[0]["value"], 16), 0xCAFEBABE)
        self.assertIn("error", lines[1])
        self.assertNotIn("value", lines[1])
        self.assertIn("bus", lines[1]["error"])
        self.assertEqual(int(lines[2]["value"], 16), 0xCAFEBABE)
        self.assertIn("attempting 0xF2401000", r.stderr)

    def test_samples_and_state_are_reported(self):
        path = self.memfile("samples.bin", 0xF6001000)
        poke(path, 0xF6000000, struct.pack("=I", 0x01020304))
        state = 'lens "A", idle\\line'
        r = run("--go", "0xF6000000", "--samples", "2", "--mem", path,
                "--state", state, "0xF6000000:4")
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = [json.loads(x) for x in r.stdout.splitlines()]
        self.assertEqual(len(lines), 2)
        self.assertEqual([x["sample"] for x in lines], [0, 1])
        self.assertEqual(lines[1]["state"], state)


if __name__ == "__main__":
    unittest.main()
