#!/usr/bin/env python3
"""tools/stage-kernel.py on synthetic kernel artefacts: determinism, device-tool use, the SHA256
manifest and every fail-closed path of `stage` and `verify`.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_stage_kernel.py
"""

import sys

sys.dont_write_bytecode = True

import filecmp  # noqa: E402
import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402

TOOL = os.path.join(s.ROOT, "tools", "stage-kernel.py")


class StageCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-stage-")
        self.device = s.copy_device(os.path.join(self.tmp, "device"))
        self.inputs = s.make_kernel_inputs(os.path.join(self.tmp, "kernel"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stage(self, out, *extra, device=None, **override):
        device = device or self.device
        argv = s.stage_args(self.inputs, out, device)
        for key, value in override.items():
            argv[argv.index("--" + key.replace("_", "-")) + 1] = value
        return s.run_tool(os.path.join(device, "tools", "stage-kernel.py"), *argv, *extra)

    def verify(self, stage, unit=s.UNIT, device=None):
        device = device or self.device
        return s.run_tool(os.path.join(device, "tools", "stage-kernel.py"), "verify", "--stage", stage,
                          "--unit", unit, "--device", device)

    def staged(self, name="stage"):
        out = os.path.join(self.tmp, name)
        result = self.stage(out)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return out

    def assertFailsWith(self, result, text):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)


class StageKernelTest(StageCase):
    def test_stage_is_deterministic_and_verifies(self):
        first, second = self.staged("one"), self.staged("two")
        comparison = filecmp.dircmp(first, second)
        self.assertFalse(comparison.left_only or comparison.right_only or comparison.diff_files)
        for sub in ("dtb", "modules"):
            self.assertFalse(filecmp.dircmp(os.path.join(first, sub), os.path.join(second, sub)).diff_files)
        self.assertEqual(self.verify(first).returncode, 0)
        names = sorted(os.listdir(os.path.join(first, "modules")))
        self.assertEqual(names, ["fyt.modules.rc", "fyt_ioctrl.ko", "m0.list", "m1.list", "m2.list",
                                 "panfrost.ko", "sprd_sensor.ko", "tp2850.ko", "ums512-gpu-glue.ko"])
        self.assertEqual(os.listdir(os.path.join(first, "dtb")), [s.DTB_NAME])
        with open(os.path.join(first, "modules", "m1.list"), encoding="utf-8") as source:
            self.assertEqual(source.read(), "sprd_sensor\ntp2850\nums512-gpu-glue\n")

    def test_manifest_records_every_file_and_the_device_tools(self):
        out = self.staged()
        with open(os.path.join(out, "fyt-kernel-stage.sha256"), encoding="utf-8") as source:
            lines = source.read().splitlines()
        self.assertEqual(lines[0], "# fyt-kernel-stage 3")
        self.assertIn("# unit %s" % s.UNIT, lines)
        self.assertIn("# dtb %s" % s.DTB_NAME, lines)
        for rel in ("tools/stage-kernel.py", "tools/gen-modules-rc.py", "tools/check-modules.py",
                    "tools/check-bootimg.py", "tools/mkdtbo-empty.py", "modules/module-order.yaml"):
            self.assertIn("# tool %s %s" % (s.sha256(os.path.join(self.device, rel)), rel), lines)
        self.assertIn("# input %s Image" % s.sha256(self.inputs["image"]), lines)
        self.assertIn("# input %s build-result.txt" % s.sha256(self.inputs["result"]), lines)
        self.assertIn("# input %s build-provenance.txt" % s.sha256(self.inputs["provenance"]), lines)
        self.assertIn("# input %s modules.dep" % s.sha256(os.path.join(self.inputs["modules"], "modules.dep")), lines)
        self.assertIn("# release %s" % s.RELEASE, lines)
        self.assertIn("# kernel-head %s" % s.KERNEL_HEAD, lines)
        self.assertIn("# modules-head %s" % s.MODULES_HEAD, lines)
        self.assertIn("# driver-commit %s" % s.DRIVER_COMMIT, lines)
        self.assertIn("# input %s k515-prepare-state" % s.sha256(self.inputs["state"]), lines)
        self.assertIn("# image-length %d" % os.path.getsize(self.inputs["image"]), lines)
        module_inputs = [line for line in lines if line.startswith("# module-input ")]
        self.assertEqual(len(module_inputs), 5)
        self.assertIn("# module-input %s extra/tp2850.ko" % s.sha256(self.inputs["module_paths"]["tp2850"]), lines)
        self.assertIn("# module-input %s kernel/drivers/gpu/panfrost.ko"
                      % s.sha256(self.inputs["module_paths"]["panfrost"]), lines)
        entries = [line for line in lines if not line.startswith("#")]
        self.assertEqual(entries, sorted(entries, key=lambda line: line.split("  ", 1)[1]))
        self.assertEqual(len(entries), 1 + 1 + 5 + 4)
        for line in entries:
            digest, rel = line.split("  ", 1)
            self.assertEqual(s.sha256(os.path.join(out, rel)), digest)

    def test_default_device_uses_its_own_module_order(self):
        # The tracked module-order.yaml names the full module set, so the five synthetic modules fail.
        out = os.path.join(self.tmp, "stage")
        result = self.stage(out, device=s.ROOT)
        self.assertFailsWith(result, "gen-modules-rc.py failed")
        self.assertFalse(os.path.exists(out))

    def test_tampered_stage_fails_verification(self):
        out = self.staged()
        with open(os.path.join(out, "Image.reloc"), "ab") as image:
            image.write(b"!")
        self.assertFailsWith(self.verify(out), "Image.reloc: sha256")

    def test_extra_missing_and_symlinked_files_fail(self):
        out = self.staged()
        s.write(os.path.join(out, "modules", "extra.ko"), s.make_ko("extra"))
        self.assertFailsWith(self.verify(out), "not listed: modules/extra.ko")
        os.unlink(os.path.join(out, "modules", "extra.ko"))
        os.unlink(os.path.join(out, "modules", "tp2850.ko"))
        self.assertFailsWith(self.verify(out), "missing: modules/tp2850.ko")
        out2 = self.staged("two")
        os.unlink(os.path.join(out2, "modules", "tp2850.ko"))
        os.symlink(self.inputs["image"], os.path.join(out2, "modules", "tp2850.ko"))
        self.assertFailsWith(self.verify(out2), "symlink in the stage")

    def test_wrong_unit_and_changed_device_tools_fail(self):
        out = self.staged()
        os.makedirs(os.path.join(self.device, "units", "other-unit"))
        shutil.copyfile(os.path.join(self.device, "units", s.UNIT, "unit.mk"),
                        os.path.join(self.device, "units", "other-unit", "unit.mk"))
        self.assertFailsWith(self.verify(out, unit="other-unit"), "not other-unit")
        with open(os.path.join(self.device, "modules", "module-order.yaml"), "a", encoding="utf-8") as order:
            order.write("# changed\n")
        self.assertFailsWith(self.verify(out), "different device tools (modules/module-order.yaml)")

    def test_stage_refuses_bad_inputs_without_writing(self):
        out = os.path.join(self.tmp, "stage")
        wrong_name = s.write(os.path.join(self.tmp, "other.dtb"), b"\xd0\x0d\xfe\xed")
        self.assertFailsWith(self.stage(out, dtb=wrong_name), "dist/fyt/%s" % s.DTB_NAME)
        s.write(self.inputs["dtb"], b"not a dtb")
        self.assertFailsWith(self.stage(out), "not a flattened device tree")
        s.write(self.inputs["dtb"], b"\xd0\x0d\xfe\xed" + b"\1" * 60)
        self.assertFailsWith(self.stage(out), "--dtb is not the %s of --build-result" % s.DTB_NAME)
        self.assertFalse(os.path.exists(out))

    def test_check_modules_failure_leaves_no_stage(self):
        bad = s.make_kernel_inputs(os.path.join(self.tmp, "bad"), vermagic="5.10.0-other SMP aarch64")
        out = os.path.join(self.tmp, "stage")
        self.inputs = bad
        result = self.stage(out)
        self.assertFailsWith(result, "check-modules.py failed")
        self.assertIn("vermagic", result.stderr)
        self.assertFalse(os.path.exists(out))
        self.assertEqual([name for name in os.listdir(self.tmp) if name.startswith(".stage")], [])

    def test_replace_only_replaces_a_stage(self):
        out = self.staged()
        self.assertFailsWith(self.stage(out), "pass --replace")
        result = self.stage(out, "--replace")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.verify(out).returncode, 0)
        other = os.path.join(self.tmp, "not-a-stage")
        os.makedirs(other)
        self.assertFailsWith(self.stage(other, "--replace"), "is not a kernel stage")
        self.assertTrue(os.path.isdir(other))

    def test_modules_dep_must_name_real_flat_unique_files(self):
        with open(os.path.join(self.inputs["modules"], "modules.dep"), "a", encoding="utf-8") as dep:
            dep.write("other/fyt_ioctrl.ko:\n")
        self.assertFailsWith(self.stage(os.path.join(self.tmp, "stage")), "appears twice")


