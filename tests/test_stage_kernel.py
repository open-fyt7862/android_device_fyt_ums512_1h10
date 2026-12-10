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


class StageKernelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-stage-")
        self.device = s.copy_device(os.path.join(self.tmp, "device"))
        self.inputs = s.make_kernel_inputs(os.path.join(self.tmp, "kernel"))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def stage(self, out, *extra, device=None, **override):
        args = {"--unit": s.UNIT, "--image-reloc": self.inputs["reloc"], "--image": self.inputs["image"],
                "--dtb": self.inputs["dtb"], "--modules-dir": self.inputs["modules"], "--out": out}
        args.update({"--" + k.replace("_", "-"): v for k, v in override.items()})
        argv = ["stage"]
        for key, value in args.items():
            argv += [key, value]
        argv += ["--device", device or self.device, *extra]
        return s.run_tool(os.path.join(device or self.device, "tools", "stage-kernel.py"), *argv)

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
        self.assertEqual(lines[0], "# fyt-kernel-stage 1")
        self.assertIn("# unit %s" % s.UNIT, lines)
        self.assertIn("# dtb %s" % s.DTB_NAME, lines)
        for rel in ("tools/stage-kernel.py", "tools/gen-modules-rc.py", "tools/check-modules.py",
                    "modules/module-order.yaml"):
            self.assertIn("# tool %s %s" % (s.sha256(os.path.join(self.device, rel)), rel), lines)
        self.assertIn("# input %s Image" % s.sha256(self.inputs["image"]), lines)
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
        self.assertFailsWith(self.stage(out, dtb=wrong_name), "file name must be %s" % s.DTB_NAME)
        s.write(self.inputs["dtb"], b"not a dtb")
        self.assertFailsWith(self.stage(out), "not a flattened device tree")
        self.assertFalse(os.path.exists(out))

    def test_check_modules_failure_leaves_no_stage(self):
        bad = s.make_kernel_inputs(os.path.join(self.tmp, "bad"), vermagic="5.10.0-other SMP aarch64")
        out = os.path.join(self.tmp, "stage")
        result = self.stage(out, image_reloc=bad["reloc"], image=bad["image"], dtb=bad["dtb"],
                            modules_dir=bad["modules"])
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


if __name__ == "__main__":
    unittest.main()
