#!/usr/bin/env python3
"""Evaluate the real device makefiles with GNU make in a synthetic Android tree.

Kati follows GNU make 3.81 semantics for everything used here ($(origin), $(shell), $(eval),
override). The tree holds a copy of this repository with synthetic gate records, stub components,
a recording vendor verifier, synthetic patched projects and a kernel stage written by
tools/stage-kernel.py. Each test works on its own copy of a pristine tree.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_make_gates.py
"""

import sys

sys.dont_write_bytecode = True

import json  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402

DEV = os.path.join("device", "fyt", "ums512_1h10")
VENDOR = os.path.join("vendor", "fyt", "ums512_1h10")
STAGE = os.path.join("device", "fyt", "ums512_1h10-kernel")

CANDIDATE_BUILD_MK = """\
override FYT_BUILD_KIND := {kind}
override FYT_BUILD_UNIT := joying-jy-tq160n4g-1
override FYT_BUILD_GATE_FYT_WITH_FM_RADIO := false
override FYT_BUILD_GATE_FYT_WITH_LIBREHU_SERVICE := false
override FYT_BUILD_GATE_FYT_WITH_XCERTPLAY := false
override FYT_BUILD_GATE_FYT_GATE_REVERSECAM_CAPTURE := false
override FYT_BUILD_GATE_FYT_GATE_REVERSECAM_DISPLAY := false
override FYT_BUILD_GATE_FYT_GATE_REVERSECAM_EARLY_KMS := false
override FYT_BUILD_GATE_FYT_MCU_VARIANT := default
override FYT_BUILD_GATE_BOARD_BT_PATH_B :=
override FYT_BUILD_GATE_FYT_MINIGBM_MAPPER := stablec
override FYT_BUILD_GATE_FYT_PB1_MESA := aosp
override FYT_BUILD_GATE_FYT_FM_HAL_DIR :=
override FYT_BUILD_GATE_FYT_FM_PACKAGES :=
"""


def find_vendor_repo():
    """FYT_VENDOR_REPO; else ../vendor (the parent repository's kernel-5.15/android/repos/ layout);
    else a sibling vendor checkout (same worktree name first). The verifier must have the
    --stock-build interface."""
    name = "android_vendor_fyt_ums512_1h10-lineage-22.2"
    worktree = os.path.basename(s.ROOT)
    candidates = [os.environ.get("FYT_VENDOR_REPO", ""),
                  os.path.join(s.ROOT, "..", "vendor"),
                  os.path.join(s.ROOT, "..", "..", "..", name, ".worktrees", worktree),
                  os.path.join(s.ROOT, "..", name),
                  os.path.join(s.ROOT, "..", "..", "..", name)]
    for candidate in candidates:
        tool = os.path.join(candidate, "verify-files.py")
        if candidate and os.path.isfile(tool):
            with open(tool, encoding="utf-8") as source:
                if "--stock-build <value>" in source.read():
                    return os.path.normpath(candidate)
    return None


class MakeGateBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="fyt-make-")
        cls.pristine = os.path.join(cls.base, "pristine")
        s.build_android_tree(cls.pristine)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="t-", dir=self.base)
        os.rmdir(self.top)
        shutil.copytree(self.pristine, self.top, symlinks=True)

    def path(self, *parts):
        return os.path.join(self.top, *parts)

    def edit(self, rel, old, new):
        with open(self.path(rel), encoding="utf-8") as source:
            text = source.read()
        self.assertIn(old, text, rel)
        s.write(self.path(rel), text.replace(old, new, 1))

    def make(self, **kw):
        return s.run_make(self.top, **kw)

    def assertPasses(self, result):
        self.assertEqual(result.returncode, 0, result.stderr[-3000:])
        self.assertIn("FYT_CONFIG_OK", result.stdout)

    def assertFails(self, result, message):
        self.assertNotEqual(result.returncode, 0, result.stdout[-2000:])
        self.assertIn(message, result.stderr)


