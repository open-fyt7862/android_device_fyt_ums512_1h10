#!/usr/bin/env python3
"""tools/release-manifest.py: release manifests pinned to device/vendor/component commits, the
developer/candidate distinction, the PB-1 experiment pairing and the AV-PIN1 snapshot check.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_release_manifest.py
"""

import sys

sys.dont_write_bytecode = True

import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402
from test_make_gates import CANDIDATE_BUILD_MK  # noqa: E402

TOOL = os.path.join(s.ROOT, "tools", "release-manifest.py")
DEVELOPER = os.path.join(s.ROOT, "manifests", "local_manifest.xml")
EXPERIMENT = "manifests/experiments/pb1-mesa-panfrost.xml"


def vendor_inputs(unset=()):
    files = {rel: {"requiredWhen": when, "sha256": "UNSET" if rel in unset else s.sha256_bytes(rel.encode())}
             for rel, when in s.STOCK_FILES.items()}
    return json.dumps({"schemaVersion": 1, "unit": s.UNIT, "stockBuild": "35420", "files": files}, indent=1) + "\n"
SHA = re.compile(r"^[0-9a-f]{40}$")
COMPONENT_KEYS = {"vendor/librehu/fytmcud": "fytmcud.commit", "vendor/librehu/reversecam": "reversecam.commit",
                  "vendor/librehu/agdspd": "agdspd.commit", "vendor/librehu/fyt-audio-hal": "fyt-audio-hal.commit",
                  "vendor/librehu/fyt-bluetooth-hal": "fyt-bluetooth-hal.commit"}


def developer_component_pins():
    """The parent pin rows that agree with the developer manifest's component revisions."""
    projects = {p.get("path"): p.get("revision") for p in ET.parse(DEVELOPER).getroot().findall("project")}
    return {key: projects[path] for path, key in COMPONENT_KEYS.items()}


def read_text(path):
    with open(path, encoding="utf-8") as source:
        return source.read()


class ReleaseCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-release-")
        self.device = s.copy_device(os.path.join(self.tmp, "device"), order=None)
        s.git(self.device, "init", "-q")
        s.git(self.device, "add", "-A")
        s.git(self.device, "commit", "-q", "-m", "developer")
        self.developer_commit = s.git(self.device, "rev-parse", "HEAD")
        s.write(os.path.join(self.device, "fyt-build.mk"), CANDIDATE_BUILD_MK.format(kind="candidate"))
        s.git(self.device, "commit", "-q", "-am", "candidate")
        self.candidate_commit = s.git(self.device, "rev-parse", "HEAD")
        self.vendor = os.path.join(self.tmp, "vendor")
        self.vendor_commit = s.init_repo(self.vendor, {
            "verify-files.py": "# verifier\n",
            "verifier-contract.json": json.dumps(s.VENDOR_CONTRACT, indent=2) + "\n",
            "units/%s/private-inputs.json" % s.UNIT: vendor_inputs()})
        self.out = os.path.join(self.tmp, "release.xml")
        self.pins = s.write(os.path.join(self.tmp, "pins.md"), s.pins_md(developer_component_pins()))

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def generate(self, device_commit=None, vendor_commit=None, experiments=(), out=None):
        args = ["generate", "--device-repo", self.device,
                "--device-commit", device_commit or self.candidate_commit, "--vendor-repo", self.vendor,
                "--vendor-commit", vendor_commit or self.vendor_commit, "--kernel-pins", self.pins,
                "-o", out or self.out]
        for experiment in experiments:
            args += ["--experiment", experiment]
        return s.run_tool(TOOL, *args)

    def assertFailsWith(self, result, text):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)

    def projects(self, path):
        return {p.get("path"): p for p in ET.parse(path).getroot().findall("project")}


