"""Shared fixtures for the host tests: synthetic kernel artefacts, git projects and an Android-like
tree that the device makefiles can be evaluated in with GNU make.

Python stdlib, git and GNU make only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import shutil  # noqa: E402
import struct  # noqa: E402
import subprocess  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, ".."))
UNIT = "joying-jy-tq160n4g-1"
DTB_NAME = "ums512-fyt6315.dtb"
RELEASE = "5.15.148-fyt"
VERMAGIC = RELEASE + " SMP preempt mod_unload aarch64"
GIT_ENV = {"GIT_AUTHOR_NAME": "fyt-test", "GIT_AUTHOR_EMAIL": "fyt-test@example.invalid",
           "GIT_COMMITTER_NAME": "fyt-test", "GIT_COMMITTER_EMAIL": "fyt-test@example.invalid",
           "GIT_AUTHOR_DATE": "2026-12-09T00:00:00Z", "GIT_COMMITTER_DATE": "2026-12-09T00:00:00Z",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

SYNTHETIC_ORDER = """\
schema: 1
groups:
  m0:
    - fyt_ioctrl
  m1:
    - sprd_sensor
    - tp2850
    - ums512-gpu-glue
  m2:
    - panfrost
edges:
  - sprd_sensor -> tp2850
  - ums512-gpu-glue -> panfrost
forbidden:
  - sample
"""
SYNTHETIC_DEP = """\
kernel/drivers/misc/fyt_ioctrl.ko:
kernel/drivers/media/sprd_sensor.ko:
extra/tp2850.ko: kernel/drivers/media/sprd_sensor.ko
kernel/drivers/gpu/ums512-gpu-glue.ko:
kernel/drivers/gpu/panfrost.ko: kernel/drivers/gpu/ums512-gpu-glue.ko
"""


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = text.encode("utf-8") if isinstance(text, str) else text
    with open(path, "wb") as out:
        out.write(data)
    if mode is not None:
        os.chmod(path, mode)
    return path


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256(path):
    with open(path, "rb") as source:
        return hashlib.sha256(source.read()).hexdigest()


# --------------------------------------------------------------------------------------------
# Kernel artefacts


def make_ko(name, vermagic=VERMAGIC, depends=None):
    """A minimal ELF64 LE AArch64 relocatable with a .modinfo section."""
    info = ["vermagic=" + vermagic, "name=" + name.replace("-", "_")]
    if depends is not None:
        info.append("depends=" + ",".join(depends))
    modinfo = b"".join(entry.encode() + b"\0" for entry in info)
    shstrtab = b"\0.modinfo\0.shstrtab\0"
    modinfo_off = 64
    shstr_off = modinfo_off + len(modinfo)
    shoff = (shstr_off + len(shstrtab) + 7) & ~7
    header = bytearray(64)
    header[0:4] = b"\x7fELF"
    header[4], header[5], header[6] = 2, 1, 1
    struct.pack_into("<HHI", header, 16, 1, 183, 1)
    struct.pack_into("<Q", header, 40, shoff)
    struct.pack_into("<HHHHHH", header, 52, 64, 0, 0, 64, 3, 2)
    body = bytes(header) + modinfo + shstrtab
    body += b"\0" * (shoff - len(body))
    sections = [struct.pack("<IIQQQQIIQQ", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
                struct.pack("<IIQQQQIIQQ", 1, 1, 2, 0, modinfo_off, len(modinfo), 0, 0, 1, 0),
                struct.pack("<IIQQQQIIQQ", 10, 3, 0, 0, shstr_off, len(shstrtab), 0, 0, 1, 0)]
    return body + b"".join(sections)


def make_image(release=RELEASE, vermagic=VERMAGIC):
    """A minimal arm64 Image: ARM\\x64 magic, text_offset 0, non-zero image_size, banner, vermagic."""
    data = bytearray(256)
    data[0x38:0x3C] = b"ARM\x64"
    data += ("Linux version %s (fyt@build) #1 SMP PREEMPT\0" % release).encode()
    data += b"\0" + vermagic.encode() + b"\0"
    struct.pack_into("<QQ", data, 0x08, 0, len(data) + 0x1000)
    return bytes(data)


def load_device_tool(name, device=ROOT):
    spec = importlib.util.spec_from_file_location("fyt_test_" + name.replace("-", "_").replace(".", "_"),
                                                  os.path.join(device, "tools", name))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def make_reloc(image):
    """Image.reloc as mkshim.py writes it: this tree's check-bootimg.build_shim (the pinned shim)."""
    return load_device_tool("check-bootimg.py").build_shim(image)


