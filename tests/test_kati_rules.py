#!/usr/bin/env python3
"""The device's rules under the restrictions Android 15's soong_ui gives Kati.

soong_ui (build/soong/ui/build/kati.go, android-15.0.0_r32) always runs ckati with
  --gen_all_targets --werror_real_to_phony --top_level_phony --werror_phony_looks_real
  --werror_writable --writable out/ --werror_implicit_rules --no_builtin_rules
so every rule of every makefile is planned for every goal, `m nothing` included, and a build stops on:
  - a .PHONY target with a '/' in its name (src/dep.cc: "PHONY target ... looks like a real file");
  - a real file depending on a phony target, or on a slash-free name with no rule (--top_level_phony;
    "real file ... depends on PHONY target");
  - a real file target outside out/ (--werror_writable: "writing to readonly directory").

KatiModel applies these rules to GNU make's rule database (`make -r -p`) of the device makefiles in a
synthetic tree whose driver models the parts of build/make the device rules touch (core/Makefile's
phony goals, copy, install and image rules, fyt-bootimg.mk as BOARD_CUSTOM_BOOTIMG_MK). When a ckati
binary is available (FYT_CKATI, or `ckati` on PATH) the same tree is also run through ckati with the
soong_ui flags. A second model checks the edges: every product goal and image depends on the PB-1
refusal marker, `nothing` on nothing, and every installed device or kernel-stage file on its recheck.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_kati_rules.py
"""

import sys

sys.dont_write_bytecode = True

import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402

DEV = os.path.join("device", "fyt", "ums512_1h10")
PRODUCT_OUT = "out/target/product/ums512_1h10"
MARKER = PRODUCT_OUT + "/obj/PACKAGING/fyt_pb1_refuse_intermediates/refused"
STAGE_STAMP = PRODUCT_OUT + "/obj/PACKAGING/fyt_kernel_stage_intermediates/verified.stamp"
SCAN_STAMP = PRODUCT_OUT + "/obj/PACKAGING/fyt_input_scan_intermediates/clean.stamp"

# The flags kati.go passes on every build (runKati and runKatiBuild), minus the Ninja file locations.
SOONG_KATI_FLAGS = ("--ninja", "--ninja_dir=out", "--no_ninja_prelude", "--use_ninja_phony_output",
                    "--detect_android_echo", "--gen_all_targets", "--no_builtin_rules", "--werror_suffix_rules",
                    "--werror_real_to_phony", "--top_level_phony", "--werror_phony_looks_real",
                    "--werror_writable", "--writable", "out/", "--werror_implicit_rules",
                    "--werror_overriding_commands")

# core/Makefile and main.mk goals of lineage-22.2 the device rules touch; all .PHONY there.
CORE_GOALS = ("droid droidcore droidcore-unbundled droid_targets dist_files checkbuild nothing bootimage "
              "bootimage-nodeps ramdisk ramdisk-nodeps rdnod systemimage systemimage-nodeps snod systemextimage "
              "systemextimage-nodeps senod vendorimage vendorimage-nodeps vnod productimage productimage-nodeps pnod "
              "odmimage odmimage-nodeps onod vendor_dlkmimage vendor_dlkmimage-nodeps vdnod odm_dlkmimage "
              "odm_dlkmimage-nodeps odnod system_dlkmimage system_dlkmimage-nodeps sdnod userdataimage "
              "userdataimage-nodeps cacheimage cacheimage-nodeps vbmetaimage vbmetaimage-nodeps superimage "
              "superimage-nodeps supernod superimage_empty superimage_dist target-files-package otapackage "
              "otardppackage partialotapackage updatepackage bacon")

