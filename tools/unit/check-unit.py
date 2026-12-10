#!/usr/bin/env python3
# Copyright (C) 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
"""Check a unit folder against the template.

usage: check-unit.py [--require-images] [<unit> ...]   (default: every folder under units/)

- device and vendor `units/<unit>/` folders must form a matched pair; the vendor Android.mk is guarded by
  ifeq ($(TARGET_PRODUCT),lineage_<unit>) (every unit shares TARGET_DEVICE ums512_1h10);
- units/<unit>/proprietary-files.txt has exactly the template's entries (same order), each with a sha1 pin;
  An entry may be commented out ("# missing in this firmware: ...") when the template line is marked optional.
- BoardConfig.mk sets every required FYT_UNIT_* variable (no empty values);
- device.mk and the lunch file lineage_<unit>.mk exist; the name uses only [a-z0-9_].
Exit status 1 on any problem.
"""
import hashlib, json, os, re, sys

DEV = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
VENDOR_CANDIDATES = (
    os.path.normpath(os.path.join(DEV, "../../../vendor/fyt/ums512_1h10")),
    os.path.normpath(os.path.join(DEV, "../android_vendor_fyt_ums512_1h10")),
    os.path.normpath(os.path.join(DEV, "../android_vendor_fyt_ums512_1h10-lineage-21-kernel4.14")),
    os.path.normpath(os.path.join(DEV, "../android_vendor_fyt_ums512_1h10-lineage-17.1")),
)
REQUIRED = ("STOCK_BUILD FIRMWARE FIRMWARE_SHA256 PANEL DENSITY AAPT_PREF_CONFIG SUPER_SIZE ELABLE_SIZE "
            "BOOT_SIZE RECOVERY_SIZE CACHE_SIZE DTBO_SIZE PRODUCT_BRAND PRODUCT_MODEL PRODUCT_MANUFACTURER").split()
NUMERIC = ("SUPER_SIZE ELABLE_SIZE BOOT_SIZE RECOVERY_SIZE CACHE_SIZE DTBO_SIZE").split()


def read_text(path):
    with open(path, encoding="utf-8") as source:
        return source.read()


def entries(path, pinned):
    out = []
    for line in read_text(path).splitlines():
        s = line.strip()
        m = re.match(r"^# missing in this firmware: (.*)$", s)
        if m:
            out.append((m.group(1), None)); continue
        if not s or s.startswith("#"):
            continue
        if pinned:
            # "spec|sha1", or "spec|stock sha1|sha1 after blob_fixup" (extract-utils); keep the last.
            spec, *pins = s.split("|")
            if not pins or len(pins) > 2 or not all(re.fullmatch(r"[0-9a-f]{40}", p) for p in pins):
                spec, pins = s, [""]
            out.append((spec, pins[-1]))
        else:
            out.append((s, None))
    return out


def optional_specs(path):
    """Template lines preceded by a comment mentioning 'optional' in the same block."""
    opt, block = set(), False
    for line in read_text(path).splitlines():
        s = line.strip()
        if not s:
            block = False
        elif s.startswith("#"):
            block = block or "optional" in s.lower()
        elif block:
            opt.add(s)
    return opt


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def vendor_root():
    if os.environ.get("FYT_VENDOR_DIR"):
        return os.environ["FYT_VENDOR_DIR"] if os.path.isdir(os.environ["FYT_VENDOR_DIR"]) else None
    return next((path for path in VENDOR_CANDIDATES if os.path.isdir(path)), None)


def android_mk_guard(unit):
    """The guard setup-makefiles.sh writes around a unit's vendor Android.mk."""
    return "ifeq ($(TARGET_PRODUCT),lineage_%s)" % unit


def check_vendor(unit, require_images, values):
    problems = []
    root = vendor_root()
    if root is None:
        return ["matching vendor repository not found"]
    directory = os.path.join(root, "units", unit)
    for name in ("Android.bp", "Android.mk", "BoardConfigVendor.mk", "ums512_1h10-vendor.mk",
                 "proprietary", "prebuilt/SHA256SUMS", "prebuilt/release.txt", "PROVENANCE.json"):
        if not os.path.exists(os.path.join(directory, name)):
            problems.append("vendor unit missing " + name)
    android_mk = os.path.join(directory, "Android.mk")
    if os.path.isfile(android_mk):
        # Every unit shares TARGET_DEVICE, so the Make modules must be guarded by the unit's lunch product.
        lines = read_text(android_mk).splitlines()
        if lines.count(android_mk_guard(unit)) != 1 or any("TARGET_DEVICE" in line for line in lines):
            problems.append("vendor Android.mk must be guarded by exactly one '%s' (run setup-makefiles.sh)"
                            % android_mk_guard(unit))
    sums = os.path.join(directory, "prebuilt", "SHA256SUMS")
    if os.path.isfile(sums):
        expected = {}
        for line in read_text(sums).splitlines():
            if line and not line.startswith("#"):
                value, name = line.split(None, 1)
                expected[name] = value
        for name, value in expected.items():
            path = os.path.join(directory, "prebuilt", name)
            if not os.path.isfile(path):
                if require_images:
                    problems.append("vendor prebuilt missing " + name)
            elif digest(path) != value:
                problems.append("vendor prebuilt SHA-256 mismatch: " + name)
    provenance_path = os.path.join(directory, "PROVENANCE.json")
    if os.path.isfile(provenance_path):
        try:
            with open(provenance_path, encoding="utf-8") as source:
                provenance = json.load(source)
        except (OSError, ValueError) as error:
            problems.append("vendor PROVENANCE.json is invalid: %s" % error)
            provenance = {}
        if provenance.get("unit") != unit:
            problems.append("vendor provenance unit does not match " + unit)
        if values.get("STOCK_BUILD") and str(provenance.get("stockBuild")) != values["STOCK_BUILD"]:
            problems.append("vendor provenance stockBuild does not match BoardConfig.mk")
        package = provenance.get("officialPackage", {})
        if values.get("FIRMWARE_SHA256") and package.get("sha256") != values["FIRMWARE_SHA256"]:
            problems.append("vendor provenance firmware SHA-256 does not match BoardConfig.mk")
        images = provenance.get("images", {})
        for name, value in expected.items() if 'expected' in locals() else ():
            if images.get(name, {}).get("sha256") != value:
                problems.append("vendor provenance image hash differs from SHA256SUMS: " + name)
    return problems


