"""ILCE-7M3 4.04 self-contained RAM kit: the libJit.so constructor (tools/native_camera/mlv2/ram_kit_ilce7m3.c),
its blob generator (make_ram_kit.py) and the launcher's persistent-state lock (ram_launch_ilce7m3.sh).

The constructor must carry the launcher and the reader itself (the 4.04 /tmp/jiritsu/ramdsk exists only inside
SET_FIRM, E0808), mount its own tmpfs on /tmp_bt only when /tmp_bt is not already a mount point, create new files
only under /tmp_bt/kit, and make no other write. The launcher must switch every mod off (sd-disabled) and stop when
the persistent state it records before and after the install differs, so on a camera the seventh "Mods" tab is the
only result signal and nothing is written to the card or the internal flash.
"""

import hashlib
import importlib.util
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from project_paths import PROJECT_ROOT

MLV2 = PROJECT_ROOT / 'tools/native_camera/mlv2'
SOURCE = MLV2 / 'ram_kit_ilce7m3.c'
LAUNCHER = MLV2 / 'ram_launch_ilce7m3.sh'


def load_make_ram_kit():
    spec = importlib.util.spec_from_file_location('make_ram_kit', MLV2 / 'make_ram_kit.py')
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fake_arm_exec(size=256):
    head = bytearray(52)
    head[:4] = b'\x7fELF'
    head[4], head[5], head[6] = 1, 1, 1      # ELFCLASS32, little endian, version
    head[16], head[18] = 2, 40               # ET_EXEC, EM_ARM
    return bytes(head) + bytes(size - 52)


def strip_c_comments(text):
    return re.sub(r'/\*.*?\*/', '', text, flags=re.S)


