#!/usr/bin/env python3
"""Host-only structural tests for the standalone LineageOS 22.2 device branch."""
import os
import re
import unittest
import xml.etree.ElementTree as ET

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
LINEAGE_COMMIT = "05181905a9103bc867995b7fe95cac624ce7ec11"
AOSP_MESA_FALLBACK = "6104692788411f58d303aa86923a9ff6ecaded22"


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
            "tools/stage-kernel.py", "tools/release-manifest.py", "patches/apply.py", "patches/series.lock",
            "fyt-build.mk", "fyt-helpers.mk", "Android.mk", "manifests/README.md",
            "manifests/experiments/pb1-mesa-panfrost.xml", "fyt-stock-files.mk", "tools/check-stock-files.py",
            "tools/fyt-local-config.py", "tools/check-inputs.py",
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

    def test_developer_manifest_keeps_aosp_mesa_and_drops_ungated_projects(self):
        manifest = ET.parse(os.path.join(ROOT, "manifests", "local_manifest.xml")).getroot()
        paths = {project.get("path") for project in manifest.findall("project")}
        removed = {project.get("name") for project in manifest.findall("remove-project")}
        self.assertNotIn("platform/external/mesa3d", removed)
        self.assertFalse({p for p in paths if "mesa" in p})
        self.assertFalse({p for p in paths if "xcertplay" in p.lower()})
        text = read("manifests", "local_manifest.xml")
        self.assertIn("DEVELOPER manifest", text)
        self.assertIn(LINEAGE_COMMIT, text)
        self.assertIn(AOSP_MESA_FALLBACK, text)

    def test_pb1_mesa_experiment_sits_beside_the_aosp_project(self):
        root = ET.parse(os.path.join(ROOT, "manifests", "experiments", "pb1-mesa-panfrost.xml")).getroot()
        self.assertEqual(root.findall("remove-project"), [])
        projects = root.findall("project")
        self.assertEqual(len(projects), 1)
        self.assertEqual(projects[0].get("path"), "external/mesa3d-panfrost")
        self.assertEqual(projects[0].get("name"), "mesa/mesa")
        self.assertEqual(projects[0].get("revision"), "65315b54f0d58875e756846ba6a3fca8816b77b0")
        text = read("manifests", "experiments", "pb1-mesa-panfrost.xml")
        self.assertIn(AOSP_MESA_FALLBACK, text)
        self.assertIn("FYT_PB1_MESA := aosp", text)
        self.assertIn("FYT_MESA_PANFROST_DIR := external/mesa3d-panfrost", read("fyt-options.mk"))
        self.assertIn("FYT_PB1_MESA := aosp", read("lineage_ums512_1h10.mk"))
        board = read("BoardConfig.mk")
        mesa_block = board.split("ifeq ($(FYT_PB1_MESA),panfrost)\nBOARD_MESA3D_USES_MESON_BUILD", 1)
        self.assertEqual(len(mesa_block), 2, "BOARD_MESA3D_* must be inside the PB-1 panfrost block")
        self.assertNotIn("BOARD_MESA3D_USES_MESON_BUILD", mesa_block[0])
        self.assertIn(AOSP_MESA_FALLBACK, read("manifests", "README.md"))

    def test_exact_lineage_manifest_commit_and_git_lfs(self):
        command = ("repo init -u https://github.com/LineageOS/android.git -b %s --git-lfs" % LINEAGE_COMMIT)
        self.assertIn(command, read("README.md"))
        self.assertIn(command, read("manifests", "README.md"))
        self.assertNotIn("-b lineage-22.2\n", read("README.md"))
        self.assertIn('LINEAGE_MANIFEST_COMMIT = "%s"' % LINEAGE_COMMIT, read("tools", "release-manifest.py"))

    def test_stale_parent_and_home_paths_are_gone(self):
        stale = ("vendor/librehu/fyt6315", "kernel-5.15/android/librehu", "~/k515", "userspace/", "FYT_SRC_DIR")
        hits = []
        for directory, dirs, files in os.walk(ROOT):
            dirs[:] = [d for d in dirs if d not in (".git", "tests", "__pycache__")]
            for name in files:
                path = os.path.join(directory, name)
                with open(path, encoding="utf-8", errors="replace") as source:
                    text = source.read()
                hits += ["%s: %s" % (os.path.relpath(path, ROOT), word) for word in stale if word in text]
        self.assertEqual(hits, [])
        self.assertIn("FYT_LIBREHU_DIR := external/LibreHU-service", read("fyt-options.mk"))

    def test_vintf_meta_version_comment_matches_file(self):
        manifest = read("manifest.xml")
        self.assertIn('<manifest version="9.0" type="device" target-level="8">', manifest)
        self.assertIn("kMetaVersion of the pinned lineage-22.2 tree: 9.0", manifest)
        self.assertNotIn("(8.0;", manifest)
        self.assertIn('<compatibility-matrix version="9.0" type="framework">', read("framework_compatibility_matrix.xml"))

    def test_hardware_sprd_comments_match_its_modules(self):
        hals = read("fyt-hals.mk")
        manifest = read("manifests", "local_manifest.xml")
        for text in (hals, manifest):
            self.assertIn("android.hardware.light-service.sprd", text)
            self.assertIn("vendor.fpsensor.hardware.fpsensorhidlsvc@2.0", text)
            self.assertIn("lib_driver_cmd_sprdwl", text)
            self.assertIn("BOARD_WPA_SUPPLICANT_PRIVATE_LIB", text)
        self.assertNotIn("light HAL and lib_driver_cmd_sprdwl (Soong namespace", manifest)
        self.assertNotRegex(read("BoardConfig.mk"), r"^BOARD_WPA_SUPPLICANT_PRIVATE_LIB")
        self.assertNotIn("lib_driver_cmd_sprdwl \\", hals)

    def test_xcertplay_policy_is_gated_and_signer_bound(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, "sepolicy", "system_ext", "private", "xcertplay_app.te")))
        for directory in ("system_ext/public", "system_ext/private", "vendor", "librehu/system_ext/private"):
            for name in os.listdir(os.path.join(ROOT, "sepolicy", directory)):
                text = read("sepolicy", directory, name)
                self.assertNotRegex(text, r"^(type|allow|allowxperm) xcertplay_app", name)
                self.assertNotRegex(text, r"(?m)^[^#]*domain=xcertplay_app", name)
        gated = os.path.join("sepolicy", "xcertplay", "system_ext", "private")
        lines = [line for line in read(gated, "seapp_contexts").splitlines() if line and not line.startswith("#")]
        self.assertEqual(lines, ["user=_app seinfo=librehu_carplay name=org.librehu.carplay "
                                 "domain=xcertplay_app type=app_data_file levelFrom=all"])
        mac = ET.parse(os.path.join(ROOT, gated, "mac_permissions.xml")).getroot()
        signer = mac.find("signer")
        self.assertEqual(signer.get("signature"), "@LIBREHU_CARPLAY")
        self.assertEqual(signer.find("package").get("name"), "org.librehu.carplay")
        self.assertEqual(signer.find("package/seinfo").get("value"), "librehu_carplay")
        self.assertIsNone(signer.find("seinfo"), "seinfo must be package-scoped")
        self.assertIn("[@LIBREHU_CARPLAY]", read(gated, "keys.conf"))
        self.assertIn("allowxperm xcertplay_app fyt_mfi_i2c_device:chr_file ioctl { 0x0703 0x0705 };",
                      read(gated, "xcertplay_app.te"))
        self.assertIn("neverallowxperm * fyt_mfi_i2c_device:chr_file ioctl { 0x0706 0x0707 };",
                      read("sepolicy", "vendor", "fyt_neverallow.te"))
        self.assertIn("FYT_WITH_XCERTPLAY := false", read("lineage_ums512_1h10.mk"))
        self.assertIn("xcertplay policy listed before SE-2", read("sepolicy", "sepolicy.mk"))

    def test_private_inputs_use_the_exact_vendor_interface(self):
        options = read("fyt-options.mk")
        self.assertIn("FYT_VENDOR_DIR := vendor/fyt/ums512_1h10", options)
        self.assertIn("FYT_VENDOR_VERIFY := $(FYT_VENDOR_DIR)/verify-files.py", options)
        self.assertIn("FYT_VENDOR_CONTRACT := $(FYT_VENDOR_DIR)/verifier-contract.json", options)
        self.assertIn("$(call fyt-run-check,stock file coverage ($(FYT_CHECK_STOCK_FILES_CMD)),"
                      "$(FYT_CHECK_STOCK_FILES_CMD))", read("BoardConfig.mk"))
        self.assertIn("PRIVATE_COVERAGE := $(FYT_CHECK_STOCK_FILES_CMD)", read("Android.mk"))
        self.assertIn("FYT_VENDOR_VERIFY_ARGS := --unit $(FYT_UNIT) $(if $(filter true,$(BOARD_BT_PATH_B)),,"
                      "--bluetooth-path-a) \\\n    --stock-build $(FYT_UNIT_STOCK_BUILD)", options)
        self.assertIn("$(call fyt-run-check,private-input verification ($(FYT_VENDOR_VERIFY_CMD)),"
                      "$(FYT_VENDOR_VERIFY_CMD))", read("BoardConfig.mk"))
        android_mk = read("Android.mk")
        self.assertIn("PRIVATE_VERIFY := $(FYT_VENDOR_VERIFY_CMD)", android_mk)
        self.assertIn("$(eval $(TARGET_OUT_VENDOR)/$(f): $(FYT_PRIVATE_INPUTS_STAMP))", android_mk)

    def test_kernel_stage_manifest_fail_closes_board_and_boot_image(self):
        board = read("BoardConfig.mk")
        self.assertIn("$(call fyt-require-file,$(FYT_KERNEL_STAGE_MANIFEST),", board)
        self.assertIn("$(call fyt-run-check,kernel stage verification", board)
        self.assertIn("FYT_KERNEL_STAGE_MANIFEST := $(FYT_KERNEL_STAGE)/fyt-kernel-stage.sha256", read("fyt-options.mk"))
        bootimg = read("fyt-bootimg.mk")
        self.assertIn("$(hide) $(PRIVATE_STAGE_VERIFY)", bootimg)
        self.assertIn("PRIVATE_STAGE_VERIFY := $(FYT_KERNEL_STAGE_VERIFY_CMD)", bootimg)

    def test_build_kind_is_tracked_and_developer(self):
        self.assertIn("override FYT_BUILD_KIND := developer", read("fyt-build.mk"))
        self.assertIn("fyt-config.local.mk", read(".gitignore"))
        unit = read("fyt-unit.mk")
        self.assertIn("refuses the git-ignored", unit)
        self.assertIn("may set only FYT_UNIT", unit)
        self.assertNotIn("include $(FYT_CONFIG_LOCAL_MK)", unit)
        for name in ("fyt-helpers.mk", "fyt-unit.mk", "fyt-options.mk"):
            self.assertIn("$(if $(filter-out undefined file,$(origin FYT_", read(name), name)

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