class MakeGateTest(MakeGateBase):
    # -- default developer configuration ---------------------------------------------------------

    def test_developer_configuration_passes_with_every_verification(self):
        result, values = self.make()
        self.assertPasses(result)
        self.assertEqual(values["FYT_UNIT"], s.UNIT)
        self.assertEqual(values["FYT_BUILD_KIND"], "developer")
        packages = values["PRODUCT_PACKAGES"].split()
        for fail_closed in ("vendor.librehu.reversecam-service", "reverseview", "fytmcud"):
            self.assertIn(fail_closed, packages)
        self.assertNotIn("fytmcud_fmwl1", packages)
        modules = values["BOARD_VENDOR_KERNEL_MODULES"].split()
        self.assertEqual(len(modules), 5)

    def test_vendor_verifier_gets_the_exact_interface(self):
        self.assertPasses(self.make()[0])
        with open(self.path(VENDOR, "calls.log"), encoding="utf-8") as log:
            calls = log.read().splitlines()
        self.assertTrue(calls)
        self.assertEqual(set(calls), {"--unit %s --bluetooth-path-a --stock-build 35420" % s.UNIT})

    def test_wrong_private_bytes_fail_configuration(self):
        s.write(self.path(VENDOR, "units", s.UNIT, "proprietary", "vendor/etc/wifi_board_config.ini"), "other\n")
        result, _ = self.make()
        self.assertFails(result, "private-input verification")
        self.assertIn("wrong bytes", result.stderr)

    def test_real_vendor_verifier_interface(self):
        vendor_repo = find_vendor_repo()
        if vendor_repo is None:
            self.skipTest("android_vendor_fyt_ums512_1h10 lineage-22.2 checkout not found (set FYT_VENDOR_REPO)")
        for name in ("verify-files.py", "verifier-contract.json"):
            shutil.copyfile(os.path.join(vendor_repo, name), self.path(VENDOR, name))
        self.assertPasses(self.make()[0])
        s.write(self.path(VENDOR, "units", s.UNIT, "proprietary", "vendor/etc/bluetooth/bt_configure_rf.ini"), "x\n")
        result, _ = self.make()
        self.assertFails(result, "private-input verification")
        self.assertIn("bt_configure_rf.ini: sha256", result.stderr)

    def test_unresolved_generated_placeholder_still_stops_every_build(self):
        with open(os.path.join(s.ROOT, "rootdir", "etc", "fstab.ums512_1h10"), encoding="utf-8") as source:
            s.write(self.path(DEV, "rootdir", "etc", "fstab.ums512_1h10"), source.read())
        self.assertFails(self.make()[0], "unresolved @GEN placeholders")

    # -- kernel stage ------------------------------------------------------------------------

    def test_kernel_stage_bytes_and_manifest_are_required(self):
        with open(self.path(STAGE, "modules", "m1.list"), "a", encoding="utf-8") as out:
            out.write("\n")
        self.assertFails(self.make()[0], "kernel stage verification")
        shutil.rmtree(self.path(STAGE))
        shutil.copytree(os.path.join(self.pristine, STAGE), self.path(STAGE))
        self.assertPasses(self.make()[0])
        os.unlink(self.path(STAGE, "fyt-kernel-stage.sha256"))
        self.assertFails(self.make()[0], "fyt-kernel-stage.sha256")

    def test_kernel_stage_must_match_the_selected_unit(self):
        os.makedirs(self.path(DEV, "units", "other-unit"))
        shutil.copyfile(self.path(DEV, "units", s.UNIT, "unit.mk"), self.path(DEV, "units", "other-unit", "unit.mk"))
        shutil.copytree(self.path(VENDOR, "units", s.UNIT), self.path(VENDOR, "units", "other-unit"))
        result, _ = self.make(env={"FYT_UNIT": "other-unit"})
        self.assertFails(result, "stage was made for unit %s, not other-unit" % s.UNIT)

    # -- patches --------------------------------------------------------------------------------

    def test_patch_drift_and_unpatched_projects_fail(self):
        s.write(self.path("system", "core", "init", "reboot_utils.cpp"), "target = \"fastboot\";\n")
        self.assertFails(self.make()[0], "Android patch verification")
        s.git(self.path("system", "core"), "reset", "-q", "--hard", "HEAD")
        result, _ = self.make()
        self.assertFails(result, "system/core: unpatched")

    # -- unit and gate immutability -------------------------------------------------------------

    def test_local_config_may_choose_only_the_unit(self):
        s.write(self.path(DEV, "fyt-config.local.mk"), "FYT_UNIT := no-such-unit\n")
        self.assertFails(self.make()[0], "FYT_UNIT 'no-such-unit' not found")
        s.write(self.path(DEV, "fyt-config.local.mk"), "FYT_GATE_REVERSECAM_CAPTURE := true\n")
        self.assertFails(self.make()[0], "may set only FYT_UNIT")
        s.write(self.path(DEV, "fyt-config.local.mk"), "override FYT_BUILD_KIND := release\n")
        self.assertFails(self.make()[0], "may set only FYT_UNIT")

    def test_developer_unit_from_environment_is_explicit(self):
        self.assertFails(self.make(env={"FYT_UNIT": "env-unit"})[0], "FYT_UNIT 'env-unit' not found")

    def test_gate_from_command_line_or_environment_is_refused_or_ignored(self):
        self.assertFails(self.make(args=("FYT_WITH_FM_RADIO=true",))[0], "origin: command line")
        result, values = self.make(env={"FYT_GATE_REVERSECAM_CAPTURE": "true"})
        self.assertPasses(result)
        self.assertIn("vendor.librehu.reversecam-service", values["PRODUCT_PACKAGES"].split())

    def test_build_kind_cannot_be_overridden(self):
        result, values = self.make(env={"FYT_BUILD_KIND": "release"}, args=("FYT_BUILD_KIND=candidate",))
        self.assertPasses(result)
        self.assertEqual(values["FYT_BUILD_KIND"], "developer")

    def test_developer_commit_must_not_carry_release_records(self):
        with open(self.path(DEV, "fyt-build.mk"), "a", encoding="utf-8") as out:
            out.write("override FYT_BUILD_UNIT := %s\n" % s.UNIT)
        self.assertFails(self.make()[0], "only candidate or release commits record it")

    def candidate(self, kind="candidate", **replace):
        text = CANDIDATE_BUILD_MK.format(kind=kind)
        for old, new in replace.items():
            text = text.replace(old, new)
        s.write(self.path(DEV, "fyt-build.mk"), text)

    def test_candidate_fixes_unit_and_gate_values(self):
        self.candidate()
        result, values = self.make()
        self.assertPasses(result)
        self.assertEqual(values["FYT_BUILD_KIND"], "candidate")
        self.assertEqual(values["FYT_UNIT"], s.UNIT)

    def test_candidate_refuses_local_config_and_environment_unit(self):
        self.candidate()
        s.write(self.path(DEV, "fyt-config.local.mk"), "FYT_UNIT := %s\n" % s.UNIT)
        self.assertFails(self.make()[0], "refuses the git-ignored")
        os.unlink(self.path(DEV, "fyt-config.local.mk"))
        self.assertFails(self.make(env={"FYT_UNIT": s.UNIT})[0], "has origin 'environment'")
        self.assertFails(self.make(args=("FYT_UNIT=" + s.UNIT,))[0], "has origin 'command line'")

    def test_candidate_gate_values_must_equal_the_record(self):
        self.candidate(**{"GATE_FYT_PB1_MESA := aosp": "GATE_FYT_PB1_MESA := panfrost"})
        self.assertFails(self.make()[0], "FYT_PB1_MESA is 'aosp' but fyt-build.mk records 'panfrost'")
        self.candidate(**{"override FYT_BUILD_GATE_FYT_MINIGBM_MAPPER := stablec\n": ""})
        self.assertFails(self.make()[0], "FYT_BUILD_GATE_FYT_MINIGBM_MAPPER has origin 'undefined'")
        self.candidate(**{"override FYT_BUILD_GATE_FYT_MCU_VARIANT": "FYT_BUILD_GATE_FYT_MCU_VARIANT"})
        self.assertFails(self.make()[0], "FYT_BUILD_GATE_FYT_MCU_VARIANT has origin 'file'")
        self.candidate(**{"override FYT_BUILD_UNIT := joying-jy-tq160n4g-1\n": ""})
        self.assertFails(self.make()[0], "FYT_BUILD_UNIT has origin 'undefined'")

    def test_release_kind_builds_only_user(self):
        self.candidate(kind="release")
        self.assertFails(self.make()[0], "release builds only TARGET_BUILD_VARIANT=user")

    def test_user_build_stays_blocked(self):
        self.assertFails(self.make(variant="user")[0], "user build blocked")

    # -- xcertplay and Mesa --------------------------------------------------------------------

    def test_xcertplay_is_refused_and_absent(self):
        result, values = self.make()
        self.assertPasses(result)
        self.assertNotIn("xcertplay", values["SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS"])
        self.edit(os.path.join(DEV, "lineage_ums512_1h10.mk"), "FYT_WITH_XCERTPLAY := false",
                  "FYT_WITH_XCERTPLAY := true")
        self.assertFails(self.make()[0], "blocked until SE-2")

    def test_pb1_mesa_default_keeps_aosp_and_experiment_is_explicit(self):
        result, values = self.make()
        self.assertPasses(result)
        self.assertEqual(values["BOARD_MESA3D_GALLIUM_DRIVERS"], "")
        self.assertNotIn("libEGL_mesa", values["PRODUCT_PACKAGES"].split())
        self.edit(os.path.join(DEV, "lineage_ums512_1h10.mk"), "FYT_PB1_MESA := aosp", "FYT_PB1_MESA := panfrost")
        self.assertFails(self.make()[0], "external/mesa3d-panfrost/android/Android.mk")
        s.write(self.path("external", "mesa3d-panfrost", "android", "Android.mk"), "# freedesktop stub\n")
        result, values = self.make()
        self.assertPasses(result)
        self.assertEqual(values["BOARD_MESA3D_GALLIUM_DRIVERS"], "panfrost")
        for module in ("libEGL_mesa", "libGLESv1_CM_mesa", "libGLESv2_mesa", "libgallium_dri"):
            self.assertIn(module, values["PRODUCT_PACKAGES"].split())
        self.edit(os.path.join(DEV, "lineage_ums512_1h10.mk"), "FYT_PB1_MESA := panfrost", "FYT_PB1_MESA := main")
        self.assertFails(self.make()[0], "FYT_PB1_MESA must be aosp or panfrost")