# Modules whose sha256 the kernel build result records (k515-build-state.py REQUIRED_MODULES, fyt).
RESULT_MODULES = ("fyt_ioctrl", "tp2850")
KERNEL_HEAD = "1" * 40
MODULES_HEAD = "2" * 40
DRIVER_COMMIT = "4" * 40


def prepare_state_text(kernel_head=KERNEL_HEAD, modules_head=MODULES_HEAD, driver=DRIVER_COMMIT, mode="fyt"):
    """W/.k515-prepare-state as k515-build-state.py write-state writes it after a fyt prepare."""
    return ("k515-prepare-state 1\nmode %s\nkernel-head %s\nmodules-head %s\nkernel-copy %s\ndriver-copy %s\n"
            "driver-pin %s\nplaced %s arch/arm64/configs/fyt6315.fragment\n"
            % (mode, kernel_head, modules_head, "7" * 64, "8" * 64, driver, "9" * 64))


MANDATORY = ("build-status kernel-release build-identity prebuilts-manifest modules-dep all-modules outside-out "
             "sources-after-build")


def build_result(image, dtb, modules, release=RELEASE, extra=()):
    """dist/fyt/build-result.txt of a passing fyt build (k515-build-state.py result). `modules` maps
    each module name to its file in the staging directory OUT/staging/lib/modules/<release>."""
    staging = os.path.commonpath(list(modules.values()))
    while not os.path.isfile(os.path.join(staging, "modules.dep")):
        staging = os.path.dirname(staging)
    dep = os.path.join(staging, "modules.dep")
    with open(dep, encoding="utf-8") as source:
        listed = sorted(line.split(":", 1)[0] for line in source if line.strip())
    lines = ["k515 build result 1", "target fyt", "kernel-head " + KERNEL_HEAD, "modules-head " + MODULES_HEAD,
             "build-status PASS exit 0", "prebuilts-manifest sha256 " + "6" * 64 + " PASS",
             "file Image sha256 " + sha256(image),
             "file %s sha256 %s" % (DTB_NAME, sha256(dtb)), "file vmlinux sha256 " + "3" * 64,
             "kernel-release %s PASS" % release,
             "build-identity build-user@build-host '#1 SMP PREEMPT Tue Sep 1 07:28:07 UTC 2026' PASS"]
    for name in RESULT_MODULES:
        lines += ["module %s sha256 %s undefined 4" % (name, sha256(modules[name])),
                  "module %s unresolved 0" % name]
    lines += ["module fyt_ioctrl built-under fyt_modules/fyt-ioctrl PASS",
              "module tp2850 built-under fyt_modules/tp2850 PASS",
              "modules-dep sha256 %s modules %d PASS" % (sha256(dep), len(listed))]
    lines += ["staged-module %s sha256 %s" % (rel, sha256(os.path.join(staging, rel))) for rel in listed]
    lines += ["all-modules staged %d dist %d PASS" % (len(listed), len(listed)),
              "outside-out dirs 3 files 0 PASS", "sources-after-build PASS problems 0",
              "mandatory %s PASS" % MANDATORY]
    lines += list(extra) + ["result PASS"]
    return "\n".join(lines) + "\n"


def provenance_text(inputs, test_mode="0", workspace=None):
    """dist/fyt/build-provenance.txt as k515-kernel.sh writes it after the result."""
    workspace = inputs["workspace"] if workspace is None else workspace
    result = sha256(inputs["result"])
    # k515-kernel.sh copies the modules-dep hash from the result (sed), not from the file.
    with open(inputs["result"], encoding="utf-8") as source:
        found = re.findall(r"(?m)^modules-dep sha256 ([0-9a-f]{64}) ", source.read())
    dep = found[0] if found else sha256(os.path.join(inputs["modules"], "modules.dep"))
    state = os.path.join(inputs["workspace"], ".k515-prepare-state")
    state_sha = sha256(state) if os.path.exists(state) else "0" * 64
    return ("target fyt\nstarted 2026-12-09T00:00:00Z\nfinished 2026-12-09T00:10:00Z\nlog %s/logs/build.log\n"
            "host k515\nworkspace %s\ntest-mode %s\nsha256 %s %s/tools/k515-kernel.sh\n"
            "sha256 %s %s/.k515-prepare-state\n"
            "build-result sha256 %s\nmodules-dep sha256 %s\nresult PASS\n"
            % (workspace, workspace, test_mode, "5" * 64, workspace, state_sha, workspace, result, dep))


