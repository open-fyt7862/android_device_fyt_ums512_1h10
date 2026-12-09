#!/usr/bin/env python3
"""Generate and check `ueventd.ums512_1h10.rc` (init-selinux.md §4.2; gate V-IN-03).

Generate: substitute the template's placeholders and write the product file.
  <N_name>        the `mmcblk0p` number of GPT partition `name` (from --gpt)
  <fm_hal_group>  --fm-hal-group (default `system` while RD-1 is open; `radio` is refused, CC-L14)
  <anything else> a value given with --set 'anything else=VALUE' (the gate-recorded sysfs paths of
                  SE-1, BT-A1, BL-1). A line whose placeholder has no value is an error, so the
                  product file never carries a guessed path; keep such a line commented out until
                  its gate records the value.

Check (--check, also run on every generated file before it is written):
  V-IN-03     every line naming /dev/block/mmcblk0p<N> ends in `# <partition>` and the GPT maps
              that partition to <N>; each partition appears once
  placeholder no `<...>` remains outside comments
  block DAC   l_agdsp 0640 root audio; wcnmodem, gnssmodem, prodnv, socko 0640 root system, each
              exactly once; a per-unit or protected partition, the whole disk, mmcblk0boot0/1 and
              mmcblk0rpmb may only appear as 0600 root root; no other partition has a node line
  nodes       the §4.2 character-device lines (ttyS2, i2c-4, gpiochip*, sprd_sensor, sprd_image,
              ttyBT0, ttyS0, i2c-3, i2c-0/1/2/5, sprd_vsp, sprd_jpg) with their exact DAC; a `[...]`
              pattern without `*` is refused because ueventd matches it literally
  sysfs       the fyt-ioctrl rules (radio/{power,antenna,reset} with <fm_hal_group>, amp_mute,
              dsp_reset); no bt_power rule (path B ships it in its own file); gate-recorded rules
              (audcp_boot, rfkill, backlight) are reported as pending until present
  fm group    <fm_hal_group> is never `radio`, and equals --fm-hal-group

This is a host check of the file; it does not replace UE-1 (the pinned ueventd applies `bind`/
`change` rules and accepts `/` in the attribute) or the on-unit `ls -l` of AN-1.

GPT input (--gpt): `name /dev/block/mmcblk0pN [size]` lines (research/unit-dumps/*/partitions/
sizes.txt), or `ls -l by-name` lines (`... name -> /dev/block/mmcblk0pN`).

Usage:
  gen-ueventd.py --gpt FILE --template IN -o OUT [--set KEY=VALUE ...] [--fm-hal-group G]
  gen-ueventd.py --gpt FILE --check RC [--fm-hal-group G]

Exit status: 0 pass, 1 rule violation, 2 usage or I/O error. Python stdlib only; no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

GATE_NOTE = "host-structural only: UE-1 (pinned ueventd semantics) and the AN-1 on-unit DAC check are still required"

BLOCK_DAC = {"l_agdsp": ("0640", "root", "audio"), "wcnmodem": ("0640", "root", "system"),
             "gnssmodem": ("0640", "root", "system"), "prodnv": ("0640", "root", "system"),
             "socko": ("0640", "root", "system")}
PERUNIT = ("miscdata", "l_fixnv1", "l_fixnv2", "l_runtimenv1", "l_runtimenv2", "persist", "fytdata", "lsecdata")
PROTECTED = ("uboot", "uboot_bak", "sml", "sml_bak", "trustos", "trustos_bak", "teecfg", "teecfg_bak", "recovery",
             "dtbo", "boot", "vbmeta", "vbmeta_bak", "vbmeta_system", "vbmeta_vendor", "odmko", "l_modem", "l_deltanv",
             "l_gdsp", "l_ldsp", "l_cdsp", "pm_sys", "logo", "fbootlogo", "uboot_log", "sysdumpdb", "oem", "lsecfs")
PROTECTED_NODES = ("/dev/block/mmcblk0", "/dev/block/mmcblk0boot0", "/dev/block/mmcblk0boot1",
                   "/dev/block/mmcblk0rpmb")
FM = "<fm_hal_group>"
NODES = {
    "/dev/ttyS2": ("0660", "root", "vendor_fyt_mcu"),
    "/dev/i2c-4": ("0660", "root", FM),
    "/dev/gpiochip*": ("0660", "root", "camera"),
    "/dev/sprd_sensor": ("0660", "cameraserver", "camera"),
    "/dev/sprd_image": ("0660", "cameraserver", "camera"),
    "/dev/ttyBT0": ("0660", "bluetooth", "bluetooth"),
    "/dev/ttyS0": ("0660", "bluetooth", "bluetooth"),
    "/dev/i2c-3": ("0660", "root", "system_ext_fyt_mfi"),
    "/dev/i2c-0": ("0600", "root", "root"), "/dev/i2c-1": ("0600", "root", "root"),
    "/dev/i2c-2": ("0600", "root", "root"), "/dev/i2c-5": ("0600", "root", "root"),
    "/dev/sprd_vsp": ("0600", "root", "root"), "/dev/sprd_jpg": ("0600", "root", "root"),
}
IOCTRL = "/sys/devices/platform/fyt-ioctrl"
SYSFS = {
    (IOCTRL, "radio/power"): ("0660", "root", FM),
    (IOCTRL, "radio/antenna"): ("0660", "root", FM),
    (IOCTRL, "radio/reset"): ("0660", "root", FM),
    (IOCTRL, "amp_mute"): ("0660", "system", "system"),
    (IOCTRL, "dsp_reset"): ("0660", "system", "system"),
}
FORBIDDEN_SYSFS = ((IOCTRL, "bt_power"),)
# Gate-recorded rules: attribute -> (mode, user, group, gate).
PENDING_SYSFS = {"stop": ("0220", "audio", "audio", "SE-1"), "agdsp": ("0220", "audio", "audio", "SE-1"),
                 "start": ("0220", "audio", "audio", "SE-1"), "state": ("0660", "bluetooth", "bluetooth", "BT-A1"),
                 "brightness": ("0660", "system", "system", "BL-1")}
KEYWORDS = ("firmware_directories", "external_firmware_handler", "modalias_handling",
            "uevent_socket_rcvbuf_size", "parallel_restorecon", "parallel_restorecon_dir")
# Two spellings: <key> (template convention above) and @GEN:<gate>:<key>@ (device tree convention,
# refused by its sepolicy.mk at build time). @GEN:S-1:mmcblk0p:<partition>@ is the GPT number.
PLACEHOLDER_RE = re.compile(r"<([^<>]+)>|@GEN:([A-Z0-9-]+):([^@]+)@")


def _ph_key(m):
    if m.group(1) is not None:
        return m.group(1)
    gate, key = m.group(2), m.group(3)
    if gate == "S-1" and key.startswith("mmcblk0p:"):
        return "N_" + key.split(":", 1)[1]
    return key


class Error(Exception):
    pass


def parse_gpt(text):
    gpt, nums = {}, {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("total"):
            continue
        m = (re.match(r"^([A-Za-z0-9_]+)\s+/dev/block/mmcblk0p(\d+)(?:\s+\d+)?\s*$", line)
             or re.match(r"^.*\s([A-Za-z0-9_]+)\s+->\s+/dev/block/mmcblk0p(\d+)\s*$", line))
        if not m:
            if re.match(r"^\S+\s+/dev/block/mmcblk0(boot[01]|rpmb)?(\s+\d+)?$", line):
                continue  # whole disk, boot areas, RPMB: not GPT partitions
            if " -> " in line or "/dev/block/" in line:
                raise Error("gpt line %d not understood: %s" % (n, line))
            continue
        name, num = m.group(1), int(m.group(2))
        if name in gpt and gpt[name] != num:
            raise Error("gpt: %s listed twice (%d, %d)" % (name, gpt[name], num))
        if num in nums and nums[num] != name:
            raise Error("gpt: mmcblk0p%d is both %s and %s" % (num, nums[num], name))
        gpt[name], nums[num] = num, name
    if not gpt:
        raise Error("gpt: no partitions found")
    return gpt


def split_comment(line):
    body, _, comment = line.partition("#")
    return body.strip(), comment.strip()


def generate(template, gpt, values, fm_group):
    if fm_group == "radio":
        raise Error("fm_hal_group must not be AOSP radio (CC-L14)")
    out, errors = [], []
    for n, raw in enumerate(template.splitlines(), 1):
        body, comment = split_comment(raw)

        def sub(m, n=n):
            key = _ph_key(m)
            if key.startswith("N_"):
                part = key[2:]
                if part not in gpt:
                    errors.append("template line %d: partition %s not in the GPT" % (n, part))
                    return m.group(0)
                return str(gpt[part])
            if key == "fm_hal_group":
                return fm_group
            if key in values:
                return values[key]
            errors.append("template line %d: no value for <%s> (record it with its gate, then --set)" % (n, key))
            return m.group(0)

        if body:
            new_body = PLACEHOLDER_RE.sub(sub, raw.partition("#")[0])
            out.append(new_body + (("#" + raw.partition("#")[2]) if "#" in raw else ""))
        else:
            out.append(raw)
    if errors:
        raise Error("\n".join(errors))
    return "\n".join(out) + "\n"


def check(text, gpt, fm_group="system_ext_fyt_i2c4"):
    errors, pending = [], []

    def err(n, msg):
        errors.append("line %d: %s" % (n, msg) if n else msg)

    if fm_group == "radio":
        err(0, "fm_hal_group must not be AOSP radio (CC-L14)")
    nodes, sysfs, parts = {}, {}, {}
    deferred = set()
    for n, raw in enumerate(text.splitlines(), 1):
        body, comment = split_comment(raw)
        if not body:
            continue
        phs = list(PLACEHOLDER_RE.finditer(body))
        for m in phs:
            err(n, "unresolved placeholder %s (fill it from its gate record)" % m.group(0))
        f = body.split()
        if phs:
            # Counted as present-but-unresolved so the same gap is not reported twice.
            for m in phs:
                k = _ph_key(m)
                if k.startswith("N_"):
                    deferred.add(k[2:])
            if len(f) == 5:
                deferred.add(f[1].split("/")[-1])
            elif comment:
                deferred.add(comment.split()[0])
            continue
        if f[0] in KEYWORDS or raw[:1].isspace() and f[0] in KEYWORDS:
            continue
        if f[0].startswith("/dev/"):
            if len(f) != 4:
                err(n, "device line needs 'node mode user group': %s" % body)
                continue
            node, dac = f[0], tuple(f[1:])
            if not re.fullmatch(r"0[0-7]{3}", dac[0]):
                err(n, "%s has invalid mode %s" % (node, dac[0]))
            elif int(dac[0], 8) & 0o007:
                err(n, "%s grants world DAC bits: %s" % (node, dac[0]))
            is_partition = re.fullmatch(r"/dev/block/mmcblk0p(\d+)", node)
            if node not in NODES and not is_partition and node not in PROTECTED_NODES:
                err(n, "%s is not an allowlisted §4.2 device rule" % node)
            if "[" in node and "*" not in node:
                err(n, "%s: ueventd matches a name without '*' literally; list each node" % node)
            if node in nodes:
                err(n, "%s already at line %d" % (node, nodes[node][1]))
            nodes[node] = (dac, n)
            m = re.fullmatch(r"/dev/block/mmcblk0p(\d+)", node)
            if m:
                name = comment.split()[0] if comment else ""
                if not name:
                    err(n, "%s needs a '# <partition>' comment (V-IN-03)" % node)
                    continue
                if name not in gpt:
                    err(n, "%s: partition %s is not in the GPT" % (node, name))
                elif gpt[name] != int(m.group(1)):
                    err(n, "%s claims %s, but the GPT has %s at mmcblk0p%d (V-IN-03)" % (
                        node, name, name, gpt[name]))
                if name in parts:
                    err(n, "partition %s already at line %d" % (name, parts[name][1]))
                parts[name] = (dac, n)
                if name in BLOCK_DAC:
                    if dac != BLOCK_DAC[name]:
                        err(n, "%s: %s, §4.2 requires %s" % (name, " ".join(dac), " ".join(BLOCK_DAC[name])))
                elif name in PERUNIT or name in PROTECTED:
                    if dac != ("0600", "root", "root"):
                        err(n, "%s is per-unit/protected: only 0600 root root is allowed, not %s" % (
                            name, " ".join(dac)))
                else:
                    err(n, "%s (%s) has no §4.2 node rule" % (node, name))
            elif re.match(r"/dev/block/mmcblk", node):
                if node in PROTECTED_NODES:
                    if dac != ("0600", "root", "root"):
                        err(n, "%s: only 0600 root root is allowed, not %s" % (node, " ".join(dac)))
                else:
                    err(n, "%s has no §4.2 node rule" % node)
        elif f[0].startswith("/sys/"):
            if len(f) != 5:
                err(n, "sysfs line needs 'path attr mode user group': %s" % body)
                continue
            key = (f[0], f[1])
            if key in sysfs:
                err(n, "%s %s already at line %d" % (key + (sysfs[key][1],)))
            sysfs[key] = (tuple(f[2:]), n)
        else:
            err(n, "unrecognised line: %s" % body)

    def resolve(dac):
        return tuple(fm_group if x == FM else x for x in dac)

    for name, dac in BLOCK_DAC.items():
        if name not in parts and name not in deferred:
            err(0, "no node line for %s (want %s)" % (name, " ".join(dac)))
    for node, dac in NODES.items():
        got = nodes.get(node)
        if not got:
            err(0, "no line for %s (want %s)" % (node, " ".join(resolve(dac))))
        elif got[0] != resolve(dac):
            err(got[1], "%s: %s, §4.2 requires %s" % (node, " ".join(got[0]), " ".join(resolve(dac))))
    for key, dac in SYSFS.items():
        got = sysfs.get(key)
        if not got:
            err(0, "no sysfs rule for %s %s (want %s)" % (key + (" ".join(resolve(dac)),)))
        elif got[0] != resolve(dac):
            err(got[1], "%s %s: %s, §4.2 requires %s" % (key + (" ".join(got[0]), " ".join(resolve(dac)))))
    for key in FORBIDDEN_SYSFS:
        if key in sysfs:
            err(sysfs[key][1], "%s %s belongs only to the path-B file ueventd.fyt-bt-path-b.rc" % key)
    pending_boot_paths = set()
    for attr, (mode, user, group, gate) in PENDING_SYSFS.items():
        hits = [(k, v) for k, v in sysfs.items() if k[1] == attr or k[1].endswith("/" + attr)]
        if not hits and attr not in deferred:
            pending.append("%s rule (%s %s %s) pending gate %s" % (attr, mode, user, group, gate))
        for k, (dac, n) in hits:
            if not k[0].startswith("/sys/devices/"):
                err(n, "%s must use the resolved /sys/devices path" % (k[0],))
            if attr in ("stop", "agdsp", "start"):
                pending_boot_paths.add(k[0])
            if attr == "state" and not k[0].endswith("/rfkill/rfkill*"):
                err(n, "%s must end in /rfkill/rfkill*" % k[0])
            if attr == "brightness" and not k[0].endswith("/backlight/sprd_backlight"):
                err(n, "%s must end in /backlight/sprd_backlight" % k[0])
            if dac != (mode, user, group):
                err(n, "%s %s: %s, §4.2 requires %s %s %s" % (k[0], k[1], " ".join(dac), mode, user, group))
    if len(pending_boot_paths) > 1:
        err(0, "SE-1 stop/agdsp/start rules must share one sysfs device path")
    for key, (dac, n) in sysfs.items():
        if key in SYSFS or key[1] in PENDING_SYSFS or key[1].split("/")[-1] in PENDING_SYSFS:
            continue
        err(n, "sysfs rule %s %s is not in §4.2" % key)
    return errors, pending


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--gpt", required=True)
    ap.add_argument("--template")
    ap.add_argument("-o", "--output")
    ap.add_argument("--check", metavar="RC")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    ap.add_argument("--fm-hal-group", default="system_ext_fyt_i2c4")
    args = ap.parse_args(argv)
    if bool(args.check) == bool(args.template):
        ap.error("give either --template (with -o) or --check")
    if args.template and not args.output:
        ap.error("--template needs -o")
    values = {}
    for kv in args.set:
        k, sep, v = kv.partition("=")
        if not sep or not v or "<" in v or ">" in v:
            ap.error("bad --set %r" % kv)
        values[k] = v
    try:
        with open(args.gpt, encoding="utf-8") as f:
            gpt = parse_gpt(f.read())
        if args.template:
            with open(args.template, encoding="utf-8") as f:
                text = generate(f.read(), gpt, values, args.fm_hal_group)
        else:
            with open(args.check, encoding="utf-8") as f:
                text = f.read()
    except (Error, OSError) as e:
        print("gen-ueventd: %s" % e, file=sys.stderr)
        return 2 if isinstance(e, OSError) else 1
    errors, pending = check(text, gpt, args.fm_hal_group)
    for e in errors:
        print("ERROR [ueventd] %s" % e)
    for p in pending:
        print("note: %s" % p)
    if errors:
        print("ueventd: FAIL (%d errors); %s" % (len(errors), GATE_NOTE))
        return 1
    if args.output:
        tmp = args.output + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, args.output)
    print("ueventd: structural PASS; %s" % GATE_NOTE)
    return 0


if __name__ == "__main__":
    sys.exit(main())