class BypassRegressionTest(MakeGateBase):
    """Each case passed configuration before the second-pass fixes; all must now fail closed."""

    # -- include guards ---------------------------------------------------------------------------

    GUARDS = ("FYT_HELPERS_MK_INCLUDED", "FYT_UNIT_LOADED", "FYT_OPTIONS_MK_INCLUDED")

    def test_include_guard_from_environment_is_refused(self):
        for guard in self.GUARDS:
            with self.subTest(guard=guard):
                self.assertFails(self.make(env={guard: "true"})[0],
                                 "include guard %s has origin 'environment'" % guard)

    def test_include_guard_from_command_line_is_refused(self):
        for guard in self.GUARDS:
            with self.subTest(guard=guard):
                self.assertFails(self.make(args=(guard + "=true",))[0],
                                 "include guard %s has origin 'command line'" % guard)

    def test_shell_switch_cannot_be_turned_off(self):
        with open(self.path(STAGE, "modules", "m1.list"), "a", encoding="utf-8") as out:
            out.write("\n")
        for how in ({"args": ("FYT_HAVE_SHELL=",)}, {"env": {"FYT_HAVE_SHELL": ""}}):
            with self.subTest(how=how):
                self.assertFails(self.make(**how)[0], "kernel stage verification")

    def test_verification_commands_cannot_be_replaced(self):
        with open(self.path(STAGE, "modules", "m1.list"), "a", encoding="utf-8") as out:
            out.write("\n")
        for var in ("FYT_KERNEL_STAGE_VERIFY_CMD", "FYT_PATCH_VERIFY_CMD", "FYT_VENDOR_VERIFY_CMD",
                    "FYT_CHECK_STOCK_FILES_CMD", "FYT_STOCK_FILES"):
            with self.subTest(var=var):
                self.assertFails(self.make(args=(var + "=true",))[0], "%s has origin 'command line'" % var)

    # -- fyt-config.local.mk is parsed, not included ----------------------------------------------

    def local(self, text):
        s.write(self.path(DEV, "fyt-config.local.mk"), text)

    def test_local_config_cannot_override_a_check(self):
        s.git(self.path("system", "core"), "reset", "-q", "--hard", "HEAD")
        for text in ("FYT_UNIT := %s\noverride FYT_PATCH_VERIFY_CMD := true\n" % s.UNIT,
                     "FYT_UNIT := %s\nFYT_PATCH_VERIFY_CMD = true\n" % s.UNIT,
                     "FYT_UNIT := %s\n$(eval override FYT_PATCH_VERIFY_CMD := true)\n" % s.UNIT,
                     "FYT_UNIT := %s\ninclude /dev/null\n" % s.UNIT,
                     "FYT_UNIT := %s\nFYT_UNIT := %s\n" % (s.UNIT, s.UNIT),
                     "FYT_UNIT := $(shell echo %s)\n" % s.UNIT,
                     "FYT_UNIT := %s \\\n  more\n" % s.UNIT,
                     "# only a comment\n",
                     "FYT_UNIT ?= %s\n" % s.UNIT):
            with self.subTest(text=text):
                self.local(text)
                self.assertFails(self.make()[0], "may set only FYT_UNIT")

    def test_local_config_with_one_unit_line_and_comments_passes(self):
        self.local("# my bench unit\n\nFYT_UNIT := %s\n" % s.UNIT)
        result, values = self.make()
        self.assertPasses(result)
        self.assertEqual(values["FYT_UNIT"], s.UNIT)

    def test_local_config_symlink_is_refused(self):
        target = self.path("elsewhere.mk")
        s.write(target, "FYT_UNIT := %s\n" % s.UNIT)
        os.symlink(target, self.path(DEV, "fyt-config.local.mk"))
        self.assertFails(self.make()[0], "not a symlink")

    # -- @GEN scan ---------------------------------------------------------------------------

    def test_placeholder_scan_error_stops_the_build(self):
        os.unlink(self.path(DEV, "config.fs"))
        self.assertFails(self.make()[0], "@GEN placeholder scan failed")

    # -- installed stock files are a subset of what the verifier hashes ------------------------------

    def vendor_manifest(self):
        path = self.path(VENDOR, "units", s.UNIT, "private-inputs.json")
        with open(path, encoding="utf-8") as source:
            return path, json.load(source)

    def test_installed_stock_file_must_be_in_the_vendor_manifest(self):
        path, manifest = self.vendor_manifest()
        del manifest["files"]["vendor/etc/wifi_board_config_aa.ini"]
        s.write(path, json.dumps(manifest))
        result, _ = self.make()
        self.assertFails(result, "stock file coverage")
        self.assertIn("vendor/etc/wifi_board_config_aa.ini is installed but not listed", result.stderr)

    def test_new_device_stock_file_needs_a_vendor_record(self):
        self.edit(os.path.join(DEV, "fyt-stock-files.mk"), "    etc/wifi_board_config_aa.ini\n",
                  "    etc/wifi_board_config_aa.ini \\\n    etc/extra_board.ini\n")
        s.write(self.path(VENDOR, "units", s.UNIT, "proprietary", "vendor", "etc", "extra_board.ini"), "x\n")
        result, _ = self.make()
        self.assertFails(result, "vendor/etc/extra_board.ini is installed but not listed")

    def test_stock_file_must_be_required_on_the_selected_path(self):
        contract = dict(s.VENDOR_CONTRACT, requiredWhen=dict(s.VENDOR_CONTRACT["requiredWhen"],
                                                             **{"bluetooth-path-a": {"bluetoothPathA": False,
                                                                                     "bluetoothPathB": False}}))
        s.write(self.path(VENDOR, "verifier-contract.json"), json.dumps(contract))
        self.assertFails(self.make()[0], "is not required on Bluetooth path A")

    def test_vendor_contract_is_required_and_must_match_the_call(self):
        os.unlink(self.path(VENDOR, "verifier-contract.json"))
        self.assertFails(self.make()[0], "verifier-contract.json")
        contract = dict(s.VENDOR_CONTRACT, arguments=["--unit", "<unit>", "--stock-build", "<value>"])
        s.write(self.path(VENDOR, "verifier-contract.json"), json.dumps(contract))
        self.assertFails(self.make()[0], "this device tree calls the verifier as")