def write_result(inputs, text):
    """Replace the build result and rewrite the provenance beside it, as one parent build would."""
    write(inputs["result"], text)
    write(inputs["provenance"], provenance_text(inputs))


def make_kernel_inputs(base, vermagic=VERMAGIC, release=RELEASE):
    """Write a fyt kernel build's dist (Image, DTB, build result and provenance), Image.reloc and the
    staging module directory OUT/staging/lib/modules/<release>; return their paths."""
    base = os.path.abspath(base)
    dist = os.path.join(base, "dist", "fyt")
    image_bytes = make_image(release, vermagic)
    image = write(os.path.join(dist, "Image"), image_bytes)
    reloc = write(os.path.join(base, "img", "Image.reloc"), make_reloc(image_bytes))
    dtb = write(os.path.join(dist, DTB_NAME), b"\xd0\x0d\xfe\xed" + b"\0" * 60)
    modules = os.path.join(base, "out", "fyt", "staging", "lib", "modules", release)
    write(os.path.join(modules, "modules.dep"), SYNTHETIC_DEP)
    paths = {}
    for line in SYNTHETIC_DEP.splitlines():
        rel = line.split(":", 1)[0]
        deps = [os.path.basename(d)[:-3].replace("-", "_") for d in line.split(":", 1)[1].split()]
        name = os.path.basename(rel)[:-3]
        paths[name] = write(os.path.join(modules, rel), make_ko(name, vermagic, deps or None))
    kernel_release = write(os.path.join(base, "out", "fyt", "kernel5.15", "include", "config", "kernel.release"),
                           release + "\n")
    state = write(os.path.join(base, ".k515-prepare-state"), prepare_state_text())
    inputs = {"image": image, "reloc": reloc, "dtb": dtb, "modules": modules,
              "result": os.path.join(dist, "build-result.txt"), "provenance": os.path.join(dist, "build-provenance.txt"),
              "dist": dist, "module_paths": paths, "workspace": base, "kernel_release": kernel_release,
              "state": state}
    write_result(inputs, build_result(image, dtb, paths, release))
    return inputs


def stage_args(inputs, out, device, unit=UNIT):
    return ["stage", "--unit", unit, "--build-result", inputs["result"], "--build-provenance", inputs["provenance"],
            "--prepare-state", inputs["state"], "--image", inputs["image"], "--image-reloc", inputs["reloc"], "--dtb", inputs["dtb"],
            "--modules-dir", inputs["modules"], "--out", out, "--device", device]


def copy_device(dest, order=SYNTHETIC_ORDER):
    """Copy this device repository (tracked layout, no .git) and use a small module order."""
    shutil.copytree(ROOT, dest, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc",
                                                              "fyt-config.local.mk"))
    if order is not None:
        write(os.path.join(dest, "modules", "module-order.yaml"), order)
    return dest


def run_tool(path, *args, cwd=None):
    return subprocess.run([sys.executable, path, *args], capture_output=True, text=True, cwd=cwd,
                          env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))


# --------------------------------------------------------------------------------------------
# git


def git(repo, *args, check=True):
    result = subprocess.run(["git", "-C", repo, *args], capture_output=True, text=True,
                            env=dict(os.environ, **GIT_ENV))
    if check and result.returncode:
        raise AssertionError("git %s failed: %s" % (" ".join(args), result.stderr))
    return result.stdout.strip()


def init_repo(repo, files):
    os.makedirs(repo, exist_ok=True)
    git(repo, "init", "-q")
    for rel, text in files.items():
        write(os.path.join(repo, rel), text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "input")
    return git(repo, "rev-parse", "HEAD")


def make_patch(repo, edits):
    """Return the patch text for `edits` ({path: new text}) against HEAD, leaving the repo clean."""
    for rel, text in edits.items():
        write(os.path.join(repo, rel), text)
    git(repo, "add", "-A")
    patch = git(repo, "diff", "--cached", "--full-index") + "\n"
    git(repo, "reset", "-q", "--hard", "HEAD")
    return patch


# --------------------------------------------------------------------------------------------
# Synthetic Android tree for GNU make


