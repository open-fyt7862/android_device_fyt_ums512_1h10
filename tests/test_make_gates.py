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
import subprocess  # noqa: E402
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


def read(path, mode="r"):
    with open(path, mode, **({} if "b" in mode else {"encoding": "utf-8"})) as source:
        return source.read()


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

    def candidate(self, kind="candidate", **replace):
        """A candidate/release commit of the device and vendor projects, pinned by the tree's one
        release manifest (tools/release-manifest.py check-tree)."""
        text = CANDIDATE_BUILD_MK.format(kind=kind)
        for old, new in replace.items():
            text = text.replace(old, new)
        s.write(self.path(DEV, "fyt-build.mk"), text)
        return s.commit_sources(self.top, kind)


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
        with open(self.path("verify-calls.log"), encoding="utf-8") as log:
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
        # A component the build includes but whose checkout is missing: the scan names its android/.
        shutil.rmtree(self.path("vendor", "librehu", "agdspd", "android"))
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


class FinalReviewRegressionTest(MakeGateBase):
    """Each case passed configuration before the final-review fixes; all must now fail closed."""

    ADAPTERS = os.path.join("vendor", "librehu", "reversecam", "android", "reversecam-adapters.mk")

    # -- reverse-camera adapter contract ------------------------------------------------------------

    def test_adapter_guard_and_outputs_cannot_come_from_outside(self):
        for how, var, origin in (
                ({"env": {"REVERSECAM_ADAPTERS_MK_INCLUDED": "true"}}, "REVERSECAM_ADAPTERS_MK_INCLUDED", "environment"),
                ({"args": ("REVERSECAM_ADAPTERS_MK_INCLUDED=true",)}, "REVERSECAM_ADAPTERS_MK_INCLUDED", "command line"),
                ({"env": {"REVERSECAM_ADAPTER_PACKAGES": "vendor.librehu.reversecam-service_dcam"}},
                 "REVERSECAM_ADAPTER_PACKAGES", "environment"),
                ({"env": {"REVERSECAM_CAPTURE_ADAPTER_MODULE": "nothing"}},
                 "REVERSECAM_CAPTURE_ADAPTER_MODULE", "environment"),
                ({"env": {"REVERSECAM_ADAPTER_MODULES_DEFINED": "reverseview_sf"}},
                 "REVERSECAM_ADAPTER_MODULES_DEFINED", "environment"),
                ({"args": ("REVERSECAM_ADAPTER_PACKAGES=reverseview_sf",)}, "REVERSECAM_ADAPTER_PACKAGES",
                 "command line"),
                ({"args": ("REVERSECAM_GATE_CAPTURE=true",)}, "REVERSECAM_GATE_CAPTURE", "command line"),
                ({"args": ("-e",), "env": {"REVERSECAM_GATE_DISPLAY": "true"}}, "REVERSECAM_GATE_DISPLAY",
                 "environment override"),
                ({"args": ("FYT_REVERSECAM_DIR=elsewhere",)}, "FYT_REVERSECAM_DIR", "command line"),
                ({"args": ("FYT_LOCATION_VARS=",)}, "FYT_LOCATION_VARS", "command line"),
                ({"args": ("FYT_REVERSECAM_PRESET_VARS=",)}, "FYT_REVERSECAM_PRESET_VARS", "command line")):
            with self.subTest(var=var, origin=origin):
                self.assertFails(self.make(**how)[0], "%s has origin '%s'" % (var, origin))

    def test_adapter_outputs_must_be_set_and_match_the_gates(self):
        text = s.ADAPTERS_MK.replace("REVERSECAM_ADAPTER_PACKAGES :=", "REVERSECAM_ADAPTER_PACKAGES := reverseview_sf")
        s.write(self.path(self.ADAPTERS), text)
        self.assertFails(self.make()[0], "is not the variant list of the true reverse-camera gates")
        s.write(self.path(self.ADAPTERS), s.ADAPTERS_MK.replace("REVERSECAM_DISPLAY_ADAPTER_MODULE := reverseview_sf\n", ""))
        self.assertFails(self.make()[0], "REVERSECAM_DISPLAY_ADAPTER_MODULE has origin 'undefined'")
        s.write(self.path(self.ADAPTERS), s.ADAPTERS_MK + "REVERSECAM_GATE_DISPLAY := true\n")
        self.assertFails(self.make()[0], "changed the REVERSECAM_GATE_* inputs")

    # -- checks cannot be switched off from the command line --------------------------------------

    def test_check_lists_and_helpers_cannot_be_replaced(self):
        for var, message in (("fyt-require-origin", "helper fyt-require-origin has origin 'command line'"),
                             ("fyt-run-check", "helper fyt-run-check has origin 'command line'"),
                             ("FYT_UNIT_NAME_CHARS", "helper FYT_UNIT_NAME_CHARS has origin 'command line'"),
                             ("FYT_FILE_ORIGIN_VARS", "FYT_FILE_ORIGIN_VARS has origin 'command line'"),
                             ("FYT_RECORDED_OPTIONS", "FYT_RECORDED_OPTIONS has origin 'command line'"),
                             ("FYT_GEN_SCAN_CMD", "FYT_GEN_SCAN_CMD has origin 'command line'"),
                             ("FYT_SOURCE_COMMITS_CMD", "FYT_SOURCE_COMMITS_CMD has origin 'command line'"),
                             ("FYT_GEN_SCAN_STATUS", "FYT_GEN_SCAN_STATUS has origin 'command line'"),
                             ("FYT_POLICY_DIR_VARS", "FYT_POLICY_DIR_VARS has origin 'command line'"),
                             ("FYT_ALL_POLICY_DIRS", "FYT_ALL_POLICY_DIRS has origin 'command line'"),
                             ("FYT_CARPLAY_PACKAGES", "FYT_CARPLAY_PACKAGES has origin 'command line'")):
            with self.subTest(var=var):
                self.assertFails(self.make(args=(var + "=",))[0], message)

    # -- developer FYT_UNIT -----------------------------------------------------------------------

    def test_developer_unit_must_be_a_plain_name(self):
        for unit in ("../joying-jy-tq160n4g-1", "units/x", "Joying", "a,b", "-unit", "unit-", "a*", "a$$b",
                     "a'b", "x" * 64):
            with self.subTest(unit=unit):
                message = "longer than 63" if len(unit) > 63 else "is not a unit name"
                self.assertFails(self.make(env={"FYT_UNIT": unit})[0], message)
                self.assertFails(self.make(args=("FYT_UNIT=" + unit,))[0], message)

    # -- @GEN placeholder scan coverage -----------------------------------------------------------

    def test_placeholder_scan_covers_every_installed_and_component_input(self):
        placeholder = "@GEN:S-1:mmcblk0p:prodnv@\n"
        for rel in (os.path.join(DEV, "overlay", "frameworks", "base", "extra.xml"),
                    os.path.join(DEV, "permissions", "extra.xml"),
                    os.path.join(DEV, "units", s.UNIT, "extra.prop"),
                    os.path.join(DEV, "manifest.xml"),
                    os.path.join(DEV, "sepolicy", "vendor", "extra.mk"),
                    os.path.join("vendor", "librehu", "reversecam", "android", "hal", "reversecam.rc"),
                    os.path.join("vendor", "librehu", "fyt-audio-hal", "android", "audio.xml")):
            with self.subTest(rel=rel):
                path = self.path(rel)
                before = read(path, "rb") if os.path.exists(path) else None
                with open(path, "a", encoding="utf-8") as out:
                    out.write(placeholder)
                result, _ = self.make()
                self.assertFails(result, "unresolved @GEN placeholders")
                self.assertIn(os.path.basename(rel), result.stderr)
                if before is None:
                    os.unlink(path)
                else:
                    s.write(path, before)
        self.assertPasses(self.make()[0])

    def test_placeholder_scan_follows_symlinks_and_refuses_dangling_ones(self):
        outside = s.write(self.path("outside", "fstab.extra"), "@GEN:FS-2:usb_host_sysfs_glob@ auto\n")
        link = self.path(DEV, "rootdir", "etc", "fstab.extra")
        os.symlink(outside, link)
        self.assertFails(self.make()[0], "unresolved @GEN placeholders")
        os.unlink(link)
        os.symlink(self.path("outside", "missing"), link)
        self.assertFails(self.make()[0], "@GEN placeholder scan failed")
        os.unlink(link)
        s.write(self.path(DEV, "rootdir", "NOTES.md"), "@GEN:S-1:mmcblk0p:prodnv@ is documented here\n")
        self.assertPasses(self.make()[0])

    # -- SE-2 xcertplay guard ---------------------------------------------------------------------

    def product_append(self, text):
        with open(self.path(DEV, "lineage_ums512_1h10.mk"), "a", encoding="utf-8") as out:
            out.write(text)

    def test_xcertplay_policy_in_any_list_or_spelling_is_refused(self):
        for line in ("BOARD_VENDOR_SEPOLICY_DIRS += device/fyt/ums512_1h10/sepolicy/xcertplay/system_ext/private\n",
                     "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS += device/fyt/ums512_1h10/sepolicy/xcertplay\n",
                     "PRODUCT_PRIVATE_SEPOLICY_DIRS += device/fyt/ums512_1h10/sepolicy/xcertplay/system_ext/private/\n",
                     "BOARD_SEPOLICY_DIRS += device/fyt/ums512_1h10/sepolicy/./xcertplay/system_ext/private\n"):
            with self.subTest(line=line):
                original = read(self.path(DEV, "lineage_ums512_1h10.mk"))
                self.product_append(line)
                self.assertFails(self.make()[0], "xcertplay policy listed before SE-2")
                s.write(self.path(DEV, "lineage_ums512_1h10.mk"), original)

    def test_xcertplay_policy_under_another_name_is_refused(self):
        os.symlink("xcertplay/system_ext/private", self.path(DEV, "sepolicy", "carplay"))
        self.product_append("BOARD_VENDOR_SEPOLICY_DIRS += device/fyt/ums512_1h10/sepolicy/carplay\n")
        result, _ = self.make()
        self.assertFails(result, "SE-2 xcertplay policy guard")
        self.assertIn("resolves to", result.stderr)
        os.unlink(self.path(DEV, "sepolicy", "carplay"))
        shutil.copytree(self.path(DEV, "sepolicy", "xcertplay", "system_ext", "private"),
                        self.path(DEV, "sepolicy", "carplay"))
        result, _ = self.make()
        self.assertFails(result, "SE-2 xcertplay policy guard")
        self.assertIn("names the SE-2 CarPlay domain", result.stderr)

    def test_carplay_package_is_refused(self):
        for package in ("LibreHU-xcertplay-app", "LibreHuCarPlay", "org.librehu.carplay"):
            with self.subTest(package=package):
                original = read(self.path(DEV, "lineage_ums512_1h10.mk"))
                self.product_append("PRODUCT_PACKAGES += %s\n" % package)
                self.assertFails(self.make()[0], "CarPlay package(s) listed before SE-2")
                s.write(self.path(DEV, "lineage_ums512_1h10.mk"), original)

    # -- candidate/release: clean exact device and vendor commits ---------------------------------

    def test_candidate_needs_clean_pinned_device_and_vendor(self):
        heads = self.candidate()
        self.assertPasses(self.make()[0])
        s.write(self.path(DEV, "BoardConfig.mk"), read(self.path(DEV, "BoardConfig.mk")) + "# local\n")
        result, _ = self.make()
        self.assertFails(result, "candidate source commits")
        self.assertIn("working tree differs from the index", result.stderr)
        s.git(self.path(DEV), "checkout", "-q", "--", "BoardConfig.mk")
        s.write(self.path(VENDOR, "units", s.UNIT, "notes.txt"), "x\n")
        self.assertFails(self.make()[0], "untracked or ignored files: units/%s/notes.txt" % s.UNIT)
        os.unlink(self.path(VENDOR, "units", s.UNIT, "notes.txt"))
        s.write(self.path(DEV, "tools", "__pycache__", "x.pyc"), "x")
        self.assertFails(self.make()[0], "untracked or ignored files: tools/__pycache__/x.pyc")
        shutil.rmtree(self.path(DEV, "tools", "__pycache__"))
        s.write(self.path(DEV, "README.md"), "moved\n")
        s.git(self.path(DEV), "commit", "-q", "-am", "unpinned")
        self.assertFails(self.make()[0], "device/fyt/ums512_1h10 is at")
        s.git(self.path(DEV), "reset", "-q", "--hard", heads["device/fyt/ums512_1h10"])
        os.unlink(self.path(".repo", "local_manifests", "fyt-release.xml"))
        self.assertFails(self.make()[0], "local_manifests")

    def test_developer_build_needs_no_release_manifest(self):
        self.assertFalse(os.path.exists(self.path(".repo", "local_manifests")))
        self.assertPasses(self.make()[0])


