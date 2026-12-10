#!/usr/bin/env python3
"""Write and check reproducible release manifests for the LineageOS 22.2 FYT 6315 build.

The developer manifest (manifests/local_manifest.xml) follows the device and vendor lineage-22.2
branch tips on purpose. A release manifest is the same file with both replaced by exact commits, plus
any PB-1 experiment the release uses, and nothing else may name a branch or tag.

  release-manifest.py generate --device-repo DIR --device-commit SHA --vendor-repo DIR --vendor-commit SHA
                               [--developer PATH] [--experiment PATH ...] -o OUT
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
      Writes OUT deterministically: equal inputs give equal bytes.
  release-manifest.py check FILE
      Every project revision is a full 40-hex commit, the device, vendor and component projects are
      present, no path is listed twice, and every remote a project uses is defined or is a Lineage
      default remote (github, aosp).
  release-manifest.py check-snapshot --release FILE --snapshot FILE
      FILE from `repo manifest -r` (gate AV-PIN1): every project has a full commit, and every project
      of the release manifest appears at the same path with the same commit.

LINEAGE_MANIFEST_COMMIT is the LineageOS/android commit both developer and release trees are
initialised from (manifests/README.md). Exit status: 0 success, 1 check failure, 2 usage error.
Python stdlib and git only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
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


class Failure(Exception):
    pass


def git(repo, *args):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                            env=dict(os.environ, GIT_OPTIONAL_LOCKS="0", LC_ALL="C"))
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


def show(repo, sha, path):
    try:
        return git(repo, "show", "%s:%s" % (sha, path))
    except Failure:
        raise Failure("%s at %s has no %s" % (repo, sha, path))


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
    record = device_record(args.device_repo, args.device_commit)
    kind, unit, mesa = record["kind"], record["unit"], record["mesa"]
    stock_count = check_vendor(args.device_repo, args.device_commit, args.vendor_repo, args.vendor_commit, record)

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
    header = [
        "RELEASE manifest written by device tools/release-manifest.py. Do not edit; regenerate.",
        "",
        "LineageOS/android manifest commit: %s (Git LFS enabled; manifests/README.md)" % LINEAGE_MANIFEST_COMMIT,
        "Device commit: %s (FYT_BUILD_KIND %s, unit %s)" % (args.device_commit, kind, unit),
        "Vendor commit: %s (%d stock file(s) pinned, Bluetooth path %s)"
        % (args.vendor_commit, stock_count, "A" if record["path_a"] else "B"),
        "Merged (from the device commit): %s" % ", ".join([developer] + sorted(experiments)),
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
    return seen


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
    gen.add_argument("--experiment", action="append", default=[],
                     help="experiment manifest path inside the device commit, under %s" % EXPERIMENT_DIR)
    gen.add_argument("-o", "--output", required=True)
    check = sub.add_parser("check", allow_abbrev=False)
    check.add_argument("file")
    snap = sub.add_parser("check-snapshot", allow_abbrev=False)
    snap.add_argument("--release", required=True)
    snap.add_argument("--snapshot", required=True)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    handlers = {"generate": cmd_generate, "check": cmd_check, "check-snapshot": cmd_check_snapshot}
    try:
        return handlers[args.command](args)
    except Failure as failure:
        print("FAIL:", failure, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