DRIVER_MK = """\
SRC_TARGET_DIR := build/make/target
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_PRODUCT := product
TARGET_COPY_OUT_RAMDISK := ramdisk
inherit-product = $(if $(wildcard $(strip $(1))),$(eval include $(strip $(1))))
include device/fyt/ums512_1h10/lineage_ums512_1h10.mk
include device/fyt/ums512_1h10/BoardConfig.mk
$(info FYTVAR FYT_UNIT=$(FYT_UNIT))
$(info FYTVAR FYT_BUILD_KIND=$(FYT_BUILD_KIND))
$(info FYTVAR PRODUCT_PACKAGES=$(strip $(PRODUCT_PACKAGES)))
$(info FYTVAR PRODUCT_COPY_FILES=$(strip $(PRODUCT_COPY_FILES)))
$(info FYTVAR BOARD_MESA3D_GALLIUM_DRIVERS=$(BOARD_MESA3D_GALLIUM_DRIVERS))
$(info FYTVAR BOARD_VENDOR_KERNEL_MODULES=$(BOARD_VENDOR_KERNEL_MODULES))
$(info FYTVAR SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS=$(strip $(SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS)))
$(info FYTVAR FYT_VENDOR_VERIFY_ARGS=$(strip $(FYT_VENDOR_VERIFY_ARGS)))
.PHONY: all
all:
\t@echo FYT_CONFIG_OK
"""

# The shape of the reversecam component's android/reversecam-adapters.mk: an include guard, the fixed
# variant names, no variant defined yet, and an error for any true gate.
ADAPTERS_MK = """\
ifndef REVERSECAM_ADAPTERS_MK_INCLUDED
REVERSECAM_ADAPTERS_MK_INCLUDED := true
REVERSECAM_CAPTURE_ADAPTER_MODULE := vendor.librehu.reversecam-service_dcam
REVERSECAM_DISPLAY_ADAPTER_MODULE := reverseview_sf
REVERSECAM_ADAPTER_MODULES_DEFINED :=
REVERSECAM_ADAPTER_PACKAGES :=
ifeq ($(REVERSECAM_GATE_CAPTURE),true)
$(error reversecam: capture adapter not available)
endif
endif
"""

# Records every call and verifies the private inputs listed in private-inputs.json (sha256 only).
VENDOR_VERIFY_STUB = r'''#!/usr/bin/env python3
import hashlib, json, os, sys
root = os.path.dirname(os.path.abspath(__file__))
# The log is kept outside the vendor project (at the Android top), so the project stays clean.
with open(os.path.join(root, "..", "..", "..", "verify-calls.log"), "a") as log:
    log.write(" ".join(sys.argv[1:]) + "\n")
args = sys.argv[1:]
if len(args) not in (4, 5) or args[0] != "--unit" or args[-2] != "--stock-build" or (
        len(args) == 5 and args[2] != "--bluetooth-path-a"):
    sys.exit("usage: verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>")
unit, stock, path_a = args[1], args[-1], len(args) == 5
manifest = json.load(open(os.path.join(root, "units", unit, "private-inputs.json")))
assert manifest["stockBuild"] == stock, "stock build"
bad = []
for rel, record in sorted(manifest["files"].items()):
    if record["requiredWhen"] == "bluetooth-path-a" and not path_a:
        continue
    try:
        data = open(os.path.join(root, "units", unit, "proprietary", rel), "rb").read()
    except OSError:
        bad.append(rel + ": missing"); continue
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        bad.append(rel + ": wrong bytes")
if bad:
    sys.exit("FAIL: " + "; ".join(bad))
print("private inputs verified")
'''

# The vendor repository's verifier-contract.json (android_vendor_fyt_ums512_1h10, lineage-22.2).
VENDOR_CONTRACT = {
    "schemaVersion": 1,
    "verifier": "verify-files.py",
    "arguments": ["--unit", "<unit>", "[--bluetooth-path-a]", "--stock-build", "<value>"],
    "manifest": "units/<unit>/private-inputs.json",
    "manifestSchemaVersion": 1,
    "privateRoot": "units/<unit>/proprietary",
    "unset": "UNSET",
    "requiredWhen": {
        "always": {"bluetoothPathA": True, "bluetoothPathB": True},
        "bluetooth-path-a": {"bluetoothPathA": True, "bluetoothPathB": False},
    },
}

STOCK_FILES = {
    "vendor/etc/wifi_board_config.ini": "always",
    "vendor/etc/wifi_board_config_aa.ini": "always",
    "vendor/etc/bluetooth/bt_configure_pskey.ini": "bluetooth-path-a",
    "vendor/etc/bluetooth/bt_configure_pskey_aa.ini": "bluetooth-path-a",
    "vendor/etc/bluetooth/bt_configure_rf.ini": "bluetooth-path-a",
    "vendor/etc/bluetooth/bt_configure_rf_aa.ini": "bluetooth-path-a",
}

