#!/usr/bin/env python3
"""patches/apply.py: the tracked series.lock, and apply/verify/record on synthetic git projects
(idempotence, drift, committed series, wrong bytes and rollback).

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m unittest -v tests/test_patches.py
"""

import sys

sys.dont_write_bytecode = True

import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fyt_test_support as s  # noqa: E402

PATCHES = os.path.join(s.ROOT, "patches")
TOOL = os.path.join(PATCHES, "apply.py")


def load_tool():
    spec = importlib.util.spec_from_file_location("fyt_apply_patches", TOOL)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TrackedLockTest(unittest.TestCase):
    def setUp(self):
        self.tool = load_tool()
        self.projects = self.tool.load_lock(os.path.join(PATCHES, "series.lock"), PATCHES)

    def test_lock_covers_every_patch_with_its_bytes(self):
        self.assertEqual([p["path"] for p in self.projects],
                         ["hardware/interfaces", "system/core", "external/minigbm"])
        listed = {(p["path"], patch["file"]) for p in self.projects for patch in p["patches"]}
        on_disk = {(path, name) for path, names in self.tool.discover_projects(PATCHES) for name in names}
        self.assertEqual(listed, on_disk)
        bluetooth = [p for p in self.projects if p["path"] == "hardware/interfaces"][0]["patches"][2]
        self.assertEqual(bluetooth["file"], "0003-bluetooth-audio-frozen-v4.patch")

    def test_lock_inputs_equal_manifest_pins_and_readme_trees(self):
        manifest = ET.parse(os.path.join(s.ROOT, "manifests", "local_manifest.xml")).getroot()
        pins = {p.get("path"): p.get("revision") for p in manifest.findall("project")}
        with open(os.path.join(PATCHES, "README.md"), encoding="utf-8") as source:
            readme = source.read()
        for project in self.projects:
            self.assertEqual(pins[project["path"]], project["inputCommit"], project["path"])
            row = "| `%s` | `%s` | `%s` |" % (project["path"], project["inputTree"], project["resultTree"])
            self.assertIn(row, readme)

    def test_readme_documents_every_patch_including_bluetooth(self):
        with open(os.path.join(PATCHES, "README.md"), encoding="utf-8") as source:
            readme = source.read()
        self.assertIn("Bluetooth-audio provider published as frozen AIDL V4", readme)
        with open(os.path.join(PATCHES, "hardware", "interfaces", "README.md"), encoding="utf-8") as source:
            hidl = source.read()
        self.assertIn("`0003` changes `bluetooth/audio/aidl/default/bluetooth_audio.xml` from version 5 to 4", hidl)
        with open(os.path.join(PATCHES, "hardware", "interfaces", "0003-bluetooth-audio-frozen-v4.patch"),
                  encoding="utf-8") as source:
            patch = source.read()
        self.assertIn("-        <version>5</version>", patch)
        self.assertIn("+        <version>4</version>", patch)

    def test_apply_sh_delegates_to_apply_py(self):
        with open(os.path.join(PATCHES, "apply.sh"), encoding="utf-8") as source:
            script = source.read()
        self.assertIn('exec python3 "$HERE/apply.py" apply --top "$TOP"', script)
        self.assertNotIn("*.patch", script)


class ApplyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="fyt-patch-")
        self.top = os.path.join(self.tmp, "top")
        os.makedirs(os.path.join(self.top, ".repo"))
        self.patches = os.path.join(self.tmp, "patches")
        self.lock = os.path.join(self.patches, "series.lock")
        self.repo = os.path.join(self.top, "external", "foo")
        self.input = s.init_repo(self.repo, {"a.txt": "one\n", "b.txt": "two\n"})
        first = s.make_patch(self.repo, {"a.txt": "one patched\n"})
        s.write(os.path.join(self.patches, "external/foo/0001-a.patch"), first)
        # The second patch is relative to the first one applied, as in a real series.
        s.git(self.repo, "apply", "--index", os.path.join(self.patches, "external/foo/0001-a.patch"))
        s.git(self.repo, "commit", "-q", "-m", "first patch (temporary)")
        second = s.make_patch(self.repo, {"c.txt": "new file\n"})
        s.git(self.repo, "reset", "-q", "--hard", self.input)
        s.write(os.path.join(self.patches, "external/foo/0002-c.patch"), second)
        self.assertEqual(self.tool("record").returncode, 0)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def tool(self, command):
        return s.run_tool(TOOL, command, "--top", self.top, "--lock", self.lock, "--patches-dir", self.patches)

    def index_tree(self):
        return s.git(self.repo, "write-tree")

    def assertFailsWith(self, result, text):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn(text, result.stderr)

    def test_record_writes_input_and_result_trees_without_touching_the_project(self):
        with open(self.lock, encoding="utf-8") as source:
            lock = json.load(source)
        project = lock["projects"][0]
        self.assertEqual(project["path"], "external/foo")
        self.assertEqual(project["inputCommit"], self.input)
        self.assertEqual(project["inputTree"], s.git(self.repo, "rev-parse", "HEAD^{tree}"))
        self.assertNotEqual(project["resultTree"], project["inputTree"])
        self.assertEqual([p["file"] for p in project["patches"]], ["0001-a.patch", "0002-c.patch"])
        self.assertEqual(s.git(self.repo, "status", "--porcelain"), "")

    def test_apply_is_deterministic_and_idempotent(self):
        self.assertFailsWith(self.tool("verify"), "external/foo: unpatched")
        first = self.tool("apply")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("applied external/foo: 2 patch(es)", first.stdout)
        tree = self.index_tree()
        with open(self.lock, encoding="utf-8") as source:
            self.assertEqual(tree, json.load(source)["projects"][0]["resultTree"])
        status = s.git(self.repo, "status", "--porcelain")
        second = self.tool("apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already applied external/foo", second.stdout)
        self.assertEqual(self.index_tree(), tree)
        self.assertEqual(s.git(self.repo, "status", "--porcelain"), status)
        self.assertEqual(self.tool("verify").returncode, 0)

    def test_committed_series_counts_as_applied(self):
        self.assertEqual(self.tool("apply").returncode, 0)
        s.git(self.repo, "commit", "-q", "-m", "fyt patches")
        self.assertEqual(self.tool("verify").returncode, 0)
        result = self.tool("apply")
        self.assertEqual(result.returncode, 0)
        self.assertIn("already applied", result.stdout)
        s.git(self.repo, "commit", "-q", "--allow-empty", "-m", "another")
        self.assertFailsWith(self.tool("verify"), "neither the input nor its patch commit")

    def test_drift_is_refused_without_changes(self):
        s.write(os.path.join(self.repo, "b.txt"), "local edit\n")
        self.assertFailsWith(self.tool("apply"), "working tree differs from the index")
        self.assertEqual(s.git(self.repo, "status", "--porcelain"), "M b.txt")
        s.git(self.repo, "checkout", "-q", "--", "b.txt")
        s.write(os.path.join(self.repo, "stray.txt"), "x\n")
        self.assertFailsWith(self.tool("apply"), "untracked or ignored files: stray.txt")
        os.unlink(os.path.join(self.repo, "stray.txt"))
        s.write(os.path.join(self.repo, "b.txt"), "other base\n")
        s.git(self.repo, "commit", "-q", "-am", "moved")
        self.assertFailsWith(self.tool("apply"), "neither input")

    def test_partly_applied_series_is_drift(self):
        s.git(self.repo, "apply", "--index", os.path.join(self.patches, "external/foo/0001-a.patch"))
        self.assertFailsWith(self.tool("apply"), "neither input")
        self.assertFailsWith(self.tool("verify"), "drifted")

    def test_patch_bytes_and_set_must_match_the_lock(self):
        path = os.path.join(self.patches, "external/foo/0002-c.patch")
        with open(path, "a", encoding="utf-8") as patch:
            patch.write("\n")
        self.assertFailsWith(self.tool("apply"), "0002-c.patch: sha256")
        self.assertEqual(s.git(self.repo, "status", "--porcelain"), "")
        os.unlink(path)
        self.assertFailsWith(self.tool("verify"), "differ from series.lock")

    def test_wrong_result_tree_rolls_the_project_back(self):
        with open(self.lock, encoding="utf-8") as source:
            lock = json.load(source)
        lock["projects"][0]["resultTree"] = "0" * 40
        with open(self.lock, "w", encoding="utf-8") as out:
            json.dump(lock, out)
        self.assertFailsWith(self.tool("apply"), "result tree")
        self.assertEqual(s.git(self.repo, "status", "--porcelain", "--untracked-files=all"), "")
        self.assertEqual(s.git(self.repo, "rev-parse", "HEAD"), self.input)

    def test_malformed_lock_is_refused(self):
        for bad in ({"schemaVersion": 2, "projects": []}, {"schemaVersion": 1},
                    {"schemaVersion": 1, "projects": [{"path": "../x", "inputCommit": "0" * 40,
                                                       "inputTree": "1" * 40, "resultTree": "2" * 40,
                                                       "patches": []}]}):
            with open(self.lock, "w", encoding="utf-8") as out:
                json.dump(bad, out)
            result = self.tool("verify")
            self.assertEqual(result.returncode, 1)
            self.assertTrue(re.search(r"series\.lock", result.stderr), result.stderr)

    def git_state(self):
        """Bytes of the index and the set of loose and packed objects: what a read-only check keeps."""
        git_dir = os.path.join(self.repo, ".git")
        with open(os.path.join(git_dir, "index"), "rb") as source:
            index = source.read()
        objects = sorted(os.path.relpath(os.path.join(root, name), git_dir)
                         for root, _, names in os.walk(os.path.join(git_dir, "objects")) for name in names)
        return index, objects

    def test_verify_and_record_write_neither_index_nor_objects(self):
        # Before: `git write-tree` on the real index stored tree objects and could refresh the index.
        before = self.git_state()
        self.assertFailsWith(self.tool("verify"), "unpatched")
        self.assertEqual(self.tool("record").returncode, 0)
        self.assertEqual(self.git_state(), before)
        self.assertEqual(self.tool("apply").returncode, 0)
        applied = self.git_state()
        self.assertEqual(self.tool("verify").returncode, 0)
        self.assertEqual(self.tool("apply").returncode, 0)
        self.assertEqual(self.git_state(), applied)
        # An index whose tree is in no object yet: the check must not store it.
        s.write(os.path.join(self.repo, "staged.txt"), "staged\n")
        s.git(self.repo, "add", "staged.txt")
        staged = self.git_state()
        self.assertFailsWith(self.tool("verify"), "drifted")
        self.assertFailsWith(self.tool("apply"), "neither input")
        self.assertEqual(self.git_state(), staged)

    def test_skip_worktree_and_assume_unchanged_hide_nothing(self):
        # Before: a hidden edit kept `git diff` quiet and the project counted as patched.
        self.assertEqual(self.tool("apply").returncode, 0)
        for flag in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(flag=flag):
                s.git(self.repo, "update-index", flag, "b.txt")
                s.write(os.path.join(self.repo, "b.txt"), "hidden edit\n")
                self.assertFailsWith(self.tool("verify"), "skip-worktree or assume-unchanged entries: b.txt")
                s.git(self.repo, "update-index", flag.replace("--", "--no-"), "b.txt")
                s.git(self.repo, "checkout", "-q", "--", "b.txt")
        self.assertEqual(self.tool("verify").returncode, 0)

    def test_inherited_git_environment_is_ignored(self):
        # Before: GIT_INDEX_FILE from the caller pointed every check at another index.
        other = os.path.join(self.tmp, "other-index")
        env = dict(os.environ, GIT_INDEX_FILE=other, PYTHONDONTWRITEBYTECODE="1")
        import subprocess
        result = subprocess.run([sys.executable, TOOL, "verify", "--top", self.top, "--lock", self.lock,
                                 "--patches-dir", self.patches], capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 1)
        self.assertIn("external/foo: unpatched", result.stderr)
        self.assertFalse(os.path.exists(other))

    def test_ignored_files_are_drift(self):
        # Before: `ls-files --exclude-standard` let info/exclude or core.excludesFile hide an added file.
        self.assertEqual(self.tool("apply").returncode, 0)
        s.write(os.path.join(self.repo, ".git", "info", "exclude"), "hidden.h\n")
        s.write(os.path.join(self.repo, "hidden.h"), "#define FYT_HIDDEN 1\n")
        self.assertNotIn("hidden.h", s.git(self.repo, "status", "--porcelain", "--untracked-files=all"))
        self.assertFailsWith(self.tool("verify"), "untracked or ignored files: hidden.h")
        os.unlink(os.path.join(self.repo, ".git", "info", "exclude"))
        excludes = s.write(os.path.join(self.tmp, "excludes"), "hidden.h\n")
        config = s.write(os.path.join(self.tmp, "gitconfig"), "[core]\n\texcludesFile = %s\n" % excludes)
        import subprocess
        result = subprocess.run([sys.executable, TOOL, "verify", "--top", self.top, "--lock", self.lock,
                                 "--patches-dir", self.patches], capture_output=True, text=True,
                                env=dict(os.environ, GIT_CONFIG_GLOBAL=config, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("untracked or ignored files: hidden.h", result.stderr)
        os.unlink(os.path.join(self.repo, "hidden.h"))
        self.assertEqual(self.tool("verify").returncode, 0)

    def test_gitignored_files_and_directories_are_drift(self):
        # A tracked .gitignore, an ignored directory and a nested repository all count as drift.
        self.assertEqual(self.tool("apply").returncode, 0)
        clean_status = s.git(self.repo, "status", "--porcelain")
        s.write(os.path.join(self.repo, ".git", "info", "exclude"), "out/\nnested/\n*.log\n")
        for rel, message in (("out/obj.o", "out/obj.o"), ("nested", "nested/"), ("build.log", "build.log")):
            with self.subTest(rel=rel):
                if rel == "nested":
                    s.init_repo(os.path.join(self.repo, "nested"), {"n.txt": "n\n"})
                else:
                    s.write(os.path.join(self.repo, rel), "x\n")
                # git status hides every one of them; the patch check does not.
                self.assertEqual(s.git(self.repo, "status", "--porcelain"), clean_status)
                self.assertFailsWith(self.tool("verify"), "untracked or ignored files: " + message)
                target = os.path.join(self.repo, rel.split("/")[0])
                shutil.rmtree(target) if os.path.isdir(target) else os.unlink(target)
        os.unlink(os.path.join(self.repo, ".git", "info", "exclude"))
        self.assertEqual(self.tool("verify").returncode, 0)

    def test_user_and_project_git_config_cannot_hide_drift(self):
        # Before: core.fileMode=false (project or user config) hid a mode-only change, and the user's
        # global config was read.
        import subprocess
        self.assertEqual(self.tool("apply").returncode, 0)
        os.chmod(os.path.join(self.repo, "b.txt"), 0o755)
        s.git(self.repo, "config", "core.fileMode", "false")
        self.assertEqual(s.git(self.repo, "diff", "--name-only"), "")
        self.assertFailsWith(self.tool("verify"), "working tree differs from the index")
        s.git(self.repo, "config", "--unset", "core.fileMode")
        config = s.write(os.path.join(self.tmp, "gitconfig"), "[core]\n\tfileMode = false\n\tcheckStat = minimal\n"
                         "\ttrustctime = false\n")
        result = subprocess.run([sys.executable, TOOL, "verify", "--top", self.top, "--lock", self.lock,
                                 "--patches-dir", self.patches], capture_output=True, text=True,
                                env=dict(os.environ, GIT_CONFIG_GLOBAL=config, PYTHONDONTWRITEBYTECODE="1"))
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("working tree differs from the index", result.stderr)
        os.chmod(os.path.join(self.repo, "b.txt"), 0o644)
        self.assertEqual(self.tool("verify").returncode, 0)
        tool = load_tool()
        for key in ("core.fileMode=true", "core.checkStat=default", "core.trustctime=true", "core.ignoreStat=false",
                    "core.fsmonitor=false", "core.untrackedCache=false"):
            self.assertIn(key, tool.GIT_FIXED)

    def test_replace_refs_do_not_fake_the_patch_commit(self):
        # Before: a replace ref gave a foreign HEAD the input commit as parent.
        with open(self.lock, encoding="utf-8") as source:
            project = json.load(source)["projects"][0]
        self.assertEqual(self.tool("apply").returncode, 0)
        # HEAD: the result tree on top of an unrelated root commit.
        unrelated = s.git(self.repo, "commit-tree", project["inputTree"], "-m", "unrelated base")
        foreign = s.git(self.repo, "commit-tree", project["resultTree"], "-p", unrelated, "-m", "foreign")
        s.git(self.repo, "reset", "-q", "--soft", foreign)
        self.assertFailsWith(self.tool("verify"), "neither the input nor its patch commit")
        fake = s.git(self.repo, "commit-tree", project["resultTree"], "-p", self.input, "-m", "fake")
        s.git(self.repo, "replace", foreign, fake)
        self.assertEqual(s.git(self.repo, "rev-parse", "HEAD^1"), self.input)
        self.assertFailsWith(self.tool("verify"), "neither the input nor its patch commit")

    def test_apply_needs_a_repo_checkout(self):
        shutil.rmtree(os.path.join(self.top, ".repo"))
        self.assertFailsWith(self.tool("apply"), "not a repo checkout")


if __name__ == "__main__":
    unittest.main()
