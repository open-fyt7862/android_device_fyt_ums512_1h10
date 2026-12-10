#!/usr/bin/env python3
"""Apply, verify or record the pin-specific Android source patches.

Every patched project is described in patches/series.lock (JSON, schemaVersion 1):

  path          project path in the Android tree; its patches are patches/<path>/*.patch
  inputCommit   the only commit the series applies to
  inputTree     inputCommit's tree
  resultTree    the tree after the whole series (git write-tree of the patched index)
  patches       the series in application order, each {"file", "sha256"} (the diff hashes)

A project is in exactly one of three states, decided from its index tree, its working tree and HEAD.
The index tree is computed read-only: the entries of `git ls-files --stage` are loaded into a
temporary index whose objects go to a temporary object directory (the project's objects are an
alternate), and `git write-tree` runs there. The project's index, object database and working tree
are never written by verify, record or the state check of apply. An index entry marked skip-worktree
or assume-unchanged hides working-tree changes from `git diff`, so it is drift. git runs without
replace objects (refs/replace, GIT_REPLACE_REF_BASE), without fsmonitor or the untracked cache, without
the system and global (user) git config and attributes, with every setting that decides what counts as
changed fixed on its command line (GIT_FIXED: file mode, full stat data, no line-ending rewriting,
submodules never ignored), and without the caller's GIT_DIR, index, object-directory, namespace or
config-injection variables.

  unpatched  HEAD == inputCommit, index tree == inputTree, working tree == index, nothing untracked
             or ignored (`git ls-files --others` without exclude rules: .gitignore, info/exclude and
             core.excludesFile cannot hide a file, and an ignored file is drift like any other)
  patched    index tree == resultTree, working tree == index, nothing untracked or ignored, and HEAD is either
             inputCommit (staged by `apply`) or a commit whose parent is inputCommit and whose tree is
             resultTree (the developer committed the staged series)
  drifted    anything else

Subcommands:
  apply  --top TOP   unpatched -> apply the series with `git apply --index` and check the result tree;
                     patched -> nothing to do. Any drift, wrong patch bytes or wrong result fails before
                     a project is touched, or restores that project to HEAD. Running it twice is a no-op.
  verify --top TOP   exit 0 only when every project is patched. BoardConfig.mk runs this.
  record --top TOP   write series.lock from the projects at their current HEAD (which must be clean
                     and unpatched). The projects are not modified.

Options: --lock FILE (default patches/series.lock next to this script), --patches-dir DIR (default
this directory). Exit status: 0 success, 1 state or rule failure, 2 usage error.
Python stdlib and git only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SCHEMA_VERSION = 1
SHA1_RE = re.compile(r"[0-9a-f]{40}")
SHA256_RE = re.compile(r"[0-9a-f]{64}")
SEGMENT_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
PATCH_RE = re.compile(r"[0-9]{4}-[A-Za-z0-9._-]+\.patch")
TOP_KEYS = {"schemaVersion", "projects"}
PROJECT_KEYS = {"path", "inputCommit", "inputTree", "resultTree", "patches"}
PATCH_KEYS = {"file", "sha256"}
# Fixed git behaviour: no optional index refresh, no user whitespace policy, no pager.
GIT_ENV = {"GIT_OPTIONAL_LOCKS": "0", "GIT_PAGER": "cat", "LC_ALL": "C"}


class Failure(Exception):
    pass


# Caller variables that would make git read another repository, index or object store, rewrite objects
# (replace refs, grafts) or inject configuration.
GIT_SCRUBBED = ("GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_DIR",
                "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE",
                "GIT_SHALLOW_FILE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CEILING_DIRECTORIES",
                "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_EXTERNAL_DIFF", "GIT_DIFF_OPTS", "GIT_CONFIG_SYSTEM",
                "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_ATTR_NOSYSTEM", "GIT_ATTR_SOURCE",
                "GIT_NO_LAZY_FETCH", "GIT_QUARANTINE_PATH", "GIT_PREFIX", "GIT_IMPLICIT_WORK_TREE")
# Settings that decide what git reports as changed, fixed on the command line (which wins over every
# config file, the project's own included). No fsmonitor: a stale monitor answer would hide working-tree
# changes from `git diff`. No untracked cache: a stale cache could hide an untracked file. Stat data
# trusted in full: core.checkStat=minimal, core.trustctime=false, core.ignoreStat or core.fileMode=false
# would hide edits or mode-only drift. No line-ending or attribute rewriting; submodules never ignored.
GIT_FIXED = ("-c", "core.autocrlf=false", "-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false",
             "-c", "core.attributesFile=" + os.devnull, "-c", "core.fileMode=true", "-c", "core.checkStat=default",
             "-c", "core.trustctime=true", "-c", "core.ignoreStat=false", "-c", "diff.ignoreSubmodules=none")


def git(repo, *args, env=None, check=True, stdin=None):
    full_env = dict(os.environ, **GIT_ENV)
    for name in list(full_env):
        if name in GIT_SCRUBBED or name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            full_env.pop(name)
    # No replace objects, and no system or global (user) git config or attributes: only the project's
    # own config is read, and GIT_FIXED overrides what matters in it.
    full_env.update(GIT_NO_REPLACE_OBJECTS="1", GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                    GIT_ATTR_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    if env:
        full_env.update(env)
    result = subprocess.run(["git", "--no-replace-objects", "-C", repo, *GIT_FIXED, *args],
                            capture_output=True, text=True, env=full_env, input=stdin)
    if check and result.returncode:
        raise Failure("%s: git %s: %s" % (repo, " ".join(args), (result.stderr or result.stdout).strip()))
    return result


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_relative(path, what):
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        raise Failure("%s: unsafe path %r" % (what, path))
    for segment in path.split("/"):
        if not SEGMENT_RE.fullmatch(segment) or segment in (".", ".."):
            raise Failure("%s: unsafe path %r" % (what, path))
    return path


def reject_duplicates(pairs):
    out = {}
    for key, value in pairs:
        if key in out:
            raise Failure("series.lock: duplicate key %r" % key)
        out[key] = value
    return out


def load_lock(lock_path, patches_dir):
    try:
        with open(lock_path, encoding="utf-8") as source:
            lock = json.load(source, object_pairs_hook=reject_duplicates)
    except OSError as error:
        raise Failure("%s: %s" % (lock_path, error.strerror))
    except ValueError as error:
        raise Failure("%s: invalid JSON: %s" % (lock_path, error))
    if not isinstance(lock, dict) or set(lock) != TOP_KEYS:
        raise Failure("series.lock: keys must be exactly %s" % sorted(TOP_KEYS))
    if type(lock["schemaVersion"]) is not int or lock["schemaVersion"] != SCHEMA_VERSION:
        raise Failure("series.lock: schemaVersion must be %d" % SCHEMA_VERSION)
    projects = lock["projects"]
    if not isinstance(projects, list) or not projects:
        raise Failure("series.lock: projects must be a non-empty list")
    seen = set()
    for project in projects:
        if not isinstance(project, dict) or set(project) != PROJECT_KEYS:
            raise Failure("series.lock: project keys must be exactly %s" % sorted(PROJECT_KEYS))
        path = safe_relative(project["path"], "series.lock")
        if path in seen:
            raise Failure("series.lock: %s listed twice" % path)
        seen.add(path)
        for key in ("inputCommit", "inputTree", "resultTree"):
            if not isinstance(project[key], str) or not SHA1_RE.fullmatch(project[key]):
                raise Failure("series.lock: %s: %s must be 40 lowercase hex digits" % (path, key))
        if project["inputTree"] == project["resultTree"]:
            raise Failure("series.lock: %s: the series does not change the tree" % path)
        patches = project["patches"]
        if not isinstance(patches, list) or not patches:
            raise Failure("series.lock: %s: patches must be a non-empty list" % path)
        names = []
        for patch in patches:
            if not isinstance(patch, dict) or set(patch) != PATCH_KEYS:
                raise Failure("series.lock: %s: patch keys must be exactly %s" % (path, sorted(PATCH_KEYS)))
            if not isinstance(patch["file"], str) or not PATCH_RE.fullmatch(patch["file"]):
                raise Failure("series.lock: %s: bad patch file name %r" % (path, patch["file"]))
            if not isinstance(patch["sha256"], str) or not SHA256_RE.fullmatch(patch["sha256"]):
                raise Failure("series.lock: %s: %s: sha256 must be 64 lowercase hex digits"
                              % (path, patch["file"]))
            names.append(patch["file"])
        if names != sorted(set(names)):
            raise Failure("series.lock: %s: patches must be unique and in lexical order" % path)
        check_patch_files(patches_dir, project)
    return projects


def check_patch_files(patches_dir, project):
    """The directory holds exactly the listed patches, each with its recorded bytes."""
    directory = os.path.join(patches_dir, project["path"])
    try:
        present = sorted(name for name in os.listdir(directory) if name.endswith(".patch"))
    except OSError:
        raise Failure("%s: patch directory missing" % directory)
    listed = [patch["file"] for patch in project["patches"]]
    if present != listed:
        raise Failure("%s: patch files %s differ from series.lock %s" % (directory, present, listed))
    for patch in project["patches"]:
        full = os.path.join(directory, patch["file"])
        if os.path.islink(full) or not os.path.isfile(full):
            raise Failure("%s: must be a regular file" % full)
        actual = sha256_file(full)
        if actual != patch["sha256"]:
            raise Failure("%s: sha256 %s, series.lock records %s" % (full, actual, patch["sha256"]))


def discover_projects(patches_dir):
    found = []
    for root, dirs, files in os.walk(patches_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__")
        patches = sorted(f for f in files if f.endswith(".patch"))
        if patches:
            found.append((os.path.relpath(root, patches_dir).replace(os.sep, "/"), patches))
    if not found:
        raise Failure("%s: no patches" % patches_dir)
    return found


def project_repo(top, path):
    repo = os.path.join(top, path)
    if not os.path.isdir(repo):
        raise Failure("%s: missing git project" % path)
    inside = git(repo, "rev-parse", "--show-toplevel", check=False)
    if inside.returncode or os.path.realpath(inside.stdout.strip()) != os.path.realpath(repo):
        raise Failure("%s: not the top of a git project" % path)
    return repo


def object_dir(repo):
    objects = git(repo, "rev-parse", "--git-path", "objects").stdout.strip()
    return os.path.normpath(os.path.join(repo, objects))


def index_tree(repo):
    """The tree of the project's index, computed without writing the index or the object database."""
    entries = git(repo, "ls-files", "--stage", "-z").stdout
    objects = object_dir(repo)
    with tempfile.TemporaryDirectory(prefix="fyt-patch-ro-") as tmp:
        os.makedirs(os.path.join(tmp, "objects"))
        env = {"GIT_INDEX_FILE": os.path.join(tmp, "index"),
               "GIT_OBJECT_DIRECTORY": os.path.join(tmp, "objects"),
               "GIT_ALTERNATE_OBJECT_DIRECTORIES": objects}
        git(repo, "update-index", "-z", "--index-info", env=env, stdin=entries)
        return git(repo, "write-tree", env=env).stdout.strip()


