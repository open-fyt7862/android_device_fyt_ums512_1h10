"""Static host checks for the two Android board-integration helper binaries.

The real compile/link gate is the pinned LineageOS Soong build. These checks keep the source, init,
SELinux and Blueprint contracts synchronized on any host without pretending to execute Android's
property service or Linux pidfds.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_android_helpers.py
"""

import importlib.util
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest

sys.dont_write_bytecode = True

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
DEVICE = ROOT


def read(*parts):
    with open(os.path.join(DEVICE, *parts), encoding="utf-8") as source:
        return source.read()


def load_android_checker():
    path = os.path.join(ROOT, "tools", "check-android-device.py")
    spec = importlib.util.spec_from_file_location("check_android_device_helpers", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TestBlueprint(unittest.TestCase):
    def test_modules_and_sources(self):
        checker = load_android_checker()
        modules = {props["name"]: (kind, props) for kind, props in checker.parse_bp(
            read("Android.bp"), "device Android.bp") if "name" in props}
        self.assertEqual(set(modules), {"fyt_integration_helper_defaults", "fyt-modload", "fyt-deadline"})
        self.assertEqual(modules["fyt-modload"][1]["srcs"], ["fyt-modload/main.cpp"])
        self.assertEqual(modules["fyt-deadline"][1]["srcs"], ["fyt-deadline/main.cpp"])
        self.assertEqual(modules["fyt-deadline"][1]["shared_libs"], ["libbase"])

    def test_helpers_ship_without_own_rc(self):
        checker = load_android_checker()
        modules = [props for _, props in checker.parse_bp(read("Android.bp"), "device Android.bp")]
        for props in modules:
            self.assertNotIn("init_rc", props)
            self.assertNotIn("vintf_fragments", props)


class TestModload(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = read("fyt-modload", "main.cpp")

    def test_uses_pidfd_poll_and_absolute_bound(self):
        for token in ("SYS_pidfd_open", "poll(&descriptor", "CLOCK_BOOTTIME", "deadline_ms"):
            self.assertIn(token, self.source)
        self.assertNotRegex(self.source, r"\bkill\s*\(")

    def test_exec_contract(self):
        for token in ('"/vendor/bin/modprobe"', '"/vendor/lib/modules"', '"-a"', '"-d"'):
            self.assertIn(token, self.source)
        self.assertIn("execv(", self.source)
        self.assertNotIn("system(", self.source)

    def test_input_is_bounded_and_path_safe(self):
        self.assertIn("kMaximumModules", self.source)
        self.assertIn("kMaximumModuleNameLength", self.source)
        self.assertIn("IsAllowedListName(list_name)", self.source)
        for name in ("m0.list", "m1.list", "m2.list"):
            self.assertIn(name, self.source)
        self.assertNotIn("../", self.source)

    def test_timeout_is_nonfatal_and_reports_init_kill(self):
        self.assertIn("WaitWithoutPidFd", self.source)
        self.assertIn("waitpid(child, &status, WNOHANG)", self.source)
        self.assertIn("Android init will kill the modprobe process group", self.source)
        self.assertIn("LogModuleStates(list_name, modules)", self.source)
        self.assertIn("kProcModules", self.source)
        self.assertRegex(self.source, r"int main\([\s\S]*return 0;\s*\}")

    def test_module_name_cannot_be_an_option(self):
        self.assertIn("value.front() == '-'", self.source)


class TestModloadRuntime(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="fyt-modload-host-")
        cls.module_dir = os.path.join(cls.tmp, "modules")
        cls.sys_module = os.path.join(cls.tmp, "sys_module")
        cls.proc_modules = os.path.join(cls.tmp, "proc_modules")
        cls.kmsg = os.path.join(cls.tmp, "kmsg")
        cls.modprobe = os.path.join(cls.tmp, "modprobe")
        cls.pid_file = os.path.join(cls.tmp, "pid")
        cls.binary = os.path.join(cls.tmp, "fyt-modload")
        os.makedirs(cls.module_dir)
        os.makedirs(os.path.join(cls.sys_module, "foo"))
        with open(os.path.join(cls.module_dir, "m0.list"), "w", encoding="utf-8") as f:
            f.write("foo\n")
        with open(cls.modprobe, "w", encoding="utf-8") as f:
            f.write("#!/bin/sh\n"
                    "echo $$ > \"$FYT_TEST_PID_FILE\"\n"
                    "case \"$FYT_TEST_MODE\" in\n"
                    "  exit3) exit 3 ;;\n"
                    "  sleep) exec sleep 30 ;;\n"
                    "  signal) kill -9 $$ ;;\n"
                    "  *) exit 0 ;;\n"
                    "esac\n")
        os.chmod(cls.modprobe, 0o755)
        compiler = shutil.which("clang++") or shutil.which("c++")
        if compiler is None:
            raise AssertionError("a C++17 compiler is required for fyt-modload host tests")
        source = os.path.join(DEVICE, "fyt-modload", "main.cpp")
        command = [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror", "-Wshadow",
                   "-Wconversion", "-Wno-sign-conversion", "-DCLOCK_BOOTTIME=CLOCK_MONOTONIC",
                   '-DFYT_MODULE_DIR="%s"' % cls.module_dir,
                   '-DFYT_MODPROBE_PATH="%s"' % cls.modprobe,
                   '-DFYT_PROC_MODULES_PATH="%s"' % cls.proc_modules,
                   '-DFYT_SYS_MODULE_PATH="%s"' % cls.sys_module,
                   '-DFYT_KMSG_PATH="%s"' % cls.kmsg,
                   source, "-o", cls.binary]
        result = subprocess.run(command, capture_output=True, text=True)
        if result.returncode:
            raise AssertionError(result.stdout + result.stderr)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def run_helper(self, mode, state="Live", args=("1", "m0.list")):
        for path in (self.kmsg, self.pid_file):
            with open(path, "w", encoding="utf-8"):
                pass
        with open(self.proc_modules, "w", encoding="utf-8") as f:
            f.write("foo 16384 0 - %s 0x0\n" % state)
        env = dict(os.environ, FYT_TEST_MODE=mode, FYT_TEST_PID_FILE=self.pid_file)
        start = time.monotonic()
        result = subprocess.run([self.binary, *args], env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL, text=True, timeout=4)
        elapsed = time.monotonic() - start
        with open(self.kmsg, encoding="utf-8") as f:
            log = f.read()
        return result, elapsed, log

    def test_exit_status_and_signal_are_logged_but_nonfatal(self):
        result, _, log = self.run_helper("exit3")
        self.assertEqual(result.returncode, 0)
        self.assertIn("modprobe exit 3", log)
        result, _, log = self.run_helper("signal")
        self.assertEqual(result.returncode, 0)
        self.assertIn("modprobe signal 9", log)

    def test_timeout_is_bounded_and_loading_module_is_reported(self):
        try:
            result, elapsed, log = self.run_helper("sleep", state="Loading")
            self.assertEqual(result.returncode, 0)
            self.assertLess(elapsed, 1.8)
            self.assertIn("timeout after 1 s", log)
            self.assertIn("module not live after load attempt: foo (Loading)", log)
        finally:
            try:
                with open(self.pid_file, encoding="utf-8") as f:
                    os.kill(int(f.read().strip()), signal.SIGKILL)
            except (FileNotFoundError, ProcessLookupError, ValueError):
                pass

    def test_exec_failure_and_bad_input_are_nonfatal(self):
        missing = self.modprobe + ".missing"
        os.rename(self.modprobe, missing)
        try:
            result, _, log = self.run_helper("ok")
            self.assertEqual(result.returncode, 0)
            self.assertIn("modprobe exit 127", log)
        finally:
            os.rename(missing, self.modprobe)
        result, _, log = self.run_helper("ok", args=("1", "../m0.list"))
        self.assertEqual(result.returncode, 0)
        self.assertIn("invalid list name", log)


class TestDeadline(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = read("fyt-deadline", "main.cpp")

    def test_absolute_boottime_deadline(self):
        self.assertIn("CLOCK_BOOTTIME, TIMER_ABSTIME", self.source)
        self.assertIn("kAudioDeadlineSeconds = 30", self.source)
        self.assertNotRegex(self.source, r"\bsleep\s*\(")

    def test_sets_only_audio_deadline_property(self):
        properties = re.findall(r'"(vendor\.[A-Za-z0-9_.-]+)"', self.source)
        self.assertEqual(properties, ["vendor.fyt.deadline.audio"])
        self.assertIn("android::base::SetProperty", self.source)
        self.assertIn("while (!android::base::SetProperty", self.source)
        self.assertIn("retry_ms = 100", self.source)
        self.assertIn("retry_ms == 10000", self.source)
        self.assertIn("publishing the fail-safe property immediately", self.source)


class TestIntegration(unittest.TestCase):
    def test_rc_and_policy_contract(self):
        rc = read("rootdir", "etc", "init", "hw", "init.ums512_1h10.rc")
        self.assertIn("service vendor.fyt-deadline /vendor/bin/fyt-deadline", rc)
        service = rc.split("service vendor.fyt-deadline", 1)[1].split("\non ", 1)[0]
        self.assertIn("disabled", service)
        self.assertIn("oneshot", service)
        self.assertIn("on early-init\n", rc)
        self.assertIn("start vendor.fyt-deadline", rc)

        contexts = read("sepolicy", "vendor", "file_contexts")
        self.assertIn("/vendor/bin/fyt-modload", contexts)
        self.assertIn("u:object_r:vendor_modprobe_exec:s0", contexts)
        self.assertIn("/vendor/bin/fyt-deadline", contexts)
        self.assertIn("u:object_r:fyt_deadline_exec:s0", contexts)


if __name__ == "__main__":
    unittest.main()