class ReleaseManifestTest(ReleaseCase):
    def test_release_pins_device_vendor_and_every_component(self):
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        projects = self.projects(self.out)
        self.assertEqual(projects["device/fyt/ums512_1h10"].get("revision"), self.candidate_commit)
        self.assertEqual(projects["vendor/fyt/ums512_1h10"].get("revision"), self.vendor_commit)
        self.assertEqual(projects["device/fyt/ums512_1h10"].get("upstream"), "lineage-22.2")
        for path, project in projects.items():
            self.assertRegex(project.get("revision"), SHA, path)
        developer = self.projects(DEVELOPER)
        for path in developer:
            if path not in ("device/fyt/ums512_1h10", "vendor/fyt/ums512_1h10"):
                self.assertEqual(projects[path].get("revision"), developer[path].get("revision"), path)
        self.assertNotIn("external/mesa3d-panfrost", projects)
        with open(self.out, encoding="utf-8") as source:
            text = source.read()
        self.assertIn("05181905a9103bc867995b7fe95cac624ce7ec11", text)
        self.assertIn("FYT_BUILD_KIND candidate, unit %s" % s.UNIT, text)
        self.assertIn("\n    kernel-stage kernel-head %s modules-head %s driver-commit %s\n"
                      % (s.KERNEL_HEAD, s.MODULES_HEAD, s.DRIVER_COMMIT), text)
        self.assertIn("references/pins.md sha256 %s" % s.sha256(self.pins), text)
        self.assertEqual(s.run_tool(TOOL, "check", self.out).returncode, 0)

    def test_release_binds_the_parent_pins(self):
        # Before: the release named no kernel, modules or driver commit and took any component pin.
        components = developer_component_pins()
        for text, message in (
                (s.pins_md(components, driver="UNSET"), "fyt-kernel-drivers.commit is 'UNSET'"),
                (s.pins_md(components, kernel_head="abc"), "fyt6315-kernel-head is 'abc'"),
                (s.pins_md(dict(components, **{"reversecam.commit": "c" * 40})),
                 "pins vendor/librehu/reversecam at %s" % components["reversecam.commit"]),
                (s.pins_md({k: v for k, v in components.items() if k != "agdspd.commit"}), "agdspd.commit is 'absent'"),
                (s.pins_md(components, extra="| `fytmcud.commit` | `%s` |\n" % ("d" * 40)), "fytmcud.commit appears twice"),
                (s.pins_md(components).replace("<!-- k515-pins:end -->", ""), "needs exactly one")):
            with self.subTest(message=message):
                s.write(self.pins, text)
                self.assertFailsWith(self.generate(), message)
                self.assertFalse(os.path.exists(self.out))

    def test_patched_projects_are_pinned_at_their_lock_input(self):
        path = os.path.join(self.device, "manifests", "local_manifest.xml")
        text = read_text(path).replace('revision="bcb8623207cf6e7a51876a891d8b7ad3d04fd8c2"', 'revision="%s"' % ("e" * 40))
        s.write(path, text)
        s.git(self.device, "commit", "-q", "-am", "moved system/core")
        self.assertFailsWith(self.generate(device_commit=s.git(self.device, "rev-parse", "HEAD")),
                             "series.lock of device")

    def test_check_needs_one_kernel_record(self):
        self.assertEqual(self.generate().returncode, 0)
        text = read_text(self.out)
        record = re.search(r"\n    kernel-stage .*\n", text).group(0)
        for bad in (text.replace(record, "\n"), text.replace(record, record + record[1:]),
                    text.replace("</manifest>", "<!--%s-->\n</manifest>" % record).replace(record, "\n", 1)):
            s.write(self.out, bad)
            self.assertFailsWith(s.run_tool(TOOL, "check", self.out), "kernel-stage kernel-head")

    def test_output_is_deterministic(self):
        second = os.path.join(self.tmp, "again.xml")
        self.assertEqual(self.generate().returncode, 0)
        self.assertEqual(self.generate(out=second).returncode, 0)
        with open(self.out, "rb") as a, open(second, "rb") as b:
            self.assertEqual(a.read(), b.read())

    def test_developer_commit_and_unknown_commits_are_refused(self):
        self.assertFailsWith(self.generate(device_commit=self.developer_commit),
                             "needs a candidate or release commit")
        self.assertFailsWith(self.generate(device_commit="lineage-22.2"), "40 lowercase hex")
        self.assertFailsWith(self.generate(vendor_commit="f" * 40), "is not in")
        self.assertFalse(os.path.exists(self.out))

    def test_vendor_commit_needs_the_unit_inputs(self):
        os.unlink(os.path.join(self.vendor, "units", s.UNIT, "private-inputs.json"))
        s.git(self.vendor, "commit", "-q", "-am", "drop")
        self.assertFailsWith(self.generate(vendor_commit=s.git(self.vendor, "rev-parse", "HEAD")),
                             "private-inputs.json")

    def test_pb1_experiment_must_match_the_device_commit(self):
        self.assertFailsWith(self.generate(experiments=[EXPERIMENT]), "FYT_PB1_MESA := aosp")
        product = os.path.join(self.device, "lineage_ums512_1h10.mk")
        with open(product, encoding="utf-8") as source:
            text = source.read()
        s.write(product, text.replace("FYT_PB1_MESA := aosp", "FYT_PB1_MESA := panfrost"))
        s.write(os.path.join(self.device, "fyt-build.mk"), CANDIDATE_BUILD_MK.format(kind="candidate").replace(
            "GATE_FYT_PB1_MESA := aosp", "GATE_FYT_PB1_MESA := panfrost"))
        s.git(self.device, "commit", "-q", "-am", "pb1")
        commit = s.git(self.device, "rev-parse", "HEAD")
        self.assertFailsWith(self.generate(device_commit=commit), "pb1-mesa-panfrost.xml must be merged")
        result = self.generate(device_commit=commit, experiments=[EXPERIMENT])
        self.assertEqual(result.returncode, 0, result.stderr)
        mesa = self.projects(self.out)["external/mesa3d-panfrost"]
        self.assertEqual(mesa.get("revision"), "65315b54f0d58875e756846ba6a3fca8816b77b0")

    def test_record_and_product_must_agree(self):
        s.write(os.path.join(self.device, "fyt-build.mk"), CANDIDATE_BUILD_MK.format(kind="candidate").replace(
            "GATE_FYT_PB1_MESA := aosp", "GATE_FYT_PB1_MESA := panfrost"))
        s.git(self.device, "commit", "-q", "-am", "mismatch")
        self.assertFailsWith(self.generate(device_commit=s.git(self.device, "rev-parse", "HEAD")),
                             "records FYT_PB1_MESA")

    def test_check_refuses_branch_revisions(self):
        self.assertFailsWith(s.run_tool(TOOL, "check", DEVELOPER), "revision 'lineage-22.2' is not a full commit")

    def test_snapshot_must_pin_everything_and_match(self):
        self.assertEqual(self.generate().returncode, 0)
        projects = self.projects(self.out)
        snapshot = os.path.join(self.tmp, "snapshot.xml")
        rows = "".join('  <project path="%s" name="n%d" revision="%s" />\n' % (path, i, p.get("revision"))
                       for i, (path, p) in enumerate(sorted(projects.items())))
        s.write(snapshot, "<manifest>\n%s  <project path=\"build/make\" name=\"b\" revision=\"%s\" />\n</manifest>\n"
                % (rows, "a" * 40))
        ok = s.run_tool(TOOL, "check-snapshot", "--release", self.out, "--snapshot", snapshot)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        s.write(snapshot, "<manifest>\n%s  <project path=\"build/make\" name=\"b\" revision=\"lineage-22.2\" />\n"
                "</manifest>\n" % rows)
        self.assertFailsWith(s.run_tool(TOOL, "check-snapshot", "--release", self.out, "--snapshot", snapshot),
                             "build/make revision")
        s.write(snapshot, "<manifest>\n%s</manifest>\n" % rows.replace(self.vendor_commit, "b" * 40))
        self.assertFailsWith(s.run_tool(TOOL, "check-snapshot", "--release", self.out, "--snapshot", snapshot),
                             "vendor/fyt/ums512_1h10 is")


