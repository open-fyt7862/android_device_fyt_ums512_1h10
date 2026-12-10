#!/usr/bin/env python3
"""Stage the Linux 5.15 kernel artefacts for the Android build, or verify a staged directory.

The stage is device/fyt/ums512_1h10-kernel (FYT_KERNEL_STAGE in fyt-options.mk). It is written only
by this command, from the outputs of one passing `fyt` kernel build, with this device tree's own
tools/gen-modules-rc.py, tools/check-modules.py, tools/check-bootimg.py and modules/module-order.yaml.
Nothing is read from the parent repository; the source contract below is checked from bytes alone.

  stage-kernel.py stage --unit UNIT --build-result FILE --build-provenance FILE --prepare-state FILE
                        --image FILE --image-reloc FILE --dtb FILE --modules-dir DIR --out DIR
                        [--device DIR] [--replace]
  stage-kernel.py verify --stage DIR --unit UNIT [--device DIR]

Source contract (the parent's `k515-kernel.sh build fyt`, kernel-5.15/specs/build-and-validation.md
§4.3-§4.4). W is the kernel workspace, DIST its dist/fyt and OUT its out/fyt; all inputs come from that
one build:
  --build-result      DIST/build-result.txt, written by k515-build-state.py result. Its first lines are
                      `k515 build result 1` and `target fyt`, its last `result PASS`, and in between it
                      has exactly one of each of these lines (the names k515-build-state.py writes):
                        kernel-head <40-hex>           modules-head <40-hex>
                        build-status PASS exit 0       kernel-release <release> PASS (no -dirty)
                        build-identity <...> PASS      prebuilts-manifest sha256 <hex> PASS
                        modules-dep sha256 <hex> modules <n> PASS
                        all-modules staged <n> dist <n> PASS
                        outside-out dirs <n> files 0 PASS
                        sources-after-build PASS problems 0
                        mandatory <checks> PASS        (naming at least MANDATORY_CHECKS)
                      plus `file <name> sha256 <hex>`, one `staged-module <path> sha256 <hex>` per module
                      of modules.dep, and, per required module, `module <m> sha256 <hex> undefined <n>`
                      with `module <m> unresolved 0` (and `touch-aod-symbols 0`, `built-under <dir> PASS`
                      where written). Any other line (heads FAIL, MISSING, DUPLICATE, FORBIDDEN,
                      outside-out file, after-build, modpost, any FAIL) is refused. `file Image` and
                      `file <FYT_UNIT_DTB>` must equal --image and --dtb; `modules-dep` must be the
                      sha256 of --modules-dir/modules.dep; the staged-module paths must be exactly the
                      modules modules.dep names, each with its bytes; every `module <name> sha256` line
                      must equal the staged <name>.ko.
  --build-provenance  DIST/build-provenance.txt from the same build: first line `target fyt`, exactly
                      one `workspace W` (absolute), `test-mode 0`, `build-result sha256 <hex>` (equal to
                      --build-result) and `modules-dep sha256 <hex>` (equal to the result's), last line
                      `result PASS`, and exactly one `sha256 <hex> W/.k515-prepare-state` line. W decides
                      where every other input must be; the file holds times and host names, so it is
                      recorded by hash only.
  --prepare-state     W/.k515-prepare-state, the k515-prepare.sh state the build ran from (k515-build-state.py
                      write-state): first line `k515-prepare-state 1`, `mode fyt`, `kernel-head` and
                      `modules-head` equal to the build result's, a full `driver-pin` (the fyt-kernel-drivers
                      commit whose copy built the own modules) and the sha256 the provenance records. The
                      driver pin is what binds the staged modules to a drivers commit: the build result does
                      not name it.
  --image             DIST/Image, the uncompressed arm64 Image of that build. Exactly one
                      `Linux version <release> (` banner. Used for the vermagic check of
                      check-modules.py and the Image.reloc check; recorded by hash and length, not staged.
  --image-reloc       mkshim.py output for --image (boot-image.md §3), from any directory. Checked with
                      the semantics of `mkshim.py --check Image.reloc --payload Image`, from this tree's
                      check-bootimg.py: an arm64 payload with text_offset 0 (5.15) that fits below the DT
                      copy, a payload that is --image zero-padded to 16 bytes, and header and code page
                      equal to check-bootimg.build_shim(--image). Staged as Image.reloc.
  --dtb               DIST/<FYT_UNIT_DTB of units/UNIT/unit.mk>, the unit's product DTB. Staged as
                      dtb/<name>.
  --modules-dir       OUT/staging/lib/modules/<release> (build/build.sh's modules_install directory) of
                      the same W. OUT/kernel5.15/include/config/kernel.release must hold <release>. The
                      directory holds modules.dep and every .ko it names (kernel/..., extra/...), and
                      no .ko that modules.dep does not name.
  --out               the stage directory; must not exist unless --replace and it is a stage.

`stage` generates m0/m1/m2.list and fyt.modules.rc with gen-modules-rc.py, runs check-modules.py
(V-MD-01) on the inputs and the generated lists, copies every module flat into modules/, and writes
fyt-kernel-stage.sha256: a header naming the unit, the DTB, the kernel release, the kernel and modules
heads of the build result, the fyt-kernel-drivers commit of the prepare state (`driver-commit`), the
Image length, the sha256 of every device tool, of the five inputs (Image, modules.dep, build-result.txt,
build-provenance.txt, k515-prepare-state) and of every source module (`module-input`, its path in
modules.dep), then one `<sha256>  <path>` line per staged file, sorted. tools/release-manifest.py
check-tree compares the three commits with the release manifest's `kernel-stage` record, which
`generate` takes from the parent's references/pins.md. Equal inputs give a
byte-equal stage. The directory is assembled beside --out and renamed into place only after every check
passed.

`verify` (run by BoardConfig.mk, Android.mk and fyt-bootimg.mk) passes only when the manifest is well
formed, names the selected unit and its DTB, records the current device tools, the five inputs and one
module-input per staged module with that module's bytes, lists exactly the files present, every hash
matches, the lists, modules and rc agree with each other, and Image.reloc is the variant R shim of
exactly the recorded Image (its payload has the recorded length and sha256). Only a version 3 stage
(with the driver commit) is accepted.

Exit status: 0 success, 1 check failure, 2 usage error. Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import stat  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DEVICE = os.path.normpath(os.path.join(HERE, ".."))
MANIFEST = "fyt-kernel-stage.sha256"
# Version 2 added the kernel/modules heads and the module-input lines, version 3 the driver commit and
# the prepare-state input; an older stage is refused (restage it).
MAGIC = "# fyt-kernel-stage 3"
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
DTB_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.dtb")
KO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.ko")
SHA_RE = re.compile(r"[0-9a-f]{64}")
DTB_MAGIC = b"\xd0\x0d\xfe\xed"
RELEASE_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]*")
HEAD_RE = re.compile(r"[0-9a-f]{40}")
MODULE_REL_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._+-]*(?:/[A-Za-z0-9_][A-Za-z0-9._+-]*)*\.ko")
# Device files whose bytes decide the stage; their hashes are part of the manifest. check-bootimg.py
# (and mkdtbo-empty.py, which it loads) define the pinned shim the Image.reloc check compares with.
DEVICE_TOOLS = ("tools/stage-kernel.py", "tools/gen-modules-rc.py", "tools/check-modules.py",
                "tools/check-bootimg.py", "tools/mkdtbo-empty.py", "modules/module-order.yaml")
INPUTS = ("Image", "build-provenance.txt", "build-result.txt", "k515-prepare-state", "modules.dep")
STATE_MAGIC = "k515-prepare-state 1"
STATE_KEYS = ("mode", "kernel-head", "modules-head", "kernel-copy", "driver-copy", "driver-pin")
RESULT_MAGIC = "k515 build result 1"
# Build-result lines required exactly once (k515-build-state.py result). A group, when present, is the
# value the stage keeps.
ONCE_LINES = {
    "kernel-head": re.compile(r"kernel-head ([0-9a-f]{40})"),
    "modules-head": re.compile(r"modules-head ([0-9a-f]{40})"),
    "build-status": re.compile(r"build-status PASS exit 0"),
    "kernel-release": re.compile(r"kernel-release (\S+) PASS"),
    "build-identity": re.compile(r"build-identity \S.* PASS"),
    "outside-out": re.compile(r"outside-out dirs [0-9]+ files 0 PASS"),
    "sources-after-build": re.compile(r"sources-after-build PASS problems 0"),
    "prebuilts-manifest": re.compile(r"prebuilts-manifest sha256 ([0-9a-f]{64}) PASS"),
    "modules-dep": re.compile(r"modules-dep sha256 ([0-9a-f]{64} modules [0-9]+) PASS"),
    "all-modules": re.compile(r"all-modules (staged [0-9]+ dist [0-9]+) PASS"),
    "mandatory": re.compile(r"mandatory ((?:[a-z-]+ )+)PASS"),
}
ONCE_TEXT = {
    "kernel-head": "'kernel-head <40-hex>'", "modules-head": "'modules-head <40-hex>'",
    "build-status": "'build-status PASS exit 0'", "kernel-release": "'kernel-release <release> PASS'",
    "build-identity": "'build-identity <identity> PASS'", "outside-out": "'outside-out dirs <n> files 0 PASS'",
    "sources-after-build": "'sources-after-build PASS problems 0'",
    "prebuilts-manifest": "'prebuilts-manifest sha256 <hex> PASS'",
    "modules-dep": "'modules-dep sha256 <hex> modules <n> PASS'",
    "all-modules": "'all-modules staged <n> dist <n> PASS'", "mandatory": "'mandatory <checks> PASS'",
}
# Checks the parent's `mandatory ... PASS` line must name (k515-build-state.py MANDATORY_FYT); each one's
# own PASS line is also required above.
MANDATORY_CHECKS = ("build-status", "kernel-release", "build-identity", "prebuilts-manifest", "modules-dep",
                    "all-modules", "outside-out", "sources-after-build")
FAILING_TOKENS = {"FAIL", "MISSING", "DUPLICATE", "FORBIDDEN"}
ARM64_MAGIC = b"ARM\x64"
IMAGE_MAX = 64 << 20
LISTS = ("m0.list", "m1.list", "m2.list")
RC = "fyt.modules.rc"


class Failure(Exception):
    pass


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def regular_file(path, what):
    try:
        mode = os.lstat(path).st_mode
    except FileNotFoundError:
        raise Failure("%s: missing (%s)" % (path, what))
    if not stat.S_ISREG(mode):
        raise Failure("%s: must be a regular file, not a symlink or special file (%s)" % (path, what))
    return path


def load_gen(device):
    path = regular_file(os.path.join(device, "tools", "gen-modules-rc.py"), "device gen-modules-rc.py")
    spec = importlib.util.spec_from_file_location("fyt_stage_gen_modules_rc", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def unit_dtb(device, unit):
    if not UNIT_RE.fullmatch(unit or ""):
        raise Failure("invalid unit name %r" % unit)
    unit_mk = regular_file(os.path.join(device, "units", unit, "unit.mk"), "unit makefile")
    with open(unit_mk, encoding="utf-8") as source:
        values = re.findall(r"^FYT_UNIT_DTB\s*:=\s*(\S+)\s*$", source.read(), re.M)
    if len(values) != 1 or not DTB_RE.fullmatch(values[0]):
        raise Failure("%s: expected exactly one FYT_UNIT_DTB := <name>.dtb" % unit_mk)
    return values[0]


def load_bootimg(device):
    path = regular_file(os.path.join(device, "tools", "check-bootimg.py"), "device check-bootimg.py")
    regular_file(os.path.join(device, "tools", "mkdtbo-empty.py"), "device mkdtbo-empty.py")
    spec = importlib.util.spec_from_file_location("fyt_stage_check_bootimg", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def read_bytes(path, what, limit=IMAGE_MAX):
    regular_file(path, what)
    with open(path, "rb") as source:
        data = source.read(limit + 1)
    if len(data) > limit:
        raise Failure("%s: larger than %d bytes (%s)" % (path, limit, what))
    return data


# --------------------------------------------------------------------------------------------
# Image.reloc: the checks of mkshim.py --check (payload_info, check_reloc), on this tree's pinned shim.


def payload_info(cb, payload):
    """text_offset 0 arm64 Image that fits below the DT copy, as mkshim.payload_info for 5.15."""
    if len(payload) < 64:
        raise Failure("payload is %d B; an arm64 Image header is 64 B" % len(payload))
    if payload[0x38:0x3C] != ARM64_MAGIC:
        raise Failure("payload has no ARM\\x64 magic at 0x38 (not an arm64 Image)")
    if payload[:4] == struct.pack("<I", cb.SHIM_CODE0) and \
            payload[cb.SHIM_PAYLOAD_OFFSET + 0x38:cb.SHIM_PAYLOAD_OFFSET + 0x3C] == ARM64_MAGIC:
        raise Failure("payload is already an Image.reloc; refusing nested shims")
    text_offset, image_size = struct.unpack_from("<QQ", payload, 0x08)
    if text_offset != 0:
        raise Failure("payload text_offset 0x%x; a Linux 5.15 Image has 0" % text_offset)
    if image_size == 0:
        raise Failure("payload image_size is 0")
    dst = (cb.UBOOT_LOAD + 0x1FFFFF) & ~0x1FFFFF
    padded = len(payload) + (-len(payload)) % 16
    end = dst + max(image_size, padded)
    if end > cb.DT_COPY:
        raise Failure("dst 0x%x + max(image_size %d, length %d) = 0x%x overlaps the DT copy at 0x%x (V-BI-07)"
                      % (dst, image_size, padded, end, cb.DT_COPY))


def check_reloc(cb, reloc, image):
    """Image.reloc must be exactly the variant R shim of `image`."""
    if len(reloc) <= cb.SHIM_PAYLOAD_OFFSET + 64:
        raise Failure("Image.reloc is %d B; too short for shim + arm64 Image" % len(reloc))
    body = reloc[cb.SHIM_PAYLOAD_OFFSET:]
    try:
        payload_info(cb, body)
    except Failure as failure:
        raise Failure("Image.reloc payload: %s" % failure)
    if len(body) % 16:
        raise Failure("Image.reloc payload length %d is not a multiple of 16" % len(body))
    if reloc != cb.build_shim(body):
        raise Failure("Image.reloc header or code page differs from the pinned shim (check-bootimg.py) "
                      "for its payload")
    if body != image + bytes((-len(image)) % 16):
        raise Failure("Image.reloc payload is not the Image (zero-padded to 16 bytes)")
    payload_info(cb, image)
    if reloc != cb.build_shim(image):
        raise Failure("Image.reloc is not check-bootimg.build_shim(Image)")


# --------------------------------------------------------------------------------------------
# Kernel build result (k515-build-state.py result)


def parse_build_result(path, dtb_name):
    """{"release", "files": {name: sha}, "modules": {name: sha}} of a passing fyt build result."""
    data = read_bytes(path, "--build-result", 1 << 20)
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise Failure("%s: not UTF-8" % path)
    if lines[-1] != "":
        raise Failure("%s: must end with a newline" % path)
    lines = lines[:-1]
    if len(lines) < 3 or lines[0] != RESULT_MAGIC or lines[1] != "target fyt" or lines[-1] != "result PASS":
        raise Failure("%s: not a passing fyt build result (needs '%s', 'target fyt', ..., 'result PASS')"
                      % (path, RESULT_MAGIC))
    files, modules, unresolved, staged = {}, {}, set(), {}
    # Lines that must appear exactly once; the value is what the stage keeps of each.
    once = {key: [] for key in ONCE_LINES}
    for line in lines[2:-1]:
        if line.startswith("result ") or line == "target fyt" or line.startswith("target "):
            raise Failure("%s: repeated result or target line %r" % (path, line))
        if FAILING_TOKENS & set(line.split()):
            raise Failure("%s: failing line %r" % (path, line))
        for key, pattern in ONCE_LINES.items():
            match = pattern.fullmatch(line)
            if match:
                once[key].append(match.group(1) if match.groups() else line)
                break
        else:
            match = re.fullmatch(r"file (\S+) sha256 ([0-9a-f]{64})", line)
            if match:
                if match.group(1) in files:
                    raise Failure("%s: file %s listed twice" % (path, match.group(1)))
                files[match.group(1)] = match.group(2)
                continue
            match = re.fullmatch(r"module (\S+) sha256 ([0-9a-f]{64}) undefined [0-9]+", line)
            if match:
                if match.group(1) in modules:
                    raise Failure("%s: module %s listed twice" % (path, match.group(1)))
                modules[match.group(1)] = match.group(2)
                continue
            match = re.fullmatch(r"staged-module (\S+) sha256 ([0-9a-f]{64})", line)
            if match:
                if match.group(1) in staged or not MODULE_REL_RE.fullmatch(match.group(1)) or \
                        ".." in match.group(1).split("/"):
                    raise Failure("%s: bad or repeated line %r" % (path, line))
                staged[match.group(1)] = match.group(2)
                continue
            match = re.fullmatch(r"module (\S+) unresolved ([0-9]+)(?: .*)?", line)
            if match:
                if match.group(2) != "0" or match.group(1) in unresolved:
                    raise Failure("%s: failing or repeated line %r" % (path, line))
                unresolved.add(match.group(1))
                continue
            if re.fullmatch(r"module \S+ touch-aod-symbols 0", line) or \
                    re.fullmatch(r"module \S+ built-under \S+ PASS", line):
                continue
            # outside-out file, after-build, modpost, touch-aod-symbols N, ... : not a passing build.
            raise Failure("%s: line %r is not part of a passing fyt build result" % (path, line))
    for key, values in once.items():
        if len(values) != 1:
            raise Failure("%s: needs exactly one %s line (found %d)" % (path, ONCE_TEXT[key], len(values)))
    release = once["kernel-release"][0]
    if not RELEASE_RE.fullmatch(release) or "-dirty" in release:
        raise Failure("%s: needs exactly one clean 'kernel-release <release> PASS'" % path)
    for name in ("Image", dtb_name):
        if name not in files:
            raise Failure("%s: no 'file %s sha256' line" % (path, name))
    for name in sorted(set(modules) - unresolved):
        raise Failure("%s: module %s has no 'module %s unresolved 0' line" % (path, name, name))
    checks = once["mandatory"][0].split()
    missing = [check for check in MANDATORY_CHECKS if check not in checks]
    if missing:
        raise Failure("%s: the mandatory line does not name %s" % (path, ", ".join(missing)))
    dep_sha, _, dep_count = once["modules-dep"][0].partition(" modules ")
    counts = once["all-modules"][0].split()
    if int(dep_count) != len(staged) or counts[1] != str(len(staged)) or counts[3] != str(len(staged)):
        raise Failure("%s: modules-dep names %s module(s), all-modules %s/%s, but %d staged-module line(s)"
                      % (path, dep_count, counts[1], counts[3], len(staged)))
    if not staged:
        raise Failure("%s: no staged-module lines" % path)
    return {"release": release, "files": files, "modules": modules, "staged": staged, "modules-dep": dep_sha,
            "kernel-head": once["kernel-head"][0], "modules-head": once["modules-head"][0]}


def check_provenance(path, result_path):
    """(W, {"build-result": sha, "modules-dep": sha}) from DIST/build-provenance.txt beside
    DIST/build-result.txt: the kernel workspace of the build and the two hashes it recorded."""
    if not os.path.samefile(os.path.dirname(os.path.abspath(path)), os.path.dirname(os.path.abspath(result_path))):
        raise Failure("--build-provenance %s is not beside --build-result %s" % (path, result_path))
    data = read_bytes(path, "--build-provenance", 1 << 20)
    if not data.startswith(b"target fyt\n"):
        raise Failure("%s: first line must be 'target fyt'" % path)
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise Failure("%s: not UTF-8" % path)
    if lines[-1] != "":
        raise Failure("%s: must end with a newline" % path)
    lines = lines[:-1]
    workspaces = [line[len("workspace "):] for line in lines if line.startswith("workspace ")]
    modes = [line for line in lines if line.startswith("test-mode")]
    if len(workspaces) != 1 or not os.path.isabs(workspaces[0]):
        raise Failure("%s: needs exactly one 'workspace <absolute path>' line" % path)
    if modes != ["test-mode 0"]:
        raise Failure("%s: needs exactly one 'test-mode 0' line (a K515_TEST_MODE build is not a product build)"
                      % path)
    if lines[-1] != "result PASS":
        raise Failure("%s: last line must be 'result PASS'" % path)
    recorded = {}
    for key in ("build-result", "modules-dep"):
        values = [m.group(1) for m in (re.fullmatch(key + r" sha256 ([0-9a-f]{64})", line) for line in lines) if m]
        if len(values) != 1:
            raise Failure("%s: needs exactly one '%s sha256 <hex>' line" % (path, key))
        recorded[key] = values[0]
    state = os.path.join(workspaces[0], ".k515-prepare-state")
    values = [m.group(1) for m in (re.fullmatch(r"sha256 ([0-9a-f]{64}) (.+)", line) for line in lines)
              if m and m.group(2) == state]
    if len(values) != 1:
        raise Failure("%s: needs exactly one 'sha256 <hex> %s' line" % (path, state))
    recorded["k515-prepare-state"] = values[0]
    return workspaces[0], recorded


def parse_prepare_state(path, result, recorded):
    """The driver commit of W/.k515-prepare-state, after checking it is the state the build ran from."""
    data = read_bytes(path, "--prepare-state", 1 << 20)
    if hashlib.sha256(data).hexdigest() != recorded:
        raise Failure("--prepare-state %s: sha256 %s, --build-provenance records %s"
                      % (path, hashlib.sha256(data).hexdigest(), recorded))
    try:
        lines = data.decode("utf-8").split("\n")
    except UnicodeDecodeError:
        raise Failure("%s: not UTF-8" % path)
    if lines[-1] != "" or lines[0] != STATE_MAGIC:
        raise Failure("%s: not a k515 prepare state (first line %r, newline at the end)" % (path, STATE_MAGIC))
    state = {}
    for line in lines[1:-1]:
        parts = line.split(" ")
        if parts[0] == "placed" and len(parts) == 3:
            continue
        if parts[0] not in STATE_KEYS or len(parts) != 2 or parts[0] in state:
            raise Failure("%s: malformed line %r" % (path, line))
        state[parts[0]] = parts[1]
    missing = [key for key in STATE_KEYS if key not in state]
    if missing:
        raise Failure("%s: missing %s" % (path, ", ".join(missing)))
    if state["mode"] != "fyt":
        raise Failure("%s: mode %s; a product stage needs the fyt prepare state" % (path, state["mode"]))
    for key in ("kernel-head", "modules-head"):
        if state[key] != result[key]:
            raise Failure("%s: %s %s, --build-result records %s" % (path, key, state[key], result[key]))
    if not HEAD_RE.fullmatch(state["driver-pin"]):
        raise Failure("%s: driver-pin is not a full commit" % path)
    return state["driver-pin"]


def same_path(path, want, what):
    """`path` names the existing file or directory `want`. Leaf symlinks are refused by the callers'
    regular_file / real-directory checks."""
    try:
        same = os.path.samefile(path, want)
    except OSError:
        same = False
    if not same:
        raise Failure("%s %s is not %s (the build's workspace from --build-provenance)" % (what, path, want))


def check_workspace(args, workspace, dtb_name, release):
    """Every input comes from the one build of `workspace`: DIST = W/dist/fyt, OUT = W/out/fyt."""
    dist = os.path.join(workspace, "dist", "fyt")
    out = os.path.join(workspace, "out", "fyt")
    for option, value, name in (("--build-result", args.build_result, "build-result.txt"),
                                ("--build-provenance", args.build_provenance, "build-provenance.txt"),
                                ("--image", args.image, "Image"), ("--dtb", args.dtb, dtb_name)):
        same_path(value, os.path.join(dist, name), option)
    same_path(args.modules_dir, os.path.join(out, "staging", "lib", "modules", release), "--modules-dir")
    kernel_release = regular_file(os.path.join(out, "kernel5.15", "include", "config", "kernel.release"),
                                  "kernel.release of the build's OUT")
    recorded = read_bytes(kernel_release, "kernel.release", 4096).decode("utf-8", "replace").strip()
    if recorded != release:
        raise Failure("%s holds %r; --build-result records kernel-release %s" % (kernel_release, recorded, release))


def image_release(image):
    found = set(m.group(1) for m in re.finditer(rb"Linux version (\S+) \(", image))
    if len(found) != 1:
        raise Failure("--image: expected one 'Linux version <release> (' banner, found %d" % len(found))
    return found.pop().decode("ascii", "replace")


def tool_hashes(device):
    return [(rel, sha256_file(regular_file(os.path.join(device, rel), "device tool"))) for rel in DEVICE_TOOLS]


def run_device_tool(device, tool, args):
    command = [sys.executable, os.path.join(device, "tools", tool)] + args
    result = subprocess.run(command, capture_output=True, text=True,
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if result.returncode:
        raise Failure("%s failed:\n%s" % (tool, (result.stdout + result.stderr).strip()))


def render_manifest(unit, dtb, release, heads, image_length, tools, inputs, module_inputs, files):
    lines = [MAGIC, "# unit %s" % unit, "# dtb %s" % dtb, "# release %s" % release,
             "# kernel-head %s" % heads[0], "# modules-head %s" % heads[1], "# driver-commit %s" % heads[2],
             "# image-length %d" % image_length]
    lines += ["# tool %s %s" % (sha, rel) for rel, sha in tools]
    lines += ["# input %s %s" % (sha, name) for name, sha in sorted(inputs)]
    lines += ["# module-input %s %s" % (sha, rel) for rel, sha in sorted(module_inputs)]
    lines += ["%s  %s" % (sha, rel) for rel, sha in sorted(files)]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------
# stage


def cmd_stage(args):
    device = os.path.abspath(args.device)
    dtb_name = unit_dtb(device, args.unit)
    gen = load_gen(device)
    cb = load_bootimg(device)
    order = regular_file(os.path.join(device, "modules", "module-order.yaml"), "device module order")
    result = parse_build_result(args.build_result, dtb_name)
    workspace, recorded = check_provenance(args.build_provenance, args.build_result)
    release = result["release"]
    check_workspace(args, workspace, dtb_name, release)
    if recorded["build-result"] != sha256_file(args.build_result):
        raise Failure("--build-provenance records build-result sha256 %s, --build-result is %s"
                      % (recorded["build-result"], sha256_file(args.build_result)))
    if recorded["modules-dep"] != result["modules-dep"]:
        raise Failure("--build-provenance records modules-dep sha256 %s, --build-result %s"
                      % (recorded["modules-dep"], result["modules-dep"]))
    same_path(args.prepare_state, os.path.join(workspace, ".k515-prepare-state"), "--prepare-state")
    driver_commit = parse_prepare_state(regular_file(args.prepare_state, "--prepare-state"), result,
                                        recorded["k515-prepare-state"])
    # Inputs are read once; the staged copies are written from these bytes.
    image_path = regular_file(args.image, "--image")
    image = read_bytes(image_path, "--image")
    reloc = read_bytes(args.image_reloc, "--image-reloc", IMAGE_MAX + 0x2000)
    dtb_path = regular_file(args.dtb, "--dtb")
    dtb = read_bytes(dtb_path, "--dtb", 4 << 20)
    if os.path.basename(dtb_path) != dtb_name:
        raise Failure("--dtb %s: file name must be %s (FYT_UNIT_DTB of %s)" % (dtb_path, dtb_name, args.unit))
    if dtb[:4] != DTB_MAGIC:
        raise Failure("--dtb %s: not a flattened device tree (bad magic)" % dtb_path)
    if hashlib.sha256(image).hexdigest() != result["files"]["Image"]:
        raise Failure("--image is not the Image of --build-result (sha256 %s, result records %s)"
                      % (hashlib.sha256(image).hexdigest(), result["files"]["Image"]))
    if hashlib.sha256(dtb).hexdigest() != result["files"][dtb_name]:
        raise Failure("--dtb is not the %s of --build-result" % dtb_name)
    if image_release(image) != release:
        raise Failure("--image banner release %s, --build-result records %s" % (image_release(image), release))
    check_reloc(cb, reloc, image)

    modules_dir = os.path.abspath(args.modules_dir)
    if os.path.islink(modules_dir) or not os.path.isdir(modules_dir):
        raise Failure("--modules-dir %s: must be a real directory" % modules_dir)
    tail = modules_dir.split(os.sep)[-4:]
    if tail != ["staging", "lib", "modules", release]:
        raise Failure("--modules-dir %s: must be <kernel OUT>/staging/lib/modules/%s (build.sh modules_install)"
                      % (modules_dir, release))
    dep = regular_file(os.path.join(modules_dir, "modules.dep"), "modules.dep")
    try:
        mods = gen.parse_modules_dep(dep)
    except gen.RuleError as error:
        raise Failure(str(error))
    flat, source_rel = {}, {}
    for rel, _, _ in mods.values():
        name = os.path.basename(rel)
        if not KO_RE.fullmatch(name) or not MODULE_REL_RE.fullmatch(rel) or ".." in rel.split("/"):
            raise Failure("modules.dep: bad module file name %r" % rel)
        if name in flat:
            raise Failure("modules.dep: %s and %s have the same file name; the vendor stage is flat" % (flat[name], rel))
        flat[name] = regular_file(os.path.join(modules_dir, rel), "module named by modules.dep")
        source_rel[name] = rel
    if sha256_file(dep) != result["modules-dep"]:
        raise Failure("%s: sha256 %s, --build-result records modules-dep %s" % (dep, sha256_file(dep), result["modules-dep"]))
    if set(source_rel.values()) != set(result["staged"]):
        diff = sorted(set(source_rel.values()) ^ set(result["staged"]))
        raise Failure("modules.dep and the staged-module lines of --build-result name different modules (%s)"
                      % ", ".join(diff))
    named = set(os.path.normpath(path) for path in flat.values())
    for root, dirs, names in os.walk(modules_dir):
        dirs.sort()
        for name in sorted(names):
            full = os.path.normpath(os.path.join(root, name))
            if name.endswith(".ko") and full not in named:
                raise Failure("--modules-dir: %s is not named by modules.dep" % os.path.relpath(full, modules_dir))
    for name in sorted(result["modules"]):
        if name + ".ko" not in flat:
            raise Failure("--build-result names module %s, which modules.dep does not list" % name)

    out = os.path.abspath(args.out)
    if os.path.lexists(out):
        if not args.replace:
            raise Failure("%s exists; pass --replace to rebuild a stage" % out)
        if os.path.islink(out) or not os.path.isfile(os.path.join(out, MANIFEST)):
            raise Failure("%s exists and is not a kernel stage; refusing to replace it" % out)
    parent = os.path.dirname(out)
    os.makedirs(parent, exist_ok=True)
    tmp = tempfile.mkdtemp(prefix=".%s.tmp-" % os.path.basename(out), dir=parent)
    try:
        lists_dir = os.path.join(tmp, "modules")
        os.makedirs(lists_dir)
        run_device_tool(device, "gen-modules-rc.py", ["--modules-dep", dep, "--order", order, "-o", lists_dir])
        run_device_tool(device, "check-modules.py", ["--modules-dir", modules_dir, "--lists-dir", lists_dir,
                                                     "--image", image_path, "--order", order])
        os.makedirs(os.path.join(tmp, "dtb"))
        for rel, data in (("Image.reloc", reloc), (os.path.join("dtb", dtb_name), dtb)):
            with open(os.path.join(tmp, rel), "wb") as staged:
                staged.write(data)
        module_inputs = []
        for name, source in sorted(flat.items()):
            shutil.copyfile(source, os.path.join(lists_dir, name))
            module_inputs.append((source_rel[name], sha256_file(os.path.join(lists_dir, name))))
            if sha256_file(source) != module_inputs[-1][1]:
                raise Failure("%s changed while it was staged" % source)
            if module_inputs[-1][1] != result["staged"][source_rel[name]]:
                raise Failure("%s: sha256 %s, --build-result records staged-module %s"
                              % (source_rel[name], module_inputs[-1][1], result["staged"][source_rel[name]]))
        for name, digest in sorted(result["modules"].items()):
            actual = sha256_file(os.path.join(lists_dir, name + ".ko"))
            if actual != digest:
                raise Failure("modules/%s.ko: sha256 %s, --build-result records %s" % (name, actual, digest))
        files = []
        for root, dirs, names in os.walk(tmp):
            dirs.sort()
            os.chmod(root, 0o755)
            for name in sorted(names):
                full = os.path.join(root, name)
                os.chmod(full, 0o644)
                files.append((os.path.relpath(full, tmp).replace(os.sep, "/"), sha256_file(full)))
        inputs = [("Image", hashlib.sha256(image).hexdigest()), ("modules.dep", sha256_file(dep)),
                  ("build-result.txt", sha256_file(args.build_result)),
                  ("build-provenance.txt", sha256_file(args.build_provenance)),
                  ("k515-prepare-state", recorded["k515-prepare-state"])]
        with open(os.path.join(tmp, MANIFEST), "w", encoding="utf-8", newline="\n") as manifest:
            manifest.write(render_manifest(args.unit, dtb_name, release,
                                           (result["kernel-head"], result["modules-head"], driver_commit),
                                           len(image),
                                           tool_hashes(device), inputs, module_inputs, files))
        os.chmod(os.path.join(tmp, MANIFEST), 0o644)
        verify(tmp, args.unit, device)
        if os.path.lexists(out):
            old = out + ".old"
            if os.path.lexists(old):
                shutil.rmtree(old)
            os.rename(out, old)
            os.rename(tmp, out)
            shutil.rmtree(old)
        else:
            os.rename(tmp, out)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    print("staged %s: unit %s, %d module(s), manifest %s" % (out, args.unit, len(flat), MANIFEST))
    return 0


# --------------------------------------------------------------------------------------------
# verify


def parse_manifest(path):
    with open(path, encoding="utf-8") as source:
        lines = source.read().split("\n")
    if lines[-1] != "":
        raise Failure("%s: must end with a newline" % MANIFEST)
    lines = lines[:-1]
    if not lines or lines[0] != MAGIC:
        raise Failure("%s: first line must be %r" % (MANIFEST, MAGIC))
    header = {"unit": [], "dtb": [], "release": [], "kernel-head": [], "modules-head": [], "driver-commit": [],
              "image-length": [], "tool": [], "input": [], "module-input": []}
    files = {}
    for number, line in enumerate(lines[1:], 2):
        if line.startswith("# "):
            fields = line[2:].split(" ")
            key = fields[0]
            if key in ("unit", "dtb", "release") and len(fields) == 2:
                header[key].append(fields[1])
            elif key in ("kernel-head", "modules-head", "driver-commit") and len(fields) == 2 and \
                    HEAD_RE.fullmatch(fields[1]):
                header[key].append(fields[1])
            elif key == "image-length" and len(fields) == 2 and re.fullmatch(r"[1-9][0-9]{0,9}", fields[1]):
                header[key].append(int(fields[1]))
            elif key in ("tool", "input") and len(fields) == 3 and SHA_RE.fullmatch(fields[1]):
                header[key].append((fields[2], fields[1]))
            elif key == "module-input" and len(fields) == 3 and SHA_RE.fullmatch(fields[1]) and \
                    MODULE_REL_RE.fullmatch(fields[2]) and ".." not in fields[2].split("/"):
                header[key].append((fields[2], fields[1]))
            else:
                raise Failure("%s:%d: bad header line" % (MANIFEST, number))
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  ([A-Za-z0-9._/-]+)", line)
        if not match:
            raise Failure("%s:%d: expected '<sha256>  <path>'" % (MANIFEST, number))
        rel = match.group(2)
        if rel.startswith("/") or ".." in rel.split("/") or rel == MANIFEST or rel in files:
            raise Failure("%s:%d: bad or repeated path %r" % (MANIFEST, number, rel))
        files[rel] = match.group(1)
    for key in ("unit", "dtb", "release", "kernel-head", "modules-head", "driver-commit", "image-length"):
        if len(header[key]) != 1:
            raise Failure("%s: needs exactly one %s header" % (MANIFEST, key))
    if not RELEASE_RE.fullmatch(header["release"][0]):
        raise Failure("%s: bad release header" % MANIFEST)
    names = [name for name, _ in header["input"]]
    if sorted(names) != sorted(INPUTS):
        raise Failure("%s: input headers must name exactly %s" % (MANIFEST, ", ".join(INPUTS)))
    return header, files


def verify(stage, unit, device):
    stage = os.path.abspath(stage)
    if os.path.islink(stage) or not os.path.isdir(stage):
        raise Failure("%s: must be a real directory" % stage)
    dtb_name = unit_dtb(device, unit)
    header, listed = parse_manifest(regular_file(os.path.join(stage, MANIFEST), "stage manifest"))
    if header["unit"][0] != unit:
        raise Failure("stage was made for unit %s, not %s" % (header["unit"][0], unit))
    if header["dtb"][0] != dtb_name:
        raise Failure("stage DTB %s, unit %s needs %s" % (header["dtb"][0], unit, dtb_name))
    recorded_tools = sorted(header["tool"])
    current_tools = sorted(tool_hashes(device))
    if recorded_tools != current_tools:
        changed = sorted(set(rel for rel, _ in set(recorded_tools) ^ set(current_tools)))
        raise Failure("stage was made with different device tools (%s); restage with tools/stage-kernel.py"
                      % ", ".join(changed))

    present = {}
    for root, dirs, names in os.walk(stage):
        for name in dirs + names:
            full = os.path.join(root, name)
            if os.path.islink(full):
                raise Failure("%s: symlink in the stage" % full)
        for name in names:
            full = os.path.join(root, name)
            rel = os.path.relpath(full, stage).replace(os.sep, "/")
            if rel != MANIFEST:
                present[rel] = full
    missing = sorted(set(listed) - set(present))
    extra = sorted(set(present) - set(listed))
    if missing or extra:
        raise Failure("stage files differ from %s (missing: %s; not listed: %s)"
                      % (MANIFEST, ", ".join(missing) or "none", ", ".join(extra) or "none"))
    for rel, expected in sorted(listed.items()):
        actual = sha256_file(regular_file(present[rel], "staged file"))
        if actual != expected:
            raise Failure("%s: sha256 %s, manifest records %s" % (rel, actual, expected))

    required = ["Image.reloc", "dtb/" + dtb_name] + ["modules/" + name for name in LISTS + (RC,)]
    for rel in required:
        if rel not in listed:
            raise Failure("stage lacks %s" % rel)
    dtbs = sorted(rel for rel in listed if rel.startswith("dtb/"))
    if dtbs != ["dtb/" + dtb_name]:
        raise Failure("dtb/ must hold exactly %s, found %s" % (dtb_name, ", ".join(dtbs)))
    others = sorted(rel for rel in listed if rel not in required and not
                    (rel.startswith("modules/") and rel.count("/") == 1 and KO_RE.fullmatch(rel[8:])))
    if others:
        raise Failure("unexpected staged file(s): %s" % ", ".join(others))

    gen = load_gen(device)
    kos = set(gen.canon(rel[8:-3]) for rel in listed if rel.startswith("modules/") and rel.endswith(".ko"))
    if not kos:
        raise Failure("no kernel modules staged")
    names = []
    for name in LISTS:
        with open(present["modules/" + name], encoding="utf-8") as source:
            names += [gen.canon(line.strip()) for line in source if line.strip()]
    if len(names) != len(set(names)) or set(names) != kos:
        raise Failure("m0/m1/m2.list do not load exactly the staged modules once each")
    # One module-input per staged module, recording the bytes it was staged from.
    sources = {}
    for rel, digest in header["module-input"]:
        name = os.path.basename(rel)
        if name in sources:
            raise Failure("%s: two module-input lines for %s" % (MANIFEST, name))
        sources[name] = digest
    staged = {rel[8:]: digest for rel, digest in listed.items() if rel.startswith("modules/") and rel.endswith(".ko")}
    if sources != staged:
        changed = sorted(set(sources.items()) ^ set(staged.items()))
        raise Failure("%s: module-input lines do not match the staged modules (%s)"
                      % (MANIFEST, ", ".join(sorted(set(name for name, _ in changed)))))
    with open(present["modules/" + RC], encoding="utf-8") as source:
        if source.read() != gen.RC_HEADER + gen.RC_BODY:
            raise Failure("modules/%s is not this tree's gen-modules-rc.py output" % RC)

    # Image.reloc must still be the shim of the Image recorded at staging time: the payload, cut to the
    # recorded length, has the recorded Image sha256, and the whole file is build_shim(payload).
    cb = load_bootimg(device)
    reloc = read_bytes(present["Image.reloc"], "staged Image.reloc", IMAGE_MAX + 0x2000)
    length = header["image-length"][0]
    image = reloc[cb.SHIM_PAYLOAD_OFFSET:cb.SHIM_PAYLOAD_OFFSET + length]
    if len(image) != length or hashlib.sha256(image).hexdigest() != dict(header["input"])["Image"]:
        raise Failure("Image.reloc payload is not the Image recorded in %s (length %d, sha256 %s)"
                      % (MANIFEST, length, dict(header["input"])["Image"]))
    check_reloc(cb, reloc, image)
    if image_release(image) != header["release"][0]:
        raise Failure("Image.reloc payload release differs from the recorded release %s" % header["release"][0])
    return len(kos)


def cmd_verify(args):
    count = verify(args.stage, args.unit, os.path.abspath(args.device))
    print("ok: kernel stage %s (unit %s, %d module(s))" % (args.stage, args.unit, count))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    stage = sub.add_parser("stage", allow_abbrev=False)
    for option in ("--unit", "--build-result", "--build-provenance", "--prepare-state", "--image", "--image-reloc",
                   "--dtb", "--modules-dir", "--out"):
        stage.add_argument(option, required=True)
    stage.add_argument("--device", default=DEFAULT_DEVICE)
    stage.add_argument("--replace", action="store_true")
    check = sub.add_parser("verify", allow_abbrev=False)
    check.add_argument("--stage", required=True)
    check.add_argument("--unit", required=True)
    check.add_argument("--device", default=DEFAULT_DEVICE)
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    try:
        return cmd_stage(args) if args.command == "stage" else cmd_verify(args)
    except (Failure, OSError, UnicodeDecodeError) as error:
        print("FAIL:", error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