# A model of the build/make rules around the device makefiles, Kati-clean itself (as the real one is).
DRIVER = """\
.DEFAULT_GOAL := droid
include driver.mk
PRODUCT_OUT := %(out)s
TARGET_OUT_VENDOR := $(PRODUCT_OUT)/vendor
TARGET_DEVICE := ums512_1h10
hide := @
my-dir = $(patsubst %%/,%%,$(dir $(lastword $(MAKEFILE_LIST))))
intermediates-dir-for = $(PRODUCT_OUT)/obj/$(1)/$(2)_intermediates
pretty = @echo $(1)
include device/fyt/ums512_1h10/Android.mk

# ---- core/Makefile model --------------------------------------------------------------------------
.PHONY: %(goals)s
define fyt-test-copy
$(2): $(1)
\t@mkdir -p $$(dir $$@) && cp $$< $$@
endef
FYT_TEST_COPY_DESTS := $(foreach p,$(PRODUCT_COPY_FILES),$(PRODUCT_OUT)/$(word 2,$(subst :, ,$(p))))
$(foreach p,$(PRODUCT_COPY_FILES),$(eval $(call fyt-test-copy,$(word 1,$(subst :, ,$(p))),$(PRODUCT_OUT)/$(word 2,$(subst :, ,$(p))))))
FYT_TEST_KOS := $(foreach m,$(BOARD_VENDOR_KERNEL_MODULES),$(TARGET_OUT_VENDOR)/lib/modules/$(notdir $(m)))
$(foreach m,$(BOARD_VENDOR_KERNEL_MODULES),$(eval $(call fyt-test-copy,$(m),$(TARGET_OUT_VENDOR)/lib/modules/$(notdir $(m)))))
FYT_TEST_DEPMOD := $(addprefix $(TARGET_OUT_VENDOR)/lib/modules/,modules.load modules.dep modules.alias modules.softdep)
$(FYT_TEST_DEPMOD): $(FYT_TEST_KOS)
\t@mkdir -p $(dir $@) && touch $@
INSTALLED_KERNEL_TARGET := $(PRODUCT_OUT)/kernel
$(eval $(call fyt-test-copy,$(TARGET_PREBUILT_KERNEL),$(INSTALLED_KERNEL_TARGET)))
$(PRODUCT_OUT)/dtb.img: $(wildcard $(BOARD_PREBUILT_DTBIMAGE_DIR)/*.dtb)
\t@mkdir -p $(dir $@) && cat $^ > $@
INSTALLED_RAMDISK_TARGET := $(PRODUCT_OUT)/ramdisk.img
$(INSTALLED_RAMDISK_TARGET): $(filter $(PRODUCT_OUT)/ramdisk/%%,$(FYT_TEST_COPY_DESTS))
\t@mkdir -p $(dir $@) && touch $@
$(PRODUCT_OUT)/vendor.img: $(filter $(TARGET_OUT_VENDOR)/%%,$(FYT_TEST_COPY_DESTS)) $(FYT_TEST_KOS) $(FYT_TEST_DEPMOD)
\t@touch $@
$(addprefix $(PRODUCT_OUT)/,system.img system_ext.img product.img):
\t@mkdir -p $(dir $@) && touch $@
FYT_TEST_SUPER_PARTS := $(addprefix $(PRODUCT_OUT)/,system.img system_ext.img vendor.img product.img)
$(PRODUCT_OUT)/super.img: $(FYT_TEST_SUPER_PARTS)
\t@touch $@
$(PRODUCT_OUT)/super_empty.img:
\t@mkdir -p $(dir $@) && touch $@
INSTALLED_BOOTIMAGE_TARGET := $(PRODUCT_OUT)/boot.img
PLATFORM_VERSION_LAST_STABLE := 15
PLATFORM_SECURITY_PATCH := 2026-12-05
include device/fyt/ums512_1h10/fyt-bootimg.mk
FYT_TEST_TARGET_FILES := $(PRODUCT_OUT)/obj/PACKAGING/target_files_intermediates/lineage_ums512_1h10-target_files.zip
$(FYT_TEST_TARGET_FILES): $(INSTALLED_BOOTIMAGE_TARGET) $(PRODUCT_OUT)/super.img
\t@mkdir -p $(dir $@) && touch $@
$(PRODUCT_OUT)/lineage_ums512_1h10-ota.zip: $(FYT_TEST_TARGET_FILES)
\t@touch $@
bootimage: $(INSTALLED_BOOTIMAGE_TARGET)
systemimage: $(PRODUCT_OUT)/system.img
vendorimage: $(PRODUCT_OUT)/vendor.img
superimage: $(PRODUCT_OUT)/super.img
target-files-package: $(FYT_TEST_TARGET_FILES)
otapackage bacon: $(PRODUCT_OUT)/lineage_ums512_1h10-ota.zip
droidcore: bootimage superimage
droid: droidcore
vnod snod supernod:
\t@echo nodeps $@
nothing:
\t@echo Successfully read the makefiles.
"""


