#!/usr/bin/env python3
"""Host-only structural tests for the standalone LineageOS 22.2 device branch."""
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))


def read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as source:
        return source.read()


class DeviceTreeTest(unittest.TestCase):
    def test_canonical_device_identity(self):
        product = read("lineage_ums512_1h10.mk")
        self.assertIn("PRODUCT_DEVICE := ums512_1h10", product)
        self.assertIn("PRODUCT_NAME := lineage_ums512_1h10", product)
        self.assertNotIn("ums512_fyt6315", "\n".join(
            read(path) for path in ("AndroidProducts.mk", "BoardConfig.mk", "device.mk", "fyt-options.mk", "manifest.xml")))

    def test_unit_owns_identity_and_dtb(self):
        loader = read("fyt-unit.mk")
        for field in ("PRODUCT_BRAND", "PRODUCT_MODEL", "PRODUCT_MANUFACTURER", "PANEL", "DENSITY", "DTB"):
            self.assertIn(field, loader)
        unit = read("units", "joying-jy-tq160n4g-1", "unit.mk")
        self.assertRegex(unit, r"FYT_UNIT_DTB := \S+\.dtb")
        self.assertNotIn("UNSET", unit)

    def test_private_inputs_are_unit_scoped(self):
        options = read("fyt-unit.mk")
        self.assertIn("vendor/fyt/ums512_1h10/units/$(FYT_UNIT)", options)
        vendor_files = read("fyt-vendor-files.mk")
        self.assertIn("$(FYT_STOCK_FILES_DIR)/vendor/", vendor_files)

    def test_no_eng_lunch_target(self):
        products = read("AndroidProducts.mk")
        self.assertNotIn("-eng", products)
        self.assertIn("lineage_ums512_1h10-bp1a-userdebug", products)
        self.assertIn("lineage_ums512_1h10-bp1a-user", products)

    def test_owned_build_inputs_are_present(self):
        required = (
            "modules/module-order.yaml", "patches/apply.sh", "manifests/local_manifest.xml",
            "tools/fyt-mkboot.py", "tools/mkdtbo-empty.py", "tools/check-bootimg.py",
            "tools/gen-modules-rc.py", "tools/check-modules.py", "tools/gen-ueventd.py",
            "tools/check-android-device.py", "tools/check-rc.py", "tools/check-sepolicy.py", "tools/check-vintf.sh",
        )
        for relative in required:
            self.assertTrue(os.path.isfile(os.path.join(ROOT, relative)), relative)
        self.assertIn("FYT_TOOLS_DIR := $(FYT_DEVICE_PATH)/tools", read("fyt-options.mk"))

    def test_developer_manifest_fetches_every_component(self):
        manifest = ET.parse(os.path.join(ROOT, "manifests", "local_manifest.xml")).getroot()
        projects = {project.get("path"): project.get("revision") for project in manifest.findall("project")}
        self.assertEqual(projects["device/fyt/ums512_1h10"], "lineage-22.2")
        self.assertEqual(projects["vendor/fyt/ums512_1h10"], "lineage-22.2")
        for path in ("vendor/librehu/fytmcud", "vendor/librehu/reversecam", "vendor/librehu/agdspd",
                     "vendor/librehu/fyt-audio-hal", "vendor/librehu/fyt-bluetooth-hal"):
            self.assertRegex(projects[path], r"^[0-9a-f]{40}$", path)

    def test_generated_hardware_values_stay_fail_closed(self):
        paths = [
            os.path.join(ROOT, "rootdir", "etc", "ueventd.ums512_1h10.rc"),
            os.path.join(ROOT, "rootdir", "etc", "fstab.ums512_1h10"),
            os.path.join(ROOT, "sepolicy", "vendor", "genfs_contexts"),
        ]
        placeholders = []
        for path in paths:
            with open(path, encoding="utf-8") as source:
                placeholders.extend(re.findall(r"@GEN:[A-Z0-9-]+:[^@]+@", source.read()))
        self.assertTrue(placeholders, "bring-up branch unexpectedly lost every evidence gate")


if __name__ == "__main__":
    unittest.main()
