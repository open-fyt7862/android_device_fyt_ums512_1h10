#!/usr/bin/env python3
"""V-IN-02 and the init integration contract on an assembled `.rc` set (init-selinux.md §3).

Host structural check only. It parses the vendor and system_ext `.rc` files that one product
installs (the board `.rc`, the generated `fyt.modules.rc`, and every project module's `init_rc`)
and checks them against the trigger table and the bounded-wait rule. It does not boot anything:
AN-1/AN-2 (service state and zero `avc: denied` on the unit) and V-IN-01 (`dmesg` timing) remain
the runtime gates.

Rules (ERROR lines; exit 1 if any):
  bounded   no `wait_for_prop`; `wait` always carries a timeout; no `exec_start`/`exec_background`;
            `exec` only as `exec u:r:vendor_modprobe:s0 -- /vendor/bin/fyt-modload <s> <list>`;
            every `on property:` trigger that starts a service has a bound: a paired
            `property:vendor.fyt.deadline.*` trigger starting the same service, or (only
            `vendor.reversecam.kms_released`) the `vendor.reversecam-kmsdeadline` oneshot
  modules   fyt.modules.rc: on early-init m0.list (10 s) then m1.list (30 s), on post-fs m2.list
            (30 s), each exactly once, nowhere else
  deadline  `start vendor.fyt-deadline` on early-init; the service is /vendor/bin/fyt-deadline,
            user system, group system, oneshot
  fytmcud   exactly one `vendor.fytmcud` definition; started only by `start vendor.fytmcud` on
            early-init in the board `.rc`, before the blocking module-load actions; class early_hal,
            user system, group system wakelock, restart_period 1, not critical; post-fs-data
            mkdir/setprop. Variant default: no `capabilities`, no `onrestart`.
            Variant fmwl1: exactly `capabilities BLOCK_SUSPEND` and
            `onrestart write /sys/power/wake_lock fytmcud_restart`, otherwise identical
  services  vendor.reversecam / reverseview / vendor.agdspd / vendor.fyt-audio-hal / vendor.fyt-deadline
            options and start triggers of the §3.2 table; no project service is `critical` or has
            `writepid`; every `start X` names a defined or AOSP service
  board     `on fs`: mkdir /mnt/vendor/prodnv and /mnt/vendor/socko before `mount_all
            /vendor/etc/fstab.${ro.hardware}`; post-fs-data wifi/bluetooth dirs; no chown/chmod of
            /sys/devices/platform/fyt-ioctrl (ueventd owns DAC, §4.2)
  fm        without --with-fm: no broadcastradio service (RD-1)

Usage:
  check-rc.py --board init.ums512_1h10.rc --modules fyt.modules.rc RC... [--variant default|fmwl1]
              [--with-fm] [--early-kms-fallback] [--json]

Exit status: 0 structural pass, 1 rule violation, 2 usage or I/O error.
Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

GATE_NOTE = "host-structural only: AN-1/AN-2 on the unit and V-IN-01 (dmesg bounds) are still required"

MODLOAD_RE = re.compile(r"^exec u:r:vendor_modprobe:s0 -- /vendor/bin/fyt-modload (\d+) (m[0-2]\.list)$")
MODULE_GROUPS = (("early-init", 10, "m0.list"), ("early-init", 30, "m1.list"), ("post-fs", 30, "m2.list"))
AOSP_SERVICES = {"vndservicemanager", "servicemanager", "hwservicemanager", "watchdogd", "ueventd",
                 "logd", "vold", "surfaceflinger", "zygote", "apexd", "vendor.hwcomposer-3"}
BOUNDED_BY_ONESHOT = {"vendor.reversecam.kms_released": "vendor.reversecam-kmsdeadline"}
DEADLINE_PRODUCERS = {"vendor.fyt.deadline.audio=1": "vendor.fyt-deadline"}
FYTMCUD_BRIDGE = ("capabilities BLOCK_SUSPEND", "onrestart write /sys/power/wake_lock fytmcud_restart")
RESERVED_AUDIO_SERVICES = {"vendor.audio-hal", "vendor.audio-hal-aidl", "vendor.audio-effect-hal-aidl"}

# §3.2 service contract: name -> (options that must be present, exactly), start triggers.
SERVICE_CONTRACT = {
    "vendor.fyt-deadline": {
        "path": "/vendor/bin/fyt-deadline",
        "require": {"user": "system", "group": "system", "oneshot": "", "disabled": ""},
        "start": ("early-init",)},
    "vendor.reversecam": {
        "path": "/vendor/bin/hw/vendor.librehu.reversecam-service",
        "require": {"class": "core", "user": "cameraserver", "group": "camera graphics system wakelock",
                    "restart_period": "1", "capabilities": "SYS_NICE",
                    "task_profiles": "ProcessCapacityHigh HighPerformance"},
        "start": ("post-fs",)},
    "reverseview": {
        "path": "/system_ext/bin/reverseview",
        "require": {"class": "core", "user": "system", "group": "graphics system", "restart_period": "1",
                    "capabilities": "SYS_NICE", "task_profiles": "ProcessCapacityHigh HighPerformance"},
        "start": ("post-fs",)},
    "vendor.agdspd": {
        "path": "/vendor/bin/agdspd",
        "require": {"class": "core", "user": "audio", "group": "audio system"},
        "start": ("post-fs",)},
    "vendor.fyt-audio-hal": {
        "path": None,
        "require": {"disabled": ""},
        "start": ("property:vendor.agdsp.state=ready", "property:vendor.agdsp.state=failed",
                  "property:vendor.fyt.deadline.audio=1")},
    "vendor.fytmcud": {
        "path": "/vendor/bin/fytmcud",
        "require": {"class": "early_hal", "user": "system", "group": "system wakelock vendor_fyt_mcu", "restart_period": "1"},
        "start": ("early-init",)},
}
POST_FS_DATA = (
    ("mkdir /data/vendor/reversecam 0770 cameraserver camera", "setprop vendor.reversecam.data_ready 1"),
    ("mkdir /data/vendor/fytmcu 0770 system system", "setprop vendor.fytmcu.data_ready 1"),
    ("mkdir /data/vendor/wifi 0770 wifi wifi",),
    ("mkdir /data/vendor/bluetooth 0770 bluetooth bluetooth",),
)


class Error(Exception):
    pass


class Section:
    def __init__(self, kind, header, file, line):
        self.kind, self.header, self.file, self.line = kind, header, file, line
        self.body = []  # (text, line)

    def where(self, line=None):
        return "%s:%d" % (self.file, line if line is not None else self.line)


class Service(Section):
    @property
    def name(self):
        return self.header[0]

    @property
    def path(self):
        return self.header[1] if len(self.header) > 1 else None

    def options(self):
        out = {}
        for text, _ in self.body:
            k, _, v = text.partition(" ")
            out.setdefault(k, []).append(v.strip())
        return out


def parse_rc(text, file):
    """init `.rc` subset: `service`, `on`, `import`; `\\` continuations; `#` comments."""
    sections, cur = [], None
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        n = i + 1
        raw = lines[i]
        while raw.endswith("\\") and i + 1 < len(lines):
            i += 1
            raw = raw[:-1] + " " + lines[i].strip()
        i += 1
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        s = " ".join(s.split())
        word = s.split(" ", 1)[0]
        if word == "service":
            parts = s.split()
            if len(parts) < 3:
                raise Error("%s:%d: service needs a name and a path" % (file, n))
            cur = Service("service", parts[1:], file, n)
            sections.append(cur)
        elif word == "on":
            trig = s[3:].strip()
            cur = Section("on", [t.strip() for t in trig.split("&&")], file, n)
            sections.append(cur)
        elif word == "import":
            cur = Section("import", [s[7:].strip()], file, n)
            sections.append(cur)
            cur = None
        else:
            if cur is None:
                raise Error("%s:%d: line outside a section: %s" % (file, n, s))
            cur.body.append((s, n))
    return sections


class Report:
    def __init__(self):
        self.errors = []
        self.notes = []

    def err(self, rule, where, msg):
        self.errors.append({"rule": rule, "where": where, "msg": msg})


def load(paths):
    out = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            out.append((p, parse_rc(f.read(), p)))
    return out


def check(files, board, modules, variant="default", with_fm=False, early_kms_fallback=False):
    """files: list of (path, sections) for every rc in the set (board and modules included)."""
    rep = Report()
    services, actions = {}, []
    for path, secs in files:
        for s in secs:
            if s.kind == "service":
                services.setdefault(s.name, []).append(s)
            elif s.kind == "on":
                actions.append(s)
            elif s.kind == "import":
                rep.notes.append("%s: import %s (not followed; list the file explicitly)" % (s.where(), s.header[0]))

    def starts(name):
        out = []
        for a in actions:
            for text, ln in a.body:
                if text == "start %s" % name:
                    out.append((a, ln))
        return out

    # bounded-wait rule --------------------------------------------------------------------
    for a in actions:
        for text, ln in a.body:
            cmd = text.split(" ", 1)[0]
            if cmd == "wait_for_prop":
                rep.err("bounded", a.where(ln), "wait_for_prop is forbidden: %s" % text)
            elif cmd == "wait":
                if len(text.split()) < 3:
                    rep.err("bounded", a.where(ln), "wait without a timeout: %s" % text)
            elif cmd in ("exec_start", "exec_background"):
                rep.err("bounded", a.where(ln), "%s is forbidden: %s" % (cmd, text))
            elif cmd == "exec":
                if not MODLOAD_RE.match(text):
                    rep.err("bounded", a.where(ln), "exec other than fyt-modload: %s" % text)
                elif os.path.abspath(a.file) != os.path.abspath(modules):
                    rep.err("modules", a.where(ln), "fyt-modload exec outside fyt.modules.rc")
    for svc_list in services.values():
        for s in svc_list:
            for text, ln in s.body:
                if text.startswith("onrestart exec") or text.startswith("onrestart wait"):
                    rep.err("bounded", s.where(ln), "unbounded onrestart command: %s" % text)
    for a in actions:
        deadline_headers = [t[len("property:"):] for t in a.header
                            if t.startswith("property:vendor.fyt.deadline.")]
        for key in deadline_headers:
            if key not in DEADLINE_PRODUCERS or a.header != ["property:" + key]:
                rep.err("bounded", a.where(), "unknown or compound deadline trigger: %s" % " && ".join(a.header))
        for text, ln in a.body:
            if text.startswith("setprop vendor.fyt.deadline."):
                rep.err("bounded", a.where(ln), "deadline properties are binary-owned, not rc-set: %s" % text)
        props = [t for t in a.header if t.startswith("property:")]
        if not props:
            continue
        for text, ln in a.body:
            if not text.startswith("start "):
                continue
            svc = text.split()[1]
            for p in props:
                condition = p[len("property:"):]
                pname = condition.split("=", 1)[0]
                if pname.startswith("vendor.fyt.deadline."):
                    continue
                bounded = any(
                    b is not a and b.header == ["property:" + key]
                    and any(x == "start %s" % svc for x, _ in b.body)
                    for b in actions for key in DEADLINE_PRODUCERS)
                one = BOUNDED_BY_ONESHOT.get(pname)
                if one and one in services and any("oneshot" == x for x, _ in services[one][0].body) and starts(one):
                    bounded = True
                if not bounded:
                    rep.err("bounded", a.where(ln), "start %s on %s has no deadline bound" % (svc, p))

    # module groups -------------------------------------------------------------------------
    mod_secs = [s for p, secs in files if os.path.abspath(p) == os.path.abspath(modules) for s in secs]
    seen = []
    for s in mod_secs:
        if s.kind == "service":
            rep.err("modules", s.where(), "fyt.modules.rc defines a service")
        if s.kind != "on":
            continue
        for text, ln in s.body:
            m = MODLOAD_RE.match(text)
            if not m:
                rep.err("modules", s.where(ln), "unexpected command in fyt.modules.rc: %s" % text)
                continue
            seen.append((" && ".join(s.header), int(m.group(1)), m.group(2), s.where(ln)))
    want = [(t, b, l) for t, b, l in MODULE_GROUPS]
    got = [(t, b, l) for t, b, l, _ in seen]
    if got != want:
        rep.err("modules", modules, "module groups %s, want %s" % (got, want))

    # board actions ----------------------------------------------------------------------------
    board_secs = [s for p, secs in files if os.path.abspath(p) == os.path.abspath(board) for s in secs]
    board_on = [s for s in board_secs if s.kind == "on"]
    for section in board_on:
        properties = [h for h in section.header if h.startswith("property:")]
        if properties and not (early_kms_fallback and section.header == ["property:vendor.reversecam.kms_released=1"]):
            rep.err("board", section.where(), "board rc property action is not allowlisted: %s" %
                    " && ".join(section.header))

    def board_cmds(trigger):
        return [(t, ln, s) for s in board_on if s.header == [trigger] for t, ln in s.body]

    fs = [t for t, _, _ in board_cmds("fs")]
    early_mount = "mount_all /vendor/etc/fstab.${ro.hardware} --early"
    late_mount = "mount_all /vendor/etc/fstab.${ro.hardware} --late"
    if early_mount not in fs:
        rep.err("board", board, "on fs: %s missing" % early_mount)
    else:
        mi = fs.index(early_mount)
        for d in ("/mnt/vendor/prodnv", "/mnt/vendor/socko"):
            want_l = "mkdir %s 0755 root root" % d
            if want_l not in fs[:mi]:
                rep.err("board", board, "on fs: '%s' must precede mount_all --early" % want_l)
    late_fs = [t for t, _, _ in board_cmds("late-fs")]
    if late_fs.count(late_mount) != 1:
        rep.err("board", board, "on late-fs: %s must appear exactly once" % late_mount)
    for a in actions:
        for text, ln in a.body:
            if re.match(r"^(chown|chmod)\b.*(?:^|\s)/(?:dev|sys)/", text):
                rep.err("board", a.where(ln), "project rc must not change /dev or /sys DAC: %s" % text)
            if re.match(r"^write\s+/(?:dev|sys)/", text):
                rep.err("board", a.where(ln), "project rc actions must not write /dev or /sys: %s" % text)
    for name in sorted(RESERVED_AUDIO_SERVICES & set(services)):
        rep.err("services", services[name][0].where(), "%s is reserved by AOSP audioserver.rc and bypasses FYT gates" % name)
    for svc_list in services.values():
        for s in svc_list:
            opts = s.options()
            if "critical" in opts:
                rep.err("services", s.where(), "%s is critical (a crash loop would reboot the unit)" % s.name)
            if "writepid" in opts:
                rep.err("services", s.where(), "%s uses writepid (task_profiles only)" % s.name)
            for text, line in s.body:
                touches_device = re.search(r"(?:^|\s)/(?:dev|sys)/", text) and re.match(
                    r"^(?:onrestart\s+)?(?:chown|chmod|write)\b", text)
                bridge_ok = s.name == "vendor.fytmcud" and variant == "fmwl1" and text in FYTMCUD_BRIDGE
                if touches_device and not bridge_ok:
                    rep.err("services", s.where(line), "%s carries an unauthorized /dev or /sys mutation: %s" % (
                        s.name, text))

    pfd = [t for a in actions if a.header == ["post-fs-data"] for t, _ in a.body]
    for group in POST_FS_DATA:
        idx = []
        for line in group:
            if line not in pfd:
                rep.err("services", "-", "on post-fs-data: '%s' missing" % line)
                idx = None
                break
            idx.append(pfd.index(line))
        if idx and idx != sorted(idx):
            rep.err("services", "-", "on post-fs-data: '%s' must precede '%s'" % group[:2])

    # service contract ---------------------------------------------------------------------------
    for name, c in SERVICE_CONTRACT.items():
        defs = services.get(name, [])
        if len(defs) != 1:
            rep.err("services", "-", "service %s defined %d times (want exactly 1)" % (name, len(defs)))
            if not defs:
                continue
        s = defs[0]
        if c["path"] and s.path != c["path"]:
            rep.err("services", s.where(), "%s runs %s, want %s" % (name, s.path, c["path"]))
        opts = s.options()
        for k, v in c["require"].items():
            got_v = opts.get(k)
            if got_v is None or got_v != [v]:
                rep.err("services", s.where(), "%s: option '%s %s' required, have %s" % (name, k, v, got_v))
        st = starts(name)
        triggers = sorted({" && ".join(a.header) for a, _ in st})
        if triggers != sorted(c["start"]):
            rep.err("services", s.where(), "%s started on %s, want %s" % (name, triggers or "nothing",
                                                                         sorted(c["start"])))
        if name == "vendor.fytmcud":
            for a, ln in st:
                if os.path.abspath(a.file) != os.path.abspath(board):
                    rep.err("fytmcud", a.where(ln), "start vendor.fytmcud belongs to the board .rc")
                module_actions = [m for m in actions if any("/vendor/bin/fyt-modload" in text
                                                            for text, _ in m.body)]
                if module_actions and actions.index(a) > min(actions.index(m) for m in module_actions):
                    rep.err("fytmcud", a.where(ln), "start vendor.fytmcud must be parsed before module-load actions")
            bridge = [t for t, _ in s.body if t in FYTMCUD_BRIDGE or t.startswith("capabilities")
                      or t.startswith("onrestart")]
            if variant == "default" and bridge:
                rep.err("fytmcud", s.where(), "default variant carries restart-bridge lines %s (FM-WL1 only)" % bridge)
            if variant == "fmwl1" and sorted(bridge) != sorted(FYTMCUD_BRIDGE):
                rep.err("fytmcud", s.where(), "FM-WL1 variant needs exactly %s, has %s" % (list(FYTMCUD_BRIDGE),
                                                                                         bridge))
            core = sorted(t for t, _ in s.body if t not in FYTMCUD_BRIDGE)
            want_core = sorted(["class early_hal", "user system", "group system wakelock vendor_fyt_mcu", "restart_period 1",
                                "interface aidl vendor.librehu.fytmcu.IFytMcu/default"])
            if core != want_core:
                rep.err("fytmcud", s.where(), "vendor.fytmcud options %s differ from the shared block %s" % (
                    core, want_core))

    # every start names a service ------------------------------------------------------------------
    for a in actions:
        for text, ln in a.body:
            if text.startswith("start ") and text.split()[1] not in services and text.split()[1] not in AOSP_SERVICES:
                rep.err("services", a.where(ln), "start of undefined service %s" % text.split()[1])

    # early-KMS fallback -------------------------------------------------------------------------
    hwc = services.get("vendor.hwcomposer-3", [])
    if early_kms_fallback:
        if not hwc or "override" not in hwc[0].options() or "disabled" not in hwc[0].options():
            rep.err("services", "-", "early-KMS fallback: vendor.hwcomposer-3 must be re-declared override + disabled")
        if sorted({" && ".join(a.header) for a, _ in starts("vendor.hwcomposer-3")}) != [
                "property:vendor.reversecam.kms_released=1"]:
            rep.err("services", "-", "early-KMS fallback: composer starts only on vendor.reversecam.kms_released=1")
    elif hwc or "vendor.reversecam-kmsdeadline" in services:
        rep.err("services", "-", "composer override / kmsdeadline present but the early-KMS fallback is not built")

    if not with_fm:
        for name, defs in services.items():
            if "broadcastradio" in name or any("broadcastradio" in (d.path or "") for d in defs):
                rep.err("fm", defs[0].where(), "%s present but RD-1 is open" % name)
    return rep


def format_report(rep, label="rc"):
    lines = ["ERROR [%s] %s: %s" % (e["rule"], e["where"], e["msg"]) for e in rep.errors]
    lines += ["note: %s" % n for n in rep.notes]
    lines.append("%s: %s (%d error%s); %s" % (label, "FAIL" if rep.errors else "structural PASS",
                                             len(rep.errors), "" if len(rep.errors) == 1 else "s", GATE_NOTE))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--board", required=True, help="init.ums512_1h10.rc")
    ap.add_argument("--modules", required=True, help="generated fyt.modules.rc")
    ap.add_argument("rc", nargs="*", help="every other installed project .rc")
    ap.add_argument("--variant", choices=("default", "fmwl1"), default="default")
    ap.add_argument("--with-fm", action="store_true")
    ap.add_argument("--early-kms-fallback", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    paths = [args.board, args.modules] + [p for p in args.rc if p not in (args.board, args.modules)]
    try:
        rep = check(load(paths), args.board, args.modules, args.variant, args.with_fm, args.early_kms_fallback)
    except (Error, OSError) as e:
        print("check-rc: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"errors": rep.errors, "notes": rep.notes, "gate": GATE_NOTE}, indent=1))
    else:
        print(format_report(rep))
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
