import unittest

from tools.research import a6700_preflight as p

PS = """\
  101 01:02:03 /Users/x/qemu-10.0.0/build/qemu-system-aarch64 -M sony-a6700,gpe-execute=on -smp 4 -m 4G -display none -monitor unix:/r/run-a/hmp.sock,server,nowait -drive if=sd,format=qcow2,file=/r/run-a/emmc.qcow2 -icount shift=1,sleep=off
  202    05:02 /opt/qemu-system-aarch64 -M sony-a6700 -smp 4 -chardev socket,id=ser0,path=/r/run-b/serial.sock,server=on,wait=off -drive if=sd,format=qcow2,file=/r/run-b/emmc.qcow2 -s -S
  303    00:09 /opt/qemu-system-aarch64 -M sony-a6700 -gdb tcp:127.0.0.1:1236 -drive if=sd,format=qcow2,file=/r/run-c/emmc.qcow2
  404    00:01 grep qemu-system-aarch64
  505    00:01 /usr/bin/python3 -m tools.research.a6700_run /r/run-d
"""

VM_STAT = """\
Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               10000.
Pages active:                            500000.
Pages inactive:                           20000.
Pages speculative:                         1000.
"""


class FreeGdbPortTests(unittest.TestCase):
    def test_picks_first_free(self):
        busy = {1234, 1235}
        self.assertEqual(p.free_gdb_port(is_free=lambda port: port not in busy), 1236)

    def test_honours_custom_range(self):
        self.assertEqual(p.free_gdb_port(range(2000, 2003), is_free=lambda port: port == 2002), 2002)

    def test_raises_when_all_busy(self):
        with self.assertRaises(RuntimeError):
            p.free_gdb_port(is_free=lambda port: False)

    def test_gdb_args_bind_loopback(self):
        self.assertEqual(p.gdb_args(1237), ["-gdb", "tcp:127.0.0.1:1237"])


class ParseQemuPsTests(unittest.TestCase):
    def setUp(self):
        self.procs = {q["pid"]: q for q in p.parse_qemu_ps(PS)}

    def test_only_qemu_binaries(self):
        self.assertEqual(sorted(self.procs), [101, 202, 303])

    def test_rundir_and_sockets(self):
        a = self.procs[101]
        self.assertEqual(a["etime"], "01:02:03")
        self.assertEqual(a["rundir"], "/r/run-a")
        self.assertEqual(a["sockets"], ["/r/run-a/hmp.sock"])
        self.assertIsNone(a["gdb_port"])
        self.assertEqual(self.procs[202]["sockets"], ["/r/run-b/serial.sock"])

    def test_gdb_ports(self):
        self.assertEqual(self.procs[202]["gdb_port"], 1234)
        self.assertTrue(self.procs[202]["waits_for_gdb"])
        self.assertEqual(self.procs[303]["gdb_port"], 1236)
        self.assertFalse(self.procs[303]["waits_for_gdb"])

    def test_no_drive(self):
        q = p.parse_qemu_ps("9 00:01 /bin/qemu-system-aarch64 -M virt\n")
        self.assertIsNone(q[0]["drive"])
        self.assertIsNone(q[0]["rundir"])


class MemoryParseTests(unittest.TestCase):
    def test_vm_stat(self):
        self.assertEqual(p.parse_vm_stat(VM_STAT), 31000 * 16384)
        self.assertIsNone(p.parse_vm_stat("garbage"))

    def test_meminfo(self):
        self.assertEqual(p.parse_meminfo("MemTotal: 8 kB\nMemAvailable:   2048 kB\n"), 2048 * 1024)
        self.assertIsNone(p.parse_meminfo("MemTotal: 8 kB\n"))


class TableTests(unittest.TestCase):
    def test_format_and_overall(self):
        checks = [p.Check("qemu binary", "PASS", "/q (1 bytes)"),
                  p.Check("running QEMU (1)", "WARN", "pid 1\n  socket /s (absent)")]
        lines = p.format_table(checks).splitlines()
        self.assertTrue(lines[0].startswith("check"))
        self.assertIn("PASS", lines[2])
        self.assertTrue(lines[4].strip().startswith("socket /s"))
        self.assertEqual(lines[4][lines[3].index("pid"):], "  socket /s (absent)")
        self.assertEqual(p.overall(checks), "WARN")
        self.assertEqual(p.overall(checks + [p.Check("x", "FAIL", "")]), "FAIL")
        self.assertEqual(p.overall([]), "PASS")

    def test_human(self):
        self.assertEqual(p.human(3 * p.GIB), "3.0 GiB")
        self.assertEqual(p.human(5 * 1024 ** 2), "5 MiB")

    def test_rel(self):
        from pathlib import Path
        self.assertEqual(p.rel("/r/a/b.md", Path("/r")), "a/b.md")
        self.assertEqual(p.rel("/elsewhere/x", Path("/r")), "/elsewhere/x")


if __name__ == "__main__":
    unittest.main()
