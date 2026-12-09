#!/usr/bin/env python3
# Copyright (C) 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
"""Check a unit folder against the template.

usage: check-unit.py [<unit> ...]   (default: every folder under units/)

- units/<unit>/proprietary-files.txt has exactly the template's entries (same order), each with a sha1 pin.
  An entry may be commented out ("# missing in this firmware: ...") when the template line is marked optional.
- unit.mk sets every required FYT_UNIT_* variable (no empty values).
Exit status 1 on any problem.
"""
import os, re, sys

DEV = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "../.."))
REQUIRED = ("STOCK_BUILD PANEL DENSITY AAPT_PREF_CONFIG SUPER_SIZE ELABLE_SIZE BOOT_SIZE RECOVERY_SIZE "
            "CACHE_SIZE DTBO_SIZE PRODUCT_BRAND PRODUCT_MODEL PRODUCT_MANUFACTURER").split()


def entries(path, pinned):
    out = []
    for line in open(path).read().splitlines():
        s = line.strip()
        m = re.match(r"^# missing in this firmware: (.*)$", s)
        if m:
            out.append((m.group(1), None)); continue
        if not s or s.startswith("#"):
            continue
        if pinned:
            spec, sep, pin = s.rpartition("|")
            if not sep or not re.fullmatch(r"[0-9a-f]{40}", pin):
                spec, pin = s, ""
            out.append((spec, pin))
        else:
            out.append((s, None))
    return out


def optional_specs(path):
    """Template lines preceded by a comment mentioning 'optional' in the same block."""
    opt, block = set(), False
    for line in open(path).read().splitlines():
        s = line.strip()
        if not s:
            block = False
        elif s.startswith("#"):
            block = block or "optional" in s.lower()
        elif block:
            opt.add(s)
    return opt


def check(unit):
    problems = []
    d = os.path.join(DEV, "units", unit)
    tmpl = [s for s, _ in entries(os.path.join(DEV, "proprietary-files.txt"), False)]
    optional = optional_specs(os.path.join(DEV, "proprietary-files.txt"))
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
    mk = open(os.path.join(d, "unit.mk")).read()
    for v in REQUIRED:
        m = re.search(r"^FYT_UNIT_%s\s*:?=[ \t]*(\S.*)?$" % v, mk, re.M)
        if not m or not m.group(1) or m.group(1).lstrip().startswith("#"):
            problems.append("unit.mk: FYT_UNIT_%s is not set" % v)
    for f in ("system.prop", "goodix-ts.kl"):
        if not os.path.exists(os.path.join(d, f)):
            problems.append("missing " + f)
    sp = os.path.join(d, "system.prop")
    if os.path.exists(sp) and not re.search(r"^ro\.fyt\.mcu_type=\d+$", open(sp).read(), re.M):
        problems.append("system.prop: ro.fyt.mcu_type=<n> not set (com.syu.ms needs it)")
    return problems


def main():
    units = sys.argv[1:] or sorted(u for u in os.listdir(os.path.join(DEV, "units"))
                                   if os.path.exists(os.path.join(DEV, "units", u, "unit.mk")))
    bad = 0
    for u in units:
        p = check(u)
        print("%s: %s" % (u, "ok" if not p else "%d problem(s)" % len(p)))
        for x in p:
            print("  - " + x)
        bad |= bool(p)
    sys.exit(bad)


if __name__ == "__main__":
    main()
