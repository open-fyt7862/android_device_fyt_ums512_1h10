#!/usr/bin/env python3
"""Write and check reproducible release manifests for the LineageOS 22.2 FYT 6315 build.

The developer manifest (manifests/local_manifest.xml) follows the device and vendor lineage-22.2
branch tips on purpose. A release manifest is the same file with both replaced by exact commits, plus
any PB-1 experiment the release uses, and nothing else may name a branch or tag.

  release-manifest.py generate --device-repo DIR --device-commit SHA --vendor-repo DIR --vendor-commit SHA
                               --kernel-pins PINS [--developer PATH] [--experiment PATH ...] -o OUT
      Every input is read with `git show <commit>:<path>` from the two pinned commits, never from a
      working tree: the developer manifest (PATH in the device commit, default
      manifests/local_manifest.xml), each experiment (PATH in the device commit, under
      manifests/experiments/), the device build record and unit, and the vendor verifier, its
      verifier-contract.json and the unit's private-inputs.json. Checks that both commits exist; that
      the device commit's fyt-build.mk is `candidate` or `release` and records FYT_BUILD_UNIT and the
      Bluetooth path; that the vendor contract is the interface the device calls; that the vendor
      manifest names the unit and its FYT_UNIT_STOCK_BUILD; that every stock file of the device commit's
      fyt-stock-files.mk on the recorded Bluetooth path is a vendor record required on that path, and
      that no required record is UNSET; and that the device commit's FYT_PB1_MESA matches the
      experiments given (panfrost exactly when manifests/experiments/pb1-mesa-panfrost.xml is merged).
      PINS is the parent's kernel-5.15/references/pins.md: every component project must be at its
      `<component>.commit` row, every patched project (the device commit's patches/series.lock) at its
      inputCommit, and the header records the parent pins' sha256 and one line
        kernel-stage kernel-head <fyt6315-kernel-head> modules-head <fyt6315-modules-head>
                     driver-commit <fyt-kernel-drivers.commit>
      (all three full commits, never UNSET). Writes OUT deterministically: equal inputs give equal bytes.
  release-manifest.py check FILE
      Every project revision is a full 40-hex commit, the device, vendor and component projects are
      present, no path is listed twice, every remote a project uses is defined or is a Lineage default
      remote (github, aosp), and the header comment holds exactly one kernel-stage record.
  release-manifest.py check-snapshot --release FILE --snapshot FILE
      FILE from `repo manifest -r` (gate AV-PIN1): every project has a full commit, and every project
      of the release manifest appears at the same path with the same commit.
  release-manifest.py check-tree --top TOP --unit UNIT
      Run by fyt-options.mk for every candidate or release build. TOP/.repo/local_manifests/ holds
      exactly one manifest, which passes `check`. Every project it pins (device, vendor, components,
      patched and other Android projects, the PB-1 Mesa experiment) is at exactly that commit, with
      index == HEAD, working tree == index, no unmerged, skip-worktree or assume-unchanged entry and no
      untracked or ignored file (the vendor project may hold its private bytes under
      units/UNIT/proprietary/, which verify-files.py hashes). A project of the device's
      patches/series.lock is pinned at its inputCommit and must be in the `patched` state of
      patches/apply.py (the recorded result tree, nothing else). The device commit records
      FYT_BUILD_UNIT UNIT and holds this tool's own bytes, and the kernel stage's manifest
      (device/fyt/ums512_1h10-kernel/fyt-kernel-stage.sha256) names exactly the kernel-head,
      modules-head and driver-commit of the kernel-stage record. Lineage's own projects outside the
      release manifest are pinned by the AV-PIN1 snapshot (check-snapshot), not here.

`generate` first checks that this file and tools/check-stock-files.py (which it loads) are byte-equal to
the device commit's own copies, so a release is written by the logic of the commit it releases; the
header records both hashes. Every git call runs with --no-replace-objects, reads blobs with
`git cat-file`, ignores the caller's GIT_DIR, index, object-directory, namespace, replace-ref and
config-injection variables, reads no system or global (user) git config or attributes, and fixes on its
command line every setting that decides what counts as changed (GIT_FIXED).

LINEAGE_MANIFEST_COMMIT is the LineageOS/android commit both developer and release trees are
initialised from (manifests/README.md). Exit status: 0 success, 1 check failure, 2 usage error.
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
import xml.etree.ElementTree as ET  # noqa: E402
import importlib.util  # noqa: E402
from xml.sax.saxutils import quoteattr  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

LINEAGE_MANIFEST_URL = "https://github.com/LineageOS/android.git"
LINEAGE_MANIFEST_COMMIT = "05181905a9103bc867995b7fe95cac624ce7ec11"
LINEAGE_BRANCH = "lineage-22.2"
DEVICE_PATH = "device/fyt/ums512_1h10"
VENDOR_PATH = "vendor/fyt/ums512_1h10"
COMPONENT_PATHS = ("vendor/librehu/fytmcud", "vendor/librehu/reversecam", "vendor/librehu/agdspd",
                   "vendor/librehu/fyt-audio-hal", "vendor/librehu/fyt-bluetooth-hal")
PB1_EXPERIMENT = "pb1-mesa-panfrost.xml"
DEVELOPER_MANIFEST = "manifests/local_manifest.xml"
EXPERIMENT_DIR = "manifests/experiments/"
REL_PATH_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*(?:/[A-Za-z0-9_][A-Za-z0-9._-]*)*")
LINEAGE_REMOTES = ("github", "aosp")
SHA_RE = re.compile(r"[0-9a-f]{40}")
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
PROJECT_ATTRS = ("path", "name", "remote", "revision", "upstream", "groups", "clone-depth")
# The files whose bytes decide what generate and check-tree accept (bind_tools).
OWN_TOOLS = ("release-manifest.py", "check-stock-files.py")
# The parent's machine-readable pins (kernel-5.15/references/pins.md, between these markers).
PINS_BEGIN = "<!-- k515-pins:begin -->"
PINS_END = "<!-- k515-pins:end -->"
PIN_ROW_RE = re.compile(r"\| `([^`|]+)` \| `([^`|]*)` \|")
# The kernel stage's three commits (stage-kernel.py header name, parent pin key).
KERNEL_PINS = (("kernel-head", "fyt6315-kernel-head"), ("modules-head", "fyt6315-modules-head"),
               ("driver-commit", "fyt-kernel-drivers.commit"))
# Each component project and the parent pin it must equal.
COMPONENT_PINS = (("vendor/librehu/fytmcud", "fytmcud.commit"), ("vendor/librehu/reversecam", "reversecam.commit"),
                  ("vendor/librehu/agdspd", "agdspd.commit"), ("vendor/librehu/fyt-audio-hal", "fyt-audio-hal.commit"),
                  ("vendor/librehu/fyt-bluetooth-hal", "fyt-bluetooth-hal.commit"))
# The release record of the kernel stage: one line of the header comment.
KERNEL_RECORD_RE = re.compile(r"^    kernel-stage kernel-head ([0-9a-f]{40}) modules-head ([0-9a-f]{40}) "
                              r"driver-commit ([0-9a-f]{40})$", re.M)
KERNEL_STAGE_PATH = "device/fyt/ums512_1h10-kernel"
STAGE_MANIFEST = "fyt-kernel-stage.sha256"


class Failure(Exception):
    pass


# Caller variables that would make git read another repository, index or object store, rewrite objects
# (replace refs, grafts) or inject configuration. git also runs with --no-replace-objects, so a
# refs/replace/ entry in a repository cannot substitute another commit, tree or blob for a pinned one.
GIT_SCRUBBED = ("GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_DIR",
                "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_NAMESPACE", "GIT_REPLACE_REF_BASE", "GIT_GRAFT_FILE",
                "GIT_SHALLOW_FILE", "GIT_CONFIG", "GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT", "GIT_CEILING_DIRECTORIES",
                "GIT_DISCOVERY_ACROSS_FILESYSTEM", "GIT_EXTERNAL_DIFF", "GIT_DIFF_OPTS", "GIT_CONFIG_SYSTEM",
                "GIT_CONFIG_GLOBAL", "GIT_CONFIG_NOSYSTEM", "GIT_ATTR_NOSYSTEM", "GIT_ATTR_SOURCE",
                "GIT_NO_LAZY_FETCH", "GIT_QUARANTINE_PATH", "GIT_PREFIX", "GIT_IMPLICIT_WORK_TREE")
# Settings that decide what git reports as changed, fixed on the command line (which wins over every
# config file, the repository's own included): no fsmonitor or untracked cache (a stale answer hides a
# change), stat data trusted in full (core.checkStat=minimal, core.trustctime=false, core.ignoreStat and
# core.fileMode=false would hide edits or mode-only drift), no line-ending or attribute rewriting.
GIT_FIXED = ("-c", "core.fsmonitor=false", "-c", "core.untrackedCache=false", "-c", "core.autocrlf=false",
             "-c", "core.attributesFile=" + os.devnull, "-c", "core.fileMode=true", "-c", "core.checkStat=default",
             "-c", "core.trustctime=true", "-c", "core.ignoreStat=false", "-c", "diff.ignoreSubmodules=none")


def git_env():
    """The caller's environment without the scrubbed variables, and without the system and global
    (user) git configuration and attributes: only the repository's own config is read, and GIT_FIXED
    overrides what matters in it."""
    env = {name: value for name, value in os.environ.items()
           if name not in GIT_SCRUBBED and not name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_"))}
    env.update(GIT_OPTIONAL_LOCKS="0", LC_ALL="C", GIT_PAGER="cat", GIT_NO_REPLACE_OBJECTS="1",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_ATTR_NOSYSTEM="1",
               GIT_TERMINAL_PROMPT="0")
    return env


def git_run(repo, *args, binary=False):
    return subprocess.run(["git", "--no-replace-objects", "-C", repo, *GIT_FIXED, *args], capture_output=True,
                          text=not binary, env=git_env())


def git(repo, *args):
    result = git_run(repo, *args)
    if result.returncode:
        raise Failure("%s: git %s: %s" % (repo, " ".join(args), result.stderr.strip()))
    return result.stdout


def commit_exists(repo, sha, what):
    if not SHA_RE.fullmatch(sha or ""):
        raise Failure("%s commit must be 40 lowercase hex digits, got %r" % (what, sha))
    try:
        resolved = git(repo, "rev-parse", "--verify", "--quiet", sha + "^{commit}").strip()
    except Failure:
        raise Failure("%s commit %s is not in %s" % (what, sha, repo))
    if resolved != sha:
        raise Failure("%s commit %s resolves to %s" % (what, sha, resolved))


def show_bytes(repo, sha, path):
    """The blob at `path` in commit `sha`, read with cat-file (no textconv, filters or replace objects)."""
    spec = "%s:%s" % (sha, path)
    kind = git_run(repo, "cat-file", "-t", spec)
    if kind.returncode or kind.stdout.strip() != "blob":
        raise Failure("%s at %s has no %s" % (repo, sha, path))
    result = git_run(repo, "cat-file", "blob", spec, binary=True)
    if result.returncode:
        raise Failure("%s at %s has no %s" % (repo, sha, path))
    return result.stdout


def show(repo, sha, path):
    try:
        return show_bytes(repo, sha, path).decode("utf-8")
    except UnicodeDecodeError:
        raise Failure("%s at %s: %s is not UTF-8" % (repo, sha, path))


def bind_tools(repo, sha):
    """The release logic is the device commit's own: this file and the stock-file checker it loads must
    be byte-equal to tools/release-manifest.py and tools/check-stock-files.py of that commit."""
    hashes = []
    for name in OWN_TOOLS:
        with open(os.path.join(HERE, name), "rb") as source:
            running = source.read()
        pinned = show_bytes(repo, sha, "tools/" + name)
        if running != pinned:
            raise Failure("%s is not tools/%s of device commit %s (sha256 %s, the commit has %s); run the "
                          "device commit's own tool" % (os.path.join(HERE, name), name, sha,
                                                        hashlib.sha256(running).hexdigest(),
                                                        hashlib.sha256(pinned).hexdigest()))
        hashes.append((name, hashlib.sha256(running).hexdigest()))
    return hashes


def load_stock_checker():
    spec = importlib.util.spec_from_file_location("fyt_release_check_stock_files",
                                                  os.path.join(HERE, "check-stock-files.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def commit_path(path, what, prefix=""):
    if not isinstance(path, str) or not REL_PATH_RE.fullmatch(path) or not path.startswith(prefix) or \
            any(segment in (".", "..") for segment in path.split("/")):
        raise Failure("%s %r must be a path inside the device commit%s" % (what, path,
                      " under %s" % prefix if prefix else ""))
    return path


def single(pattern, text, what):
    values = re.findall(pattern, text, re.M)
    if len(values) != 1:
        raise Failure("%s must be set exactly once" % what)
    return values[0]


def device_record(repo, sha):
    build = show(repo, sha, "fyt-build.mk")
    kinds = re.findall(r"^override FYT_BUILD_KIND := (\S+)\s*$", build, re.M)
    if len(kinds) != 1:
        raise Failure("device %s: fyt-build.mk must set FYT_BUILD_KIND exactly once" % sha)
    if kinds[0] not in ("candidate", "release"):
        raise Failure("device %s: FYT_BUILD_KIND is %r; a release manifest needs a candidate or release commit"
                      % (sha, kinds[0]))
    units = re.findall(r"^override FYT_BUILD_UNIT := (\S+)\s*$", build, re.M)
    if len(units) != 1 or not UNIT_RE.fullmatch(units[0]):
        raise Failure("device %s: fyt-build.mk must record FYT_BUILD_UNIT exactly once" % sha)
    unit_mk = show(repo, sha, "units/%s/unit.mk" % units[0])
    stock_build = single(r"^FYT_UNIT_STOCK_BUILD := (\S+)\s*$", unit_mk,
                         "device %s: units/%s/unit.mk FYT_UNIT_STOCK_BUILD" % (sha, units[0]))
    bt = re.findall(r"^override FYT_BUILD_GATE_BOARD_BT_PATH_B :=[ ]*(\S*)\s*$", build, re.M)
    if len(bt) != 1 or bt[0] not in ("", "true"):
        raise Failure("device %s: fyt-build.mk must record FYT_BUILD_GATE_BOARD_BT_PATH_B once (empty or true)" % sha)
    product = show(repo, sha, "lineage_ums512_1h10.mk")
    mesa = re.findall(r"^FYT_PB1_MESA := (\S+)\s*$", product, re.M)
    if len(mesa) != 1:
        raise Failure("device %s: lineage_ums512_1h10.mk must set FYT_PB1_MESA exactly once" % sha)
    recorded = re.findall(r"^override FYT_BUILD_GATE_FYT_PB1_MESA := (\S*)\s*$", build, re.M)
    if recorded != mesa:
        raise Failure("device %s: fyt-build.mk records FYT_PB1_MESA %s, the product sets %s" % (sha, recorded, mesa))
    return {"kind": kinds[0], "unit": units[0], "mesa": mesa[0], "stock_build": stock_build,
            "path_a": bt[0] != "true"}


def check_vendor(device_repo, device_sha, vendor_repo, vendor_sha, record):
    """The vendor commit hashes every stock file the device commit installs, with nothing UNSET."""
    checker = load_stock_checker()
    show(vendor_repo, vendor_sha, "verify-files.py")
    try:
        table = checker.parse_contract(show(vendor_repo, vendor_sha, "verifier-contract.json"),
                                       "vendor %s verifier-contract.json" % vendor_sha)
        files = checker.parse_manifest(
            show(vendor_repo, vendor_sha, "units/%s/private-inputs.json" % record["unit"]), record["unit"],
            record["stock_build"], table, "vendor %s units/%s/private-inputs.json" % (vendor_sha, record["unit"]))
        lists = checker.parse_stock_files_mk(show(device_repo, device_sha, "fyt-stock-files.mk"),
                                             "device %s fyt-stock-files.mk" % device_sha)
    except checker.Failure as failure:
        raise Failure(str(failure))
    stock = checker.stock_files_for(lists, record["path_a"])
    failures = checker.check_subset(stock, files, table, record["path_a"])
    if failures:
        raise Failure("vendor %s: %s" % (vendor_sha, "; ".join(failures)))
    unset = checker.unpinned(files, table, record["path_a"])
    if unset:
        raise Failure("vendor %s: required private inputs still UNSET: %s" % (vendor_sha, ", ".join(unset)))
    return len(stock)


def parse_text(text, what):
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise Failure("%s: %s" % (what, error))
    if root.tag != "manifest":
        raise Failure("%s: root element must be <manifest>" % what)
    return root


def parse(path):
    try:
        with open(path, encoding="utf-8") as source:
            text = source.read()
    except (OSError, UnicodeDecodeError) as error:
        raise Failure("%s: %s" % (path, error))
    return parse_text(text, path)


def project_fields(element):
    return {key: element.get(key) for key in PROJECT_ATTRS if element.get(key) is not None}


def render(header, remotes, removes, projects):
    out = ['<?xml version="1.0" encoding="UTF-8"?>', "<!--"]
    out += ["    " + line if line else "" for line in header]
    out += ["-->", "<manifest>"]
    for name, fetch in remotes:
        out.append("  <remote name=%s fetch=%s />" % (quoteattr(name), quoteattr(fetch)))
    out.append("")
    for name in removes:
        out.append("  <remove-project name=%s />" % quoteattr(name))
    if removes:
        out.append("")
    for fields in projects:
        attrs = " ".join("%s=%s" % (key, quoteattr(fields[key])) for key in PROJECT_ATTRS if key in fields)
        out.append("  <project %s />" % attrs)
    out.append("</manifest>")
    return "\n".join(out) + "\n"


def cmd_generate(args):
    commit_exists(args.device_repo, args.device_commit, "device")
    commit_exists(args.vendor_repo, args.vendor_commit, "vendor")
    tools = bind_tools(args.device_repo, args.device_commit)
    record = device_record(args.device_repo, args.device_commit)
    kind, unit, mesa = record["kind"], record["unit"], record["mesa"]
    stock_count = check_vendor(args.device_repo, args.device_commit, args.vendor_repo, args.vendor_commit, record)

    parent_pins, pins_sha = read_parent_pins(args.kernel_pins)
    kernel = {name: parent_pin(parent_pins, key, args.kernel_pins) for name, key in KERNEL_PINS}
    lock = series_lock(args.device_repo, args.device_commit)

    developer = commit_path(args.developer, "--developer")
    experiments = [commit_path(path, "--experiment", EXPERIMENT_DIR) for path in args.experiment]
    if len(set(experiments)) != len(experiments):
        raise Failure("--experiment lists the same file twice")
    sources = [(path, show(args.device_repo, args.device_commit, path)) for path in [developer] + experiments]
    names = [os.path.basename(path) for path in experiments]
    if (PB1_EXPERIMENT in names) != (mesa == "panfrost"):
        raise Failure("device %s sets FYT_PB1_MESA := %s; %s must be merged exactly when it is panfrost"
                      % (args.device_commit, mesa, PB1_EXPERIMENT))
    remotes, removes, projects, paths = [], [], [], set()
    for source, text in sources:
        root = parse_text(text, "device %s:%s" % (args.device_commit, source))
        for child in root:
            if child.tag == "remote":
                entry = (child.get("name"), child.get("fetch"))
                if any(name == entry[0] for name, _ in remotes):
                    raise Failure("%s: remote %s defined twice" % (source, entry[0]))
                remotes.append(entry)
            elif child.tag == "remove-project":
                removes.append(child.get("name"))
            elif child.tag == "project":
                fields = project_fields(child)
                if fields["path"] in paths:
                    raise Failure("%s: project path %s listed twice" % (source, fields["path"]))
                paths.add(fields["path"])
                if fields["path"] == DEVICE_PATH:
                    fields["revision"], fields["upstream"] = args.device_commit, LINEAGE_BRANCH
                elif fields["path"] == VENDOR_PATH:
                    fields["revision"], fields["upstream"] = args.vendor_commit, LINEAGE_BRANCH
                projects.append(fields)
            else:
                raise Failure("%s: unsupported element <%s>" % (source, child.tag))
    by_path = {fields["path"]: fields for fields in projects}
    for path, key in COMPONENT_PINS:
        want = parent_pin(parent_pins, key, args.kernel_pins)
        if path not in by_path or by_path[path].get("revision") != want:
            raise Failure("%s pins %s at %s, %s records %s" % (developer, path, (by_path.get(path) or {}).get(
                "revision", "nothing"), args.kernel_pins, want))
    for path, input_commit in sorted(lock.items()):
        if path not in by_path or by_path[path].get("revision") != input_commit:
            raise Failure("%s pins %s at %s; patches/series.lock of device %s applies to %s"
                          % (developer, path, (by_path.get(path) or {}).get("revision", "nothing"),
                             args.device_commit, input_commit))
    header = [
        "RELEASE manifest written by device tools/release-manifest.py. Do not edit; regenerate.",
        "",
        "LineageOS/android manifest commit: %s (Git LFS enabled; manifests/README.md)" % LINEAGE_MANIFEST_COMMIT,
        "Device commit: %s (FYT_BUILD_KIND %s, unit %s)" % (args.device_commit, kind, unit),
        "Vendor commit: %s (%d stock file(s) pinned, Bluetooth path %s)"
        % (args.vendor_commit, stock_count, "A" if record["path_a"] else "B"),
        "Merged (from the device commit): %s" % ", ".join([developer] + sorted(experiments)),
        "Written by the device commit's own tools: %s" % ", ".join("%s sha256 %s" % pair for pair in tools),
        "Parent pins: references/pins.md sha256 %s; the kernel stage (device tools/stage-kernel.py) must" % pins_sha,
        "carry exactly these commits (release-manifest.py check-tree):",
        "kernel-stage kernel-head %s modules-head %s driver-commit %s"
        % (kernel["kernel-head"], kernel["modules-head"], kernel["driver-commit"]),
        "Every project below is pinned to a full commit. Lineage's own projects still follow the",
        "manifest commit's branches until the AV-PIN1 repo manifest -r snapshot is recorded;",
        "check it with release-manifest.py check-snapshot.",
    ]
    text = render(header, remotes, removes, projects)
    with open(args.output + ".tmp", "w", encoding="utf-8", newline="\n") as out:
        out.write(text)
    try:
        check_release(args.output + ".tmp")
    except Failure:
        os.unlink(args.output + ".tmp")
        raise
    os.replace(args.output + ".tmp", args.output)
    print("wrote %s: device %s, vendor %s, unit %s" % (args.output, args.device_commit, args.vendor_commit, unit))
    return 0


def read_parent_pins(path):
    """{key: value} of the parent's machine-readable pin rows, and the file's sha256."""
    try:
        with open(path, "rb") as source:
            data = source.read()
        text = data.decode("utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise Failure("--kernel-pins %s: %s" % (path, error))
    if text.count(PINS_BEGIN) != 1 or text.count(PINS_END) != 1:
        raise Failure("--kernel-pins %s: needs exactly one %s ... %s block (kernel-5.15/references/pins.md)"
                      % (path, PINS_BEGIN, PINS_END))
    block = text.split(PINS_BEGIN, 1)[1].split(PINS_END, 1)[0]
    rows = {}
    for key, value in PIN_ROW_RE.findall(block):
        if key in rows:
            raise Failure("--kernel-pins %s: %s appears twice" % (path, key))
        rows[key] = value
    return rows, hashlib.sha256(data).hexdigest()


def parent_pin(rows, key, path):
    value = rows.get(key, "")
    if not SHA_RE.fullmatch(value):
        raise Failure("--kernel-pins %s: %s is %r, not a full commit" % (path, key, value or "absent"))
    return value


def series_lock(repo, sha):
    """{path: inputCommit} of patches/series.lock in the device commit."""
    try:
        lock = json.loads(show(repo, sha, "patches/series.lock"))
        return {project["path"]: project["inputCommit"] for project in lock["projects"]}
    except (ValueError, KeyError, TypeError):
        raise Failure("device %s: patches/series.lock is not a valid series lock" % sha)


def release_record(path):
    """The kernel-stage record of a release manifest: exactly one line, in the header comment."""
    try:
        with open(path, encoding="utf-8") as source:
            text = source.read()
    except (OSError, UnicodeDecodeError) as error:
        raise Failure("%s: %s" % (path, error))
    found = KERNEL_RECORD_RE.findall(text)
    header = text.split("<manifest>", 1)[0]
    if len(found) != 1 or len(KERNEL_RECORD_RE.findall(header)) != 1 or "-->" not in header:
        raise Failure("%s: needs exactly one 'kernel-stage kernel-head <sha> modules-head <sha> driver-commit "
                      "<sha>' line in its header comment (release-manifest.py generate)" % path)
    return dict(zip((name for name, _ in KERNEL_PINS), found[0]))


def check_release(path):
    root = parse(path)
    remotes = {child.get("name") for child in root if child.tag == "remote"}
    seen = {}
    for child in root:
        if child.tag != "project":
            continue
        where = child.get("path") or child.get("name")
        revision = child.get("revision") or ""
        if not SHA_RE.fullmatch(revision):
            raise Failure("%s: project %s revision %r is not a full commit" % (path, where, revision))
        remote = child.get("remote")
        if remote not in remotes and remote not in LINEAGE_REMOTES:
            raise Failure("%s: project %s uses undefined remote %r" % (path, where, remote))
        if where in seen:
            raise Failure("%s: project path %s listed twice" % (path, where))
        seen[where] = revision
    for required in (DEVICE_PATH, VENDOR_PATH) + COMPONENT_PATHS:
        if required not in seen:
            raise Failure("%s: release manifest lacks %s" % (path, required))
    release_record(path)
    return seen


def release_manifest_of(top):
    """The single release manifest of an Android tree: .repo/local_manifests/ holds exactly one .xml."""
    directory = os.path.join(top, ".repo", "local_manifests")
    if not os.path.isdir(directory):
        raise Failure("%s: missing; a candidate or release tree is synced from one release manifest "
                      "(manifests/README.md)" % directory)
    names = sorted(name for name in os.listdir(directory) if name.endswith(".xml"))
    if len(names) != 1:
        raise Failure("%s must hold exactly one release manifest, found %s" % (directory, names or "none"))
    path = os.path.join(directory, names[0])
    if os.path.islink(path) or not os.path.isfile(path):
        raise Failure("%s: must be a regular file" % path)
    return path


def clean_head(top, path, allowed_untracked=""):
    """HEAD of the project at `path`, which must be a clean checkout of it: index == HEAD tree, working
    tree == index, no unmerged, skip-worktree or assume-unchanged entry, and no untracked or ignored
    file except under `allowed_untracked`."""
    repo = os.path.join(top, path)
    inside = git_run(repo, "rev-parse", "--show-toplevel") if os.path.isdir(repo) else None
    if inside is None or inside.returncode or \
            os.path.realpath(inside.stdout.strip()) != os.path.realpath(repo):
        raise Failure("%s: not the top of a git project" % path)
    head = git(repo, "rev-parse", "--verify", "HEAD^{commit}").strip()
    problems = []
    if git(repo, "ls-files", "--unmerged").strip():
        problems.append("unmerged index entries")
    hidden = [entry[2:] for entry in git(repo, "ls-files", "-v", "-z").split("\0")
              if entry and (entry[0] == "S" or entry[0].islower())]
    if hidden:
        problems.append("skip-worktree or assume-unchanged entries: %s" % " ".join(hidden[:5]))
    if git_run(repo, "diff", "--cached", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
               "HEAD", "--").returncode:
        problems.append("index differs from HEAD")
    if git_run(repo, "diff", "--quiet", "--no-ext-diff", "--no-textconv", "--ignore-submodules=none").returncode:
        problems.append("working tree differs from the index")
    others = [name for name in git(repo, "ls-files", "--others", "-z").split("\0") if name]
    stray = [name for name in others if not (allowed_untracked and name.startswith(allowed_untracked))]
    if stray:
        problems.append("untracked or ignored files: %s" % " ".join(stray[:5]))
    if problems:
        raise Failure("%s is not a clean checkout of %s: %s" % (path, head, "; ".join(problems)))
    return head


def load_tree_tool(path, name):
    if os.path.islink(path) or not os.path.isfile(path):
        raise Failure("%s: missing" % path)
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def cmd_check_tree(args):
    """Candidate/release builds (fyt-options.mk): every project the tree's one release manifest pins is a
    clean checkout of exactly that commit (a patched project: at its recorded result tree on that
    commit), and the kernel stage carries the commits the manifest records."""
    if not UNIT_RE.fullmatch(args.unit):
        raise Failure("--unit %r is not a unit name" % args.unit)
    top = os.path.abspath(args.top)
    manifest = release_manifest_of(top)
    pins = check_release(manifest)
    record = release_record(manifest)
    # The device project first: its tools decide everything else and must be the pinned bytes.
    device_repo = os.path.join(top, DEVICE_PATH)
    device = clean_head(top, DEVICE_PATH)
    if pins[DEVICE_PATH] != device:
        raise Failure("%s is at %s, %s pins %s" % (DEVICE_PATH, device, manifest, pins[DEVICE_PATH]))
    bind_tools(device_repo, device)
    record_unit = device_record(device_repo, device)["unit"]
    if record_unit != args.unit:
        raise Failure("device %s records FYT_BUILD_UNIT %s, the build selected %s" % (device, record_unit, args.unit))

    apply = load_tree_tool(os.path.join(device_repo, "patches", "apply.py"), "fyt_release_apply")
    try:
        lock = {project["path"]: project for project in apply.load_lock(
            os.path.join(device_repo, "patches", "series.lock"), os.path.join(device_repo, "patches"))}
    except apply.Failure as failure:
        raise Failure(str(failure))
    for path in sorted(set(lock) - set(pins)):
        raise Failure("%s: patched project %s (patches/series.lock) is not pinned" % (manifest, path))
    # The vendor project may hold its private bytes, git-ignored, under the contract's privateRoot of
    # this unit; the vendor commit's contract must be the one the device calls.
    checker = load_stock_checker()
    private_root = checker.EXPECTED_CONTRACT["privateRoot"].replace("<unit>", args.unit) + "/"
    checked = []
    for path, revision in sorted(pins.items()):
        if path == DEVICE_PATH:
            continue
        if path in lock:
            project = lock[path]
            if revision != project["inputCommit"]:
                raise Failure("%s pins %s at %s; patches/series.lock applies to %s"
                              % (manifest, path, revision, project["inputCommit"]))
            try:
                state, detail = apply.state_of(apply.project_repo(top, path), project)
            except apply.Failure as failure:
                raise Failure(str(failure))
            if state != "patched":
                raise Failure("%s is not a clean patched checkout of %s: %s (%s)" % (path, revision, state, detail))
        else:
            head = clean_head(top, path, private_root if path == VENDOR_PATH else "")
            if head != revision:
                raise Failure("%s is at %s, %s pins %s" % (path, head, manifest, revision))
        checked.append(path)
    try:
        checker.parse_contract(show(os.path.join(top, VENDOR_PATH), pins[VENDOR_PATH], "verifier-contract.json"),
                               "vendor %s verifier-contract.json" % pins[VENDOR_PATH])
    except checker.Failure as failure:
        raise Failure(str(failure))

    # The kernel stage is not a project: its manifest names the commits it was built from.
    stage_tool = load_tree_tool(os.path.join(device_repo, "tools", "stage-kernel.py"), "fyt_release_stage")
    stage_manifest = os.path.join(top, KERNEL_STAGE_PATH, STAGE_MANIFEST)
    try:
        header, _ = stage_tool.parse_manifest(stage_tool.regular_file(stage_manifest, "kernel stage manifest"))
    except (stage_tool.Failure, OSError, UnicodeDecodeError) as error:
        raise Failure("%s: %s" % (stage_manifest, error))
    for name, _ in KERNEL_PINS:
        if header[name][0] != record[name]:
            raise Failure("kernel stage %s %s, %s records %s (restage from the pinned kernel build)"
                          % (name, header[name][0], manifest, record[name]))
    print("ok: %d project(s) clean at the commits %s pins (%s patched); kernel stage at kernel %s modules %s "
          "drivers %s" % (len(checked) + 1, manifest, len([p for p in checked if p in lock]),
                          record["kernel-head"], record["modules-head"], record["driver-commit"]))
    return 0


def cmd_check(args):
    seen = check_release(args.file)
    print("ok: %s pins %d project(s) to full commits" % (args.file, len(seen)))
    return 0


def cmd_check_snapshot(args):
    release = check_release(args.release)
    root = parse(args.snapshot)
    snapshot = {}
    for child in root:
        if child.tag != "project":
            continue
        where = child.get("path") or child.get("name")
        revision = child.get("revision") or ""
        if not SHA_RE.fullmatch(revision):
            raise Failure("%s: project %s revision %r is not a full commit" % (args.snapshot, where, revision))
        snapshot[where] = revision
    for where, revision in sorted(release.items()):
        if snapshot.get(where) != revision:
            raise Failure("%s: %s is %s, release manifest pins %s"
                          % (args.snapshot, where, snapshot.get(where, "absent"), revision))
    print("ok: %s pins all %d project(s) and matches %s" % (args.snapshot, len(snapshot), args.release))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", allow_abbrev=False)
    gen.add_argument("--developer", default=DEVELOPER_MANIFEST,
                     help="developer manifest path inside the device commit (default %s)" % DEVELOPER_MANIFEST)
    gen.add_argument("--device-repo", required=True)
    gen.add_argument("--device-commit", required=True)
    gen.add_argument("--vendor-repo", required=True)
    gen.add_argument("--vendor-commit", required=True)
    gen.add_argument("--kernel-pins", required=True,
                     help="the parent's kernel-5.15/references/pins.md (kernel, modules, driver and component pins)")
    gen.add_argument("--experiment", action="append", default=[],
                     help="experiment manifest path inside the device commit, under %s" % EXPERIMENT_DIR)
    gen.add_argument("-o", "--output", required=True)
    check = sub.add_parser("check", allow_abbrev=False)
    check.add_argument("file")
    snap = sub.add_parser("check-snapshot", allow_abbrev=False)
    snap.add_argument("--release", required=True)
    snap.add_argument("--snapshot", required=True)
    tree = sub.add_parser("check-tree", allow_abbrev=False)
    tree.add_argument("--top", required=True)
    tree.add_argument("--unit", required=True)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    handlers = {"generate": cmd_generate, "check": cmd_check, "check-snapshot": cmd_check_snapshot,
                "check-tree": cmd_check_tree}
    try:
        return handlers[args.command](args)
    except Failure as failure:
        print("FAIL:", failure, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