class AcceptanceRegressionTest(MakeGateBase):
    """Each case passed configuration before the acceptance-review fixes; all must now fail closed."""

    def test_include_paths_are_checked_before_their_include(self):
        # Before: FYT_DEVICE_PATH was checked after it had already named the included helpers.
        s.write(self.path("elsewhere", "fyt-helpers.mk"), "fyt-require-origin =\n")
        for var in ("FYT_DEVICE_PATH", "DEVICE_PATH"):
            with self.subTest(var=var):
                result = self.make(args=(var + "=elsewhere",))[0]
                self.assertFails(result, "%s has origin 'command line'" % var)
        # `make -e`: the environment value wins over the :=, and the value check refuses it.
        self.assertFails(self.make(args=("-e",), env={"DEVICE_PATH": "elsewhere"})[0],
                         "DEVICE_PATH is 'elsewhere', not device/fyt/ums512_1h10")
        self.assertFails(self.make(args=("-e",), env={"FYT_DEVICE_PATH": "elsewhere"})[0],
                         "FYT_DEVICE_PATH is 'elsewhere', not device/fyt/ums512_1h10")
        # An ordinary environment value loses to the := and is harmless.
        result, values = self.make(env={"DEVICE_PATH": "elsewhere", "FYT_DEVICE_PATH": "elsewhere"})
        self.assertPasses(result)

    def test_developer_unit_origin_is_strict(self):
        # Before: with `make -e` an environment unit silently replaced the one fyt-config.local.mk names.
        s.write(self.path(DEV, "fyt-config.local.mk"), "FYT_UNIT := %s\n" % s.UNIT)
        self.assertFails(self.make(args=("-e",), env={"FYT_UNIT": s.UNIT})[0],
                         "FYT_UNIT has origin 'environment override'")
        os.unlink(self.path(DEV, "fyt-config.local.mk"))
        result, values = self.make(env={"FYT_UNIT": s.UNIT})
        self.assertPasses(result)
        self.assertEqual(values["FYT_UNIT"], s.UNIT)
        # 63 characters pass the length rule (and stop only because no such unit exists).
        self.assertFails(self.make(env={"FYT_UNIT": "x" * 63})[0], "FYT_UNIT '%s' not found" % ("x" * 63))

    def test_placeholder_scan_covers_sources_components_and_the_whole_device(self):
        placeholder = "@GEN:S-1:mmcblk0p:prodnv@\n"
        for rel in (os.path.join(DEV, "fyt-modload", "main.cpp"),
                    os.path.join(DEV, "Android.bp"),
                    os.path.join(DEV, "manifests", "extra.xml"),
                    os.path.join("vendor", "librehu", "agdspd", "agdsp.conf"),
                    os.path.join("vendor", "librehu", "fytmcud", "src", "main.c"),
                    os.path.join("vendor", "librehu", "reversecam", "Android.bp")):
            with self.subTest(rel=rel):
                path = self.path(rel)
                before = read(path, "rb") if os.path.exists(path) else None
                s.write(path, (before or b"") + placeholder.encode())
                result, _ = self.make()
                self.assertFails(result, "unresolved @GEN placeholders")
                self.assertIn(os.path.basename(rel), result.stderr)
                if before is None:
                    os.unlink(path)
                else:
                    s.write(path, before)
        # Host tools and tests quote the syntax, other units are not installed, component tests are not built.
        for rel in (os.path.join(DEV, "tools", "notes.txt"), os.path.join(DEV, "tests", "fixture.txt"),
                    os.path.join(DEV, "units", "other-unit", "unit.mk"),
                    os.path.join("vendor", "librehu", "agdspd", "tests", "fixture.txt")):
            s.write(self.path(rel), placeholder)
        self.assertPasses(self.make()[0])

    def test_candidate_needs_every_pinned_project_clean(self):
        # Before: check-tree looked at the device and vendor projects only.
        self.candidate()
        self.assertPasses(self.make()[0])
        adapters = self.path("vendor", "librehu", "reversecam", "android", "reversecam-adapters.mk")
        s.write(adapters, read(adapters) + "# local\n")
        result = self.make()[0]
        self.assertFails(result, "candidate source commits")
        self.assertIn("vendor/librehu/reversecam is not a clean checkout", result.stderr)
        s.git(self.path("vendor", "librehu", "reversecam"), "checkout", "-q", "--", "android/reversecam-adapters.mk")
        s.write(self.path("hardware", "interfaces", "audio", "extra.h"), "x\n")
        self.assertIn("hardware/interfaces is not a clean patched checkout", self.make()[0].stderr)
        os.unlink(self.path("hardware", "interfaces", "audio", "extra.h"))
        self.assertPasses(self.make()[0])

    def test_candidate_kernel_stage_must_match_the_release_record(self):
        self.candidate()
        manifest = self.path(".repo", "local_manifests", "fyt-release.xml")
        s.write(manifest, read(manifest).replace("driver-commit " + s.DRIVER_COMMIT, "driver-commit " + "a" * 40))
        result = self.make()[0]
        self.assertFails(result, "candidate source commits")
        self.assertIn("kernel stage driver-commit %s" % s.DRIVER_COMMIT, result.stderr)