def hidden_entries(repo):
    """Index entries whose working-tree state git diff does not look at (skip-worktree, assume-unchanged)."""
    hidden = []
    for entry in git(repo, "ls-files", "-v", "-z").stdout.split("\0"):
        if entry and (entry[0] == "S" or entry[0].islower()):
            hidden.append(entry[2:])
    return hidden


def untracked_files(repo):
    """Every file not in the index, ignored ones included (no exclude rules are applied)."""
    return [path for path in git(repo, "ls-files", "--others", "-z").stdout.split("\0") if path]


def state_of(repo, project):
    """Return (state, detail) for one project without modifying it."""
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
    if git(repo, "ls-files", "--unmerged").stdout.strip():
        return "drifted", "unmerged index entries"
    hidden = hidden_entries(repo)
    if hidden:
        return "drifted", "skip-worktree or assume-unchanged entries: %s" % " ".join(hidden[:5])
    index_tree_id = index_tree(repo)
    if git(repo, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
           check=False).returncode:
        return "drifted", "working tree differs from the index"
    untracked = untracked_files(repo)
    if untracked:
        return "drifted", "untracked or ignored files: %s" % " ".join(untracked[:5])
    if index_tree_id == project["inputTree"]:
        if head != project["inputCommit"]:
            return "drifted", "HEAD %s is not the input commit %s" % (head, project["inputCommit"])
        return "unpatched", head
    if index_tree_id == project["resultTree"]:
        if head == project["inputCommit"]:
            return "patched", "staged on %s" % head
        parent = git(repo, "rev-parse", "--verify", "HEAD^1^{commit}", check=False).stdout.strip()
        head_tree = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
        if parent == project["inputCommit"] and head_tree == project["resultTree"]:
            return "patched", "committed as %s" % head
        return "drifted", "result tree present but HEAD %s is neither the input nor its patch commit" % head
    return "drifted", "index tree %s is neither input %s nor result %s" % (
        index_tree_id, project["inputTree"], project["resultTree"])


