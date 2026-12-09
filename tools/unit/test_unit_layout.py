#!/usr/bin/env python3
"""Host checks for the shared-family/per-unit boundary."""
import importlib.util
import os
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
DEV = os.path.normpath(os.path.join(HERE, "../.."))


def read(*parts):
    with open(os.path.join(DEV, *parts), encoding="utf-8") as source:
        return source.read()


def load_checker():
    path = os.path.join(HERE, "check-unit.py")
    spec = importlib.util.spec_from_file_location("check_unit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class UnitLayoutTest(unittest.TestCase):
    def test_checked_in_unit_and_vendor_pair(self):
        self.assertEqual(load_checker().check("joying_jy_tq160n4g_1"), [])

    def test_bluetooth_type_choice_is_unit_specific(self):
        self.assertNotIn("com.syu.ps", read("common", "fyt-apps-disabled.txt").splitlines())
        self.assertIn("com.syu.ps", read("units", "joying_jy_tq160n4g_1", "apps-disabled.txt").splitlines())

    def test_overscan_comes_from_unit_property(self):
        script = read("common", "rootdir", "bin", "fyt_firstboot.sh")
        self.assertIn("getprop ro.fyt.unit.overscan", script)
        self.assertNotIn("wm overscan 16,0,16,0", script)
        self.assertIn("ro.fyt.unit.overscan=16,0,16,0",
                      read("units", "joying_jy_tq160n4g_1", "system.prop"))

    def test_new_unit_does_not_copy_joying_defaults(self):
        source = read("tools", "unit", "new-unit.py")
        self.assertNotIn('shutil.copy(os.path.join(DEV, "units/joying_jy_tq160n4g_1/goodix-ts.kl")', source)
        self.assertIn('"apps-disabled.txt"', source)
        self.assertIn("ro.fyt.unit.overscan=TODO", source)
        self.assertIn('"PROVENANCE.json"', source)
        self.assertIn('"release": {"tag": None}', source)

    def test_releasetools_has_no_reference_unit_partition_sizes(self):
        source = read("common", "releasetools.py")
        self.assertNotIn("352792576", source)
        self.assertNotIn("52436992", source)


if __name__ == "__main__":
    unittest.main()