class PinnedInputsTest(ReleaseCase):
    """Inputs come only from the pinned commits. Each case passed before the second-pass fixes."""

    def vendor_commit_with(self, rel, text):
        s.write(os.path.join(self.vendor, rel), text)
        s.git(self.vendor, "add", "-A")
        s.git(self.vendor, "commit", "-q", "-m", "change " + rel)
        return s.git(self.vendor, "rev-parse", "HEAD")

    def test_working_tree_manifest_edits_are_ignored(self):
        # Before: --developer and --experiment were read from the working tree.
        path = os.path.join(self.device, "manifests", "local_manifest.xml")
        with open(path, encoding="utf-8") as source:
            text = source.read()
        s.write(path, text.replace("</manifest>", '  <project path="evil" name="evil" remote="github" '
                                                  'revision="%s" />\n</manifest>' % ("e" * 40)))
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("evil", self.projects(self.out))

    def test_manifest_paths_must_be_inside_the_commit(self):
        for bad in (DEVELOPER, "../x.xml", "manifests/../fyt-build.mk"):
            result = s.run_tool(TOOL, "generate", "--device-repo", self.device, "--device-commit",
                                self.candidate_commit, "--vendor-repo", self.vendor, "--vendor-commit",
                                self.vendor_commit, "--kernel-pins", self.pins, "--developer", bad, "-o", self.out)
            self.assertFailsWith(result, "must be a path inside the device commit")
        self.assertFailsWith(self.generate(experiments=["manifests/local_manifest.xml"]), "under manifests/experiments/")
        self.assertFailsWith(self.generate(experiments=["manifests/experiments/none.xml"]), "has no")

    def test_vendor_commit_needs_the_verifier_contract(self):
        os.unlink(os.path.join(self.vendor, "verifier-contract.json"))
        s.git(self.vendor, "commit", "-q", "-am", "drop contract")
        self.assertFailsWith(self.generate(vendor_commit=s.git(self.vendor, "rev-parse", "HEAD")),
                             "verifier-contract.json")
        bad = dict(s.VENDOR_CONTRACT, unset="NONE")
        commit = self.vendor_commit_with("verifier-contract.json", json.dumps(bad))
        self.assertFailsWith(self.generate(vendor_commit=commit), "this device tree calls the verifier as")

    def test_unset_required_inputs_are_refused(self):
        # Before: an UNSET-only vendor commit (the current lineage-22.2 tip) made a release manifest.
        commit = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT,
                                         vendor_inputs(unset=("vendor/etc/bluetooth/bt_configure_rf.ini",)))
        self.assertFailsWith(self.generate(vendor_commit=commit),
                             "required private inputs still UNSET: vendor/etc/bluetooth/bt_configure_rf.ini")
        self.assertFalse(os.path.exists(self.out))

    def test_device_stock_files_must_be_vendor_records(self):
        inputs = json.loads(vendor_inputs())
        del inputs["files"]["vendor/etc/wifi_board_config_aa.ini"]
        commit = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT, json.dumps(inputs))
        self.assertFailsWith(self.generate(vendor_commit=commit),
                             "vendor/etc/wifi_board_config_aa.ini is installed but not listed")
        inputs = json.loads(vendor_inputs())
        inputs["files"]["vendor/etc/bluetooth/bt_configure_rf.ini"]["requiredWhen"] = "never"
        contract = dict(s.VENDOR_CONTRACT, requiredWhen=dict(s.VENDOR_CONTRACT["requiredWhen"],
                        never={"bluetoothPathA": False, "bluetoothPathB": False}))
        self.vendor_commit_with("verifier-contract.json", json.dumps(contract))
        commit = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT, json.dumps(inputs))
        self.assertFailsWith(self.generate(vendor_commit=commit), "is not required on Bluetooth path A")

    def test_release_logic_is_bound_to_the_device_commit(self):
        # Before: any copy of the tool could write a release for any commit.
        result = self.generate()
        self.assertEqual(result.returncode, 0, result.stderr)
        with open(self.out, encoding="utf-8") as source:
            text = source.read()
        for name in ("release-manifest.py", "check-stock-files.py"):
            self.assertIn("%s sha256 %s" % (name, s.sha256(os.path.join(s.ROOT, "tools", name))), text)
        for name in ("release-manifest.py", "check-stock-files.py"):
            with self.subTest(name=name):
                with open(os.path.join(self.device, "tools", name), "a", encoding="utf-8") as tool:
                    tool.write("# older logic\n")
                s.git(self.device, "commit", "-q", "-am", "tool change " + name)
                self.assertFailsWith(self.generate(device_commit=s.git(self.device, "rev-parse", "HEAD")),
                                     "is not tools/%s of device commit" % name)
                s.git(self.device, "reset", "-q", "--hard", self.candidate_commit)

    def test_replace_refs_cannot_stand_in_for_a_pinned_commit(self):
        # Before: `git replace <developer> <candidate>` made a developer commit read as a candidate.
        s.git(self.device, "replace", self.developer_commit, self.candidate_commit)
        self.assertFailsWith(self.generate(device_commit=self.developer_commit), "needs a candidate or release commit")
        unset = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT,
                                        vendor_inputs(unset=("vendor/etc/wifi_board_config.ini",)))
        s.git(self.vendor, "replace", unset, self.vendor_commit)
        self.assertFailsWith(self.generate(vendor_commit=unset), "still UNSET")

    def test_caller_git_environment_is_ignored(self):
        import subprocess
        env = dict(os.environ, GIT_DIR=os.path.join(self.vendor, ".git"), PYTHONDONTWRITEBYTECODE="1",
                   GIT_CONFIG_PARAMETERS="'core.attributesfile'='/nonexistent'")
        result = subprocess.run([sys.executable, TOOL, "generate", "--device-repo", self.device, "--device-commit",
                                 self.candidate_commit, "--vendor-repo", self.vendor, "--vendor-commit",
                                 self.vendor_commit, "--kernel-pins", self.pins, "-o", self.out],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vendor_stock_build_must_match_the_device_unit(self):
        inputs = json.loads(vendor_inputs())
        inputs["stockBuild"] = "35421"
        commit = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT, json.dumps(inputs))
        self.assertFailsWith(self.generate(vendor_commit=commit), "FYT_UNIT_STOCK_BUILD")


