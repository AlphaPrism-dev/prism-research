"""Tests for tools.research.libmpr_qemu_ipc_trace (E2300003)."""
from __future__ import annotations

import unittest

from tools.research.libmpr_qemu_ipc_trace import (
    ROOT,
    probe_qemu_live_readiness,
    resolve_firmware_root,
    run_ipc_and_abi_verification,
    scan_avcam_osal_queues,
)


try:
    resolve_firmware_root(ROOT)
    _HAS_FIRMWARE = True
except FileNotFoundError:
    _HAS_FIRMWARE = False


@unittest.skipUnless(_HAS_FIRMWARE, "ILCE-6400 2.00 unpacked firmware not present")
class LibmprQemuIpcTests(unittest.TestCase):
    def test_qemu_readiness_fails_closed_when_boot_inputs_missing(self) -> None:
        probe = probe_qemu_live_readiness(ROOT)
        self.assertFalse(probe["live_qemu_bootable"])
        self.assertIn("emmc.img", probe["missing_boot_inputs"])
        self.assertIn("setting.tar", probe["missing_boot_inputs"])
        self.assertIsNotNone(probe["present_firmware_inputs"]["libmpr_so"])
        self.assertIsNotNone(probe["present_firmware_inputs"]["av_cam_bin"])

    def test_avcam_shared_osal_queue_census(self) -> None:
        fw_root = resolve_firmware_root(ROOT)
        avcam = (fw_root / "0700_part_image" / "dev" / "nflasha3_unpacked" / "av-cam.bin").read_bytes()
        hits = scan_avcam_osal_queues(avcam)
        self.assertEqual(hits["DMM_QUEUE"]["count"], 98)
        self.assertEqual(hits["SACLIB_QUEUE"]["count"], 14)
        self.assertEqual(hits["UTIMER_0"]["count"], 122)
        self.assertEqual(hits["UPMCTRL"]["count"], 11)
        self.assertEqual(hits["META_SUPPLIER"]["count"], 2)
        self.assertEqual(hits["CODEC_55001F"]["count"], 0)
        self.assertEqual(hits["CODEC_C70047"]["count"], 0)

    def test_cross_binary_unicorn_ipc_and_abi_replay(self) -> None:
        receipt = run_ipc_and_abi_verification(ROOT)
        abis = receipt["abi_items"]

        osal = abis["osal-uipc-bridge"]
        self.assertEqual(osal["patched_osal_imports_count"], 14)
        reqs = {ev["request"] for ev in osal["ioctl_events"]}
        self.assertIn("0x80000006", reqs)
        self.assertIn("0x80000007", reqs)
        self.assertEqual(osal["avcam_upmctrl_0x00920277_replay"]["status"], "returned")
        self.assertEqual(osal["avcam_osal_events"][0]["qid"], "0x00920277")

        self.assertEqual(abis["mpr-if-command-bus"]["mcmd_set_region_info_0x88340d"]["status"], "returned")
        self.assertEqual(abis["wfs-fsys-io-contract"]["handle_alloc_0x880949"]["status"], "returned")
        self.assertEqual(abis["wfs-fsys-io-contract"]["handle_find_0x8809fd"]["status"], "returned")
        self.assertEqual(abis["xavc-multiplex-abi"]["is_allowed_codec_0x13"]["r0"], "0x00000001")
        self.assertEqual(abis["xavc-multiplex-abi"]["is_allowed_codec_0x06"]["r0"], "0x00000001")
        self.assertEqual(abis["ifo-metadata-abi"]["xavc_ifo_update_params_0x7c1431"]["status"], "returned")
        self.assertEqual(abis["ifo-metadata-abi"]["mp4_ifo_update_params_0x7bba3d"]["status"], "returned")

        vas = receipt["live_executed_vas"]
        self.assertGreater(vas["libmpr_so_count"], 300)
        self.assertGreater(vas["libosal_uipc_so_count"], 50)
        self.assertGreater(vas["av_cam_bin_count"], 20)


if __name__ == "__main__":
    unittest.main()