def kati_binary():
    for candidate in (os.environ.get("FYT_CKATI", ""), shutil.which("ckati") or ""):
        if candidate and os.access(candidate, os.X_OK):
            return candidate
    return None


class KatiModel:
    """Targets, prerequisites and phony flags from `make -r -p` output, checked with Kati's rules."""

    def __init__(self, database):
        files = database.split("\n# Files\n", 1)[1].split("\n# files hash-table stats", 1)[0]
        self.rules = {}      # target -> list of normal prerequisites
        self.phony = set()
        for entry in files.split("\n\n"):
            lines = [line for line in entry.split("\n") if line]
            if not lines or lines[0] == "# Not a target:":
                if any(line.startswith("#  Phony target") for line in lines):
                    name = next((line.split(":", 1)[0] for line in lines if not line.startswith("#")), None)
                    if name:
                        self.phony.add(name)
                continue
            head = next((line for line in lines if not line.startswith(("#", "\t"))), None)
            if head is None:
                continue
            match = re.match(r"^(.+?)::?(?:\s+(.*))?$", head)
            if not match or match.group(1).startswith("."):
                continue
            name = match.group(1)
            prerequisites = (match.group(2) or "").split("|", 1)[0].split()
            self.rules[name] = prerequisites
            if any(line.startswith("#  Phony target") for line in lines):
                self.phony.add(name)

    def is_phony(self, name):
        # --top_level_phony: a prerequisite with no rule and no '/' counts as phony.
        return name in self.phony or (name not in self.rules and "/" not in name)

    def violations(self):
        found = []
        for name, prerequisites in sorted(self.rules.items()):
            if name in self.phony and "/" in name:
                found.append('PHONY target "%s" looks like a real file (contains a "/")' % name)
            if name not in self.phony:
                if not name.startswith("out/"):
                    found.append('writing to readonly directory: "%s"' % name)
                for prerequisite in prerequisites:
                    if self.is_phony(prerequisite):
                        found.append('real file "%s" depends on PHONY target "%s"' % (name, prerequisite))
        return found

    def reaches(self, start, goal):
        seen, todo = set(), [start]
        while todo:
            name = todo.pop()
            if name == goal:
                return True
            if name in seen:
                continue
            seen.add(name)
            todo.extend(self.rules.get(name, ()))
        return False


def make_database(top, makefile, *args):
    result = subprocess.run(["make", "-r", "-p", "-n", "-C", top, "-f", makefile, "TARGET_BUILD_VARIANT=userdebug",
                             "MAKECMDGOALS=", *args], capture_output=True, text=True, env=s.clean_env())
    if result.returncode:
        raise AssertionError("make -p failed: %s" % result.stderr[-3000:])
    return KatiModel(result.stdout)