def check(unit, require_images=False):
    problems = []
    d = os.path.join(DEV, "units", unit)
    if not re.fullmatch(r"[a-z0-9]+(_[a-z0-9]+)*", unit):
        problems.append("unit name must be lower case letters, digits and underscores (it is part of the lunch target)")
    tmpl = [s for s, _ in entries(os.path.join(DEV, "common", "proprietary-files.txt"), False)]
    optional = optional_specs(os.path.join(DEV, "common", "proprietary-files.txt"))
    got = entries(os.path.join(d, "proprietary-files.txt"), True)
    if [s for s, _ in got] != tmpl:
        a, b = set(tmpl), set(s for s, _ in got)
        problems.append("blob list differs from the template: only in template %s; only in unit %s"
                        % (sorted(a - b), sorted(b - a)))
    for spec, pin in got:
        if pin is None and spec not in optional:
            problems.append("required blob missing in this firmware: " + spec)
        elif pin == "":
            problems.append("no sha1 pin: " + spec)
    mk = read_text(os.path.join(d, "BoardConfig.mk"))
    values = {}
    for v in REQUIRED:
        m = re.search(r"^FYT_UNIT_%s\s*:?=[ \t]*(\S.*)?$" % v, mk, re.M)
        if not m or not m.group(1) or m.group(1).lstrip().startswith("#"):
            problems.append("BoardConfig.mk: FYT_UNIT_%s is not set" % v)
        else:
            values[v] = m.group(1).strip()
    if values.get("FIRMWARE_SHA256") and not re.fullmatch(r"[0-9a-f]{64}", values["FIRMWARE_SHA256"]):
        problems.append("BoardConfig.mk: FYT_UNIT_FIRMWARE_SHA256 must be 64 lower-case hex characters")
    for v in NUMERIC:
        if values.get(v) and not re.fullmatch(r"[1-9][0-9]*", values[v]):
            problems.append("BoardConfig.mk: FYT_UNIT_%s must be a positive integer" % v)
    for f in ("device.mk", "lineage_%s.mk" % unit, "system.prop", "goodix-ts.kl", "apps-disabled.txt"):
        path = os.path.join(d, f)
        if not os.path.exists(path):
            problems.append("missing " + f)
        elif "TODO" in read_text(path):
            problems.append(f + ": unresolved TODO")
    lunch = os.path.join(d, "lineage_%s.mk" % unit)
    if os.path.exists(lunch):
        text = read_text(lunch)
        if not re.search(r"^PRODUCT_NAME\s*:=\s*lineage_%s\s*$" % re.escape(unit), text, re.M):
            problems.append("lineage_%s.mk: PRODUCT_NAME must be lineage_%s" % (unit, unit))
        if not re.search(r"^PRODUCT_DEVICE\s*:=\s*ums512_1h10\s*$", text, re.M):
            problems.append("lineage_%s.mk: PRODUCT_DEVICE must stay ums512_1h10 (FYT recovery checks it)" % unit)
    sp = os.path.join(d, "system.prop")
    if os.path.exists(sp):
        props = read_text(sp)
        if not re.search(r"^ro\.fyt\.mcu_type=\d+$", props, re.M):
            problems.append("system.prop: ro.fyt.mcu_type=<n> not set (com.syu.ms needs it)")
        if not re.search(r"^ro\.fyt\.unit\.overscan=-?\d+,-?\d+,-?\d+,-?\d+$", props, re.M):
            problems.append("system.prop: ro.fyt.unit.overscan=<l,t,r,b> not set")
    problems.extend(check_vendor(unit, require_images, values))
    return problems


def main():
    args = sys.argv[1:]
    require_images = False
    if "--require-images" in args:
        args.remove("--require-images")
        require_images = True
    if any(arg.startswith("-") for arg in args):
        sys.exit("usage: check-unit.py [--require-images] [<unit> ...]")
    units = args or sorted(u for u in os.listdir(os.path.join(DEV, "units"))
                           if os.path.exists(os.path.join(DEV, "units", u, "BoardConfig.mk")))
    bad = 0
    for u in units:
        p = check(u, require_images=require_images)
        print("%s: %s" % (u, "ok" if not p else "%d problem(s)" % len(p)))
        for x in p:
            print("  - " + x)
        bad |= bool(p)
    sys.exit(bad)


if __name__ == "__main__":
    main()