class MakeRamKitTests(unittest.TestCase):
    def setUp(self):
        self.mk = load_make_ram_kit()
        self.text = LAUNCHER.read_text(encoding='ascii')
        self.digest = hashlib.sha256(b'archive').hexdigest()

    def test_digest_pinned_right_before_set_eu(self):
        pinned = self.mk.pin_launcher(self.text, self.digest)
        self.assertIn(f'\nset -- {self.digest}\nset -eu\n', pinned)
        self.assertEqual(pinned.count('set -- '), self.text.count('set -- ') + 1)
        self.assertEqual(pinned.replace(f'set -- {self.digest}\n', '', 1), self.text)

    def test_pin_refuses_bad_input(self):
        with self.assertRaises(ValueError):
            self.mk.pin_launcher(self.text, 'ABC')
        with self.assertRaises(ValueError):
            self.mk.pin_launcher(self.text.replace('\nset -eu\n', '\n'), self.digest)
        with self.assertRaises(ValueError):
            self.mk.pin_launcher(self.mk.pin_launcher(self.text, self.digest), self.digest)
        with self.assertRaises(ValueError):
            self.mk.pin_launcher('#!/bin/bash\nset -eu\n', self.digest)

    def test_reader_must_be_an_arm_executable(self):
        with self.assertRaises(ValueError):
            self.mk.build(b'archive', b'not an elf' + bytes(64), self.text)
        x86 = bytearray(fake_arm_exec())
        x86[18] = 3
        with self.assertRaises(ValueError):
            self.mk.build(b'archive', bytes(x86), self.text)

    def test_header_carries_exact_blobs(self):
        reader = fake_arm_exec(300)
        header, manifest = self.mk.build(b'archive', reader, self.text)
        self.assertEqual(manifest['archive']['sha256'], self.digest)
        self.assertEqual(manifest['reader'], {'bytes': 300, 'sha256': hashlib.sha256(reader).hexdigest()})
        for name, size in (('RAM_KIT_LAUNCHER', manifest['launcher']['bytes']), ('RAM_KIT_READER', 300)):
            m = re.search(rf'static const unsigned char {name}\[(\d+)\] = \{{(.*?)\}};', header, re.S)
            self.assertIsNotNone(m)
            self.assertEqual(int(m.group(1)), size)
            data = bytes(int(v, 16) for v in re.findall(r'0x([0-9a-f]{2})', m.group(2)))
            self.assertEqual(len(data), size)
            if name == 'RAM_KIT_READER':
                self.assertEqual(data, reader)
            else:
                self.assertEqual(hashlib.sha256(data).hexdigest(), manifest['launcher']['sha256'])
                self.assertTrue(data.decode('ascii').startswith('#!/bin/sh\n'))

    @unittest.skipUnless(shutil.which('sh'), 'no POSIX sh on this host')
    def test_pinned_launcher_is_valid_sh(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'launch.sh'
            path.write_text(self.mk.pin_launcher(self.text, self.digest), encoding='ascii')
            subprocess.run(['sh', '-n', str(path)], check=True)


class RamKitConstructorTests(unittest.TestCase):
    def setUp(self):
        self.text = SOURCE.read_text(encoding='ascii')
        self.code = strip_c_comments(self.text)

    def test_only_the_expected_system_calls(self):
        defined = {name: int(num) for name, num in re.findall(r'#define SYS_(\w+)\s+(\d+)', self.code)}
        self.assertEqual(defined, {'exit': 1, 'fork': 2, 'read': 3, 'write': 4, 'open': 5, 'close': 6, 'execve': 11,
                                   'mount': 21, 'mkdir': 39, 'dup2': 63, 'setsid': 66, 'wait4': 114, 'getuid': 199})
        used = set(re.findall(r'sc\d\(SYS_(\w+)', self.code))
        self.assertEqual(used, set(defined))
        self.assertNotRegex(self.code, r'sc\d\(\s*\d')       # every call goes through a named number

    def test_writes_only_new_files_in_its_own_tmpfs(self):
        for path in ('/setting', '/etc', 'nflasha', '/dev/mmca', '/tmp/', 'ld.so.preload', '/mnt'):
            self.assertNotIn(path, self.code)
        self.assertIn('#define KIT_DIR      "/tmp_bt/kit"', self.code)
        self.assertIn('O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW', self.code)
        self.assertEqual(self.code.count('SYS_write,'), 1)
        self.assertEqual(self.code.count('SYS_mount,'), 1)
        self.assertIn('(long)"tmpfs", (long)"/tmp_bt", (long)"tmpfs", MS_NOSUID | MS_NODEV', self.code)
        self.assertNotIn('O_TRUNC', self.code)

    def test_refuses_before_mounting(self):
        body = self.code[self.code.index('static void ram_kit_launch'):]
        uid = body.index('SYS_getuid')
        fork = body.index('SYS_fork')
        check = body.index('tmp_bt_mounted() != 0')
        mount = body.index('SYS_mount')
        mkdir = body.index('SYS_mkdir')
        execve = body.index('SYS_execve')
        self.assertLess(uid, fork)
        self.assertLess(check, mount)
        self.assertLess(mount, mkdir)
        self.assertLess(mkdir, execve)
        self.assertIn('" /tmp_bt "', self.code)
        self.assertIn('if (n >= MOUNTS_MAX) { sc1(SYS_close, fd); return -1; }', self.code)   # fails closed

    def test_runs_the_embedded_launcher_with_a_fixed_environment(self):
        self.assertIn('#include "ram_kit_blobs.h"', self.code)
        self.assertIn('#define KIT_LAUNCHER KIT_DIR "/mlv2_ram_launch.sh"', self.code)
        self.assertIn('argv[1] = KIT_LAUNCHER;', self.code)
        self.assertIn('envp[0] = "PATH=/bin:/sbin:/usr/bin:/usr/sbin";', self.code)
        self.assertIn('__attribute__((constructor)) static void ram_kit_launch(void)', self.code)


class LauncherLockTests(unittest.TestCase):
    def setUp(self):
        text = LAUNCHER.read_text(encoding='ascii')
        self.code = '\n'.join(line for line in text.splitlines() if not line.lstrip().startswith('#'))

    def test_changed_state_disables_mods_and_stops(self):
        changed = self.code.index('echo A7M3_RAM_PERSISTENT_CHANGED')
        lock = self.code.index(': > sd-disabled', changed)
        stop = self.code.index('exit 1', lock)
        watch = self.code.index('validate_returned_card()')
        self.assertLess(changed, lock)
        self.assertLess(lock, stop)
        self.assertLess(stop, watch)
        self.assertIn('echo A7M3_RAM_LOCKED', self.code[lock:stop])

    def test_no_result_file_outside_the_tmpfs_stage(self):
        for line in self.code.splitlines():
            for target in re.findall(r'>\s*"?([^\s;|&")]+)', line):
                if target.startswith('/') and target != '/dev/null':
                    self.fail(f'launcher redirects to {target}: {line}')


if __name__ == '__main__':
    unittest.main()
