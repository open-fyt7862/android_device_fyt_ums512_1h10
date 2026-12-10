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

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def generate(self, device_commit=None, vendor_commit=None, experiments=(), out=None):
        args = ["generate", "--device-repo", self.device,
                "--device-commit", device_commit or self.candidate_commit, "--vendor-repo", self.vendor,
                "--vendor-commit", vendor_commit or self.vendor_commit, "-o", out or self.out]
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
        self.assertEqual(s.run_tool(TOOL, "check", self.out).returncode, 0)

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
                                self.vendor_commit, "--developer", bad, "-o", self.out)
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
                                 self.vendor_commit, "-o", self.out], capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_vendor_stock_build_must_match_the_device_unit(self):
        inputs = json.loads(vendor_inputs())
        inputs["stockBuild"] = "35421"
        commit = self.vendor_commit_with("units/%s/private-inputs.json" % s.UNIT, json.dumps(inputs))
        self.assertFailsWith(self.generate(vendor_commit=commit), "FYT_UNIT_STOCK_BUILD")


class CheckTreeTest(ReleaseCase):
    """check-tree: candidate/release builds use clean checkouts of exactly the pinned commits."""

    def setUp(self):
        super().setUp()
        self.assertEqual(self.generate().returncode, 0)
        self.top = os.path.join(self.tmp, "top")
        s.write(os.path.join(self.top, ".repo", "local_manifests", "fyt-release.xml"), read_text(self.out))
        self.tdev = os.path.join(self.top, "device", "fyt", "ums512_1h10")
        self.tven = os.path.join(self.top, "vendor", "fyt", "ums512_1h10")
        for src, dst, commit in ((self.device, self.tdev, self.candidate_commit),
                                 (self.vendor, self.tven, self.vendor_commit)):
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            s.git(self.tmp, "clone", "-q", "--no-checkout", src, dst)
            s.git(dst, "checkout", "-q", "--detach", commit)

    def check(self, unit=s.UNIT):
        return s.run_tool(TOOL, "check-tree", "--top", self.top, "--unit", unit)

    def test_clean_pinned_checkouts_pass(self):
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(self.candidate_commit, result.stdout)
        # The vendor project's private bytes are ignored files under units/<unit>/proprietary/.
        s.write(os.path.join(self.tven, "units", s.UNIT, "proprietary", "vendor", "etc", "x.ini"), "x\n")
        self.assertEqual(self.check().returncode, 0)

    def test_dirty_device_or_vendor_is_refused(self):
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
        )
        for change, message in cases:
            with self.subTest(message=message):
                change()
                self.assertFailsWith(self.check(), message)
                for repo in (self.tdev, self.tven):
                    s.git(repo, "update-index", "--no-assume-unchanged", "fyt-options.mk", check=False)
                    s.git(repo, "reset", "-q", "--hard")
                    s.git(repo, "clean", "-q", "-fdx", "-e", "units/%s/proprietary" % s.UNIT)
                self.assertEqual(self.check().returncode, 0)

    def test_heads_must_be_the_pinned_commits(self):
        s.git(self.tdev, "checkout", "-q", "--detach", self.developer_commit)
        self.assertFailsWith(self.check(), "device/fyt/ums512_1h10 is at %s" % self.developer_commit)
        s.git(self.tdev, "checkout", "-q", "--detach", self.candidate_commit)
        s.write(os.path.join(self.tven, "NOTES"), "x\n")
        s.git(self.tven, "add", "NOTES")
        s.git(self.tven, "commit", "-q", "-m", "moved")
        self.assertFailsWith(self.check(), "vendor/fyt/ums512_1h10 is at")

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