class OptionsOnlyTest(unittest.TestCase):
    """fyt-options.mk alone, for values whose full product path is refused today (path B)."""

    def run_options(self, bt_path_b):
        with tempfile.TemporaryDirectory(prefix="fyt-opt-") as top:
            s.copy_device(os.path.join(top, DEV), order=None)
            s.write(os.path.join(top, "vendor", "librehu", "reversecam", "android", "reversecam-adapters.mk"),
                    s.ADAPTERS_MK)
            with open(os.path.join(s.ROOT, "lineage_ums512_1h10.mk"), encoding="utf-8") as source:
                gates = source.read().split("# Product inheritance")[0]
            gates = gates.replace("BOARD_BT_PATH_B :=", "BOARD_BT_PATH_B := %s" % bt_path_b)
            s.write(os.path.join(top, "gates.mk"), gates)
            s.write(os.path.join(top, "driver.mk"),
                    "include gates.mk\ninclude %s/fyt-options.mk\n"
                    "$(info FYTVAR ARGS=$(strip $(FYT_VENDOR_VERIFY_ARGS)))\n"
                    "$(info FYTVAR FILES=$(strip $(FYT_STOCK_FILES)))\nall: ; @true\n" % DEV)
            result, values = s.run_make(top)
        self.assertEqual(result.returncode, 0, result.stderr)
        return values

    def test_bluetooth_path_selects_flag_and_files(self):
        path_a = self.run_options("")
        self.assertEqual(path_a["ARGS"], "--unit %s --bluetooth-path-a --stock-build 35420" % s.UNIT)
        self.assertEqual(len(path_a["FILES"].split()), 6)
        path_b = self.run_options("true")
        self.assertEqual(path_b["ARGS"], "--unit %s --stock-build 35420" % s.UNIT)
        self.assertEqual(path_b["FILES"].split(), ["etc/wifi_board_config.ini", "etc/wifi_board_config_aa.ini"])


if __name__ == "__main__":
    unittest.main()