PATCHED_PROJECTS = {
    "hardware/interfaces": ({"audio/ModulePrimary.h": "class ModulePrimary final {};\n"},
                            [{"audio/ModulePrimary.h": "class ModulePrimary {};\n"}]),
    "system/core": ({"init/reboot_utils.cpp": "target = \"bootloader\";\n"},
                    [{"init/reboot_utils.cpp": "target = \"recovery\";\n"}]),
    "external/minigbm": ({"drv.c": "backends\n"}, [{"drv.c": "backends sprd\n"}]),
}


def resolve_placeholders(device):
    """Replace every @GEN:<gate>:<key>@ with a dummy value (synthetic gate records)."""
    for base in ("rootdir", "sepolicy", "config.fs"):
        path = os.path.join(device, base)
        paths = [path] if os.path.isfile(path) else [
            os.path.join(r, f) for r, _, fs in os.walk(path) for f in fs]
        for full in paths:
            if full.endswith((".md", ".mk")):
                continue
            with open(full, encoding="utf-8") as source:
                text = source.read()
            new = re.sub(r"@GEN:[A-Z0-9-]+:([^@]+)@", lambda m: "gen_" + re.sub(r"[^A-Za-z0-9]", "_", m.group(1)), text)
            if new != text:
                with open(full, "w", encoding="utf-8") as out:
                    out.write(new)


def build_android_tree(top):
    """Create a synthetic Android top in which the device makefiles evaluate to success."""
    os.makedirs(os.path.join(top, ".repo"))
    write(os.path.join(top, "driver.mk"), DRIVER_MK)
    device = copy_device(os.path.join(top, "device", "fyt", "ums512_1h10"))
    resolve_placeholders(device)
    # Components.
    rc = os.path.join(top, "vendor", "librehu", "reversecam", "android")
    write(os.path.join(rc, "reversecam-adapters.mk"), ADAPTERS_MK)
    write(os.path.join(rc, "hal", "vendor.librehu.reversecam.fcm.xml"), "<compatibility-matrix/>\n")
    for comp, parts in (("reversecam", ("system_ext/public", "system_ext/private", "vendor")),
                        ("fytmcud", ("system_ext/public", "system_ext/private", "vendor")),
                        ("agdspd", ("vendor",)), ("fyt-audio-hal", ("vendor",)),
                        ("fyt-bluetooth-hal", ("vendor",))):
        for part in parts:
            write(os.path.join(top, "vendor", "librehu", comp, "android", "sepolicy", part, "stub.te"), "# stub\n")
    write(os.path.join(top, "system", "libvintf", "include", "vintf", "constants.h"),
          "constexpr Version kMetaVersion{9, 0};\n")
    # Vendor repository with a recording verifier and pinned private inputs.
    vendor = os.path.join(top, "vendor", "fyt", "ums512_1h10")
    write(os.path.join(vendor, "verify-files.py"), VENDOR_VERIFY_STUB, 0o755)
    write(os.path.join(vendor, ".gitignore"), "units/*/proprietary/**\n!units/*/proprietary/.gitkeep\n")
    write(os.path.join(vendor, "verifier-contract.json"), json.dumps(VENDOR_CONTRACT, indent=2) + "\n")
    files = {}
    for rel, when in STOCK_FILES.items():
        path = write(os.path.join(vendor, "units", UNIT, "proprietary", rel), "stock %s\n" % rel)
        files[rel] = {"requiredWhen": when, "sha256": sha256(path)}
    write(os.path.join(vendor, "units", UNIT, "private-inputs.json"),
          json.dumps({"schemaVersion": 1, "unit": UNIT, "stockBuild": "35420", "files": files}, indent=1))
    # Patched projects with a synthetic series and lock.
    patches = os.path.join(device, "patches")
    for rel in ("hardware/interfaces", "system/core", "external/minigbm"):
        shutil.rmtree(os.path.join(patches, rel))
    os.unlink(os.path.join(patches, "series.lock"))
    for rel, (files_in, series) in PATCHED_PROJECTS.items():
        repo = os.path.join(top, rel)
        init_repo(repo, files_in)
        for number, edits in enumerate(series, 1):
            write(os.path.join(patches, rel, "%04d-change.patch" % number), make_patch(repo, edits))
    tool = os.path.join(patches, "apply.py")
    for command in ("record", "apply"):
        result = run_tool(tool, command, "--top", top)
        if result.returncode:
            raise AssertionError("apply.py %s: %s%s" % (command, result.stdout, result.stderr))
    # Kernel stage from explicit synthetic artefacts.
    inputs = make_kernel_inputs(os.path.join(top, "kernel-out"))
    result = run_tool(os.path.join(device, "tools", "stage-kernel.py"),
                      *stage_args(inputs, os.path.join(top, "device", "fyt", "ums512_1h10-kernel"), device))
    if result.returncode:
        raise AssertionError("stage-kernel.py: %s%s" % (result.stdout, result.stderr))
    return device


