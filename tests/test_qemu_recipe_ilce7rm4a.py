"""run.sh RECIPE=ilce_7rm4a (E0828): the recipe's defaults, its refusals and that set variables win.

RecipeRefusals runs the whole run.sh: each case is refused by the recipe before any input is read or QEMU
starts. RecipeBlock executes the recipe block cut out of run.sh (recipe_default() through its esac) under
`set -euo pipefail` and prints the resulting variables and QEMU arguments, so no packaged inputs or QEMU
build are needed.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'emulators/qemu-a6400/run.sh'
TEXT = RUN.read_text(encoding='utf-8')
BLOCK = TEXT[TEXT.index('ilce_7rm4a)\n'):TEXT.index('Unknown RECIPE=')]

# Options E0812..E0827 established for boot, card, stills, movie and playback.
EXPECTED_ONES = ('CRCDC_MODEL', 'PCIE_LINKUP', 'DFE_DDR_READY', 'DFE_DDR_LP', 'PCIE_ROOTPORT', 'REAR_CONTROLS',
                 'PCIE_CARD_READER', 'STILL_CAPTURE', 'FE_DMAC_POLL', 'ZMA1_STARTUP', 'ZMA1_JPEG_FILL',
                 'ZMA1_JPEG_DECODE', 'CLKRST_MODEL', 'CAIF_CAPTURE_SYNC', 'MOVIE_CODEC_HLE', 'CODEC_LIMITS',
                 'PL330_DMA', 'AUDIO_IO', 'NFC_RFDET_IDLE')


def _run(env_extra):
    env = {k: v for k, v in os.environ.items() if k not in ('RECIPE', 'A6400_PACKAGED_DATA_DIR')}
    env.update(env_extra)
    return subprocess.run(['bash', str(RUN)], env=env, capture_output=True, text=True, timeout=60, check=False)


class RecipeText(unittest.TestCase):
    def test_every_option_is_a_default(self):
        listed = set()
        for m in re.finditer(r'for v in ([A-Z0-9_ \\\n]+); do\n\s+recipe_default "\$v" 1', BLOCK):
            listed.update(m.group(1).replace('\\', ' ').split())
        self.assertEqual(listed, set(EXPECTED_ONES))
        for line in ('recipe_default MACHINE_NAME sony-a7rm4a', 'recipe_default PCIE_CARD_READER_DEVICE 0x8750+0x8751',
                     'recipe_default LIVEVIEW_SOURCE bars', 'recipe_default EVSEL_LATE_US 500',
                     'recipe_default EMOUNT_LENS fe50f18', 'recipe_default SUBMICRO_PAGE ""',
                     'RECIPE_ARGS+=(-global cxd90045-campig.iif1-model=on)',
                     'RECIPE_ARGS+=(-global sd-card.speed-class=10)'):
            self.assertIn(line, BLOCK)

    def test_recipe_args_reach_qemu_and_icount_stays(self):
        self.assertIn('${RECIPE_ARGS[@]+"${RECIPE_ARGS[@]}"}', TEXT)
        self.assertIn('${QEMU_EXTRA--icount shift=0,sleep=on}', TEXT)

    def test_recipe_runs_before_the_option_checks(self):
        self.assertLess(TEXT.index('case "${RECIPE:-}" in'), TEXT.index('ZMA1_JPEG_FILL=1 requires ZMA1_STARTUP=1'))


@unittest.skipIf(sys.platform == 'win32', 'bash recipe tests require POSIX bash')
class RecipeRefusals(unittest.TestCase):
    def test_unknown_recipe(self):
        r = _run({'RECIPE': 'ilce_9'})
        self.assertEqual(r.returncode, 1)
        self.assertIn('Unknown RECIPE=ilce_9', r.stderr)

    def test_needs_packaged_inputs(self):
        r = _run({'RECIPE': 'ilce_7rm4a'})
        self.assertEqual(r.returncode, 1)
        self.assertIn('needs A6400_PACKAGED_DATA_DIR', r.stderr)

    def test_refuses_another_body_package(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'manifest.json').write_text(json.dumps({'body': 'ilce_6400', 'outputs': []}))
            r = _run({'RECIPE': 'ilce_7rm4a', 'A6400_PACKAGED_DATA_DIR': d})
        self.assertEqual(r.returncode, 1)
        self.assertIn('is not an ilce_7rm4a package', r.stderr)

    def test_missing_card_image(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, 'manifest.json').write_text(json.dumps({'body': 'ilce_7rm4a', 'outputs': []}))
            r = _run({'RECIPE': 'ilce_7rm4a', 'A6400_PACKAGED_DATA_DIR': d, 'PCIE_SD0': str(Path(d, 'none.img'))})
        self.assertEqual(r.returncode, 1)
        self.assertIn('PCIE_SD0 is not a file', r.stderr)


START = TEXT.index('recipe_default() {')
END = TEXT.index('\nesac\n', TEXT.index('Unknown RECIPE=')) + len('\nesac\n')
SNIPPET = TEXT[START:END]
SHOW = ('MACHINE_NAME', 'SUBMICRO_FRAMES', 'SUBMICRO_FRAMES_SHA', 'SUBMICRO_PAGE', 'ULOGIO', 'IDT_CAM',
        'LIVEVIEW_SOURCE', 'EVSEL_LATE_US', 'EMOUNT_LENS', 'PCIE_CARD_READER_DEVICE') + EXPECTED_ONES


def _block(d, env_extra=None, unset=()):
    """Run the recipe block with packaged dir d; return (variables, RECIPE_ARGS, exported names)."""
    script = 'set -euo pipefail\n' + SNIPPET + ''.join(
        f'printf "V %s=%s\\n" {v} "${{{v}-<unset>}}"\n' for v in SHOW) + \
        'for a in ${RECIPE_ARGS[@]+"${RECIPE_ARGS[@]}"}; do printf "A %s\\n" "$a"; done\n' + \
        'export -p | sed -n "s/^declare -x \\([A-Z0-9_]*\\)=.*/X \\1/p"\n'
    env = {k: v for k, v in os.environ.items() if k not in SHOW and not k.startswith('PCIE_SD')}
    for k in unset:
        env.pop(k, None)
    env.update({'RECIPE': 'ilce_7rm4a', 'A6400_PACKAGED_DATA_DIR': d})
    env.update(env_extra or {})
    r = subprocess.run(['bash', '-c', script], env=env, capture_output=True, text=True, timeout=60, check=False)
    if r.returncode:
        raise AssertionError(f'recipe block failed ({r.returncode}): {r.stderr}')
    variables, args, exported = {}, [], set()
    for line in r.stdout.splitlines():
        tag, _, rest = line.partition(' ')
        if tag == 'V':
            k, _, v = rest.partition('=')
            variables[k] = v
        elif tag == 'A':
            args.append(rest)
        elif tag == 'X':
            exported.add(rest)
    return variables, args, exported


@unittest.skipIf(sys.platform == 'win32', 'bash recipe tests require POSIX bash')
class RecipeBlock(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.d = self._tmp.name
        Path(self.d, 'manifest.json').write_text(json.dumps({'body': 'ilce_7rm4a', 'outputs': [
            {'path': 'idt_cam.bin', 'sha256': '1' * 64},
            {'path': 'submicro-frames-powered.bin', 'sha256': 'ab' * 32}]}))

    def tearDown(self):
        self._tmp.cleanup()

    def test_defaults_are_set_and_exported(self):
        v, args, exported = _block(self.d)
        for name in EXPECTED_ONES:
            self.assertEqual(v[name], '1', name)
        self.assertEqual(v['MACHINE_NAME'], 'sony-a7rm4a')
        self.assertEqual(v['SUBMICRO_FRAMES'], f'{self.d}/submicro-frames-powered.bin')
        self.assertEqual(v['SUBMICRO_FRAMES_SHA'], 'ab' * 32)   # read from manifest.json
        self.assertEqual((v['SUBMICRO_PAGE'], v['ULOGIO']), ('', ''))
        self.assertEqual(v['IDT_CAM'], f'{self.d}/idt_cam.bin')
        self.assertEqual((v['LIVEVIEW_SOURCE'], v['EVSEL_LATE_US'], v['EMOUNT_LENS']), ('bars', '500', 'fe50f18'))
        self.assertEqual(v['PCIE_CARD_READER_DEVICE'], '0x8750+0x8751')
        self.assertTrue(set(SHOW) <= exported, set(SHOW) - exported)   # run.sh's later python steps see them
        self.assertEqual(args, ['-global', 'cxd90045-campig.iif1-model=on', '-global', 'sd-card.speed-class=10',
                                '-drive', 'if=none,id=pcie-sd0', '-drive', 'if=none,id=pcie-sd1'])

    def test_a_set_variable_wins_even_when_empty(self):
        v, _, _ = _block(self.d, {'LIVEVIEW_SOURCE': 'none', 'PCIE_ROOTPORT': '0', 'EMOUNT_LENS': '',
                                  'MACHINE_NAME': 'sony-a7rm4a-test'})
        self.assertEqual((v['LIVEVIEW_SOURCE'], v['PCIE_ROOTPORT'], v['EMOUNT_LENS'], v['MACHINE_NAME']),
                         ('none', '0', '', 'sony-a7rm4a-test'))
        self.assertEqual(v['STILL_CAPTURE'], '1')   # the others still get their defaults

    def test_own_submicro_frames_get_no_manifest_hash(self):
        own = str(Path(self.d, 'own-frames.bin'))
        v, _, _ = _block(self.d, {'SUBMICRO_FRAMES': own})
        self.assertEqual(v['SUBMICRO_FRAMES'], own)
        self.assertEqual(v['SUBMICRO_FRAMES_SHA'], '<unset>')

    def test_card_images_raw_and_qcow2(self):
        raw, q = Path(self.d, 'card.img'), Path(self.d, 'card2.qcow2')
        raw.write_bytes(b''), q.write_bytes(b'')
        _, args, _ = _block(self.d, {'PCIE_SD0': str(raw), 'PCIE_SD1': str(q)})
        self.assertEqual(args[-4:], ['-drive', f'if=none,id=pcie-sd0,file={raw},format=raw',
                                     '-drive', f'if=none,id=pcie-sd1,file={q},format=qcow2'])


if __name__ == '__main__':
    unittest.main()