class SourceContractTest(StageCase):
    """The kernel build result, provenance, modules.dep location and Image.reloc <-> Image binding.
    Each case was accepted before the source contract existed."""

    def write_result(self, text):
        s.write_result(self.inputs, text)

    def result_text(self):
        with open(self.inputs["result"], encoding="utf-8") as source:
            return source.read()

    def test_reloc_must_be_the_shim_of_this_image(self):
        out = os.path.join(self.tmp, "stage")
        # The pre-contract fixture: any bytes named Image.reloc.
        s.write(self.inputs["reloc"], b"FYTRELOC" + s.make_image())
        self.assertFailsWith(self.stage(out), "Image.reloc")
        # A valid shim, but of a different Image.
        s.write(self.inputs["reloc"], s.make_reloc(s.make_image(release="5.15.148-other")))
        self.assertFailsWith(self.stage(out), "Image.reloc payload is not the Image")
        # The right payload behind a changed code page.
        good = bytearray(s.make_reloc(s.make_image()))
        good[0x44] ^= 1
        s.write(self.inputs["reloc"], bytes(good))
        self.assertFailsWith(self.stage(out), "differs from the pinned shim")
        self.assertFalse(os.path.exists(out))

    def test_image_must_be_a_5_15_arm64_image(self):
        image = bytearray(s.make_image())
        image[0x08:0x10] = (0x80000).to_bytes(8, "little")
        s.write(self.inputs["image"], bytes(image))
        s.write(self.inputs["reloc"], s.make_reloc(bytes(image)))
        self.write_result(s.build_result(self.inputs["image"], self.inputs["dtb"], self.inputs["module_paths"]))
        self.assertFailsWith(self.stage(os.path.join(self.tmp, "stage")), "text_offset 0x80000")

    def test_build_result_must_pass_and_name_these_bytes(self):
        out = os.path.join(self.tmp, "stage")
        good = self.result_text()
        for bad, message in (
                (good.replace("result PASS\n", "result FAIL\n"), "not a passing fyt build result"),
                (good.replace("target fyt", "target b1"), "not a passing fyt build result"),
                (good.replace("build-status PASS exit 0", "build-status FAIL exit 2"), "failing line"),
                (good.replace("kernel-release %s PASS" % s.RELEASE, "kernel-release %s FAIL" % s.RELEASE), "failing line"),
                (good.replace("kernel-release %s PASS\n" % s.RELEASE, ""), "kernel-release"),
                (good.replace(s.sha256(self.inputs["image"]), "0" * 64), "--image is not the Image of --build-result"),
                (good.replace(s.sha256(self.inputs["module_paths"]["tp2850"]), "0" * 64),
                 "tp2850.ko: sha256"),
                (good.replace("result PASS\n", "module tp2850 MISSING\nresult PASS\n"), "failing line"),
                (good.replace("k515 build result 1", "k515 build result 2"), "not a passing fyt build result")):
            with self.subTest(message=message):
                self.write_result(bad)
                self.assertFailsWith(self.stage(out), message)
                self.assertFalse(os.path.exists(out))
        self.write_result(good)
        result = self.stage(out)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_result_module_must_be_staged(self):
        text = self.result_text().replace("result PASS\n", "module extra_mod sha256 %s undefined 0\n"
                                          "module extra_mod unresolved 0\nresult PASS\n" % ("4" * 64))
        self.write_result(text)
        self.assertFailsWith(self.stage(os.path.join(self.tmp, "stage")), "names module extra_mod")

    def test_provenance_must_be_beside_the_result_and_for_fyt(self):
        out = os.path.join(self.tmp, "stage")
        elsewhere = s.write(os.path.join(self.tmp, "elsewhere", "build-provenance.txt"), "target fyt\n")
        self.assertFailsWith(self.stage(out, build_provenance=elsewhere), "is not beside --build-result")
        s.write(self.inputs["provenance"], "target b1\n")
        self.assertFailsWith(self.stage(out), "first line must be 'target fyt'")

    def test_modules_dir_is_the_staging_directory_of_the_release(self):
        out = os.path.join(self.tmp, "stage")
        moved = os.path.join(self.tmp, "modules-copy")
        shutil.copytree(self.inputs["modules"], moved)
        self.assertFailsWith(self.stage(out, modules_dir=moved), "staging/lib/modules/%s" % s.RELEASE)
        other = os.path.join(self.tmp, "o", "staging", "lib", "modules", "5.15.0-other")
        shutil.copytree(self.inputs["modules"], other)
        self.assertFailsWith(self.stage(out, modules_dir=other), "staging/lib/modules/%s" % s.RELEASE)

    def test_image_banner_must_match_the_result_release(self):
        image = s.make_image(release="5.15.148-other")
        s.write(self.inputs["image"], image)
        s.write(self.inputs["reloc"], s.make_reloc(image))
        self.write_result(s.build_result(self.inputs["image"], self.inputs["dtb"], self.inputs["module_paths"]))
        self.assertFailsWith(self.stage(os.path.join(self.tmp, "stage")), "banner release")

    def test_verify_binds_reloc_to_the_recorded_image(self):
        out = self.staged()
        manifest = os.path.join(out, "fyt-kernel-stage.sha256")
        other = s.make_reloc(s.make_image(release="5.15.148-other"))
        old_hash = s.sha256(os.path.join(out, "Image.reloc"))
        s.write(os.path.join(out, "Image.reloc"), other)
        with open(manifest, encoding="utf-8") as source:
            text = source.read()
        # Rewrite the file hash too, as an edit of the stage by hand would.
        s.write(manifest, text.replace(old_hash + "  Image.reloc", s.sha256(os.path.join(out, "Image.reloc"))
                                       + "  Image.reloc"))
        self.assertFailsWith(self.verify(out), "Image.reloc payload is not the Image recorded")

    def test_verify_requires_every_input_header(self):
        out = self.staged()
        manifest = os.path.join(out, "fyt-kernel-stage.sha256")
        with open(manifest, encoding="utf-8") as source:
            lines = source.read().splitlines(True)
        s.write(manifest, "".join(line for line in lines if not line.endswith(" build-result.txt\n")))
        self.assertFailsWith(self.verify(out), "input headers must name exactly")