def clean_env(extra=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith(("FYT_", "BOARD_", "TARGET_", "MAKE"))}
    env.update(extra or {})
    return env


def run_make(top, variant="userdebug", env=None, args=()):
    result = subprocess.run(["make", "-s", "-C", top, "-f", "driver.mk", "TARGET_BUILD_VARIANT=" + variant, *args],
                            capture_output=True, text=True, env=clean_env(env))
    values = {}
    for line in result.stdout.splitlines():
        if line.startswith("FYTVAR "):
            key, _, value = line[7:].partition("=")
            values[key] = value
    return result, values


COMPONENT_PATHS = ("vendor/librehu/fytmcud", "vendor/librehu/reversecam", "vendor/librehu/agdspd",
                   "vendor/librehu/fyt-audio-hal", "vendor/librehu/fyt-bluetooth-hal")


def stage_commits(top):
    """{kernel-head, modules-head, driver-commit} of the synthetic tree's kernel stage manifest."""
    with open(os.path.join(top, "device", "fyt", "ums512_1h10-kernel", "fyt-kernel-stage.sha256"),
              encoding="utf-8") as source:
        lines = source.read().splitlines()
    return {key: line.split()[2] for line in lines for key in ("kernel-head", "modules-head", "driver-commit")
            if line.startswith("# %s " % key)}


def release_manifest_text(pins, record):
    """A release manifest as release-manifest.py generate writes it: a header comment with the one
    kernel-stage record, then one project per pinned path."""
    rows = "".join('  <project path="%s" name="%s" remote="fyt-open" revision="%s" />\n'
                   % (rel, rel.replace("/", "_"), revision) for rel, revision in sorted(pins.items()))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<!--\n    RELEASE manifest (synthetic test tree)\n\n'
            "    kernel-stage kernel-head %s modules-head %s driver-commit %s\n-->\n<manifest>\n"
            '  <remote name="fyt-open" fetch="https://github.com/open-fyt7862/" />\n\n%s</manifest>\n'
            % (record["kernel-head"], record["modules-head"], record["driver-commit"], rows))


def commit_sources(top, message="sources"):
    """Make the device, vendor and component projects of a synthetic tree clean git commits and write the
    one release manifest (.repo/local_manifests/fyt-release.xml) that pins them, the patched projects
    at their series.lock input commits, and records the kernel stage's commits; return the pins."""
    pins = {}
    for rel in ("device/fyt/ums512_1h10", "vendor/fyt/ums512_1h10") + COMPONENT_PATHS:
        repo = os.path.join(top, rel)
        if not os.path.isdir(os.path.join(repo, ".git")):
            git(repo, "init", "-q")
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "--allow-empty", "-m", message)
        pins[rel] = git(repo, "rev-parse", "HEAD")
    with open(os.path.join(top, "device", "fyt", "ums512_1h10", "patches", "series.lock"), encoding="utf-8") as source:
        for project in json.load(source)["projects"]:
            pins[project["path"]] = project["inputCommit"]
    write(os.path.join(top, ".repo", "local_manifests", "fyt-release.xml"),
          release_manifest_text(pins, stage_commits(top)))
    return pins


def pins_md(components, kernel_head=KERNEL_HEAD, modules_head=MODULES_HEAD, driver=DRIVER_COMMIT, extra=""):
    """The parent's references/pins.md machine-readable block with the rows release-manifest.py reads."""
    rows = [("fyt-kernel-drivers.commit", driver), ("fyt6315-kernel-head", kernel_head),
            ("fyt6315-modules-head", modules_head)] + sorted(components.items())
    body = "".join("| `%s` | `%s` |\n" % row for row in rows)
    return ("# Source pins\n\n<!-- k515-pins:begin -->\n| Key | Value |\n|---|---|\n%s%s<!-- k515-pins:end -->\n"
            % (body, extra))
