#!/usr/bin/env python3
"""Host structural validator for the assembled Android device integration (P6 offline checks).

It reads a source tree laid out like the Android build top (the real lineage-22.2 tree, or a small
synthetic tree in the tests): `device/fyt/ums512_1h10/` plus the project components wherever the
device makefiles point. It evaluates the product and board makefiles with a small make evaluator,
reads the project `Android.bp` files with a small Blueprint reader, assembles what one product
would install (packages, `.rc` set, VINTF fragments, compatibility matrices, policy directories)
and checks it against android-vendor.md and init-selinux.md.

What this is not: it runs no Android build. The real gates stay separate and are listed at the end
of every report: AV-5 (`m selinux_policy` + secilc + treble/sepolicy tests), V-AV-01/05
(`checkvintf --check-compat`, see check-vintf.sh), V-AV-07 (`lpdump` of the built super.img),
V-PK-02, AN-1/AN-2 on the unit. Unsupported make constructs are reported, never guessed.

Subcommands (default `all`):
  product   lunch choices x {user, userdebug}: AndroidProducts.mk/product/board variables,
            BoardConfig values of android-vendor §1 (boot and super dimensions included),
            core_64_bit, shipping API 29, user-build release properties, package inclusion and
            mutual exclusion (fytmcud vs fytmcud_fmwl1, agdspd_once, FM before RD-1, LibreHU-service
            before PIN-1), the §2.1 HAL implementations and §2.3 absences, policy directory
            placement, the FM-WL1 package/policy pairing, reversecam FCM file per Android 15/16,
            install destinations of the board .rc, ueventd and fstab
  vintf     device manifest (target-level 8, meta-version, no <kernel>), project fragments and
            the device framework compatibility matrices: V-AV-02 inventory (structural), V-AV-05
            manifest/FCM consistency, `optional` per platform version (FCM-A16)
  lpdump    V-AV-07 on `lpdump` text output
  all       product + vintf + check-sepolicy + check-rc + gen-ueventd --check (with --gpt) and the
            rc<->policy zero-denial shape (setprop types settable by vendor_init, /data/vendor
            labels, every service binary labelled with an _exec type, FM-WL1 shape)

Usage:
  check-android-device.py [all|product|vintf] --tree ROOT [--platform-version 15|16]
        [--modules-rc FILE] [--gpt FILE] [--meta-version M] [--vintf-dir DIR] [--with-fm] [--pin1]
        [--early-kms-fallback] [-D VAR=VALUE ...] [--json]
  check-android-device.py lpdump FILE

Exit status: 0 structural pass, 1 rule violation, 2 usage or I/O error.
Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import xml.etree.ElementTree as ET  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))

DEVICE_PATH = "device/fyt/ums512_1h10"
PRODUCT = "lineage_ums512_1h10"
DEVICE = "ums512_1h10"
HARDWARE = "ums512_1h10"
SDK = {15: 35, 16: 36}
VARIANTS = ("userdebug", "user")

GATES = ("AV-5 (m selinux_policy, secilc, treble_sepolicy_tests, sepolicy_tests)",
         "V-AV-01/V-AV-05 (checkvintf --check-compat; check-vintf.sh --out)",
         "V-AV-07 (lpdump of the built super.img)", "V-PK-02", "AN-1/AN-2 on the unit")

# android-vendor.md §1 BoardConfig block (exact values after expansion; DEVICE_PATH substituted).
BOARD_EXACT = {
    "BOARD_BOOT_HEADER_VERSION": "2",
    "BOARD_KERNEL_PAGESIZE": "2048",
    "BOARD_BOOTIMAGE_PARTITION_SIZE": "36700160",
    "BOARD_INCLUDE_DTB_IN_BOOTIMG": "true",
    "BOARD_USES_RECOVERY_AS_BOOT": "false",
    "BOARD_RAMDISK_USE_LZ4": "true",
    "BOARD_CUSTOM_BOOTIMG": "true",
    "BOARD_CUSTOM_BOOTIMG_MK": DEVICE_PATH + "/fyt-bootimg.mk",
    "TARGET_NO_RECOVERY": "true",
    "AB_OTA_UPDATER": "false",
    "BOARD_AVB_ENABLE": "false",
    "PRODUCT_USE_DYNAMIC_PARTITIONS": "true",
    "BOARD_SUPER_PARTITION_SIZE": "4299161600",
    "BOARD_SUPER_PARTITION_GROUPS": "group_unisoc",
    "BOARD_GROUP_UNISOC_SIZE": "4294967296",
    "BOARD_GROUP_UNISOC_PARTITION_LIST": "system system_ext vendor product",
    "TARGET_COPY_OUT_SYSTEM_EXT": "system_ext",
    "TARGET_COPY_OUT_VENDOR": "vendor",
    "TARGET_COPY_OUT_PRODUCT": "product",
    "BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE": "erofs",
    "BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE": "erofs",
    "BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE": "erofs",
    "BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE": "erofs",
    "DEVICE_MANIFEST_FILE": DEVICE_PATH + "/manifest.xml",
    "TARGET_FS_CONFIG_GEN": DEVICE_PATH + "/config.fs",
}
BOARD_CONTAINS = {
    "DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE": DEVICE_PATH + "/framework_compatibility_matrix.xml",
    "BOARD_VENDOR_SEPOLICY_DIRS": DEVICE_PATH + "/sepolicy/vendor",
    "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS": DEVICE_PATH + "/sepolicy/system_ext/public",
    "SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS": DEVICE_PATH + "/sepolicy/system_ext/private",
}
BOARD_ASSIGNED = ("TARGET_PREBUILT_KERNEL", "BOARD_VENDOR_KERNEL_MODULES", "BOARD_PREBUILT_DTBIMAGE_DIR")
# android-vendor §1 "Not built": none of these may be set.
BOARD_ABSENT = ("BOARD_BUILD_SYSTEM_ROOT_IMAGE", "BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE",
                "BOARD_INIT_BOOT_IMAGE_PARTITION_SIZE",
                "BOARD_USES_VENDOR_DLKMIMAGE", "BOARD_VENDOR_DLKMIMAGE_FILE_SYSTEM_TYPE",
                "BOARD_ODMIMAGE_FILE_SYSTEM_TYPE", "BOARD_RECOVERYIMAGE_PARTITION_SIZE",
                "BOARD_USES_GENERIC_KERNEL_IMAGE")
SUPER_METADATA_RESERVE = 4 * 1024 * 1024

POLICY_VARS = {"BOARD_VENDOR_SEPOLICY_DIRS": "vendor", "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS": "public",
               "SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS": "private"}

# Project packages (android-vendor §2.2, init-selinux §3.1) and the HAL modules the project owns.
REQUIRED_PACKAGES = ("vendor.librehu.reversecam-service", "reverseview", "agdspd", "fyt-modload",
                     "fyt-deadline", "com.android.hardware.audio", "android.hardware.audio.service-aidl.fyt",
                     "android.hardware.bluetooth-service.fyt")
FYTMCUD_CHOICES = ("fytmcud", "fytmcud_fmwl1")
EXTERNAL_REQUIRED_PACKAGES = {"com.android.hardware.audio"}
FORBIDDEN_PACKAGES = {
    "agdspd_once": "A-1 bench binary, installable: false",
    "agdsp-conf-check": "host tool",
    "mcu-early": "deleted; fytmcud replaces it (init-selinux §3.3)",
    "reversecam-cli": "not built (reverse-service gates)",
}
FM_PACKAGE_RE = re.compile(r"broadcastradio|tef668x|librehu[-_]?fm", re.I)
LIBREHU_SERVICE_RE = re.compile(r"^(LibreHU-service|LibreHuService|org\.librehu\.service)$")
# §2.1: HAL -> accepted package-name prefixes (exact module names are read at prepare time, PB-1).
HAL_PACKAGES = {
    "graphics.composer3": ("android.hardware.composer.hwc3-service.drm",),
    "graphics.allocator": ("android.hardware.graphics.allocator-service.minigbm",
                           "android.hardware.graphics.allocator-V1-service.minigbm"),
    "graphics.mapper": ("mapper.minigbm", "android.hardware.graphics.mapper@4.0-impl.minigbm"),
    "audio": ("android.hardware.audio.service-aidl.fyt",),
    "bluetooth": ("android.hardware.bluetooth-service.fyt",),
    "bluetooth.audio": ("android.hardware.bluetooth.audio-impl",),
    "wifi": ("android.hardware.wifi-service",),
    "wifi.supplicant": ("wpa_supplicant",),
    "wifi.hostapd": ("hostapd",),
    "security.keymint": ("android.hardware.security.keymint-service",),
    "gatekeeper": ("com.android.hardware.gatekeeper.nonsecure",),
    "health": ("android.hardware.health-service.example",),
    "power": ("android.hardware.power-service.example",),
    "thermal": ("com.android.hardware.thermal",),
    "usb": ("android.hardware.usb-service.example",),
    "light": ("android.hardware.light-service",),
    "drm": ("android.hardware.drm-service.clearkey",),
}
# §2.3 intentionally absent (package-name and VINTF-name stems). broadcastradio is handled as FM.
ABSENT_HALS = ("android.hardware.camera.provider", "android.hardware.gnss", "android.hardware.radio",
               "android.hardware.secure_element", "android.hardware.biometrics", "android.hardware.vibrator",
               "android.hardware.sensors", "android.hardware.memtrack", "android.hardware.boot",
               "android.hardware.oemlock", "android.hardware.weaver", "android.hardware.authsecret",
               "android.hardware.identity", "android.hardware.nfc", "android.hardware.ir", "android.hardware.tv",
               "android.hardware.automotive", "android.hardware.renderscript", "android.hardware.soundtrigger",
               "android.hardware.tetheroffload", "android.hardware.neuralnetworks", "android.hardware.contexthub",
               "android.hardware.confirmationui", "android.hardware.uwb", "android.hardware.media.c2")
# §2.1 VINTF names for an assembled (built) manifest directory.
REQUIRED_VINTF = ("android.hardware.graphics.composer3", "android.hardware.graphics.allocator",
                  "android.hardware.audio.core", "android.hardware.audio.effect",
                  "android.hardware.bluetooth", "android.hardware.bluetooth.audio", "android.hardware.wifi",
                  "android.hardware.wifi.supplicant", "android.hardware.wifi.hostapd",
                  "android.hardware.security.keymint", "android.hardware.security.secureclock",
                  "android.hardware.security.sharedsecret", "android.hardware.gatekeeper",
                  "android.hardware.health", "android.hardware.power", "android.hardware.thermal",
                  "android.hardware.usb", "android.hardware.light", "android.hardware.drm",
                  "vendor.librehu.reversecam", "vendor.librehu.fytmcu")
PROJECT_HALS = {"vendor.librehu.reversecam": ("IReverseCamera", "default", 1),
                "vendor.librehu.fytmcu": ("IFytMcu", "default", 1)}
REVERSECAM_FCM = {15: "vendor.librehu.reversecam.fcm.xml", 16: "vendor.librehu.reversecam.fcm.a16.xml"}

COPY_DEST = {
    "board_rc": "vendor/etc/init/hw/init.%s.rc" % HARDWARE,
    "ueventd": "vendor/etc/ueventd.rc",
    "fstab": "vendor/etc/fstab.%s" % HARDWARE,
    "modules_rc": "vendor/etc/init/fyt.modules.rc",
}


class Error(Exception):
    pass


def _load_tool(name, filename):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# --------------------------------------------------------------------------------------------
# Make subset
# --------------------------------------------------------------------------------------------

ASSIGN_RE = re.compile(r"^(?:(?:override|export)\s+)?([A-Za-z0-9_.\-]+)\s*(::=|:=|\+=|\?=|=)\s*(.*)$")
INHERIT_RE = re.compile(r"^\$\(call\s+(inherit-product|inherit-product-if-exists)\s*,\s*(.+)\)$")


class Make:
    """Evaluates the make subset device trees use. Recipes and rules are skipped; unknown
    functions expand to empty and are reported in `notes`."""

    def __init__(self, root, defines=None):
        self.root = root
        self.vars = {}
        self.flavor = {}
        self.notes = []
        self.inherited = []   # (path, exists)
        self.files = []
        self.stack = []
        for k, v in (defines or {}).items():
            self.set(k, v, ":=")

    # values ---------------------------------------------------------------------------------
    def set(self, name, value, op):
        if op in (":=", "::="):
            self.vars[name], self.flavor[name] = self.expand(value), "simple"
        elif op == "=":
            self.vars[name], self.flavor[name] = value, "recursive"
        elif op == "?=":
            if name not in self.vars:
                self.vars[name], self.flavor[name] = value, "recursive"
        elif op == "+=":
            if name not in self.vars:
                self.vars[name], self.flavor[name] = value, "recursive"
            elif self.flavor.get(name) == "simple":
                self.vars[name] = (self.vars[name] + " " + self.expand(value)).strip()
            else:
                self.vars[name] = (self.vars[name] + " " + value).strip()

    def get(self, name):
        if name not in self.vars:
            return ""
        v = self.vars[name]
        return self.expand(v) if self.flavor.get(name) == "recursive" else v

    def words(self, name):
        return self.get(name).split()

    def expand(self, s, depth=0):
        if depth > 30:
            raise Error("make: expansion too deep")
        out, i = [], 0
        while i < len(s):
            c = s[i]
            if c != "$":
                out.append(c)
                i += 1
                continue
            if i + 1 >= len(s):
                break
            n = s[i + 1]
            if n == "$":
                out.append("$")
                i += 2
            elif n in "({":
                close = ")" if n == "(" else "}"
                j, d = i + 2, 1
                while j < len(s) and d:
                    if s[j] == n:
                        d += 1
                    elif s[j] == close:
                        d -= 1
                    j += 1
                if d:
                    raise Error("make: unbalanced $%s in %r" % (n, s))
                out.append(self._ref(s[i + 2:j - 1], depth))
                i = j
            else:
                out.append(self.get(n))
                i += 2
        return "".join(out)

    def _args(self, s):
        args, cur, d = [], [], 0
        for ch in s:
            if ch in "({":
                d += 1
            elif ch in ")}":
                d -= 1
            if ch == "," and d == 0:
                args.append("".join(cur))
                cur = []
            else:
                cur.append(ch)
        args.append("".join(cur))
        return args

    def _ref(self, inner, depth):
        m = re.match(r"^([a-z-]+)[ \t]+(.*)$", inner, re.S)
        if not m:
            return self.get(self.expand(inner, depth + 1))
        fn, rest = m.group(1), m.group(2)
        ex = lambda x: self.expand(x, depth + 1)  # noqa: E731
        a = self._args(rest)
        if fn == "call":
            macro = ex(a[0]).strip()
            if macro == "my-dir":
                return self.stack[-1] if self.stack else ""
            if macro in ("inherit-product", "inherit-product-if-exists"):
                self.notes.append("inherit-product inside an expression is not followed: %s" % inner)
                return ""
            self.notes.append("$(call %s) not modelled (expands to empty)" % macro)
            return ""
        if fn == "strip":
            return " ".join(ex(rest).split())
        if fn == "subst":
            return ex(a[2]).replace(ex(a[0]), ex(a[1]))
        if fn == "findstring":
            return ex(a[0]) if ex(a[0]) in ex(a[1]) else ""
        if fn in ("filter", "filter-out"):
            pats = ex(a[0]).split()
            words = ex(a[1]).split()
            keep = [w for w in words if any(_mk_match(p, w) for p in pats)]
            return " ".join(keep if fn == "filter" else [w for w in words if w not in keep])
        if fn == "if":
            cond = ex(a[0]).strip()
            return ex(a[1]) if cond else (ex(a[2]) if len(a) > 2 else "")
        if fn == "addprefix":
            return " ".join(ex(a[0]) + w for w in ex(a[1]).split())
        if fn == "addsuffix":
            return " ".join(w + ex(a[0]) for w in ex(a[1]).split())
        if fn == "wildcard":
            import glob
            res = []
            for pat in ex(rest).split():
                res += sorted(os.path.relpath(p, self.root) for p in glob.glob(os.path.join(self.root, pat)))
            return " ".join(res)
        if fn in ("info", "warning"):
            return ""
        if fn == "error":
            raise Error("make $(error): %s" % ex(rest))
        if fn in ("firstword",):
            w = ex(rest).split()
            return w[0] if w else ""
        if fn == "sort":
            return " ".join(sorted(set(ex(rest).split())))
        self.notes.append("make function $(%s ...) not modelled (expands to empty)" % fn)
        return ""

    # files ----------------------------------------------------------------------------------
    def eval_file(self, rel, required=True):
        full = os.path.join(self.root, rel)
        if not os.path.isfile(full):
            if required:
                raise Error("%s does not exist" % rel)
            return False
        self.files.append(rel)
        with open(full, encoding="utf-8") as f:
            text = f.read()
        self.stack.append(os.path.dirname(rel))
        try:
            self._eval(text, rel)
        finally:
            self.stack.pop()
        return True

    def _eval(self, text, rel):
        lines, buf = [], ""
        for raw in text.splitlines():
            if raw.startswith("\t") and not buf:
                lines.append(("recipe", raw))
                continue
            line = re.sub(r"(?<!\\)#.*$", "", raw)
            if line.rstrip().endswith("\\"):
                buf += line.rstrip()[:-1] + " "
                continue
            lines.append(("line", (buf + line).strip()))
            buf = ""
        conds = []  # [active, taken]
        in_define = None

        def active():
            return all(c[0] for c in conds)

        for kind, line in lines:
            if in_define is not None:
                if line == "endef":
                    if active():
                        self.set(in_define[0], "\n".join(in_define[1]), "=")
                    in_define = None
                else:
                    in_define[1].append(line)
                continue
            if kind == "recipe" or not line:
                continue
            word = line.split(None, 1)[0]
            if word in ("ifeq", "ifneq", "ifdef", "ifndef"):
                parent = active()
                val = self._cond(line) if parent else False
                conds.append([parent and val, parent and val])
                continue
            if word == "else":
                if not conds:
                    raise Error("%s: else without if" % rel)
                rest = line[4:].strip()
                parent = all(c[0] for c in conds[:-1])
                if conds[-1][1]:
                    conds[-1][0] = False
                elif rest:
                    val = parent and self._cond(rest)
                    conds[-1] = [val, val]
                else:
                    conds[-1] = [parent, True]
                continue
            if word == "endif":
                if not conds:
                    raise Error("%s: endif without if" % rel)
                conds.pop()
                continue
            if word == "define":
                in_define = (line.split()[1], [])
                continue
            if not active():
                continue
            m = INHERIT_RE.match(line)
            if m:
                path = self.expand(m.group(2)).strip()
                ok = self.eval_file(path, required=False)
                self.inherited.append((path, ok))
                if not ok and m.group(1) == "inherit-product" and not _external(path):
                    raise Error("%s: inherited %s does not exist" % (rel, path))
                continue
            if word in ("include", "-include", "sinclude"):
                for path in self.expand(line.split(None, 1)[1]).split():
                    ok = self.eval_file(path, required=False)
                    if not ok:
                        if word == "include" and not _external(path):
                            raise Error("%s: include %s does not exist" % (rel, path))
                        self.inherited.append((path, False))
                continue
            m = ASSIGN_RE.match(line)
            if m and ":" not in m.group(1):
                self.set(m.group(1), m.group(3), m.group(2))
                continue
            if line.startswith("$(") and line.endswith(")"):
                self.expand(line)
                continue
            if re.match(r"^[^=]*:", line):
                continue  # rule line (recipes are skipped)
            if word in ("export", "unexport", "vpath", ".PHONY"):
                continue
            self.notes.append("%s: line not modelled: %s" % (rel, line))
        if conds:
            raise Error("%s: missing endif" % rel)

    def _cond(self, line):
        word, rest = line.split(None, 1)
        if word in ("ifdef", "ifndef"):
            defined = bool(self.get(self.expand(rest.strip())).strip())
            return defined if word == "ifdef" else not defined
        rest = rest.strip()
        if rest.startswith("("):
            inner = rest[1:rest.rindex(")")]
            a = self._args(inner)
            if len(a) != 2:
                raise Error("make: cannot parse %s" % line)
            x, y = self.expand(a[0]).strip(), self.expand(a[1]).strip()
        else:
            m = re.match(r"""^(["'])(.*?)\1\s+(["'])(.*?)\3$""", rest)
            if not m:
                raise Error("make: cannot parse %s" % line)
            x, y = self.expand(m.group(2)), self.expand(m.group(4))
        return (x == y) if word == "ifeq" else (x != y)


def _mk_match(pat, word):
    if "%" not in pat:
        return pat == word
    pre, _, post = pat.partition("%")
    return word.startswith(pre) and word.endswith(post) and len(word) >= len(pre) + len(post)


def _external(path):
    """AOSP/Lineage files a source-only tree does not carry."""
    return path.startswith(("build/", "vendor/lineage/", "$(SRC_TARGET_DIR)", "frameworks/", "hardware/",
                            "packages/", "system/", "external/", "device/sample", "prebuilts/"))


# --------------------------------------------------------------------------------------------
# Blueprint subset
# --------------------------------------------------------------------------------------------

BP_TOKEN = re.compile(r'\s+|//[^\n]*|/\*.*?\*/|(?P<s>"(?:[^"\\]|\\.)*")|(?P<w>[A-Za-z_][A-Za-z0-9_]*|-?\d+)'
                      r'|(?P<p>[{}\[\]:,=+()])', re.S)


def parse_bp(text, where):
    toks = []
    pos = 0
    while pos < len(text):
        m = BP_TOKEN.match(text, pos)
        if not m:
            raise Error("%s: Blueprint syntax at offset %d" % (where, pos))
        if m.group("s") is not None:
            toks.append(("s", json.loads(m.group("s"))))
        elif m.group("w") is not None:
            toks.append(("w", m.group("w")))
        elif m.group("p") is not None:
            toks.append(("p", m.group("p")))
        pos = m.end()
    i = 0
    env, modules = {}, []

    def value():
        nonlocal i
        v = atom()
        while i < len(toks) and toks[i] == ("p", "+"):
            i += 1
            w = atom()
            v = v + w
        return v

    def atom():
        nonlocal i
        t = toks[i]
        i += 1
        if t[0] == "s":
            return t[1]
        if t == ("p", "["):
            out = []
            while toks[i] != ("p", "]"):
                out.append(value())
                if toks[i] == ("p", ","):
                    i += 1
            i += 1
            return out
        if t == ("p", "{"):
            return props()
        if t[0] == "w":
            if t[1] in ("true", "false"):
                return t[1] == "true"
            if re.fullmatch(r"-?\d+", t[1]):
                return int(t[1])
            if t[1] in env:
                return env[t[1]]
            raise Error("%s: unknown Blueprint variable %s" % (where, t[1]))
        raise Error("%s: unexpected Blueprint token %r" % (where, t))

    def props():
        nonlocal i
        out = {}
        while toks[i] != ("p", "}"):
            k = toks[i][1]
            i += 1
            if toks[i] not in (("p", ":"), ("p", "=")):
                raise Error("%s: expected ':' after %s" % (where, k))
            i += 1
            out[k] = value()
            if toks[i] == ("p", ","):
                i += 1
        i += 1
        return out

    while i < len(toks):
        t = toks[i]
        if t[0] != "w":
            raise Error("%s: unexpected %r" % (where, t))
        i += 1
        if toks[i] == ("p", "{"):
            i += 1
            modules.append((t[1], props()))
        elif toks[i] == ("p", "="):
            i += 1
            env[t[1]] = value()
        elif toks[i] == ("p", "+") and toks[i + 1] == ("p", "="):
            i += 2
            env[t[1]] = env.get(t[1], []) + value()
        else:
            raise Error("%s: unexpected %r after %s" % (where, toks[i], t[1]))
    return modules


class Module:
    def __init__(self, mtype, props, bpdir):
        self.type, self.props, self.dir = mtype, props, bpdir

    @property
    def name(self):
        return self.props.get("name")

    def paths(self, key):
        return [os.path.normpath(os.path.join(self.dir, p)) for p in self.props.get(key, [])]

    def partition(self):
        p = self.props
        if p.get("system_ext_specific"):
            return "system_ext"
        if p.get("vendor") or p.get("soc_specific") or p.get("proprietary"):
            return "vendor"
        if p.get("product_specific"):
            return "product"
        return "system"


def load_modules(root, scan_dirs):
    mods, defaults = {}, {}
    seen = set()
    for d in scan_dirs:
        top = os.path.join(root, d)
        if not os.path.isdir(top):
            continue
        for dirpath, dirnames, filenames in os.walk(top):
            dirnames[:] = sorted(x for x in dirnames if not x.startswith(".") and x not in ("build", "out"))
            if "Android.bp" not in filenames:
                continue
            bp = os.path.join(dirpath, "Android.bp")
            if bp in seen:
                continue
            seen.add(bp)
            rel = os.path.relpath(dirpath, root)
            with open(bp, encoding="utf-8") as f:
                for mtype, props in parse_bp(f.read(), os.path.relpath(bp, root)):
                    m = Module(mtype, props, rel)
                    if not m.name:
                        continue
                    if m.name in mods or m.name in defaults:
                        raise Error("module %s defined twice (%s, %s)" % (m.name, rel, (mods.get(m.name)
                                                                                        or defaults[m.name]).dir))
                    (defaults if mtype.endswith("_defaults") else mods)[m.name] = m
    # merge defaults (lists append, scalars from the module win)
    def merged(m, depth=0):
        out = {}
        for dn in m.props.get("defaults", []):
            d = defaults.get(dn)
            if d is None:
                continue
            for k, v in merged(d, depth + 1).items():
                if k in ("name",):
                    continue
                out[k] = v
                if k in ("init_rc", "vintf_fragments"):
                    out[k] = [os.path.relpath(os.path.join(d.dir, x), m.dir) for x in v]
        for k, v in m.props.items():
            if isinstance(v, list) and isinstance(out.get(k), list):
                out[k] = out[k] + v
            else:
                out[k] = v
        return out

    for m in mods.values():
        m.props = merged(m)
    return mods


# --------------------------------------------------------------------------------------------
# Report
# --------------------------------------------------------------------------------------------

class Report:
    def __init__(self):
        self.errors, self.notes = [], []

    def err(self, rule, where, msg):
        self.errors.append({"rule": rule, "where": where, "msg": msg})

    def note(self, msg):
        self.notes.append(msg)

    def merge(self, other, prefix):
        for e in other.errors:
            self.errors.append({"rule": "%s/%s" % (prefix, e["rule"]), "where": e["where"], "msg": e["msg"]})
        for n in other.notes:
            self.notes.append("%s: %s" % (prefix, n))


# --------------------------------------------------------------------------------------------
# Product evaluation
# --------------------------------------------------------------------------------------------

class Combo:
    def __init__(self, choice, product_mk, variant):
        self.choice, self.product_mk, self.variant = choice, product_mk, variant
        self.prod = None
        self.board = None


def lunch_choices(root, rep):
    rel = DEVICE_PATH + "/AndroidProducts.mk"
    mk = Make(root, {"LOCAL_DIR": DEVICE_PATH})
    mk.eval_file(rel)
    makefiles = {}
    for w in mk.words("PRODUCT_MAKEFILES"):
        name, _, path = w.rpartition(":")
        name = name or os.path.splitext(os.path.basename(path))[0]
        makefiles[name] = path
    choices = []
    for c in mk.words("COMMON_LUNCH_CHOICES"):
        parts = c.split("-")
        if len(parts) not in (2, 3):
            rep.err("product", rel, "lunch choice %s is not <product>[-<release>]-<variant>" % c)
            continue
        choices.append((c, parts[0], parts[-1]))
    for n in mk.notes:
        rep.note(n)
    return makefiles, choices


def evaluate(root, product_mk, variant, platform, defines):
    base = {"TARGET_BUILD_VARIANT": variant, "TARGET_PRODUCT": PRODUCT, "PLATFORM_VERSION": str(platform),
            "PLATFORM_SDK_VERSION": str(SDK.get(platform, 0)), "SRC_TARGET_DIR": "build/make/target",
            "TARGET_COPY_OUT_VENDOR": "vendor", "TARGET_COPY_OUT_SYSTEM_EXT": "system_ext",
            "TARGET_COPY_OUT_PRODUCT": "product", "TARGET_COPY_OUT_ODM": "vendor/odm",
            "TARGET_COPY_OUT_RAMDISK": "ramdisk", "TARGET_COPY_OUT_VENDOR_RAMDISK": "vendor_ramdisk"}
    base.update(defines)
    prod = Make(root, base)
    prod.eval_file(product_mk)
    board_defs = dict(base)
    for k in prod.vars:
        board_defs[k] = prod.get(k)
    board_defs["TARGET_DEVICE"] = prod.get("PRODUCT_DEVICE")
    board = Make(root, board_defs)
    board.eval_file(DEVICE_PATH + "/BoardConfig.mk")
    return prod, board


def copy_files(prod):
    out = []
    for w in prod.words("PRODUCT_COPY_FILES"):
        parts = w.split(":")
        if len(parts) < 2:
            continue
        out.append((parts[0], parts[1]))
    return out


def resolve_packages(prod, mods):
    """Requested names, installed modules after `required` and `overrides`."""
    requested = prod.words("PRODUCT_PACKAGES")
    names, queue = [], list(requested)
    while queue:
        n = queue.pop(0)
        if n in names:
            continue
        names.append(n)
        m = mods.get(n)
        if m:
            queue += m.props.get("required", [])
    overridden = set()
    for n in names:
        m = mods.get(n)
        if m:
            overridden.update(m.props.get("overrides", []))
    installed = [n for n in names if n not in overridden]
    return requested, names, installed


def component_dirs(board):
    """Policy dir -> (component root, scan root) for `<scan>/<comp>/android/sepolicy/...` paths."""
    out = set()
    for var in POLICY_VARS:
        for d in board.words(var):
            m = re.match(r"^(.*)/([^/]+)/android/sepolicy/", d + "/")
            if m:
                out.add(m.group(1))
    return sorted(out)


def check_product(root, platform=15, defines=None, with_fm=False, pin1=False, rep=None):
    rep = rep or Report()
    defines = defines or {}
    makefiles, choices = lunch_choices(root, rep)
    wanted = {(PRODUCT, v) for v in VARIANTS}
    have = {(p, v) for _, p, v in choices}
    for p, v in sorted(wanted - have):
        rep.err("product", DEVICE_PATH + "/AndroidProducts.mk", "COMMON_LUNCH_CHOICES lacks %s %s" % (p, v))
    for c, p, v in choices:
        if v not in VARIANTS + ("eng",):
            rep.err("product", c, "unknown build variant %s" % v)
        if p not in makefiles:
            rep.err("product", c, "lunch product %s has no PRODUCT_MAKEFILES entry" % p)
    combos = []
    for c, p, v in sorted(set(choices)):
        if p in makefiles:
            combos.append(Combo(c, makefiles[p], v))
    results = []
    for combo in combos:
        try:
            combo.prod, combo.board = evaluate(root, combo.product_mk, combo.variant, platform, defines)
        except Error as e:
            rep.err("make", combo.choice, str(e))
            continue
        results.append(combo)
        _check_combo(root, combo, platform, with_fm, pin1, rep)
    return rep, results


def _props(prod):
    out = []
    for var in prod.vars:
        if re.match(r"^PRODUCT_[A-Z_]*PROPERTIES$|^PRODUCT_PROPERTY_OVERRIDES$|^PRODUCT_[A-Z_]*_PROP$", var):
            out += prod.words(var)
    return out


def _check_combo(root, combo, platform, with_fm, pin1, rep):
    prod, board, c = combo.prod, combo.board, combo.choice
    for n in prod.notes + board.notes:
        rep.note("%s: %s" % (c, n))
    if prod.get("PRODUCT_NAME") != PRODUCT:
        rep.err("product", c, "PRODUCT_NAME is %r, want %s" % (prod.get("PRODUCT_NAME"), PRODUCT))
    if prod.get("PRODUCT_DEVICE") != DEVICE:
        rep.err("product", c, "PRODUCT_DEVICE is %r, want %s" % (prod.get("PRODUCT_DEVICE"), DEVICE))
    if prod.get("PRODUCT_SHIPPING_API_LEVEL") != "29":
        rep.err("product", c, "PRODUCT_SHIPPING_API_LEVEL is %r, want 29" % prod.get("PRODUCT_SHIPPING_API_LEVEL"))
    overlay = DEVICE_PATH + "/overlay"
    if overlay not in prod.words("PRODUCT_PACKAGE_OVERLAYS"):
        rep.err("product", c, "PRODUCT_PACKAGE_OVERLAYS lacks %s (BT-A1 fail-closed default)" % overlay)
    defaults = os.path.join(root, overlay, "frameworks/base/packages/SettingsProvider/res/values/defaults.xml")
    try:
        defaults_root = ET.parse(defaults).getroot()
        bluetooth_default = [x.text for x in defaults_root.findall("bool")
                             if x.get("name") == "def_bluetooth_on"]
        if bluetooth_default != ["false"]:
            rep.err("product", c, "SettingsProvider overlay must set def_bluetooth_on=false until BT-A1")
    except (OSError, ET.ParseError) as e:
        rep.err("product", c, "cannot read Bluetooth safety overlay: %s" % e)
    inh = [p for p, _ in prod.inherited]
    if not any(p.endswith("product/core_64_bit.mk") for p in inh):
        rep.err("product", c, "does not inherit $(SRC_TARGET_DIR)/product/core_64_bit.mk (android-vendor §1)")
    if any(p.endswith("core_64_bit_only.mk") for p in inh):
        rep.err("product", c, "inherits core_64_bit_only.mk; 32-bit app support is selected (§1)")
    props = _props(prod)
    if combo.variant == "user":
        for want in ("ro.adb.secure=1", "persist.sys.usb.config=none"):
            if want not in props:
                rep.err("product", c, "user build lacks %s (android-vendor §1 release rules)" % want)
    for p in props:
        if p.startswith("ro.boot.selinux") or p.startswith("androidboot.selinux"):
            rep.err("product", c, "SELinux mode set through a property: %s" % p)
    if "androidboot.selinux" in board.get("BOARD_KERNEL_CMDLINE") + board.get("BOARD_BOOTCONFIG"):
        rep.err("product", c, "androidboot.selinux in BOARD_KERNEL_CMDLINE/BOARD_BOOTCONFIG (boot args come "
                              "only from fyt-mkboot.py profiles)")

    # BoardConfig -------------------------------------------------------------------------------
    for k, want in BOARD_EXACT.items():
        got = " ".join(board.get(k).split())
        if got != want:
            rep.err("board", c, "%s is %r, android-vendor §1 requires %r" % (k, got, want))
    for k, want in BOARD_CONTAINS.items():
        if k == "DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE":
            # Android 15: the §1 file. Android 16+: a device matrix without `optional` (FCM-A16), which
            # may be a separate file; exactly one device matrix either way.
            dev = [w for w in board.words(k) if re.fullmatch(re.escape(DEVICE_PATH) +
                                                             r"/framework_compatibility_matrix(\.[\w-]+)?\.xml", w)]
            if len(dev) != 1 or (platform < 16 and dev[0] != want):
                rep.err("board", c, "%s must list exactly one device matrix (%s on Android 15), has %s" % (
                    k, want, dev or "none"))
            continue
        if want not in board.words(k):
            rep.err("board", c, "%s does not list %s" % (k, want))
    for k in BOARD_ASSIGNED:
        if k not in board.vars:
            rep.err("board", c, "%s is not assigned (android-vendor §1 kernel row)" % k)
    for k in BOARD_ABSENT:
        if board.get(k).strip():
            rep.err("board", c, "%s is set; android-vendor §1 builds no recovery/vendor_boot/init_boot/"
                                "vendor_dlkm/odm image" % k)
    try:
        sup = int(board.get("BOARD_SUPER_PARTITION_SIZE"))
        grp = int(board.get("BOARD_GROUP_UNISOC_SIZE"))
        boot = int(board.get("BOARD_BOOTIMAGE_PARTITION_SIZE"))
        if grp != sup - SUPER_METADATA_RESERVE:
            rep.err("board", c, "group_unisoc %d != super %d - 4 MiB" % (grp, sup))
        if boot % int(board.get("BOARD_KERNEL_PAGESIZE") or 1):
            rep.err("board", c, "boot partition size is not a page multiple")
    except ValueError:
        pass
    for g in board.words("BOARD_SUPER_PARTITION_GROUPS"):
        if g != "group_unisoc":
            rep.err("board", c, "extra super group %s" % g)
    bmk = os.path.join(root, DEVICE_PATH, "fyt-bootimg.mk")
    if os.path.isfile(bmk):
        with open(bmk, encoding="utf-8") as f:
            t = f.read()
        for need in ("fyt-mkboot.py", "check-bootimg.py", "--bootargs-profile", "A-userdebug",
                     "INSTALLED_BOOTIMAGE_TARGET"):
            if need not in t:
                rep.err("board", "fyt-bootimg.mk", "does not mention %s (android-vendor §1)" % need)
        if "androidboot.selinux" in t:
            rep.err("board", "fyt-bootimg.mk", "androidboot.selinux in the boot recipe")
    else:
        rep.err("board", c, "%s/fyt-bootimg.mk missing" % DEVICE_PATH)

    # policy directories --------------------------------------------------------------------------
    for var, part in POLICY_VARS.items():
        words = board.words(var)
        for d in words:
            if words.count(d) > 1:
                rep.err("policy", c, "%s lists %s twice" % (var, d))
            if not os.path.isdir(os.path.join(root, d)):
                rep.err("policy", c, "%s lists missing directory %s" % (var, d))
            kind = ("public" if d.endswith("/system_ext/public") else "private" if d.endswith("/system_ext/private")
                    else "vendor" if re.search(r"/sepolicy/(vendor|fm-wl1)$", d) or d.endswith("/sepolicy") else None)
            if kind is not None and kind != part:
                rep.err("policy", c, "%s is %s policy but listed in %s" % (d, kind, var))

    # packages --------------------------------------------------------------------------------------
    scan = [DEVICE_PATH] + component_dirs(board)
    try:
        mods = load_modules(root, scan)
    except Error as e:
        rep.err("blueprint", c, str(e))
        mods = {}
    combo.mods = mods
    requested, names, installed = resolve_packages(prod, mods)
    combo.requested, combo.names, combo.installed = requested, names, installed
    for n in requested:
        if requested.count(n) > 1:
            rep.note("%s: %s listed more than once in PRODUCT_PACKAGES" % (c, n))
    for n in REQUIRED_PACKAGES:
        if n not in requested:
            rep.err("packages", c, "PRODUCT_PACKAGES lacks %s" % n)
        elif n not in mods and n not in EXTERNAL_REQUIRED_PACKAGES:
            rep.err("packages", c, "%s is not defined by any Android.bp under %s" % (n, ", ".join(scan)))
    chosen = [n for n in FYTMCUD_CHOICES if n in requested]
    if len(chosen) != 1:
        rep.err("packages", c, "exactly one of fytmcud / fytmcud_fmwl1 must be in PRODUCT_PACKAGES, have %s"
                % (chosen or "none"))
    for n in chosen:
        if n not in mods:
            rep.err("packages", c, "%s is not defined by any Android.bp under %s" % (n, ", ".join(scan)))
    combo.fmwl1 = chosen == ["fytmcud_fmwl1"]
    for n in names:
        if n in FORBIDDEN_PACKAGES:
            rep.err("packages", c, "%s must not be installed: %s" % (n, FORBIDDEN_PACKAGES[n]))
        m = mods.get(n)
        if m and m.props.get("installable") is False:
            rep.err("packages", c, "%s has installable: false" % n)
        if m and m.type.endswith("_host"):
            rep.err("packages", c, "%s is a host module" % n)
        if FM_PACKAGE_RE.search(n) and not with_fm:
            rep.err("packages", c, "%s is an FM/radio package but RD-1 is open (init-selinux §4.6)" % n)
        if LIBREHU_SERVICE_RE.match(n) and not pin1:
            rep.err("packages", c, "%s included before PIN-1 records the fork pin (build-and-validation §3)" % n)
        for stem in ABSENT_HALS:
            if n.startswith(stem):
                rep.err("packages", c, "%s implements a HAL android-vendor §2.3 keeps absent" % n)
    for a in names:
        m = mods.get(a)
        for b in (m.props.get("overrides", []) if m else []):
            if b in requested:
                rep.err("packages", c, "%s and %s are mutually exclusive (%s overrides %s); list one" % (a, b, a, b))
    for hal, prefixes in HAL_PACKAGES.items():
        if not any(n.startswith(p) for n in requested for p in prefixes):
            rep.err("hal", c, "no PRODUCT_PACKAGES entry implements %s (android-vendor §2.1; expected %s)" % (
                hal, " or ".join(prefixes)))
    for src, dest in copy_files(prod):
        if re.search(r"android\.hardware\.vulkan\.", dest):
            rep.err("hal", c, "%s declares a Vulkan feature (android-vendor §2.3)" % dest)

    # FM-WL1 pairing -------------------------------------------------------------------------------
    vendor_dirs = board.words("BOARD_VENDOR_SEPOLICY_DIRS")
    fmwl1_dirs = [d for d in vendor_dirs if d.endswith("/sepolicy/fm-wl1")]
    if combo.fmwl1 and not fmwl1_dirs:
        rep.err("fmwl1", c, "fytmcud_fmwl1 selected without its sepolicy/fm-wl1 directory (every restart "
                            "would leave AVC denials)")
    if not combo.fmwl1 and fmwl1_dirs:
        rep.err("fmwl1", c, "sepolicy/fm-wl1 listed without fytmcud_fmwl1 (grants the bridge to a build "
                            "that has none)")

    # component policy directories --------------------------------------------------------------------
    for pkg in ("vendor.librehu.reversecam-service", "agdspd") + tuple(chosen):
        m = mods.get(pkg)
        if not m:
            continue
        for sub, var in (("sepolicy/vendor", "BOARD_VENDOR_SEPOLICY_DIRS"),
                         ("sepolicy/system_ext/public", "SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS"),
                         ("sepolicy/system_ext/private", "SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS")):
            d = os.path.normpath(os.path.join(m.dir, sub))
            if os.path.isdir(os.path.join(root, d)) and d not in board.words(var):
                rep.err("policy", c, "%s ships %s but %s does not list it" % (pkg, d, var))

    # FCM selection (FCM-A16) ----------------------------------------------------------------------
    fcm = board.words("DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE")
    combo.fcm = fcm
    rc_mod = mods.get("vendor.librehu.reversecam-service")
    want_name = REVERSECAM_FCM[16 if platform >= 16 else 15]
    rev = [f for f in fcm if os.path.basename(f) in REVERSECAM_FCM.values()]
    if len(rev) != 1 or os.path.basename(rev[0]) != want_name:
        rep.err("fcm", c, "Android %d needs exactly %s in DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE, have %s" % (
            platform, want_name, [os.path.basename(f) for f in rev] or "none"))
    elif rc_mod and os.path.normpath(rev[0]) != os.path.normpath(os.path.join(rc_mod.dir, "hal", want_name)):
        rep.err("fcm", c, "%s is not the reverse HAL module's file (%s/hal)" % (rev[0], rc_mod.dir))
    for f in fcm:
        if not os.path.isfile(os.path.join(root, f)):
            rep.err("fcm", c, "matrix %s does not exist" % f)

    # install destinations ----------------------------------------------------------------------
    copies = copy_files(prod)
    combo.copies = copies
    dests = {d: s for s, d in copies}
    for key in ("board_rc", "ueventd", "fstab"):
        want = COPY_DEST[key]
        if want not in dests:
            rep.err("install", c, "PRODUCT_COPY_FILES installs nothing at %s" % want)
        elif not os.path.isfile(os.path.join(root, dests[want])):
            rep.err("install", c, "%s source %s missing" % (want, dests[want]))
    for s, d in copies:
        if re.search(r"(^|/)ueventd\.[^/]*rc$", d) and d != COPY_DEST["ueventd"]:
            rep.err("install", c, "ueventd file installed at %s; Android 15 with first API 29 reads only "
                                  "/vendor/etc/ueventd.rc on the vendor side" % d)
        if os.path.basename(d) == "fstab.%s" % HARDWARE and d not in (COPY_DEST["fstab"],) and "ramdisk" not in d:
            rep.err("install", c, "fstab installed at %s" % d)


# --------------------------------------------------------------------------------------------
# VINTF
# --------------------------------------------------------------------------------------------

def _xml(path):
    try:
        return ET.parse(path).getroot()
    except (ET.ParseError, OSError) as e:
        raise Error("%s: %s" % (path, e))


def manifest_hals(root_el, where):
    out = []
    for h in root_el.findall("hal"):
        name = (h.findtext("name") or "").strip()
        fq = [x.text.strip() for x in h.findall("fqname")]
        for iface in h.findall("interface"):
            for inst in iface.findall("instance"):
                fq.append("%s/%s" % (iface.findtext("name").strip(), inst.text.strip()))
        out.append({"name": name, "format": h.get("format", "hidl"), "version": (h.findtext("version") or "").strip(),
                    "fqnames": fq, "where": where})
    return out


def check_vintf(root, combo, platform, meta_version=None, vintf_dir=None, with_fm=False, rep=None):
    rep = rep or Report()
    c = combo.choice
    board = combo.board
    man_path = board.get("DEVICE_MANIFEST_FILE")
    full = os.path.join(root, man_path)
    hals = []
    if not os.path.isfile(full):
        rep.err("vintf", c, "device manifest %s missing" % man_path)
    else:
        m = _xml(full)
        if m.tag != "manifest" or m.get("type") != "device":
            rep.err("vintf", man_path, "root must be <manifest type=\"device\">")
        if m.get("target-level") != "8":
            rep.err("vintf", man_path, "target-level is %r, want 8 (FCM 8)" % m.get("target-level"))
        ver = m.get("version")
        if not ver:
            rep.err("vintf", man_path, "manifest version (libvintf meta-version) missing")
        elif meta_version and ver != meta_version:
            rep.err("vintf", man_path, "manifest version %s != pinned meta-version %s" % (ver, meta_version))
        elif not meta_version:
            rep.note("%s: manifest version %s not compared (pass --meta-version, the pinned libvintf "
                     "kMetaVersion; V-AV-01)" % (man_path, ver))
        if m.find("kernel") is not None:
            rep.err("vintf", man_path, "<kernel> is generated by assemble_vintf, not written by hand")
        if m.find("sepolicy") is not None:
            rep.note("%s: <sepolicy> in the source manifest is filled in by the build" % man_path)
        hals += manifest_hals(m, man_path)
    for name in combo.installed:
        mod = combo.mods.get(name)
        if not mod:
            continue
        for frag in mod.paths("vintf_fragments"):
            fp = os.path.join(root, frag)
            if not os.path.isfile(fp):
                rep.err("vintf", c, "%s: vintf fragment %s missing" % (name, frag))
                continue
            fr = _xml(fp)
            if fr.tag != "manifest" or fr.get("type") != "device":
                rep.err("vintf", frag, "fragment root must be <manifest type=\"device\">")
            hals += manifest_hals(fr, frag)
    _inventory(hals, rep, c, with_fm, built=False)

    # FCM consistency ---------------------------------------------------------------------------------
    fcm_hals = []
    for f in combo.fcm:
        fp = os.path.join(root, f)
        if not os.path.isfile(fp):
            continue
        m = _xml(fp)
        if m.tag != "compatibility-matrix" or m.get("type") != "framework":
            rep.err("fcm", f, "root must be <compatibility-matrix type=\"framework\">")
        for h in m.findall("hal"):
            ent = {"name": (h.findtext("name") or "").strip(), "format": h.get("format", "hidl"),
                   "optional": h.get("optional"), "versions": [x.text.strip() for x in h.findall("version")],
                   "fqnames": ["%s/%s" % (i.findtext("name").strip(), x.text.strip())
                               for i in h.findall("interface") for x in i.findall("instance")],
                   "where": f}
            fcm_hals.append(ent)
            if platform >= 16 and ent["optional"] is not None:
                rep.err("fcm", f, "%s: `optional` is not supported from Android 16 (FCM-A16)" % ent["name"])
            if platform < 16 and ent["name"] in PROJECT_HALS and ent["optional"] != "true":
                rep.err("fcm", f, "%s: Android 15 entry must be optional=\"true\" (init-selinux §5)" % ent["name"])
            if not ent["name"].startswith("vendor.librehu."):
                rep.note("%s: device matrix also lists %s" % (f, ent["name"]))
    for name, (iface, inst, ver) in PROJECT_HALS.items():
        man = [h for h in hals if h["name"] == name]
        mat = [h for h in fcm_hals if h["name"] == name]
        if len(mat) != 1:
            rep.err("fcm", c, "%s in %d compatibility matrices, want exactly 1 (V-AV-05)" % (name, len(mat)))
            continue
        e = mat[0]
        if e["format"] != "aidl":
            rep.err("fcm", e["where"], "%s must be format=\"aidl\"" % name)
        if "%s/%s" % (iface, inst) not in e["fqnames"] or len(e["fqnames"]) != 1:
            rep.err("fcm", e["where"], "%s must list exactly %s/%s, has %s" % (name, iface, inst, e["fqnames"]))
        if not any(_in_range(ver, v) for v in e["versions"]):
            rep.err("fcm", e["where"], "%s matrix versions %s exclude the frozen V%d" % (name, e["versions"], ver))
        for h in man:
            if h["version"] and not any(_in_range(int(h["version"]), v) for v in e["versions"]):
                rep.err("fcm", h["where"], "%s manifest version %s not in matrix %s" % (name, h["version"],
                                                                                         e["versions"]))
    for e in fcm_hals:
        if e["name"].startswith("vendor.librehu.") and e["name"] not in PROJECT_HALS:
            rep.err("fcm", e["where"], "unknown project HAL %s in the device matrix" % e["name"])
        if not any(h["name"] == e["name"] for h in hals) and (platform >= 16 or e["optional"] != "true"):
            rep.err("fcm", e["where"], "%s is required by the matrix but no installed module declares it" % e["name"])

    # built manifest directory (optional) ---------------------------------------------------------------
    if vintf_dir:
        built = []
        for dp, _, fns in os.walk(vintf_dir):
            for fn in sorted(fns):
                if fn.endswith(".xml"):
                    r = _xml(os.path.join(dp, fn))
                    if r.tag == "manifest":
                        built += manifest_hals(r, os.path.join(dp, fn))
        _inventory(built, rep, "built:" + vintf_dir, with_fm, built=True)
    return rep


def _in_range(v, spec):
    lo, _, hi = spec.partition("-")
    try:
        return int(lo) <= v <= int(hi or lo)
    except ValueError:
        return False


def _inventory(hals, rep, where, with_fm, built):
    by = {}
    for h in hals:
        by.setdefault(h["name"], []).append(h)
    for name, (iface, inst, ver) in PROJECT_HALS.items():
        got = by.get(name, [])
        if len(got) != 1:
            rep.err("vintf", where, "%s declared %d times, want exactly 1 (V-AV-02)" % (name, len(got)))
            continue
        h = got[0]
        if h["format"] != "aidl" or h["version"] != str(ver) or h["fqnames"] != ["%s/%s" % (iface, inst)]:
            rep.err("vintf", h["where"], "%s must be aidl V%d %s/%s, is %s V%s %s" % (
                name, ver, iface, inst, h["format"], h["version"], h["fqnames"]))
    for name, got in by.items():
        if len(got) > 1 and name not in PROJECT_HALS:
            rep.err("vintf", where, "%s declared %d times (%s)" % (name, len(got), ", ".join(x["where"] for x in got)))
        for stem in ABSENT_HALS:
            if name == stem or name.startswith(stem + "."):
                rep.err("vintf", got[0]["where"], "%s is kept absent by android-vendor §2.3" % name)
        if "broadcastradio" in name and not with_fm:
            rep.err("vintf", got[0]["where"], "%s present but RD-1 is open" % name)
    if built:
        for name in REQUIRED_VINTF:
            if len(by.get(name, [])) != 1:
                rep.err("vintf", where, "%s appears %d times in the built manifest, want 1 (V-AV-02)" % (
                    name, len(by.get(name, []))))


# --------------------------------------------------------------------------------------------
# lpdump (V-AV-07)
# --------------------------------------------------------------------------------------------

def check_lpdump(text, rep=None):
    rep = rep or Report()

    def num(pattern):
        m = re.search(pattern, text, re.M)
        return int(m.group(1)) if m else None

    if num(r"^Metadata max size:\s*(\d+) bytes") != 65536:
        rep.err("lpdump", "-", "metadata maximum is not 65536 bytes")
    if num(r"^Metadata slot count:\s*(\d+)") != 2:
        rep.err("lpdump", "-", "metadata slot count is not 2")
    m = re.search(r"Block device table:.*?Size:\s*(\d+) bytes", text, re.S)
    if not m or int(m.group(1)) != 4299161600:
        rep.err("lpdump", "-", "super block device size is not 4299161600")
    groups = dict((g, int(s)) for g, s in re.findall(r"Name:\s*(\S+)\s*\n\s*Maximum size:\s*(\d+) bytes", text))
    want = {"group_unisoc": 4294967296}
    extra = {g: s for g, s in groups.items() if g != "default"}
    if extra != want:
        rep.err("lpdump", "-", "groups %s, want %s" % (extra, want))
    parts = {}
    for blk in text.split("------------------------"):
        n = re.search(r"^\s*Name:\s*(\S+)\s*$", blk, re.M)
        g = re.search(r"^\s*Group:\s*(\S+)\s*$", blk, re.M)
        if n and g:
            parts[n.group(1)] = g.group(1)
    if sorted(p for p, g in parts.items() if g == "group_unisoc") != sorted(["system", "system_ext", "vendor",
                                                                             "product"]):
        rep.err("lpdump", "-", "group_unisoc holds %s, want system system_ext vendor product" % sorted(parts))
    return rep


# --------------------------------------------------------------------------------------------
# Assembly: policy + rc + ueventd + zero-denial cross checks
# --------------------------------------------------------------------------------------------

def check_assembled(root, combo, modules_rc=None, gpt=None, with_fm=False, early_kms=False, rep=None):
    rep = rep or Report()
    c = combo.choice
    sp = _load_tool("check_sepolicy", "check-sepolicy.py")
    rc = _load_tool("check_rc", "check-rc.py")
    variant = "fmwl1" if combo.fmwl1 else "default"
    board = combo.board

    def dirs(var):
        return [os.path.join(root, d) for d in board.words(var) if os.path.isdir(os.path.join(root, d))]

    pol = None
    try:
        pol = sp.load(dirs("BOARD_VENDOR_SEPOLICY_DIRS"), dirs("SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS"),
                      dirs("SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS"))
        srep = sp.check(pol, variant, with_fm)
        rep.merge(srep, "%s sepolicy" % c)
        model = srep.model
    except sp.Error as e:
        rep.err("sepolicy", c, str(e))
        model = None

    # rc set -------------------------------------------------------------------------------------
    dests = {d: s for s, d in combo.copies}
    board_rc = dests.get(COPY_DEST["board_rc"])
    mrc = modules_rc or (os.path.join(root, dests[COPY_DEST["modules_rc"]]) if COPY_DEST["modules_rc"] in dests
                         else None)
    rc_files = []   # (path, partition)
    if board_rc:
        rc_files.append((os.path.join(root, board_rc), "vendor"))
    for s, d in combo.copies:
        if d.startswith("vendor/etc/init/") and d.endswith(".rc") and d not in (COPY_DEST["board_rc"],
                                                                                 COPY_DEST["modules_rc"]):
            rc_files.append((os.path.join(root, s), "vendor"))
    for name in combo.installed:
        mod = combo.mods.get(name)
        if not mod:
            continue
        for p in mod.paths("init_rc"):
            rc_files.append((os.path.join(root, p), mod.partition()))
    if not board_rc:
        rep.err("rc", c, "no board .rc installed; rc checks skipped")
    elif not mrc or not os.path.isfile(mrc):
        rep.err("rc", c, "fyt.modules.rc not found: pass --modules-rc (gen-modules-rc.py output) or install it "
                         "at %s" % COPY_DEST["modules_rc"])
    else:
        paths = [p for p, _ in rc_files] + [mrc]
        try:
            loaded = rc.load(paths)
            rrep = rc.check(loaded, os.path.join(root, board_rc), mrc, variant, with_fm, early_kms)
            rep.merge(rrep, "%s rc" % c)
        except (rc.Error, OSError) as e:
            rep.err("rc", c, str(e))
            loaded = []
        if pol is not None and model is not None:
            _zero_denial(rep, c, loaded, dict(rc_files), pol, model, sp)

    # fstab ----------------------------------------------------------------------------------------
    fstab_src = dests.get(COPY_DEST["fstab"])
    if fstab_src:
        _check_fstab(os.path.join(root, fstab_src), rep, c)
    else:
        rep.err("fstab", c, "no second-stage fstab installed")

    _check_generated_placeholders(root, combo, rc_files, rep)

    # ueventd ---------------------------------------------------------------------------------------
    ue_src = dests.get(COPY_DEST["ueventd"])
    if ue_src and gpt:
        ue = _load_tool("gen_ueventd", "gen-ueventd.py")
        with open(gpt, encoding="utf-8") as f:
            g = ue.parse_gpt(f.read())
        with open(os.path.join(root, ue_src), encoding="utf-8") as f:
            errors, pending = ue.check(f.read(), g, "system_ext_fyt_i2c4" if not with_fm else _fm_group(root, ue_src))
        for e in errors:
            rep.err("ueventd", ue_src, e)
        for p in pending:
            rep.note("%s ueventd: %s" % (c, p))
    elif ue_src:
        rep.err("ueventd", c, "V-IN-03 not run: --gpt is required for assembled validation")
    return rep


def _check_generated_placeholders(root, combo, rc_files, rep):
    paths = [os.path.join(root, DEVICE_PATH, "rootdir"),
             os.path.join(root, DEVICE_PATH, "sepolicy"),
             os.path.join(root, DEVICE_PATH, "config.fs")]
    for var in POLICY_VARS:
        paths.extend(os.path.join(root, d) for d in combo.board.words(var))
    paths.extend(path for path, _ in rc_files)
    for name in combo.installed:
        mod = combo.mods.get(name)
        if mod:
            paths.extend(os.path.join(root, p) for p in mod.paths("vintf_fragments"))
    seen = set()
    for path in paths:
        candidates = []
        if os.path.isfile(path):
            candidates = [path]
        elif os.path.isdir(path):
            for directory, _, files in os.walk(path):
                candidates.extend(os.path.join(directory, f) for f in files
                                  if not f.endswith((".md", ".mk")))
        for candidate in candidates:
            if candidate in seen:
                continue
            seen.add(candidate)
            try:
                with open(candidate, encoding="utf-8") as f:
                    for number, line in enumerate(f, 1):
                        if re.search(r"@GEN:[A-Z0-9-]+:[^@]+@", line):
                            rep.err("placeholders", "%s:%d" % (os.path.relpath(candidate, root), number),
                                    "unresolved generated value in installed input")
            except (OSError, UnicodeDecodeError) as e:
                rep.err("placeholders", os.path.relpath(candidate, root), "cannot scan installed input: %s" % e)


def _check_fstab(path, rep, combo):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        rep.err("fstab", combo, "cannot read %s: %s" % (path, e))
        return
    entries = {}
    for number, raw in enumerate(text.splitlines(), 1):
        fields = raw.split("#", 1)[0].split()
        if not fields:
            continue
        if len(fields) != 5:
            rep.err("fstab", "%s:%d" % (path, number), "entry must have exactly five fields")
            continue
        entries[fields[1]] = (fields, number)
    data = entries.get("/data")
    if not data:
        rep.err("fstab", combo, "missing encrypted /data mount")
    else:
        fields, number = data
        if "latemount" not in set(fields[4].split(",")):
            rep.err("fstab", "%s:%d" % (path, number), "/data must use latemount after KeyMint starts")
    if "/misc" in entries or any(fields[0].endswith("/by-name/misc") for fields, _ in entries.values()):
        rep.err("fstab", combo, "/misc stays absent until MISC-1 proves stock recovery BCB safety")
    for mount_point in ("/mnt/vendor/prodnv", "/mnt/vendor/socko"):
        if mount_point not in entries:
            rep.err("fstab", combo, "missing %s mount" % mount_point)
            continue
        fields, number = entries[mount_point]
        where = "%s:%d" % (path, number)
        mount_flags = set(fields[3].split(","))
        fs_mgr_flags = set(fields[4].split(","))
        if fields[2] != "ext4" or "ro" not in mount_flags or "noload" not in mount_flags:
            rep.err("fstab", where, "%s must be ext4 ro,noload (no journal replay)" % mount_point)
        if "nofail" not in fs_mgr_flags:
            rep.err("fstab", where, "%s must use nofail so corruption cannot stall boot" % mount_point)


def _fm_group(root, ue_src):
    with open(os.path.join(root, ue_src), encoding="utf-8") as f:
        for line in f:
            p = line.split("#")[0].split()
            if len(p) == 4 and p[0] == "/dev/i2c-4":
                return p[3]
    return "system"


def _zero_denial(rep, c, loaded, partitions, pol, model, sp):
    """rc commands that would be denied under the assembled policy (structural approximation)."""
    props = [(k, t) for k, t, *_ in pol.contexts["property"]]
    norms = {k: n for k, t, n, *_ in pol.contexts["property"]}
    setters = {(d, t) for d, t, cond in model.setprops if cond is None}
    fcs = [(k[0], t) for k, t, *_ in pol.contexts["file"]]

    def prop_type(name):
        best = None
        for key, typ in props:
            exact = " exact " in " %s " % norms.get(key, "")
            if (exact and name == key) or (not exact and name.startswith(key)):
                if best is None or len(key) > len(best[0]):
                    best = (key, typ)
        return best[1] if best else None

    def label(path):
        hit = None
        for regex, typ in fcs:
            try:
                if re.fullmatch(regex, path):
                    hit = typ
            except re.error:
                continue
        return hit

    for path, secs in loaded:
        part = partitions.get(path, "vendor")
        for s in secs:
            body = s.body
            if s.kind == "service":
                exe = s.header[1]
                t = label(exe)
                if t is None or not t.endswith("_exec"):
                    rep.err("zero-denial", s.where(), "service %s binary %s has no *_exec label in the assembled "
                                                      "file_contexts (init cannot pick its domain)" % (s.name, exe))
                for text, ln in body:
                    if text.startswith("onrestart write /sys/power/wake_lock") and part == "vendor":
                        pass  # shape checked by the FM-WL1 rules of check-rc and check-sepolicy
            if s.kind != "on":
                continue
            for text, ln in body:
                f = text.split()
                if f[0] == "setprop" and len(f) >= 3 and part == "vendor" and f[1].startswith("vendor."):
                    t = prop_type(f[1])
                    if t is None:
                        rep.err("zero-denial", s.where(ln), "setprop %s: no property_contexts entry" % f[1])
                    elif ("vendor_init", t) not in setters:
                        rep.err("zero-denial", s.where(ln), "setprop %s runs as vendor_init but set_prop(vendor_init,"
                                                            " %s) is missing" % (f[1], t))
                if f[0] == "mkdir" and len(f) >= 2 and re.match(r"^/data/vendor/(reversecam|fytmcu)$", f[1]):
                    t = label(f[1])
                    if t is None:
                        rep.err("zero-denial", s.where(ln), "%s has no file_contexts label (would be "
                                                            "vendor_data_file)" % f[1])
                if f[0] == "exec" and len(f) > 3 and f[1].startswith("u:r:"):
                    t = label(f[3])
                    if t is None or not t.endswith("_exec"):
                        rep.err("zero-denial", s.where(ln), "exec %s: binary has no *_exec label for domain %s"
                                % (f[3], f[1]))


# --------------------------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------------------------

def run_all(args, rep, what):
    defines = dict(d.split("=", 1) for d in args.define)
    if args.modules_rc:
        rep.note("fyt.modules.rc override used: %s (must byte-match the staged install input)" % args.modules_rc)
    _, combos = check_product(args.tree, args.platform_version, defines, args.with_fm, args.pin1, rep)
    if not combos:
        rep.err("product", "-", "no lunch combination could be evaluated")
    for combo in combos:
        if not hasattr(combo, "mods"):
            continue
        if what in ("all", "vintf"):
            try:
                check_vintf(args.tree, combo, args.platform_version, args.meta_version, args.vintf_dir,
                            args.with_fm, rep)
            except Error as e:
                rep.err("vintf", combo.choice, str(e))
        if what == "all":
            check_assembled(args.tree, combo, args.modules_rc, args.gpt, args.with_fm, args.early_kms_fallback, rep)
    return rep


def format_report(rep, label):
    seen, lines = set(), []
    for e in rep.errors:
        line = "ERROR [%s] %s: %s" % (e["rule"], e["where"], e["msg"])
        if line not in seen:
            seen.add(line)
            lines.append(line)
    for n in dict.fromkeys(rep.notes):
        lines.append("note: %s" % n)
    lines.append("%s: %s (%d error%s). Host-structural only; still required: %s" % (
        label, "FAIL" if rep.errors else "structural PASS", len(seen), "" if len(seen) == 1 else "s",
        "; ".join(GATES)))
    return "\n".join(lines)


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = "all"
    if argv and argv[0] in ("all", "product", "vintf", "lpdump"):
        cmd = argv.pop(0)
    if cmd == "lpdump":
        ap = argparse.ArgumentParser(prog="check-android-device.py lpdump")
        ap.add_argument("file")
        a = ap.parse_args(argv)
        try:
            with open(a.file, encoding="utf-8") as f:
                rep = check_lpdump(f.read())
        except OSError as e:
            print("check-android-device: %s" % e, file=sys.stderr)
            return 2
        print(format_report(rep, "lpdump (V-AV-07 on lpdump output)"))
        return 1 if rep.errors else 0
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--tree", required=True, help="Android build top or a synthetic tree")
    ap.add_argument("--platform-version", type=int, choices=(15, 16), default=15)
    ap.add_argument("--modules-rc", help="generated fyt.modules.rc (gen-modules-rc.py)")
    ap.add_argument("--gpt", help="partition map for V-IN-03 (gen-ueventd.py --check)")
    ap.add_argument("--meta-version", help="libvintf kMetaVersion of the pinned tree")
    ap.add_argument("--vintf-dir", help="built vendor/etc/vintf directory (inventory of the assembled manifest)")
    ap.add_argument("--with-fm", action="store_true", help="RD-1 closed")
    ap.add_argument("--pin1", action="store_true", help="PIN-1 closed (LibreHU-service fork pinned)")
    ap.add_argument("--early-kms-fallback", action="store_true")
    ap.add_argument("-D", "--define", action="append", default=[], metavar="VAR=VALUE")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    gate_defines = {"FYT_MCU_VARIANT", "FYT_FMWL1", "BOARD_BT_PATH_B",
                    "FYT_WITH_FM_RADIO", "FYT_WITH_LIBREHU_SERVICE",
                    "FYT_GATE_REVERSECAM_CAPTURE", "FYT_GATE_REVERSECAM_DISPLAY",
                    "FYT_GATE_REVERSECAM_EARLY_KMS", "FYT_WITH_XCERTPLAY", "FYT_PB1_MESA",
                    "FYT_MINIGBM_MAPPER", "FYT_BUILD_KIND"}
    for d in args.define:
        if "=" not in d:
            ap.error("bad -D %r" % d)
        if d.split("=", 1)[0] in gate_defines:
            ap.error("gate switch %s must come from the product makefile, not -D" % d.split("=", 1)[0])
    rep = Report()
    try:
        run_all(args, rep, cmd)
    except (Error, OSError) as e:
        print("check-android-device: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"errors": rep.errors, "notes": rep.notes, "gates_not_replaced": list(GATES)}, indent=1))
    else:
        print(format_report(rep, "android-device %s" % cmd))
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