class KatiModelSelfTest(unittest.TestCase):
    """The model reports exactly what ckati refuses: the b6b1844 PB-1 refusal is the regression case."""

    OLD_REFUSAL = """\
PRODUCT_OUT := out/target/product/ums512_1h10
REFUSE := out/target/product/ums512_1h10/obj/PACKAGING/fyt_pb1_refuse_intermediates/refused
.PHONY: $(REFUSE) droid nothing
$(REFUSE):
\t@false
droid $(PRODUCT_OUT)/vendor.img: $(REFUSE)
nothing:
"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-kati-self-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def model(self, text):
        s.write(os.path.join(self.tmp, "t.mk"), text)
        return make_database(self.tmp, "t.mk", "nothing")

    def test_old_refusal_is_reported(self):
        found = self.model(self.OLD_REFUSAL).violations()
        self.assertIn('PHONY target "%s" looks like a real file (contains a "/")'
                      % "out/target/product/ums512_1h10/obj/PACKAGING/fyt_pb1_refuse_intermediates/refused", found)
        self.assertIn('real file "out/target/product/ums512_1h10/vendor.img" depends on PHONY target '
                      '"out/target/product/ums512_1h10/obj/PACKAGING/fyt_pb1_refuse_intermediates/refused"', found)

    def test_top_level_phony_and_writable_rules(self):
        found = self.model("out/a.img: droid\nout/b.img: undeclared\nreal-name:\n\t@true\n"
                           ".PHONY: droid\ndroid:\nnothing:\n").violations()
        self.assertIn('real file "out/a.img" depends on PHONY target "droid"', found)
        self.assertIn('real file "out/b.img" depends on PHONY target "undeclared"', found)
        self.assertIn('writing to readonly directory: "real-name"', found)
        self.assertEqual(self.model(".PHONY: droid nothing\nout/marker:\n\t@false\ndroid out/c.img: out/marker\n"
                                    "nothing:\n").violations(), [])

    def test_ckati_agrees_with_the_model(self):
        ckati = kati_binary()
        if ckati is None:
            self.skipTest("no ckati (set FYT_CKATI)")
        s.write(os.path.join(self.tmp, "t.mk"), self.OLD_REFUSAL)
        os.makedirs(os.path.join(self.tmp, "out"))
        result = subprocess.run([ckati, *SOONG_KATI_FLAGS, "-f", "t.mk"], cwd=self.tmp, capture_output=True,
                                text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("looks like a real file", result.stderr + result.stdout)
        for text, message in (("out/a.img: droid\n.PHONY: droid\ndroid:\n", "depends on PHONY target"),
                              ("out/b.img: undeclared\n", "depends on PHONY target"),
                              ("real-name:\n\t@true\n", "writing to readonly directory"),
                              (".PHONY: droid nothing\nout/marker:\n\t@false\ndroid out/c.img: out/marker\nnothing:\n",
                               None)):
            with self.subTest(text=text):
                s.write(os.path.join(self.tmp, "t.mk"), text)
                result = subprocess.run([ckati, *SOONG_KATI_FLAGS, "-f", "t.mk"], cwd=self.tmp,
                                        capture_output=True, text=True)
                if message is None:
                    self.assertEqual(result.returncode, 0, result.stderr)
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertIn(message, result.stderr + result.stdout)


class DeviceKatiRulesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="fyt-kati-")
        cls.pristine = os.path.join(cls.base, "pristine")
        s.build_android_tree(cls.pristine)
        s.write(os.path.join(cls.pristine, "kati.mk"), DRIVER % {"out": PRODUCT_OUT, "goals": CORE_GOALS})

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="t-", dir=self.base)
        os.rmdir(self.top)
        shutil.copytree(self.pristine, self.top, symlinks=True)

    def panfrost(self):
        path = os.path.join(self.top, DEV, "lineage_ums512_1h10.mk")
        with open(path, encoding="utf-8") as source:
            text = source.read()
        s.write(path, text.replace("FYT_PB1_MESA := aosp", "FYT_PB1_MESA := panfrost"))
        s.write(os.path.join(self.top, "external", "mesa3d-panfrost", "android", "Android.mk"), "# freedesktop stub\n")

    def test_device_rules_obey_kati_restrictions(self):
        for mesa in ("aosp", "panfrost"):
            with self.subTest(mesa=mesa):
                if mesa == "panfrost":
                    self.panfrost()
                model = make_database(self.top, "kati.mk", "nothing")
                self.assertEqual(model.violations(), [])
                self.assertIn(PRODUCT_OUT + "/vendor.img", model.rules)

    def test_aosp_refuses_every_product_goal_and_image_but_not_nothing(self):
        model = make_database(self.top, "kati.mk", "nothing")
        self.assertNotIn(MARKER, model.phony)
        self.assertIn(MARKER, model.rules)
        self.assertFalse(model.reaches("nothing", MARKER))
        for goal in CORE_GOALS.split() + ["fyt-bootimage"]:
            if goal == "nothing":
                continue
            with self.subTest(goal=goal):
                self.assertIn(goal, model.phony)
                self.assertTrue(model.reaches(goal, MARKER), goal)
        for image in ("boot.img", "boot.part.img", "kernel", "dtb.img", "ramdisk.img", "system.img",
                      "system_ext.img", "vendor.img", "product.img", "super.img", "super_empty.img"):
            with self.subTest(image=image):
                self.assertIn(MARKER, model.rules[PRODUCT_OUT + "/" + image])
        # Whatever packs the images (target files, OTA) reaches the marker through them.
        self.assertTrue(model.reaches(PRODUCT_OUT + "/lineage_ums512_1h10-ota.zip", MARKER))

    def test_panfrost_has_no_refusal(self):
        self.panfrost()
        model = make_database(self.top, "kati.mk", "nothing")
        self.assertNotIn(MARKER, model.rules)
        self.assertFalse(model.reaches("droid", MARKER))

    def test_installed_files_depend_on_their_rechecks(self):
        model = make_database(self.top, "kati.mk", "nothing")
        vendor = PRODUCT_OUT + "/vendor"
        for path in ("/lib/modules/m0.list", "/lib/modules/m2.list", "/lib/modules/panfrost.ko",
                     "/lib/modules/modules.load", "/etc/init/fyt.modules.rc"):
            with self.subTest(path=path):
                self.assertIn(STAGE_STAMP, model.rules[vendor + path])
                self.assertIn(SCAN_STAMP, model.rules[vendor + path])
        for path in (vendor + "/etc/ueventd.rc", vendor + "/etc/fstab.ums512_1h10",
                     vendor + "/etc/init/hw/init.ums512_1h10.rc", PRODUCT_OUT + "/ramdisk/fstab.ums512_1h10",
                     PRODUCT_OUT + "/vendor.img", PRODUCT_OUT + "/kernel", PRODUCT_OUT + "/dtb.img"):
            with self.subTest(path=path):
                self.assertIn(SCAN_STAMP, model.rules[path])
        for path in (PRODUCT_OUT + "/vendor.img", PRODUCT_OUT + "/kernel", PRODUCT_OUT + "/dtb.img"):
            self.assertIn(STAGE_STAMP, model.rules[path])
        stamp = model.rules[SCAN_STAMP]
        for source in ("device/fyt/ums512_1h10/rootdir/etc/ueventd.ums512_1h10.rc",
                       "device/fyt/ums512_1h10-kernel/modules/m1.list", "device/fyt/ums512_1h10/tools/check-inputs.py"):
            self.assertIn(source, stamp)

    def test_m_nothing_runs_and_droid_fails_at_build_time(self):
        def run(*goals):
            return subprocess.run(["make", "-C", self.top, "-f", "kati.mk", "TARGET_BUILD_VARIANT=userdebug",
                                   "MAKECMDGOALS=", *goals], capture_output=True, text=True, env=s.clean_env())
        result = run("nothing")
        self.assertEqual(result.returncode, 0, result.stderr[-2000:])
        self.assertIn("Successfully read the makefiles.", result.stdout)
        for goal in ((), ("droid",), ("vnod",), (PRODUCT_OUT + "/super.img",)):
            with self.subTest(goal=goal):
                result = run(*goal)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("only the pre-product `m nothing` route is allowed", result.stderr)
                self.assertFalse(os.path.exists(os.path.join(self.top, PRODUCT_OUT, "super.img")))

    def test_ckati_accepts_m_nothing_with_the_soong_flags(self):
        ckati = kati_binary()
        if ckati is None:
            self.skipTest("no ckati (set FYT_CKATI)")
        for mesa in ("aosp", "panfrost"):
            with self.subTest(mesa=mesa):
                if mesa == "panfrost":
                    self.panfrost()
                os.makedirs(os.path.join(self.top, "out"), exist_ok=True)
                result = subprocess.run([ckati, *SOONG_KATI_FLAGS, "-f", "kati.mk", "TARGET_BUILD_VARIANT=userdebug"],
                                        cwd=self.top, capture_output=True, text=True, env=s.clean_env())
                self.assertEqual(result.returncode, 0, (result.stdout + result.stderr)[-3000:])
                self.assertNotIn("looks like a real file", result.stderr)
                ninja = [name for name in os.listdir(os.path.join(self.top, "out")) if name.endswith(".ninja")]
                self.assertTrue(ninja)


if __name__ == "__main__":
    unittest.main()