def apply_project(repo, project, patches_dir):
    directory = os.path.join(patches_dir, project["path"])
    for patch in project["patches"]:
        full = os.path.join(directory, patch["file"])
        git(repo, "apply", "--check", "--index", "--whitespace=nowarn", full)
    try:
        for patch in project["patches"]:
            git(repo, "apply", "--index", "--whitespace=nowarn", os.path.join(directory, patch["file"]))
        tree = git(repo, "write-tree").stdout.strip()
        if tree != project["resultTree"]:
            raise Failure("%s: result tree %s, series.lock records %s" % (project["path"], tree, project["resultTree"]))
    except Failure:
        # The project was clean at inputCommit before the first patch; put it back there.
        git(repo, "read-tree", "--reset", "-u", "HEAD", check=False)
        raise


def cmd_apply(args):
    if not os.path.isdir(os.path.join(args.top, ".repo")):
        raise Failure("%s is not a repo checkout (no .repo)" % args.top)
    projects = load_lock(args.lock, args.patches_dir)
    planned = []
    for project in projects:
        repo = project_repo(args.top, project["path"])
        state, detail = state_of(repo, project)
        if state == "drifted":
            raise Failure("%s: %s" % (project["path"], detail))
        planned.append((repo, project, state))
    for repo, project, state in planned:
        if state == "patched":
            print("already applied %s (%s)" % (project["path"], project["resultTree"]))
            continue
        apply_project(repo, project, args.patches_dir)
        print("applied %s: %d patch(es), tree %s" % (project["path"], len(project["patches"]), project["resultTree"]))
    print("Android patches staged at their recorded result trees; commit each project or build as is")
    return 0


