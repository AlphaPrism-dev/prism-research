"""E1300019. Constructed observation records only, without firmware or devices."""
from pathlib import Path
import tempfile
import unittest

from tools.research import avcam_ec_adc as adc

P = 0x6201000C
CB = 0x62075800
REQUEST = [
    (0x6386419C, "W", P, 4, 0xFFF0),
    (0x638641A4, "W", P + 4, 1, 0),
    (0x638641AC, "W", P + 5, 1, 2),
]
REPLY = [
    (0x63A59708, "R", P, 4, 0xFFF0),
    (0x63A596A8, "R", P + 4, 1, 0),
    (0x63A596B0, "R", P + 5, 1, 2),
    (0x63A596C8, "R", 0x64438968, 2, 0xFFFF),
    (0x63A596CC, "W", P + 6, 2, 0xFFFF),
]
LOAD = (0x638641B2, "R", P + 6, 2, 0xFFFF)
CALLS = [
    ("osal_valloc_msg_wait", 0x720018, 0x62301DF4, 8, 1),
    ("allocated_block", 0x62301DF4, 4, P),
    ("allocated", 0), ("osal_snd_sync_msg", 0x720018, P),
    ("dispatch", P - 12, CB), ("handler", P, 0),
    ("sent", 0), ("osal_free_msg", 0x720018, P), ("freed", 0),
]


class AdcContractTests(unittest.TestCase):
    def test_equal_values_have_distinct_provenance(self):
        hit, stale = REQUEST + REPLY + [LOAD], REQUEST + [LOAD]
        adc.verify_read(hit, P, 0, 2, 0xFFFF, True, True)
        adc.verify_read(stale, P, 0, 2, 0xFFFF, False, True)
        for events, registered in ((hit, False), (stale, True)):
            with self.assertRaises(ValueError):
                adc.verify_read(events, P, 0, 2, 0xFFFF, registered, True)

    def test_reject_wrong_cell_writer_width_and_order(self):
        for bad in (REPLY[:-2] + [(0x63A596C8, "R", 0x64438980, 2, 0xFFFF), REPLY[-1]],
                    REPLY[:-1] + [(0x63A596BA, "W", P + 6, 2, 0xFFFF)],
                    REPLY[:-1] + [(0x63A596CC, "W", P + 6, 4, 0xFFFF)],
                    REPLY + [REPLY[-1]], REPLY[:-2] + REPLY[-2:][::-1]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adc.verify_read(REQUEST + bad + [LOAD], P, 0, 2, 0xFFFF, True, True)

    def test_get_d_upper_bound_and_rejections(self):
        for unit, channel in ((1, 11), (0, 12), (2, 0)):
            events = [(0x63A59C60, "W", P, 4, 0xFFF0), (0x63A59C66, "W", P + 4, 1, unit),
                      (0x63A59C6E, "W", P + 5, 1, channel), REPLY[0], (0x63A596A8, "R", P + 4, 1, unit)]
            if unit < 2:
                events.append((0x63A596B0, "R", P + 5, 1, channel))
            if unit == 1:
                result = 0x3FF
                events += [(0x63A596C8, "R", 0x64438992, 2, result), (0x63A596CC, "W", P + 6, 2, result)]
            else:
                result = 0xFFFF
                events.append((0x63A596BA, "W", P + 6, 2, result))
            adc.verify_read(events, P, unit, channel, result, True, False)
            with self.assertRaises(ValueError):
                adc.verify_read(events[:-1] + [REPLY[-2], events[-1]], P, unit, channel, result, True, False)

    def test_lifetime_and_callback_identity(self):
        self.assertEqual(adc.verify_transfer(CALLS, adc.EC, CB), (P, 0))
        absent = CALLS[:4] + [("sent", 0xFFFFFC04)] + CALLS[-2:]
        self.assertEqual(adc.verify_transfer(absent, adc.EC, 0), (P, 0xFFFFFC04))
        for bad in (absent, CALLS[:4] + CALLS[5:], CALLS[:-2], CALLS + CALLS[-2:],
                    CALLS[:1] + [("allocated_block", 0x62301DF4, 4, P - 32)] + CALLS[2:],
                    CALLS[:4] + [("dispatch", P - 12, CB + 32)] + CALLS[5:],
                    CALLS[:-2] + [("osal_free_msg", 0x720018, P + 16)] + CALLS[-1:],
                    CALLS[:-3] + [("sent", 0xFFFFFC04)] + CALLS[-2:]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                adc.verify_transfer(bad, adc.EC, CB)
        with self.assertRaises(ValueError):
            adc.verify_transfer(CALLS[:4] + CALLS[-3:], adc.EC, 0)

    def test_wrong_updater_or_archive_fails_before_emulation(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            tree = Path(tmp)
            (tree / "nflasha3_unpacked").mkdir()
            (tree / "nflasha3_unpacked/av-cam.bin").write_bytes(b"fixture")
            with self.assertRaisesRegex(ValueError, "av-cam.bin: input SHA-256"):
                adc.replay(tree)
            for name in adc.SNAPSHOTS:
                (tree / name).write_bytes(b"fixture")
                with self.assertRaisesRegex(ValueError, name + ": input SHA-256"):
                    adc.replay(tree, tree / name)