class ParentContractTest(StageCase):
    """The parent's build-result PASS lines (k515-build-state.py names), its provenance and the one
    workspace every input comes from. Each case was accepted before this contract."""

    def result_text(self):
        with open(self.inputs["result"], encoding="utf-8") as source:
            return source.read()

    def with_result(self, text):
        s.write_result(self.inputs, text)
        return self.stage(os.path.join(self.tmp, "stage"))

    def test_every_required_pass_line_is_needed_once(self):
        good = self.result_text()
        for line, name in (("kernel-head %s" % s.KERNEL_HEAD, "kernel-head"),
                           ("modules-head %s" % s.MODULES_HEAD, "modules-head"),
                           ("build-identity build-user@build-host '#1 SMP PREEMPT Tue Sep 1 07:28:07 UTC 2026' PASS",
                            "build-identity"),
                           ("outside-out dirs 3 files 0 PASS", "outside-out"),
                           ("sources-after-build PASS problems 0", "sources-after-build"),
                           ("build-status PASS exit 0", "build-status"),
                           ("prebuilts-manifest sha256 %s PASS" % ("6" * 64), "prebuilts-manifest"),
                           ("modules-dep sha256 %s modules 5 PASS"
                            % s.sha256(os.path.join(self.inputs["modules"], "modules.dep")), "modules-dep"),
                           ("all-modules staged 5 dist 5 PASS", "all-modules"),
                           ("mandatory %s PASS" % s.MANDATORY, "mandatory")):
            with self.subTest(missing=name):
                self.assertIn(line + "\n", good)
                self.assertFailsWith(self.with_result(good.replace(line + "\n", "")), "needs exactly one '%s" % name)
            with self.subTest(repeated=name):
                self.assertFailsWith(self.with_result(good.replace(line + "\n", line + "\n" + line + "\n")),
                                     "needs exactly one '%s" % name)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "stage")))

    def test_failing_or_foreign_lines_are_refused(self):
        good = self.result_text()
        before_result = lambda extra: good.replace("result PASS\n", extra + "\nresult PASS\n")  # noqa: E731
        cases = (
            (good.replace("outside-out dirs 3 files 0 PASS", "outside-out dirs 3 files 1 FAIL"), "failing line"),
            (before_result("outside-out file <workspace-parent>/external/x.o"), "not part of a passing"),
            (good.replace("sources-after-build PASS problems 0", "sources-after-build FAIL problems 1"), "failing line"),
            (before_result("after-build kernel tree changed"), "not part of a passing"),
            (good.replace("build-status PASS exit 0", "build-status PASS exit 0\nheads FAIL (trees moved during the build)"),
             "failing line"),
            (good.replace("UTC 2026' PASS", "UTC 2026' FAIL"), "failing line"),
            (good.replace("kernel-head " + s.KERNEL_HEAD, "kernel-head 1234"), "kernel-head"),
            (good.replace("module tp2850 unresolved 0", "module tp2850 unresolved 2 a b"), "failing or repeated"),
            (good.replace("module tp2850 unresolved 0\n", ""), "has no 'module tp2850 unresolved 0'"),
            (before_result("module tp2850 touch-aod-symbols 1 x"), "not part of a passing"),
            (before_result("modpost sample unresolved 1 sym"), "not part of a passing"),
            (before_result("note this build was special"), "not part of a passing"),
        )
        for text, message in cases:
            with self.subTest(message=message, text=text[-120:]):
                self.assertFailsWith(self.with_result(text), message)
        self.assertEqual(self.with_result(good).returncode, 0)

    def test_provenance_names_one_real_workspace(self):
        out = os.path.join(self.tmp, "stage")
        workspace = self.inputs["workspace"]
        good = s.provenance_text(self.inputs)
        for text, message in (
                (good.replace("workspace ", "space "), "exactly one 'workspace"),
                (good.replace("workspace %s" % workspace, "workspace relative/dir"), "exactly one 'workspace"),
                (good.replace("result PASS\n", "workspace %s\nresult PASS\n" % workspace), "exactly one 'workspace"),
                (s.provenance_text(self.inputs, test_mode="1"), "test-mode 0"),
                (good.replace("test-mode 0\n", ""), "test-mode 0"),
                (s.provenance_text(self.inputs, workspace=os.path.join(self.tmp, "elsewhere")), "is not"),
                (good.replace("result PASS\n", "result FAIL\n"), "last line must be 'result PASS'"),
                (good.replace("result PASS\n", ""), "last line must be 'result PASS'"),
                (good.replace("build-result sha256 ", "build-result sha256 x"), "build-result sha256"),
                (good.replace("modules-dep sha256 ", "modules-dep: "), "modules-dep sha256")):
            with self.subTest(message=message):
                s.write(self.inputs["provenance"], text)
                self.assertFailsWith(self.stage(out), message)
        self.assertFalse(os.path.exists(out))

    def test_provenance_records_this_result_and_modules_dep(self):
        out = os.path.join(self.tmp, "stage")
        # A result rewritten after the build: the provenance still records the old one.
        stale = s.provenance_text(self.inputs).replace(s.sha256(self.inputs["result"]), "7" * 64)
        s.write(self.inputs["provenance"], stale)
        self.assertFailsWith(self.stage(out), "records build-result sha256 %s" % ("7" * 64))
        dep = s.sha256(os.path.join(self.inputs["modules"], "modules.dep"))
        s.write(self.inputs["provenance"], s.provenance_text(self.inputs).replace(
            "modules-dep sha256 " + dep, "modules-dep sha256 " + "8" * 64))
        self.assertFailsWith(self.stage(out), "records modules-dep sha256 %s" % ("8" * 64))
        self.assertFalse(os.path.exists(out))

    def test_result_binds_modules_dep_and_every_staged_module(self):
        good = self.result_text()
        dep_path = os.path.join(self.inputs["modules"], "modules.dep")
        tp2850 = s.sha256(self.inputs["module_paths"]["tp2850"])
        for text, message in (
                (good.replace("modules-dep sha256 " + s.sha256(dep_path), "modules-dep sha256 " + "9" * 64),
                 "--build-result records modules-dep"),
                (good.replace("staged-module extra/tp2850.ko sha256 " + tp2850,
                              "staged-module extra/tp2850.ko sha256 " + "a" * 64),
                 "extra/tp2850.ko: sha256 %s, --build-result records staged-module" % tp2850),
                (good.replace("staged-module extra/tp2850.ko", "staged-module extra/other.ko"),
                 "name different modules (extra/other.ko, extra/tp2850.ko)"),
                (good.replace("staged-module extra/tp2850.ko sha256 %s\n" % tp2850, ""),
                 "modules-dep names 5 module(s), all-modules 5/5, but 4 staged-module line(s)"),
                (good.replace("all-modules staged 5 dist 5", "all-modules staged 5 dist 6"), "all-modules 5/6"),
                (good.replace(" outside-out sources-after-build PASS", " sources-after-build PASS"),
                 "the mandatory line does not name outside-out"),
                (good.replace("staged-module extra/tp2850.ko", "staged-module ../tp2850.ko"), "bad or repeated"),
                (good.replace("result PASS\n", "staged-module kernel/drivers/unlisted.ko sha256 %s unlisted FAIL\n"
                              "result PASS\n" % ("b" * 64)), "failing line"),
                (good.replace("result PASS\n", "staged-module-name tp2850.ko DUPLICATE\nresult PASS\n"),
                 "failing line"),
                (good.replace("result PASS\n", "all-modules differs tp2850.ko FAIL\nresult PASS\n"), "failing line")):
            with self.subTest(message=message):
                self.assertFailsWith(self.with_result(text), message)
        self.assertEqual(self.with_result(good).returncode, 0)

    def test_inputs_must_come_from_the_same_dist_and_out(self):
        out = os.path.join(self.tmp, "stage")
        copy_dir = os.path.join(self.tmp, "copies")
        os.makedirs(copy_dir)
        image = shutil.copyfile(self.inputs["image"], os.path.join(copy_dir, "Image"))
        self.assertFailsWith(self.stage(out, image=image), "--image %s is not" % image)
        dtb = shutil.copyfile(self.inputs["dtb"], os.path.join(copy_dir, s.DTB_NAME))
        self.assertFailsWith(self.stage(out, dtb=dtb), "--dtb %s is not" % dtb)
        linked = os.path.join(self.inputs["dist"], "other.dtb")
        os.link(self.inputs["dtb"], linked)
        self.assertFailsWith(self.stage(out, dtb=linked), "file name must be %s" % s.DTB_NAME)
        # A second build's OUT with the same release: same tail, other workspace.
        other = s.make_kernel_inputs(os.path.join(self.tmp, "other-build"))
        self.assertFailsWith(self.stage(out, modules_dir=other["modules"]), "--modules-dir")
        self.assertFalse(os.path.exists(out))

    def test_out_kernel_release_must_match(self):
        out = os.path.join(self.tmp, "stage")
        s.write(self.inputs["kernel_release"], "5.15.148-other\n")
        self.assertFailsWith(self.stage(out), "records kernel-release %s" % s.RELEASE)
        os.unlink(self.inputs["kernel_release"])
        self.assertFailsWith(self.stage(out), "kernel.release")
        self.assertFalse(os.path.exists(out))

    def test_every_module_in_the_staging_dir_is_named_by_modules_dep(self):
        s.write(os.path.join(self.inputs["modules"], "extra", "unlisted.ko"), s.make_ko("unlisted"))
        self.assertFailsWith(self.stage(os.path.join(self.tmp, "stage")),
                             "extra/unlisted.ko is not named by modules.dep")

    def edit_manifest(self, out, old, new):
        manifest = os.path.join(out, "fyt-kernel-stage.sha256")
        with open(manifest, encoding="utf-8") as source:
            text = source.read()
        self.assertIn(old, text)
        s.write(manifest, text.replace(old, new, 1))

    def test_verify_binds_module_inputs_and_heads(self):
        out = self.staged()
        digest = s.sha256(self.inputs["module_paths"]["tp2850"])
        self.edit_manifest(out, "# module-input %s extra/tp2850.ko\n" % digest, "")
        self.assertFailsWith(self.verify(out), "module-input lines do not match the staged modules (tp2850.ko)")
        out = self.staged("two")
        self.edit_manifest(out, "# module-input %s" % digest, "# module-input %s" % ("0" * 64))
        self.assertFailsWith(self.verify(out), "module-input lines do not match")
        out = self.staged("three")
        self.edit_manifest(out, "# kernel-head %s\n" % s.KERNEL_HEAD, "")
        self.assertFailsWith(self.verify(out), "needs exactly one kernel-head header")
        out = self.staged("four")
        self.edit_manifest(out, "# fyt-kernel-stage 3", "# fyt-kernel-stage 2")
        self.assertFailsWith(self.verify(out), "first line must be '# fyt-kernel-stage 3'")
        out = self.staged("five")
        self.edit_manifest(out, "# driver-commit %s\n" % s.DRIVER_COMMIT, "")
        self.assertFailsWith(self.verify(out), "needs exactly one driver-commit header")

    def test_prepare_state_binds_the_driver_commit(self):
        # Before: the stage named no fyt-kernel-drivers commit; the prepare state was recorded by hash only.
        out = os.path.join(self.tmp, "stage")
        state = self.inputs["state"]
        for text, message in (
                (s.prepare_state_text(driver="abc"), "driver-pin is not a full commit"),
                (s.prepare_state_text(mode="baseline"), "mode baseline"),
                (s.prepare_state_text(kernel_head="3" * 40), "kernel-head %s, --build-result records" % ("3" * 40)),
                (s.prepare_state_text(modules_head="3" * 40), "modules-head %s, --build-result" % ("3" * 40)),
                (s.prepare_state_text().replace("driver-pin %s\n" % s.DRIVER_COMMIT, ""), "missing driver-pin"),
                (s.prepare_state_text().replace("k515-prepare-state 1", "k515-prepare-state 2"),
                 "not a k515 prepare state")):
            with self.subTest(message=message):
                s.write(state, text)
                s.write(self.inputs["provenance"], s.provenance_text(self.inputs))
                self.assertFailsWith(self.stage(out), message)
        s.write(state, s.prepare_state_text())
        s.write(self.inputs["provenance"], s.provenance_text(self.inputs))
        # A state edited after the build no longer has the hash the provenance recorded.
        s.write(state, s.prepare_state_text(driver="5" * 40))
        self.assertFailsWith(self.stage(out), "--build-provenance records")
        s.write(self.inputs["provenance"], s.provenance_text(self.inputs).replace(
            "/.k515-prepare-state\n", "/other-state\n"))
        self.assertFailsWith(self.stage(out), "needs exactly one 'sha256 <hex> %s/.k515-prepare-state'"
                             % self.inputs["workspace"])
        copy = shutil.copyfile(state, os.path.join(self.tmp, "state-copy"))
        s.write(self.inputs["provenance"], s.provenance_text(self.inputs))
        self.assertFailsWith(self.stage(out, prepare_state=copy), "--prepare-state %s is not" % copy)
        self.assertFalse(os.path.exists(out))
        self.assertEqual(self.stage(out).returncode, 0)


if __name__ == "__main__":
    unittest.main()