class AndroidMkTest(MakeGateBase):
    """Android.mk and fyt-bootimg.mk rules: the PB-1 image refusal and the build-time kernel-stage recheck."""

    DRIVER = """\
PRODUCT_OUT := out/target/product/ums512_1h10
TARGET_OUT_VENDOR := $(PRODUCT_OUT)/vendor
TARGET_DEVICE := ums512_1h10
my-dir = $(patsubst %/,%,$(dir $(lastword $(MAKEFILE_LIST))))
intermediates-dir-for = out/target/product/ums512_1h10/obj/$(1)/$(2)_intermediates
pretty = @echo $(1)
.DEFAULT_GOAL := droid
include driver.mk
include device/fyt/ums512_1h10/Android.mk
INSTALLED_KERNEL_TARGET := $(PRODUCT_OUT)/kernel
INSTALLED_RAMDISK_TARGET := $(PRODUCT_OUT)/ramdisk.img
INSTALLED_BOOTIMAGE_TARGET := $(PRODUCT_OUT)/boot.img
PLATFORM_VERSION_LAST_STABLE := 15
PLATFORM_SECURITY_PATCH := 2026-12-05
include device/fyt/ums512_1h10/fyt-bootimg.mk
$(INSTALLED_KERNEL_TARGET) $(INSTALLED_RAMDISK_TARGET):
\t@mkdir -p $(dir $@) && touch $@
.PHONY: droid nothing
droid:
nothing:
"""

    def setUp(self):
        super().setUp()
        s.write(self.path("android.mk"), self.DRIVER)

    def run_goal(self, *goals, dry=False, ninja=False):
        """make -f android.mk GOAL... (an argument with '=' is a command-line variable).

        Configuration (default): MAKECMDGOALS holds the goals, as when soong_ui evaluates the product and
        board configuration. ninja=True: MAKECMDGOALS is empty, as in soong_ui's Kati pass, which sees no
        ordinary goal, and the goal is then built as Ninja would build it."""
        command = ["make", "-C", self.top, "-f", "android.mk", "TARGET_BUILD_VARIANT=userdebug"]
        command += ["-n"] if dry else []
        command += ["MAKECMDGOALS="] if ninja else []
        return subprocess.run(command + list(goals), capture_output=True, text=True, env=s.clean_env())

    def panfrost(self):
        self.edit(os.path.join(DEV, "lineage_ums512_1h10.mk"), "FYT_PB1_MESA := aosp", "FYT_PB1_MESA := panfrost")
        s.write(self.path("external", "mesa3d-panfrost", "android", "Android.mk"), "# freedesktop stub\n")

    REFUSED = ("droid", "systemimage", "vendorimage", "bootimage", "superimage", "dist_files", "otapackage",
               "target-files-package", "bacon", "fyt-bootimage",
               # -nodeps image goals call the image builder directly (core/Makefile).
               "snod", "systemimage-nodeps", "vnod", "vendorimage-nodeps", "pnod", "productimage-nodeps",
               "senod", "systemextimage-nodeps", "supernod", "superimage-nodeps", "bootimage-nodeps",
               "ramdisk-nodeps", "userdataimage-nodeps", "vbmetaimage-nodeps",
               "out/target/product/ums512_1h10/vendor.img", "out/target/product/ums512_1h10/boot.img",
               "out/target/product/ums512_1h10/system.img", "out/target/product/ums512_1h10/super.img")
    MESSAGE = "only the pre-product `m nothing` route is allowed"

    def test_aosp_mesa_allows_only_m_nothing(self):
        result = self.run_goal("nothing")
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        # Configuration: every goal but `nothing` stops before Kati or Ninja run (an allowed-goal list,
        # so a module, a file or a goal this list does not know is refused as well).
        for goal in self.REFUSED + ("fytmcud", "nothing droid", "checkbuild"):
            with self.subTest(phase="configuration", goal=goal):
                result = self.run_goal(*goal.split())
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(self.MESSAGE, result.stderr)
                self.assertIn("refused goal(s): %s" % goal.replace("nothing ", ""), result.stderr)
        # Build: the refusal marker fails every product goal and image file, and the default goal.
        for goal in self.REFUSED + ("",):
            with self.subTest(phase="ninja", goal=goal):
                result = self.run_goal(*([goal] if goal else []), ninja=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(self.MESSAGE, result.stderr)
        self.assertFalse(os.path.exists(self.path("out/target/product/ums512_1h10/boot.img")))

    def test_refusal_and_recheck_lists_cannot_be_replaced(self):
        for var in ("FYT_PB1_REFUSED_GOALS", "FYT_PB1_REFUSE", "FYT_KERNEL_STAGE_INSTALLED", "FYT_ANDROID_MK_VARS",
                    "FYT_INPUT_SCAN_STAMP", "FYT_DEVICE_COPY_INSTALLED", "FYT_FINAL_POLICY_DIRS",
                    "FYT_PB1_ALLOWED_GOALS", "FYT_PB1_REFUSED_MAKE_GOALS"):
            with self.subTest(var=var):
                result = self.run_goal("nothing", var + "=")
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("%s has origin 'command line'" % var, result.stderr)
        result = self.run_goal("droid", "FYT_PB1_ALLOWED_GOALS=droid nothing")
        self.assertIn("FYT_PB1_ALLOWED_GOALS has origin 'command line'", result.stderr)

    def test_panfrost_mesa_lifts_the_image_refusal(self):
        self.panfrost()
        for goal in ("nothing", "droid"):
            with self.subTest(goal=goal):
                result = self.run_goal(goal)
                self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        dry = self.run_goal("out/target/product/ums512_1h10/vendor.img", dry=True)
        self.assertEqual(dry.returncode, 0, dry.stderr[-2000:])
        self.assertNotIn("fyt_pb1_refuse", dry.stdout)

    def test_boot_image_recipe_refuses_aosp_mesa(self):
        result = self.run_goal("out/target/product/ums512_1h10/boot.img", ninja=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(self.MESSAGE, result.stderr)
        # The recipe check holds even if Android.mk were not read (it is in fyt-bootimg.mk itself).
        self.panfrost()
        dry = self.run_goal("out/target/product/ums512_1h10/boot.img", dry=True)
        self.assertIn('if [ "panfrost" != panfrost ]', dry.stdout)
        self.assertIn("no boot image before PB-1", dry.stdout)

    def test_installed_kernel_stage_files_recheck_the_stage(self):
        vendor = "out/target/product/ums512_1h10/vendor"
        for goal in (vendor + "/lib/modules/m1.list", vendor + "/lib/modules/panfrost.ko",
                     vendor + "/etc/init/fyt.modules.rc", "out/target/product/ums512_1h10/kernel"):
            with self.subTest(goal=goal):
                dry = self.run_goal(goal, dry=True, ninja=True)
                self.assertEqual(dry.returncode, 0, dry.stderr[-2000:])
                self.assertIn("stage-kernel.py verify --stage device/fyt/ums512_1h10-kernel", dry.stdout)
                self.assertIn("check-inputs.py placeholders", dry.stdout)
        result = self.run_goal(vendor + "/lib/modules/m1.list", ninja=True)
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        for stamp in ("fyt_kernel_stage_intermediates/verified.stamp", "fyt_input_scan_intermediates/clean.stamp"):
            self.assertTrue(os.path.exists(self.path("out/target/product/ums512_1h10/obj/PACKAGING", stamp)))

    def test_installed_device_files_rescan_placeholders(self):
        vendor = "out/target/product/ums512_1h10/vendor"
        for goal in (vendor + "/etc/ueventd.rc", vendor + "/etc/fstab.ums512_1h10",
                     "out/target/product/ums512_1h10/ramdisk/fstab.ums512_1h10"):
            with self.subTest(goal=goal):
                dry = self.run_goal(goal, dry=True, ninja=True)
                self.assertEqual(dry.returncode, 0, dry.stderr[-2000:])
                self.assertIn("check-inputs.py placeholders", dry.stdout)
                self.assertIn("device/fyt/ums512_1h10/rootdir", dry.stdout)
                self.assertIn("device/fyt/ums512_1h10-kernel", dry.stdout)

    def test_final_policy_lists_are_checked_after_every_board_config(self):
        # A BoardConfig read after the device's (Lineage's) adds a copy of the gated policy.
        shutil.copytree(self.path(DEV, "sepolicy", "xcertplay", "system_ext", "private"),
                        self.path("device", "lineage", "sepolicy", "carplay"))
        driver = self.DRIVER.replace("include driver.mk\n", "include driver.mk\n"
                                     "SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += device/lineage/sepolicy/carplay\n")
        s.write(self.path("android.mk"), driver)
        result = self.run_goal("nothing")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("SE-2 xcertplay policy guard on the final lists", result.stderr)
        s.write(self.path("android.mk"), self.DRIVER.replace(
            "include driver.mk\n", "include driver.mk\nBOARD_VENDOR_SEPOLICY_DIRS += device/lineage/XcertPlay\n"))
        os.makedirs(self.path("device", "lineage", "XcertPlay"))
        self.assertIn("xcertplay policy listed before SE-2", self.run_goal("nothing").stderr)
        s.write(self.path("android.mk"), self.DRIVER.replace(
            "include driver.mk\n", "include driver.mk\nBOARD_VENDOR_SEPOLICY_DIRS += device/lineage/missing\n"))
        result = self.run_goal("nothing")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("listed policy directory is missing", result.stderr)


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
