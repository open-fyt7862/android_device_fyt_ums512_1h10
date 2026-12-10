#!/usr/bin/env python3
"""Stage the Linux 5.15 kernel artefacts for the Android build, or verify a staged directory.

The stage is device/fyt/ums512_1h10-kernel (FYT_KERNEL_STAGE in fyt-options.mk). It is written only
by this command, from explicitly named kernel build outputs, with this device tree's own
tools/gen-modules-rc.py, tools/check-modules.py and modules/module-order.yaml. Nothing is read from a
home-directory build tree or the parent repository.

  stage-kernel.py stage --unit UNIT --image-reloc FILE --image FILE --dtb FILE --modules-dir DIR
                        --out DIR [--device DIR] [--replace]
      --image-reloc  mkshim.py output, staged as Image.reloc (boot-image.md §3)
      --image        the uncompressed arm64 Image of the same build; used only for the vermagic
                     check of check-modules.py, recorded by hash, not staged
      --dtb          the unit's product DTB; its file name must equal FYT_UNIT_DTB of
                     units/UNIT/unit.mk. Staged as dtb/<name>
      --modules-dir  the kernel's module directory: modules.dep plus every .ko it names
      --out          the stage directory; must not exist unless --replace and it is a stage
  stage-kernel.py verify --stage DIR --unit UNIT [--device DIR]

`stage` generates m0/m1/m2.list and fyt.modules.rc with gen-modules-rc.py, runs check-modules.py
(V-MD-01) on the inputs and the generated lists, copies every module flat into modules/, and writes
fyt-kernel-stage.sha256: a header naming the unit, the DTB and the sha256 of every device tool and
input used, then one `<sha256>  <path>` line per staged file, sorted. Equal inputs give a byte-equal
stage. The directory is assembled beside --out and renamed into place only after every check passed.

`verify` (run by BoardConfig.mk and fyt-bootimg.mk) passes only when the manifest is well formed, names
the selected unit and its DTB, records the current device tools, lists exactly the files present,
every hash matches, and the lists, modules and rc agree with each other.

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
import subprocess  # noqa: E402
import tempfile  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DEVICE = os.path.normpath(os.path.join(HERE, ".."))
MANIFEST = "fyt-kernel-stage.sha256"
MAGIC = "# fyt-kernel-stage 1"
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
DTB_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\.dtb")
KO_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]*\.ko")
SHA_RE = re.compile(r"[0-9a-f]{64}")
DTB_MAGIC = b"\xd0\x0d\xfe\xed"
# Device files whose bytes decide the stage; their hashes are part of the manifest.
DEVICE_TOOLS = ("tools/stage-kernel.py", "tools/gen-modules-rc.py", "tools/check-modules.py",
                "modules/module-order.yaml")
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


def tool_hashes(device):
    return [(rel, sha256_file(regular_file(os.path.join(device, rel), "device tool"))) for rel in DEVICE_TOOLS]


def run_device_tool(device, tool, args):
    command = [sys.executable, os.path.join(device, "tools", tool)] + args
    result = subprocess.run(command, capture_output=True, text=True,
                            env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
    if result.returncode:
        raise Failure("%s failed:\n%s" % (tool, (result.stdout + result.stderr).strip()))


def render_manifest(unit, dtb, tools, inputs, files):
    lines = [MAGIC, "# unit %s" % unit, "# dtb %s" % dtb]
    lines += ["# tool %s %s" % (sha, rel) for rel, sha in tools]
    lines += ["# input %s %s" % (sha, name) for name, sha in inputs]
    lines += ["%s  %s" % (sha, rel) for rel, sha in sorted(files)]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------------------------
# stage


def cmd_stage(args):
    device = os.path.abspath(args.device)
    dtb_name = unit_dtb(device, args.unit)
    gen = load_gen(device)
    order = regular_file(os.path.join(device, "modules", "module-order.yaml"), "device module order")
    reloc = regular_file(args.image_reloc, "--image-reloc")
    image = regular_file(args.image, "--image")
    dtb = regular_file(args.dtb, "--dtb")
    if os.path.basename(dtb) != dtb_name:
        raise Failure("--dtb %s: file name must be %s (FYT_UNIT_DTB of %s)" % (dtb, dtb_name, args.unit))
    with open(dtb, "rb") as source:
        if source.read(4) != DTB_MAGIC:
            raise Failure("--dtb %s: not a flattened device tree (bad magic)" % dtb)
    if os.path.getsize(reloc) == 0:
        raise Failure("--image-reloc %s: empty" % reloc)
    modules_dir = os.path.abspath(args.modules_dir)
    if os.path.islink(modules_dir) or not os.path.isdir(modules_dir):
        raise Failure("--modules-dir %s: must be a real directory" % modules_dir)
    dep = regular_file(os.path.join(modules_dir, "modules.dep"), "modules.dep")
    try:
        mods = gen.parse_modules_dep(dep)
    except gen.RuleError as error:
        raise Failure(str(error))
    flat = {}
    for rel, _, _ in mods.values():
        name = os.path.basename(rel)
        if not KO_RE.fullmatch(name):
            raise Failure("modules.dep: bad module file name %r" % rel)
        if name in flat:
            raise Failure("modules.dep: %s and %s have the same file name; the vendor stage is flat" % (flat[name], rel))
        flat[name] = regular_file(os.path.join(modules_dir, rel), "module named by modules.dep")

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
                                                     "--image", image, "--order", order])
        os.makedirs(os.path.join(tmp, "dtb"))
        shutil.copyfile(reloc, os.path.join(tmp, "Image.reloc"))
        shutil.copyfile(dtb, os.path.join(tmp, "dtb", dtb_name))
        for name, source in sorted(flat.items()):
            shutil.copyfile(source, os.path.join(lists_dir, name))
        files = []
        for root, dirs, names in os.walk(tmp):
            dirs.sort()
            os.chmod(root, 0o755)
            for name in sorted(names):
                full = os.path.join(root, name)
                os.chmod(full, 0o644)
                files.append((os.path.relpath(full, tmp).replace(os.sep, "/"), sha256_file(full)))
        inputs = [("Image", sha256_file(image)), ("modules.dep", sha256_file(dep))]
        with open(os.path.join(tmp, MANIFEST), "w", encoding="utf-8", newline="\n") as manifest:
            manifest.write(render_manifest(args.unit, dtb_name, tool_hashes(device), inputs, files))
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
    header = {"unit": [], "dtb": [], "tool": [], "input": []}
    files = {}
    for number, line in enumerate(lines[1:], 2):
        if line.startswith("# "):
            fields = line[2:].split(" ")
            key = fields[0]
            if key in ("unit", "dtb") and len(fields) == 2:
                header[key].append(fields[1])
            elif key in ("tool", "input") and len(fields) == 3 and SHA_RE.fullmatch(fields[1]):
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
    if len(header["unit"]) != 1 or len(header["dtb"]) != 1:
        raise Failure("%s: needs exactly one unit and one dtb header" % MANIFEST)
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
    if sorted(name for name, _ in header["input"]) != ["Image", "modules.dep"]:
        raise Failure("%s: input headers must name Image and modules.dep" % MANIFEST)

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
    with open(present["modules/" + RC], encoding="utf-8") as source:
        if source.read() != gen.RC_HEADER + gen.RC_BODY:
            raise Failure("modules/%s is not this tree's gen-modules-rc.py output" % RC)
    return len(kos)


def cmd_verify(args):
    count = verify(args.stage, args.unit, os.path.abspath(args.device))
    print("ok: kernel stage %s (unit %s, %d module(s))" % (args.stage, args.unit, count))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    stage = sub.add_parser("stage", allow_abbrev=False)
    for option in ("--unit", "--image-reloc", "--image", "--dtb", "--modules-dir", "--out"):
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