def cmd_verify(args):
    projects = load_lock(args.lock, args.patches_dir)
    failures = []
    for project in projects:
        try:
            repo = project_repo(args.top, project["path"])
            state, detail = state_of(repo, project)
        except Failure as failure:
            failures.append(str(failure))
            continue
        if state != "patched":
            failures.append("%s: %s (%s); run device/fyt/ums512_1h10/patches/apply.sh" % (project["path"], state, detail))
        else:
            print("ok: %s %s (%s)" % (project["path"], project["resultTree"], detail))
    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    return 1 if failures else 0


def cmd_record(args):
    projects = []
    for path, names in discover_projects(args.patches_dir):
        repo = project_repo(args.top, path)
        head = git(repo, "rev-parse", "--verify", "HEAD^{commit}").stdout.strip()
        head_tree = git(repo, "rev-parse", "HEAD^{tree}").stdout.strip()
        if index_tree(repo) != head_tree or hidden_entries(repo) or git(
                repo, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
                check=False).returncode or \
                untracked_files(repo):
            raise Failure("%s: record needs a clean, unpatched checkout at its input commit" % path)
        with tempfile.TemporaryDirectory(prefix="fyt-patch-index-") as tmp:
            os.makedirs(os.path.join(tmp, "objects"))
            env = {"GIT_INDEX_FILE": os.path.join(tmp, "index"),
                   "GIT_OBJECT_DIRECTORY": os.path.join(tmp, "objects"),
                   "GIT_ALTERNATE_OBJECT_DIRECTORIES": object_dir(repo)}
            git(repo, "read-tree", head, env=env)
            for name in names:
                git(repo, "apply", "--cached", "--whitespace=nowarn",
                    os.path.join(args.patches_dir, path, name), env=env)
            result = git(repo, "write-tree", env=env).stdout.strip()
        projects.append({
            "path": path, "inputCommit": head, "inputTree": head_tree, "resultTree": result,
            "patches": [{"file": name, "sha256": sha256_file(os.path.join(args.patches_dir, path, name))}
                        for name in names]})
    text = json.dumps({"schemaVersion": SCHEMA_VERSION, "projects": projects}, indent=2) + "\n"
    with open(args.lock + ".tmp", "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    os.replace(args.lock + ".tmp", args.lock)
    load_lock(args.lock, args.patches_dir)
    print("wrote %s: %d project(s)" % (args.lock, len(projects)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    parser.add_argument("command", choices=("apply", "verify", "record"))
    parser.add_argument("--top", required=True, help="Android source root")
    parser.add_argument("--lock", default=os.path.join(HERE, "series.lock"))
    parser.add_argument("--patches-dir", default=HERE)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    args.top = os.path.abspath(args.top)
    args.lock = os.path.abspath(args.lock)
    args.patches_dir = os.path.abspath(args.patches_dir)
    try:
        return {"apply": cmd_apply, "verify": cmd_verify, "record": cmd_record}[args.command](args)
    except Failure as failure:
        print("FAIL:", failure, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