class CheckTreeTest(unittest.TestCase):
    """check-tree: candidate/release builds use clean checkouts of exactly the pinned commits of every
    project of the release manifest, and a kernel stage with the recorded commits."""

    DEV = os.path.join("device", "fyt", "ums512_1h10")
    VEN = os.path.join("vendor", "fyt", "ums512_1h10")

    @classmethod
    def setUpClass(cls):
        cls.base = tempfile.mkdtemp(prefix="fyt-check-tree-")
        cls.pristine = os.path.join(cls.base, "pristine")
        s.build_android_tree(cls.pristine)
        s.write(os.path.join(cls.pristine, cls.DEV, "fyt-build.mk"), CANDIDATE_BUILD_MK.format(kind="candidate"))
        cls.pins = s.commit_sources(cls.pristine, "candidate")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.base, ignore_errors=True)

    def setUp(self):
        self.top = tempfile.mkdtemp(prefix="t-", dir=self.base)
        os.rmdir(self.top)
        shutil.copytree(self.pristine, self.top, symlinks=True)
        self.tdev = os.path.join(self.top, self.DEV)
        self.tven = os.path.join(self.top, self.VEN)
        self.tool = os.path.join(self.tdev, "tools", "release-manifest.py")
        self.manifest = os.path.join(self.top, ".repo", "local_manifests", "fyt-release.xml")

    def check(self, unit=s.UNIT, env=None):
        import subprocess
        return subprocess.run([sys.executable, self.tool, "check-tree", "--top", self.top, "--unit", unit],
                              capture_output=True, text=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1",
                                                                       **(env or {})))

    def assertFailsWith(self, result, text):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)

    def restore(self):
        for rel in (self.DEV, self.VEN) + s.COMPONENT_PATHS:
            repo = os.path.join(self.top, rel)
            s.git(repo, "update-index", "--no-assume-unchanged", "fyt-options.mk", check=False)
            s.git(repo, "reset", "-q", "--hard", self.pins[rel])
            s.git(repo, "clean", "-q", "-fdx", "-e", "units/%s/proprietary" % s.UNIT)
        self.assertEqual(self.check().returncode, 0, self.check().stderr)

    def test_clean_pinned_checkouts_pass(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("ok: 10 project(s) clean", result.stdout)
        self.assertIn("(3 patched)", result.stdout)
        # The vendor project's private bytes are ignored files under units/<unit>/proprietary/.
        s.write(os.path.join(self.tven, "units", s.UNIT, "proprietary", "vendor", "etc", "x.ini"), "x\n")
        self.assertEqual(self.check().returncode, 0)

    def test_dirty_device_vendor_or_component_is_refused(self):
        reversecam = os.path.join(self.top, "vendor", "librehu", "reversecam")
        cases = (
            (lambda: s.write(os.path.join(self.tdev, "fyt-options.mk"), "# edited\n"), "working tree differs"),
            (lambda: (s.write(os.path.join(self.tdev, "fyt-options.mk"), "# edited\n"),
                      s.git(self.tdev, "add", "fyt-options.mk")), "index differs from HEAD"),
            (lambda: s.write(os.path.join(self.tdev, "fyt-config.local.mk"), "FYT_UNIT := x\n"),
             "untracked or ignored files: fyt-config.local.mk"),
            (lambda: s.write(os.path.join(self.tdev, "tools", "__pycache__", "a.pyc"), "x"),
             "untracked or ignored files: tools/__pycache__/a.pyc"),
            (lambda: s.write(os.path.join(self.tven, "verify-files.py"), "# other\n"), "working tree differs"),
            (lambda: s.write(os.path.join(self.tven, "units", "other", "proprietary", "x"), "x"),
             "untracked or ignored files: units/other/proprietary/x"),
            (lambda: s.git(self.tdev, "update-index", "--assume-unchanged", "fyt-options.mk"), "assume-unchanged"),
            # Components: before, only device and vendor were checked.
            (lambda: s.write(os.path.join(reversecam, "android", "reversecam-adapters.mk"), "# edited\n"),
             "vendor/librehu/reversecam is not a clean checkout"),
            (lambda: s.write(os.path.join(reversecam, "android", "sepolicy", "vendor", "extra.te"), "allow x y;\n"),
             "untracked or ignored files: android/sepolicy/vendor/extra.te"),
            (lambda: (s.write(os.path.join(self.top, "vendor", "librehu", "agdspd", ".gitignore"), "*.o\n"),
                      s.git(os.path.join(self.top, "vendor", "librehu", "agdspd"), "add", ".gitignore"),
                      s.git(os.path.join(self.top, "vendor", "librehu", "agdspd"), "commit", "-q", "-m", "ignore"),
                      s.write(os.path.join(self.top, "vendor", "librehu", "agdspd", "x.o"), "x")),
             "vendor/librehu/agdspd is not a clean checkout of"),
        )
        for change, message in cases:
            with self.subTest(message=message):
                change()
                self.assertFailsWith(self.check(), message)
                self.restore()

    def test_patched_projects_must_be_at_their_result_tree(self):
        core = os.path.join(self.top, "system", "core")
        s.write(os.path.join(core, "init", "reboot_utils.cpp"), "target = \"fastboot\";\n")
        self.assertFailsWith(self.check(), "system/core is not a clean patched checkout")
        s.git(core, "checkout", "-q", "--", "init/reboot_utils.cpp")
        s.write(os.path.join(core, "build.o"), "x")
        self.assertFailsWith(self.check(), "untracked or ignored files: build.o")
        os.unlink(os.path.join(core, "build.o"))
        self.assertEqual(self.check().returncode, 0)
        s.git(core, "reset", "-q", "--hard", "HEAD")
        self.assertFailsWith(self.check(), "system/core is not a clean patched checkout of")
        self.assertIn("unpatched", self.check().stderr)

    def test_heads_must_be_the_pinned_commits(self):
        s.write(os.path.join(self.tdev, "README.md"), "moved\n")
        s.git(self.tdev, "commit", "-q", "-am", "moved")
        self.assertFailsWith(self.check(), "device/fyt/ums512_1h10 is at")
        self.restore()
        fytmcud = os.path.join(self.top, "vendor", "librehu", "fytmcud")
        s.git(fytmcud, "commit", "-q", "--allow-empty", "-m", "moved")
        self.assertFailsWith(self.check(), "vendor/librehu/fytmcud is at")

    def test_every_patched_project_must_be_pinned_at_its_lock_input(self):
        text = read_text(self.manifest)
        core = self.pins["system/core"]
        s.write(self.manifest, text.replace(core, "f" * 40))
        self.assertFailsWith(self.check(), "pins system/core at %s; patches/series.lock applies to %s" % ("f" * 40, core))
        s.write(self.manifest, "\n".join(line for line in text.split("\n") if 'path="system/core"' not in line))
        self.assertFailsWith(self.check(), "patched project system/core (patches/series.lock) is not pinned")

    def test_kernel_stage_must_carry_the_recorded_commits(self):
        # Before: any passing kernel build could be staged into a release tree.
        text = read_text(self.manifest)
        for name, value in (("driver-commit", s.DRIVER_COMMIT), ("kernel-head", s.KERNEL_HEAD),
                            ("modules-head", s.MODULES_HEAD)):
            with self.subTest(name=name):
                s.write(self.manifest, text.replace("%s %s" % (name, value), "%s %s" % (name, "a" * 40)))
                self.assertFailsWith(self.check(), "kernel stage %s %s, %s records %s"
                                     % (name, value, self.manifest, "a" * 40))
        s.write(self.manifest, text)
        stage_manifest = os.path.join(self.top, "device", "fyt", "ums512_1h10-kernel", "fyt-kernel-stage.sha256")
        os.unlink(stage_manifest)
        self.assertFailsWith(self.check(), "fyt-kernel-stage.sha256")
        s.write(self.manifest, "\n".join(line for line in text.split("\n") if "kernel-stage" not in line))
        self.assertFailsWith(self.check(), "needs exactly one 'kernel-stage")

    def test_git_config_cannot_hide_drift(self):
        # Before: core.fileMode=false in the project or user config hid a mode-only change.
        options = os.path.join(self.tdev, "fyt-options.mk")
        os.chmod(options, 0o755)
        s.git(self.tdev, "config", "core.fileMode", "false")
        self.assertEqual(s.git(self.tdev, "status", "--porcelain"), "")
        self.assertFailsWith(self.check(), "working tree differs from the index")
        s.git(self.tdev, "config", "--unset", "core.fileMode")
        config = s.write(os.path.join(self.base, "user-gitconfig"), "[core]\n\tfileMode = false\n")
        self.assertFailsWith(self.check(env={"GIT_CONFIG_GLOBAL": config}), "working tree differs from the index")
        os.chmod(options, 0o644)
        self.assertEqual(self.check(env={"GIT_CONFIG_GLOBAL": config}).returncode, 0)

    def test_running_tool_must_be_the_device_commits_own(self):
        copy = os.path.join(self.top, "elsewhere", "release-manifest.py")
        with open(self.tool, encoding="utf-8") as source:
            s.write(copy, source.read() + "# other logic\n")
        shutil.copyfile(os.path.join(self.tdev, "tools", "check-stock-files.py"),
                        os.path.join(self.top, "elsewhere", "check-stock-files.py"))
        self.assertFailsWith(s.run_tool(copy, "check-tree", "--top", self.top, "--unit", s.UNIT),
                             "is not tools/release-manifest.py of device commit")

    def test_exactly_one_release_manifest_and_matching_unit(self):
        self.assertFailsWith(self.check(unit="other-unit"), "the build selected other-unit")
        self.assertFailsWith(self.check(unit="../x"), "is not a unit name")
        local = os.path.join(self.top, ".repo", "local_manifests")
        s.write(os.path.join(local, "extra.xml"), "<manifest/>\n")
        self.assertFailsWith(self.check(), "exactly one release manifest")
        shutil.rmtree(local)
        self.assertFailsWith(self.check(), "local_manifests: missing")
        s.write(os.path.join(local, "dev.xml"), read_text(DEVELOPER))
        self.assertFailsWith(self.check(), "is not a full commit")


if __name__ == "__main__":
    unittest.main()
