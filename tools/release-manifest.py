#!/usr/bin/env python3
"""Write and check reproducible release manifests for the LineageOS 22.2 FYT 6315 build.

The developer manifest (manifests/local_manifest.xml) follows the device and vendor lineage-22.2
branch tips on purpose. A release manifest is the same file with both replaced by exact commits, plus
any PB-1 experiment the release uses, and nothing else may name a branch or tag.

  release-manifest.py generate --developer FILE --device-repo DIR --device-commit SHA
                               --vendor-repo DIR --vendor-commit SHA [--experiment FILE ...] -o OUT
      Checks that both commits exist; that the device commit's fyt-build.mk is `candidate` or
      `release` and records FYT_BUILD_UNIT; that the vendor commit has verify-files.py and the unit's
      private-inputs.json; and that the device commit's FYT_PB1_MESA matches the experiments given
      (panfrost exactly when manifests/experiments/pb1-mesa-panfrost.xml is merged). Writes OUT
      deterministically: equal inputs give equal bytes.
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
from xml.sax.saxutils import quoteattr  # noqa: E402

LINEAGE_MANIFEST_URL = "https://github.com/LineageOS/android.git"
LINEAGE_MANIFEST_COMMIT = "05181905a9103bc867995b7fe95cac624ce7ec11"
LINEAGE_BRANCH = "lineage-22.2"
DEVICE_PATH = "device/fyt/ums512_1h10"
VENDOR_PATH = "vendor/fyt/ums512_1h10"
COMPONENT_PATHS = ("vendor/librehu/fytmcud", "vendor/librehu/reversecam", "vendor/librehu/agdspd",
                   "vendor/librehu/fyt-audio-hal", "vendor/librehu/fyt-bluetooth-hal")
PB1_EXPERIMENT = "pb1-mesa-panfrost.xml"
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
    show(repo, sha, "units/%s/unit.mk" % units[0])
    product = show(repo, sha, "lineage_ums512_1h10.mk")
    mesa = re.findall(r"^FYT_PB1_MESA := (\S+)\s*$", product, re.M)
    if len(mesa) != 1:
        raise Failure("device %s: lineage_ums512_1h10.mk must set FYT_PB1_MESA exactly once" % sha)
    recorded = re.findall(r"^override FYT_BUILD_GATE_FYT_PB1_MESA := (\S*)\s*$", build, re.M)
    if recorded != mesa:
        raise Failure("device %s: fyt-build.mk records FYT_PB1_MESA %s, the product sets %s" % (sha, recorded, mesa))
    return kinds[0], units[0], mesa[0]


def parse(path):
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError) as error:
        raise Failure("%s: %s" % (path, error))
    if root.tag != "manifest":
        raise Failure("%s: root element must be <manifest>" % path)
    return root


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
    kind, unit, mesa = device_record(args.device_repo, args.device_commit)
    show(args.vendor_repo, args.vendor_commit, "verify-files.py")
    show(args.vendor_repo, args.vendor_commit, "units/%s/private-inputs.json" % unit)

    sources = [args.developer] + list(args.experiment)
    names = [os.path.basename(path) for path in args.experiment]
    if (PB1_EXPERIMENT in names) != (mesa == "panfrost"):
        raise Failure("device %s sets FYT_PB1_MESA := %s; %s must be merged exactly when it is panfrost"
                      % (args.device_commit, mesa, PB1_EXPERIMENT))
    remotes, removes, projects, paths = [], [], [], set()
    for source in sources:
        root = parse(source)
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
        "Vendor commit: %s" % args.vendor_commit,
        "Merged: %s" % ", ".join(["local_manifest.xml"] + sorted(names)),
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
    gen.add_argument("--developer", required=True)
    gen.add_argument("--device-repo", required=True)
    gen.add_argument("--device-commit", required=True)
    gen.add_argument("--vendor-repo", required=True)
    gen.add_argument("--vendor-commit", required=True)
    gen.add_argument("--experiment", action="append", default=[])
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
