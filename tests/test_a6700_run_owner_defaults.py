"""Owner decision 2026-12-13: a6700_run turns scanout and web-UI control on by default (hermetic)."""
import argparse
import unittest
from unittest import mock

from tools.research import a6700_run


def _args(**kw):
    base = dict(scanout=False, no_scanout=False, webui_control=False, no_webui_control=False,
                no_webui=False, machine_opts="", snapshot_on=None, snapshot_at=None,
                load_snapshot=None, require_snapshot=False, from_rung=None, cp_link=None)
    base.update(kw)
    return argparse.Namespace(**base)


class OwnerDefaults(unittest.TestCase):
    def setUp(self):
        p = mock.patch.dict("os.environ", {}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        import os
        os.environ.pop("A6700_WEBUI", None)

    def test_plain_run_gets_both(self):
        a = _args()
        self.assertEqual(a6700_run.apply_owner_defaults(a), ["scanout", "webui-control"])
        self.assertTrue(a.scanout and a.webui_control)

    def test_opt_outs(self):
        a = _args(no_scanout=True, no_webui_control=True)
        self.assertEqual(a6700_run.apply_owner_defaults(a), [])
        self.assertFalse(a.scanout or a.webui_control)

    def test_no_webui_keeps_control_off(self):
        a = _args(no_webui=True)
        self.assertEqual(a6700_run.apply_owner_defaults(a), ["scanout"])

    def test_snapshot_runs_keep_both_off(self):
        for kw in ({"snapshot_on": "G1"}, {"snapshot_at": 30.0}, {"load_snapshot": "t30"},
                   {"require_snapshot": True}, {"from_rung": "r1"}, {"cp_link": "/tmp/x.sock"}):
            with self.subTest(kw):
                a = _args(**kw)
                self.assertEqual(a6700_run.apply_owner_defaults(a), [])

    def test_explicit_machine_opts_win(self):
        a = _args(machine_opts="display-scanout=off,ap-keys-live=x")
        self.assertEqual(a6700_run.apply_owner_defaults(a), [])


if __name__ == "__main__":
    unittest.main()
