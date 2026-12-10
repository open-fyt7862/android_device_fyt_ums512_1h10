#!/usr/bin/env python3
"""tools/check-inputs.py: the @GEN placeholder scan and the SE-2 xcertplay policy guard.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_check_inputs.py
"""

import sys

sys.dont_write_bytecode = True

import os  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402

TOOL = os.path.join(s.ROOT, "tools", "check-inputs.py")


class CheckInputsCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-inputs-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_tool(self, *args):
        return s.run_tool(TOOL, *args)

    def path(self, *parts):
        return os.path.join(self.tmp, *parts)


class PlaceholderTest(CheckInputsCase):
    def test_tracked_tree_still_has_its_gate_placeholders(self):
        result = self.run_tool("placeholders", *(os.path.join(s.ROOT, rel) for rel in
                                                 ("rootdir", "sepolicy", "config.fs", "overlay", "permissions",
                                                  "manifest.xml", "framework_compatibility_matrix.xml",
                                                  os.path.join("units", s.UNIT))))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        found = {os.path.relpath(line.rsplit(":", 1)[0], s.ROOT) for line in result.stdout.splitlines()}
        self.assertIn(os.path.join("rootdir", "etc", "ueventd.ums512_1h10.rc"), found)
        self.assertIn(os.path.join("rootdir", "etc", "fstab.ums512_1h10"), found)
        self.assertIn(os.path.join("sepolicy", "vendor", "genfs_contexts"), found)

    def test_clean_files_pass_and_docs_are_skipped(self):
        s.write(self.path("root", "a.rc"), "on boot\n    # @GEN:<gate>:<key>@ is the convention\n")
        s.write(self.path("root", "README.md"), "@GEN:S-1:mmcblk0p:prodnv@\n")
        s.write(self.path("single.xml"), "<x/>\n")
        result = self.run_tool("placeholders", self.path("root"), self.path("single.xml"))
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(result.stdout, "")

    def test_placeholders_are_reported_with_their_line(self):
        s.write(self.path("root", "sub", "b.mk"), "X := 1\nY := @GEN:BL-1:backlight_parent_path@\n")
        s.write(self.path("root", "c.bin"), b"\0\1@GEN:SE-1:audcp_boot_path@\0")
        result = self.run_tool("placeholders", self.path("root"))
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(),
                         ["%s:1" % self.path("root", "c.bin"), "%s:2" % self.path("root", "sub", "b.mk")])

    def test_symlinks_are_followed_and_unreadable_inputs_are_errors(self):
        target = s.write(self.path("elsewhere", "x.rc"), "@GEN:FS-2:usb_host_sysfs_glob@\n")
        os.makedirs(self.path("root"))
        os.symlink(target, self.path("root", "x.rc"))
        os.symlink(self.path("elsewhere"), self.path("root", "dir"))
        os.symlink(self.path("root"), self.path("root", "loop"))
        result = self.run_tool("placeholders", self.path("root"))
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertEqual(len(result.stdout.splitlines()), 2)
        os.symlink(self.path("missing"), self.path("root", "dangling"))
        result = self.run_tool("placeholders", self.path("root"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("dangling symlink", result.stdout)
        result = self.run_tool("placeholders", self.path("no-such-root"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("missing", result.stdout)

    def test_usage_errors(self):
        for args in ((), ("placeholders",), ("other", "x"), ("placeholders", "--all")):
            with self.subTest(args=args):
                self.assertEqual(self.run_tool(*args).returncode, 2)


class XcertplayTest(CheckInputsCase):
    def test_device_policy_directories_are_clean_and_the_gated_one_is_not(self):
        dirs = [os.path.join(s.ROOT, "sepolicy", rel) for rel in
                ("vendor", "system_ext/public", "system_ext/private", "librehu/system_ext/private",
                 "vendor-bt-path-b")]
        result = self.run_tool("no-xcertplay", *dirs)
        self.assertEqual(result.returncode, 0, result.stdout)
        gated = os.path.join(s.ROOT, "sepolicy", "xcertplay", "system_ext", "private")
        self.assertEqual(self.run_tool("no-xcertplay", gated).returncode, 1)

    def test_renamed_copies_and_symlinks_are_found(self):
        gated = os.path.join(s.ROOT, "sepolicy", "xcertplay", "system_ext", "private")
        os.symlink(gated, self.path("carplay"))
        result = self.run_tool("no-xcertplay", self.path("carplay"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("resolves to", result.stdout)
        for name, text in (("seapp_contexts", "user=_app seinfo=librehu_carplay name=org.librehu.carplay\n"),
                           ("a.te", "type xcertplay_app, domain;\n"),
                           ("mac_permissions.xml", '<signer signature="@LIBREHU_CARPLAY" >\n')):
            with self.subTest(name=name):
                s.write(self.path("copy-" + name, name), text)
                result = self.run_tool("no-xcertplay", self.path("copy-" + name))
                self.assertEqual(result.returncode, 1, result.stdout)
                self.assertIn("names the SE-2 CarPlay domain", result.stdout)

    def test_comments_pass_and_missing_directories_fail(self):
        s.write(self.path("policy", "file.te"), "# xcertplay_app lives in sepolicy/xcertplay (SE-2)\n")
        result = self.run_tool("no-xcertplay", self.path("policy"))
        self.assertEqual(result.returncode, 0, result.stdout)
        # Before: a listed directory that did not exist was skipped, so the guard proved nothing about it.
        result = self.run_tool("no-xcertplay", self.path("policy"), self.path("not-there"))
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("listed policy directory is missing", result.stdout)
        s.write(self.path("a-file"), "x\n")
        self.assertEqual(self.run_tool("no-xcertplay", self.path("a-file")).returncode, 2)

    def test_any_letter_case_and_symlinked_files_are_found(self):
        gated = os.path.join(s.ROOT, "sepolicy", "xcertplay", "system_ext", "private", "seapp_contexts")
        os.makedirs(self.path("linked"))
        os.symlink(gated, self.path("linked", "seapp_contexts"))
        result = self.run_tool("no-xcertplay", self.path("linked"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("resolves to", result.stdout)
        os.makedirs(self.path("XcertPlay-policy"))
        self.assertEqual(self.run_tool("no-xcertplay", self.path("XcertPlay-policy")).returncode, 1)
        s.write(self.path("upper", "a.te"), "type XCERTPLAY_APP, domain;\n")
        result = self.run_tool("no-xcertplay", self.path("upper"))
        self.assertEqual(result.returncode, 1)
        self.assertIn("names the SE-2 CarPlay domain", result.stdout)


if __name__ == "__main__":
    unittest.main()
