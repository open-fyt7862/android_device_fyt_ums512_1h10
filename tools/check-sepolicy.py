#!/usr/bin/env python3
"""Host structural check of the assembled SELinux policy fragments (init-selinux.md §4).

This is NOT gate AV-5. AV-5 (build-and-validation.md §5) builds the `user` policy in the pinned
lineage-22.2 tree (`m selinux_policy`), runs `secilc` on the split policy as `init` does and runs
AOSP `treble_sepolicy_tests` and `sepolicy_tests`. This script needs no Android tree: it parses the
project's own policy directories (component and device fragments, exactly as they would be listed in
BOARD_VENDOR_SEPOLICY_DIRS / SYSTEM_EXT_{PUBLIC,PRIVATE}_SEPOLICY_DIRS) and checks the structure
the integration spec fixes. It cannot see AOSP base-policy grants, so a pass here is necessary,
not sufficient. Every report ends with the line naming the gates it does not replace.

Checks (each failure is one line `ERROR [rule] location: message`):
  decl        every type/attribute/property type is declared exactly once across all directories
              (component and device policy must not redeclare each other's names)
  placement   canonical platform-visible names live in system_ext/public, vendor-owned names in
              vendor (§4.1); vendor policy names nothing declared only in system_ext/private; no
              vendor rule has librehu_app, reverseview or xcertplay_app as its source (§4.1)
  undeclared  every name the project policy references is declared in the assembled set or is a
              known AOSP name (an undeclared name fails `m selinux_policy`)
  required    the device-owned types of §4.2-§4.3 are declared
  neverallow  every §4.5 rule is present (semantic match: sets compared as sets); identical
              duplicates are noted, not failed
  violation   no allow/allowxperm in the assembled project policy violates any assembled
              neverallow/neverallowxperm, evaluated over the project's own types plus known AOSP
              domains (attribute membership from type, typeattribute and the hal_* macros),
              for both the user and the userdebug evaluation of userdebug_or_eng()
  ioctl       every ioctl grant on a bounded device type has an allowxperm, inside the bound,
              and equal to the §4.4 set for its domain
  recovery    `-recovery` appears only in block-device write neverallows; the per-unit and
              protected open/read/ioctl rule has no exception; no project rule grants `recovery`
  contexts    property_contexts and service_contexts keys are unique; the §4.1/§4.3 lines are each
              present exactly once; each property type is declared with the macro §4.3 names; the
              service types are hal_service_type + service_manager_type in system_ext/public;
              file_contexts/genfs_contexts keys are unique
  partitions  by-name labels of §4.2 (per-unit, protected, WCN, l_agdsp, prodnv, socko)
  setprop     each §4.3 setter holds set_prop on its property type
  fmwl1       --variant default: no sysfs_wake_lock write or block_suspend for vendor_init or
              fyt_mcu; --variant fmwl1: both, for both domains (init-selinux §3.3)
  fm          without --with-fm (RD-1 open): no hal_broadcastradio member, no FM placeholder

Usage:
  check-sepolicy.py --vendor DIR [--vendor DIR ...] --public DIR ... --private DIR ...
                    [--variant default|fmwl1] [--with-fm] [--json]

Exit status: 0 structural pass, 1 rule violation, 2 usage or I/O error.
Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402

GATE_NOTE = ("host-structural only: AV-5 (`m selinux_policy`, secilc on the split policy, "
             "treble_sepolicy_tests, sepolicy_tests) is still required")

PARTS = ("vendor", "public", "private")

# --------------------------------------------------------------------------------------------
# Spec tables (init-selinux.md). tests/host/test_android_device.py compares these with the spec.
# --------------------------------------------------------------------------------------------

# §4.5, verbatim.
REQUIRED_NEVERALLOWS = r"""
neverallow * fyt_socko_file:file { execute execute_no_trans map };
neverallow * fyt_socko_file:system module_load;
neverallow * { fyt_socko_file vendor_prodnv_file }:file { write append create unlink rename setattr };
neverallow { domain -recovery } { fyt_perunit_block_device fyt_protected_block_device fyt_wcn_block_device agdsp_block_device fyt_prodnv_block_device fyt_socko_block_device }:blk_file { write append };
neverallow * { fyt_perunit_block_device fyt_protected_block_device }:blk_file { open read ioctl };
neverallow * sysfs_fyt_mmc_force_ro:file { write append };
neverallow { domain -librehu_app -hal_broadcastradio_server } i2c4_device:chr_file { open read write ioctl };
neverallow { appdomain -librehu_app } i2c4_device:chr_file { open read write ioctl };
neverallowxperm * i2c4_device:chr_file ioctl { 0x0706 0x0707 };
neverallow { hal_audio_default agdspd } i2c4_device:chr_file open;
neverallowxperm * fyt_mfi_i2c_device:chr_file ioctl { 0x0706 0x0707 };
neverallow { domain -fyt_mcu } fytmcu_device:chr_file { open read write ioctl };
neverallowxperm * fytmcu_device:chr_file ioctl ~{ 0x5401 0x5402 0x540b };
neverallow { domain -librehu_app -hal_reversecam_default -servicemanager userdebug_or_eng(`-shell') } fyt_mcu:binder call;
neverallow { domain -fyt_mcu -init -vendor_init } vendor_fytmcu_data_file:file { write append create unlink rename };
neverallow { domain -librehu_app -ueventd -vendor_init } sysfs_librehu_board:file write;
neverallow { domain -hal_broadcastradio_server -ueventd -vendor_init } sysfs_fyt_radio:file write;
neverallow { domain -agdspd -ueventd } sysfs_audcp_boot:file write;
neverallow { domain -hal_bluetooth_default -ueventd } sysfs_rfkill_ttybt:file write;
neverallow { domain -hal_bluetooth_default -ueventd } sysfs_fyt_bt_power:file write;
neverallow { domain -hal_reversecam_default } { sprd_camera_device reverse_gpio_device }:chr_file { open read write ioctl };
neverallow { domain -hal_reversecam_default } sysfs_reverse_dt:file { open read };
neverallowxperm * reverse_gpio_device:chr_file ioctl ~{ 0xb401 0xb405 0xb407 };
neverallowxperm * sprd_camera_device:chr_file ioctl ~{
    0x5208 0x5212 0x521a 0x5218 0x52ff
    0x5a00-0x5a05 0x5a07 0x5a09-0x5a0a 0x5a0e-0x5a13 0x5a18 0x5a1f-0x5a20 0x5a2e-0x5a2f 0x5a36 };
neverallow { domain -reverseview -librehu_app -hal_reversecam_default -fyt_mcu -servicemanager userdebug_or_eng(`-shell') } hal_reversecam_default:binder call;
neverallow { domain -fyt_mcu -vendor_init -init } vendor_fytmcu_prop:property_service set;
neverallow { domain -fyt_deadline -init } vendor_fyt_deadline_prop:property_service set;
neverallow { domain -hal_reversecam_default -fyt_deadline -vendor_init -init } { vendor_reversecam_prop vendor_reversecam_state_prop }:property_service set;
"""

# §4.3 property_contexts, verbatim.
REQUIRED_PROPERTY_CONTEXTS = """
vendor.agdsp.                      u:object_r:vendor_agdsp_prop:s0              prefix string
vendor.audio.agdsp_standby_ack     u:object_r:vendor_audio_agdsp_ack_prop:s0    exact string
vendor.reversecam.state            u:object_r:vendor_reversecam_state_prop:s0   exact enum INIT OFF STARTING LIVE NO_SIGNAL FAULT
vendor.reversecam.                 u:object_r:vendor_reversecam_prop:s0         prefix string
vendor.fytmcu.                     u:object_r:vendor_fytmcu_prop:s0             prefix string
vendor.fyt.deadline.               u:object_r:vendor_fyt_deadline_prop:s0       prefix bool
"""

# §4.1 vendor_service_contexts, verbatim.
REQUIRED_SERVICE_CONTEXTS = """
vendor.librehu.reversecam.IReverseCamera/default  u:object_r:hal_reversecam_service:s0
vendor.librehu.fytmcu.IFytMcu/default            u:object_r:hal_fytmcu_service:s0
"""
LIBREHU_SEAPP = ("user=system seinfo=platform isPrivApp=true name=org.librehu.service "
                 "domain=librehu_app type=system_app_data_file")

# §4.3 property table: type -> (declaring macro, setters).
PROPERTY_TYPES = {
    "vendor_agdsp_prop": ("vendor_restricted_prop", ("agdspd",)),
    "vendor_audio_agdsp_ack_prop": ("vendor_internal_prop", ("hal_audio_default",)),
    "vendor_reversecam_state_prop": ("vendor_restricted_prop", ("hal_reversecam_default",)),
    "vendor_reversecam_prop": ("vendor_internal_prop", ("vendor_init", "hal_reversecam_default")),
    "vendor_fytmcu_prop": ("vendor_restricted_prop", ("fyt_mcu", "vendor_init")),
    "vendor_fyt_deadline_prop": ("vendor_internal_prop", ("fyt_deadline",)),
}

SERVICE_TYPES = ("hal_reversecam_service", "hal_fytmcu_service")

# §4.1: platform-visible names (system_ext/public).
PUBLIC_NAMES = ("librehu_app", "reverseview", "i2c4_device", "sysfs_librehu_board", "fyt_mfi_i2c_device",
                "hal_reversecam", "hal_reversecam_client", "hal_reversecam_server",
                "hal_fytmcu", "hal_fytmcu_client", "hal_fytmcu_server",
                "hal_reversecam_service", "hal_fytmcu_service")
# Rules with these sources belong in system_ext/private (§4.1).
CORE_SOURCES = ("librehu_app", "reverseview", "xcertplay_app")

# §4.2-§4.4: vendor-declared names the device/components must provide.
VENDOR_NAMES = (
    "fytmcu_device", "fyt_mcu", "vendor_fytmcu_data_file", "reverse_gpio_device", "sprd_camera_device",
    "hal_reversecam_default", "sysfs_tp2850", "sysfs_reverse_dt", "vendor_reversecam_data_file",
    "agdspd", "agdsp_block_device", "sysfs_audcp_boot", "fyt_deadline",
    "fyt_ext_bt_tty_device", "fyt_i2c_other_device", "fyt_vsp_device", "fyt_wcn_block_device",
    "fyt_prodnv_block_device", "fyt_socko_block_device", "fyt_perunit_block_device",
    "fyt_protected_block_device", "vendor_prodnv_file", "fyt_socko_file", "fyt_wcn_config_file",
    "sysfs_fyt_radio",
    "sysfs_fyt_bt_power", "sysfs_fyt_ioctrl", "sysfs_rfkill_ttybt", "sysfs_fyt_mmc_force_ro",
) + tuple(PROPERTY_TYPES)

# §4.4 exact ioctl sets: (domain, type) -> commands. FM HAL: subset of the i2c4 set (RD-1).
IOCTL_EXACT = {
    ("fyt_mcu", "fytmcu_device"): {0x5401, 0x5402, 0x540b},
    ("hal_reversecam_default", "reverse_gpio_device"): {0xb401, 0xb405, 0xb407},
    ("librehu_app", "i2c4_device"): {0x0703, 0x0705},
    ("xcertplay_app", "fyt_mfi_i2c_device"): {0x0703, 0x0705},
}
IOCTL_SUBSET = {"i2c4_device": {0x0703, 0x0705}}
# Device types whose ioctls are bounded by a §4.5 neverallowxperm.
BOUNDED_TYPES = ("fytmcu_device", "reverse_gpio_device", "sprd_camera_device", "i2c4_device",
                 "fyt_mfi_i2c_device")

# §4.2 partition labels (file_contexts on the by-name path).
PERUNIT_PARTS = ("miscdata", "l_fixnv1", "l_fixnv2", "l_runtimenv1", "l_runtimenv2", "persist", "fytdata",
                 "lsecdata")
PROTECTED_PARTS = ("uboot", "uboot_bak", "sml", "sml_bak", "trustos", "trustos_bak", "teecfg", "teecfg_bak",
                   "recovery", "dtbo", "boot", "vbmeta", "vbmeta_bak", "vbmeta_system", "vbmeta_vendor", "odmko",
                   "l_modem", "l_deltanv", "l_gdsp", "l_ldsp", "l_cdsp", "pm_sys", "logo", "fbootlogo",
                   "uboot_log", "sysdumpdb", "oem", "lsecfs")
PARTITION_LABELS = dict(
    [(p, "fyt_perunit_block_device") for p in PERUNIT_PARTS]
    + [(p, "fyt_protected_block_device") for p in PROTECTED_PARTS]
    + [("l_agdsp", "agdsp_block_device"), ("wcnmodem", "fyt_wcn_block_device"),
       ("gnssmodem", "fyt_wcn_block_device"), ("prodnv", "fyt_prodnv_block_device"),
       ("socko", "fyt_socko_block_device")])
AOSP_PARTITION_LABELS = {"userdata": "userdata_block_device", "metadata": "metadata_block_device",
                         "cache": "cache_block_device", "misc": "misc_block_device",
                         "super": "super_block_device"}
# Whole-disk, boot areas and RPMB (SS-F21): any file_contexts path matching these must be protected.
PROTECTED_NODES = ("/dev/block/mmcblk0", "/dev/block/mmcblk0boot0", "/dev/block/mmcblk0boot1",
                   "/dev/block/mmcblk0rpmb")

# Names that AOSP system/sepolicy (Android 15) declares and the project policy references.
AOSP_DOMAINS = ("init", "vendor_init", "ueventd", "apexd", "vold", "tee", "wpa_supplicant_macsec",
                "shell", "su", "servicemanager", "vndservicemanager",
                "system_server", "surfaceflinger", "kernel", "recovery", "cameraserver", "vendor_modprobe",
                "hal_audio_default", "hal_bluetooth_default", "hal_wifi_default", "hal_wifi_supplicant_default",
                "hal_light_default", "dumpstate", "watchdogd", "system_app", "platform_app", "priv_app",
                "untrusted_app")
AOSP_COREDOMAINS = ("init", "ueventd", "shell", "su", "servicemanager", "system_server", "surfaceflinger",
                    "kernel", "recovery", "cameraserver", "dumpstate", "watchdogd", "system_app",
                    "platform_app", "priv_app", "untrusted_app")
AOSP_APPS = ("system_app", "platform_app", "priv_app", "untrusted_app")
# Exact extra source exclusions accepted when an Android 15 base-policy grant would make the
# stronger project neverallow fail to compile. Key: (targets, classes, permissions). Every entry
# is cited in device sepolicy README §6; no other AOSP domain is accepted merely because it exists.
AOSP_NEVERALLOW_EXCEPTIONS = {
    (("fyt_socko_file",), ("file",), ("execute", "execute_no_trans", "map")): {"init"},
    (("fyt_perunit_block_device", "fyt_protected_block_device"), ("blk_file",),
     ("ioctl", "open", "read")): {"init"},
    (("sysfs_fyt_mmc_force_ro",), ("file",), ("append", "write")): {"ueventd", "vendor_init"},
    (("sysfs_audcp_boot",), ("file",), ("write",)): {"vendor_init"},
    (("sysfs_rfkill_ttybt",), ("file",), ("write",)): {"vendor_init"},
    (("sysfs_fyt_bt_power",), ("file",), ("write",)): {"vendor_init"},
    (("sysfs_reverse_dt",), ("file",), ("open", "read")): {
        "apexd", "hal_bluetooth", "hal_telephony_server", "hal_wifi", "hal_wifi_supplicant", "init", "tee",
        "ueventd", "vendor_init", "vold", "wpa_supplicant_macsec"},
}
AOSP_TYPES = {
    "sysfs_wake_lock": ("sysfs_type", "fs_type"), "sysfs": ("sysfs_type", "fs_type"),
    "sysfs_leds": ("sysfs_type", "fs_type"), "vendor_configs_file": ("file_type", "vendor_file_type"),
    "block_device": ("dev_type",), "kmsg_device": ("dev_type",), "audio_device": ("dev_type",),
    "input_device": ("dev_type",), "kmem_device": ("dev_type",), "port_device": ("dev_type",),
    "serial_device": ("dev_type",), "tty_device": ("dev_type",), "video_device": ("dev_type",),
    "graphics_device": ("dev_type",), "hci_attach_dev": ("dev_type",),
    "dmabuf_system_heap_device": ("dev_type",), "proc_asound": ("fs_type",),
    "build_vendor_prop": ("property_type",), "build_prop": ("property_type",),
    "boot_status_prop": ("property_type",), "surfaceflinger_service": ("service_manager_type",),
    "power_service": ("service_manager_type",), "system_app_data_file": ("file_type", "data_file_type"),
    "vendor_file": ("file_type", "vendor_file_type"), "vendor_toolbox_exec": ("file_type", "exec_type"),
    "hal_audio_default_exec": ("file_type", "exec_type", "vendor_file_type"),
    "userdata_block_device": ("dev_type",), "metadata_block_device": ("dev_type",),
    "cache_block_device": ("dev_type",), "misc_block_device": ("dev_type",), "super_block_device": ("dev_type",),
    "mnt_vendor_file": ("file_type",), "vendor_data_file": ("file_type", "data_file_type"),
    "hal_bluetooth_default_exec": ("file_type", "exec_type", "vendor_file_type"),
    "hal_graphics_composer_default_exec": ("file_type", "exec_type", "vendor_file_type"),
    "hal_graphics_allocator_default_exec": ("file_type", "exec_type", "vendor_file_type"),
    "hal_light_default_exec": ("file_type", "exec_type", "vendor_file_type"),
    "same_process_hal_file": ("file_type", "vendor_file_type"),
}
AOSP_ATTRIBUTES = ("domain", "coredomain", "appdomain", "dev_type", "sysfs_type", "fs_type", "file_type",
                   "data_file_type", "core_data_file_type", "exec_type", "vendor_file_type",
                   "system_file_type", "hal_service_type", "service_manager_type", "property_type",
                   "mlstrustedsubject", "hal_graphics_allocator", "hal_graphics_allocator_client",
                   "hal_graphics_allocator_server", "hal_broadcastradio", "hal_broadcastradio_client",
                   "hal_broadcastradio_server", "hal_audio", "hal_audio_server", "hal_audio_client",
                   "hal_bluetooth", "hal_bluetooth_server", "hal_bluetooth_client", "hal_telephony_server",
                   "hal_wifi",
                   "hal_wifi_supplicant", "contextmount_type",
                   "app_api_service", "system_api_service", "system_server_service")
AOSP_NAMES = set(AOSP_DOMAINS) | set(AOSP_TYPES) | set(AOSP_ATTRIBUTES) | {"self"}

PERM_MACROS = {
    "r_file_perms": {"getattr", "open", "read", "ioctl", "lock", "map", "watch", "watch_reads"},
    "w_file_perms": {"open", "append", "write", "lock", "map"},
    "x_file_perms": {"getattr", "execute", "execute_no_trans", "map"},
    "r_dir_perms": {"open", "getattr", "read", "search", "ioctl", "lock", "watch", "watch_reads"},
}
PERM_MACROS["rw_file_perms"] = PERM_MACROS["r_file_perms"] | PERM_MACROS["w_file_perms"]
PERM_MACROS["create_file_perms"] = PERM_MACROS["rw_file_perms"] | {"create", "rename", "setattr", "unlink"}
PERM_MACROS["rw_dir_perms"] = PERM_MACROS["r_dir_perms"] | {"add_name", "remove_name", "write"}
PERM_MACROS["create_dir_perms"] = PERM_MACROS["rw_dir_perms"] | {"create", "reparent", "rename", "rmdir",
                                                                  "setattr"}
CLASS_MACROS = {
    "global_capability_class_set": {"capability", "cap_userns"},
    "global_capability2_class_set": {"capability2", "cap2_userns"},
    "file_class_set": {"file", "dir", "lnk_file", "chr_file", "blk_file", "sock_file", "fifo_file"},
    "dir_file_class_set": {"file", "dir", "lnk_file", "chr_file", "blk_file", "sock_file", "fifo_file"},
}
PROP_MACROS = ("vendor_restricted_prop", "vendor_internal_prop", "vendor_public_prop", "system_restricted_prop",
               "system_internal_prop", "system_public_prop", "system_vendor_config_prop")
KNOWN_MACROS = set(PROP_MACROS) | {
    "hal_attribute", "hal_server_domain", "hal_client_domain", "hal_attribute_service", "init_daemon_domain",
    "binder_use", "binder_call", "binder_service", "r_dir_file", "get_prop", "set_prop", "wakelock_use",
    "userdebug_or_eng", "app_domain", "net_domain", "add_service", "add_hwservice", "domain_auto_trans",
    "domain_trans", "file_type_auto_trans", "use_apex_info"}
RULE_KEYWORDS = ("allow", "allowxperm", "neverallow", "neverallowxperm", "dontaudit", "dontauditxperm",
                 "auditallow")


class Error(Exception):
    pass


# --------------------------------------------------------------------------------------------
# Parsing
# --------------------------------------------------------------------------------------------

TOKEN_RE = re.compile(r"\s+|(?P<q>`[^']*')|(?P<w>[A-Za-z0-9_.$*~\-]+)|(?P<p>[{}():;,])")


def strip_comments(text):
    return "\n".join(line.split("#", 1)[0] for line in text.splitlines())


def tokenize(text):
    """Tokens with line numbers. m4 `quoted' strings become one token (quotes stripped)."""
    out = []
    pos, line = 0, 1
    while pos < len(text):
        m = TOKEN_RE.match(text, pos)
        if not m:
            raise Error("line %d: unexpected character %r" % (line, text[pos]))
        s = m.group(0)
        if m.group("q") is not None:
            out.append(("Q", s[1:-1], line))
        elif m.group("w") is not None:
            out.append(("W", s, line))
        elif m.group("p") is not None:
            out.append(("P", s, line))
        line += s.count("\n")
        pos = m.end()
    return out


class Stmt:
    __slots__ = ("kind", "args", "file", "line", "cond", "part", "text")

    def __init__(self, kind, args, file, line, cond, part, text):
        self.kind, self.args, self.file, self.line = kind, args, file, line
        self.cond, self.part, self.text = cond, part, text

    def where(self):
        return "%s:%d" % (self.file, self.line)


def _read_group(toks, i):
    """toks[i] is '('. Return (raw token list inside, index after ')')."""
    depth, j, inner = 0, i, []
    while j < len(toks):
        t = toks[j]
        if t[0] == "P" and t[1] == "(":
            depth += 1
            if depth > 1:
                inner.append(t)
        elif t[0] == "P" and t[1] == ")":
            depth -= 1
            if depth == 0:
                return inner, j + 1
            inner.append(t)
        else:
            inner.append(t)
        j += 1
    raise Error("line %d: unbalanced '('" % toks[i][2])


def _split_args(inner):
    args, cur, depth = [], [], 0
    for t in inner:
        if t[0] == "P" and t[1] in "({":
            depth += 1
        elif t[0] == "P" and t[1] in ")}":
            depth -= 1
        if t[0] == "P" and t[1] == "," and depth == 0:
            args.append(cur)
            cur = []
        else:
            cur.append(t)
    args.append(cur)
    return args


def _tok_text(toks):
    return " ".join(t[1] for t in toks)


def parse_te(text, file, part, cond=None):
    toks = tokenize(strip_comments(text))
    return _parse_tokens(toks, file, part, cond)


def _parse_tokens(toks, file, part, cond):
    stmts = []
    i = 0
    while i < len(toks):
        kind, val, line = toks[i]
        if kind == "P" and val == ";":
            i += 1
            continue
        if kind != "W":
            raise Error("%s:%d: unexpected %r" % (file, line, val))
        if i + 1 < len(toks) and toks[i + 1][:2] == ("P", "("):
            inner, j = _read_group(toks, i + 1)
            if val == "userdebug_or_eng":
                if len(inner) == 1 and inner[0][0] == "Q":
                    sub = [(k, v, n + inner[0][2] - 1) for k, v, n in tokenize(inner[0][1])]
                else:
                    sub = inner
                stmts.extend(_parse_tokens(sub, file, part, "debug"))
            else:
                args = [_tok_text(a).strip() for a in _split_args(inner)]
                stmts.append(Stmt("macro:" + val, args, file, line, cond, part,
                                  "%s(%s)" % (val, ", ".join(args))))
            i = j
            continue
        # keyword statement up to ';' at depth 0
        j, depth, body = i + 1, 0, []
        while j < len(toks):
            t = toks[j]
            if t[0] == "P" and t[1] in "{(":
                depth += 1
            elif t[0] == "P" and t[1] in "})":
                depth -= 1
            if t[0] == "P" and t[1] == ";" and depth == 0:
                break
            body.append(t)
            j += 1
        if j >= len(toks):
            raise Error("%s:%d: statement '%s' has no ';'" % (file, line, val))
        stmts.append(Stmt(val, body, file, line, cond, part, val + " " + _tok_text(body) + ";"))
        i = j + 1
    return stmts


def _elem(body, i):
    """Parse one set element at body[i]: word, {set}, ~{set}, ~word. Returns (tokens, negated, next)."""
    t = body[i]
    neg = False
    if t[0] == "W" and t[1] == "~":
        neg, i = True, i + 1
        t = body[i]
    elif t[0] == "W" and t[1].startswith("~") and len(t[1]) > 1:
        return [t[1][1:]], True, i + 1
    if t[0] == "P" and t[1] == "{":
        j, items = i + 1, []
        while not (body[j][0] == "P" and body[j][1] == "}"):
            w = body[j]
            if w[0] == "W" and j + 1 < len(body) and body[j + 1][:2] == ("P", "("):
                inner, k = _read_group(body, j + 1)
                items.append("%s(%s)" % (w[1], " ".join(x[1] for x in inner)))
                j = k
                continue
            if w[0] != "W":
                raise Error("line %d: unexpected %r in set" % (w[2], w[1]))
            items.append(w[1])
            j += 1
        return items, neg, j + 1
    if t[0] != "W":
        raise Error("line %d: expected a name, got %r" % (t[2], t[1]))
    return [t[1]], neg, i + 1


class Rule:
    __slots__ = ("kind", "src", "tgt", "cls", "perms", "pneg", "xperm", "stmt")

    def key(self):
        return (self.kind, frozenset(self.src), frozenset(self.tgt), frozenset(self.cls),
                frozenset(self.perms), self.pneg)


def parse_rule(st):
    body = st.args
    r = Rule()
    r.kind, r.stmt = st.kind, st
    r.src, _, i = _elem(body, 0)
    r.tgt, _, i = _elem(body, i)
    if not (body[i][0] == "P" and body[i][1] == ":"):
        raise Error("%s: expected ':' in %s" % (st.where(), st.text))
    r.cls, _, i = _elem(body, i + 1)
    r.xperm = st.kind.endswith("xperm")
    if r.xperm:
        if body[i][1] != "ioctl":
            raise Error("%s: only ioctl xperms are supported" % st.where())
        i += 1
    r.perms, r.pneg, i = _elem(body, i)
    if i != len(body):
        raise Error("%s: trailing tokens in %s" % (st.where(), st.text))
    return r


def parse_ioctls(items):
    out = set()
    for it in items:
        m = re.fullmatch(r"(0x[0-9a-fA-F]+)(?:-(0x[0-9a-fA-F]+))?", it)
        if not m:
            raise Error("bad ioctl value %r" % it)
        lo = int(m.group(1), 16)
        hi = int(m.group(2), 16) if m.group(2) else lo
        if hi < lo:
            raise Error("bad ioctl range %r" % it)
        out.update(range(lo, hi + 1))
    return out


def parse_contexts(text, file, part, kind):
    """Returns list of (key, type, normalized line, lineno)."""
    out = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        f = line.split()
        if kind == "genfs":
            if f[0] != "genfscon" or len(f) < 4:
                raise Error("%s:%d: bad genfscon line" % (file, n))
            key, ctx = (f[1], f[2]), f[3]
        elif kind == "file":
            key, ctx = (f[0], f[1] if len(f) == 3 else None), f[-1]
        else:
            key, ctx = f[0], f[1] if len(f) > 1 else ""
        m = re.fullmatch(r"u:object_r:([A-Za-z0-9_]+):s0", ctx)
        if not m:
            raise Error("%s:%d: bad context %r" % (file, n, ctx))
        out.append((key, m.group(1), " ".join(f), n))
    return out


CONTEXT_FILES = {"file_contexts": "file", "genfs_contexts": "genfs", "property_contexts": "property",
                 "service_contexts": "service", "vndservice_contexts": "service",
                 "hwservice_contexts": "service", "seapp_contexts": "seapp"}


class Policy:
    def __init__(self):
        self.stmts = []
        self.contexts = {k: [] for k in ("file", "genfs", "property", "service", "seapp")}
        self.dirs = []

    def load_dir(self, path, part):
        if not os.path.isdir(path):
            raise Error("policy directory %s does not exist" % path)
        self.dirs.append((path, part))
        for name in sorted(os.listdir(path)):
            full = os.path.join(path, name)
            if not os.path.isfile(full):
                continue
            with open(full, encoding="utf-8") as f:
                text = f.read()
            rel = full
            if name.endswith(".te"):
                self.stmts.extend(parse_te(text, rel, part))
            elif name in CONTEXT_FILES:
                kind = CONTEXT_FILES[name]
                if kind == "seapp":
                    for n, raw in enumerate(text.splitlines(), 1):
                        line = raw.split("#", 1)[0].strip()
                        if not line:
                            continue
                        norm = " ".join(line.split())
                        domain = next((x.split("=", 1)[1] for x in norm.split()
                                       if x.startswith("domain=")), "")
                        self.contexts[kind].append(((norm,), domain, norm, "%s:%d" % (rel, n), part))
                    continue
                for key, typ, norm, n in parse_contexts(text, rel, part, kind):
                    self.contexts[kind].append((key, typ, norm, "%s:%d" % (rel, n), part))


# --------------------------------------------------------------------------------------------
# Model
# --------------------------------------------------------------------------------------------

class Model:
    """Declarations, attribute membership and expanded allow rules of the project policy."""

    def __init__(self, pol):
        self.pol = pol
        self.decls = {}      # name -> list of (kind, part, where, detail)
        self.attrs_of = {}   # type -> set(attr), unconditional
        self.attrs_dbg = {}  # type -> set(attr), only inside userdebug_or_eng()
        self._cur = None
        self.refs = []       # (name, stmt)
        self.allows = []     # Rule with concrete fields (src, tgt, cls, perms as sets), cond
        self.xallows = []
        self.never = []      # Rule
        self.prop_macro = {}  # prop type -> macro
        self.setprops = set()  # (domain, type)
        self.notes = []
        self.unknown_macros = []
        for st in pol.stmts:
            self._cur = st
            self._stmt(st)

    def declare(self, name, kind, st, detail=None):
        self.decls.setdefault(name, []).append((kind, st.part, st.where(), detail))

    def member(self, t, *attrs):
        table = self.attrs_dbg if self._cur is not None and self._cur.cond else self.attrs_of
        table.setdefault(t, set()).update(a for a in attrs if a)

    def ref(self, names, st):
        for n in names:
            n = n.lstrip("-~")
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", n):
                self.refs.append((n, st))

    def add_allow(self, st, src, tgt, cls, perms, kind="allow"):
        r = Rule()
        r.kind, r.stmt, r.src, r.tgt, r.cls, r.perms, r.pneg, r.xperm = kind, st, src, tgt, cls, perms, False, False
        self.allows.append(r)

    def _stmt(self, st):
        k = st.kind
        if k == "type":
            names = [t[1] for t in st.args if t[0] == "W"]
            self.declare(names[0], "type", st, tuple(names[1:]))
            self.member(names[0], *names[1:])
            self.ref(names[1:], st)
        elif k == "attribute":
            self.declare(st.args[0][1], "attribute", st)
        elif k == "typeattribute":
            names = [t[1] for t in st.args if t[0] == "W"]
            self.member(names[0], *names[1:])
            self.ref(names, st)
        elif k in RULE_KEYWORDS:
            r = parse_rule(st)
            self.ref(r.src + r.tgt, st)
            if k == "allow":
                self.allows.append(r)
            elif k == "allowxperm":
                self.xallows.append(r)
            elif k.startswith("neverallow"):
                self.never.append(r)
        elif k.startswith("macro:"):
            self._macro(k[6:], st.args, st)
        elif k in ("type_transition", "typealias", "expandattribute", "genfscon"):
            pass
        else:
            self.notes.append("%s: statement '%s' not modelled" % (st.where(), k))

    def _macro(self, m, a, st):
        if m in PROP_MACROS:
            self.declare(a[0], "type", st, (m,))
            self.member(a[0], "property_type")
            self.prop_macro.setdefault(a[0], []).append(m)
            return
        if m not in KNOWN_MACROS:
            self.unknown_macros.append((m, st))
        names = [x for arg in a for x in arg.replace("{", " ").replace("}", " ").split()]
        if m == "hal_attribute":
            for suffix in ("", "_client", "_server"):
                self.declare("hal_%s%s" % (a[0], suffix), "attribute", st)
            return
        self.ref(names, st)
        if m == "hal_server_domain":
            self.member(a[0], a[1], a[1] + "_server")
        elif m == "hal_client_domain":
            self.member(a[0], a[1] + "_client")
        elif m == "binder_call":
            src, tgt = a[0].split(), _setwords(a[1])
            self.add_allow(st, src, tgt, ["binder"], ["call", "transfer"])
            self.add_allow(st, tgt, src, ["binder"], ["transfer"])
        elif m == "binder_use":
            self.add_allow(st, [a[0]], ["servicemanager"], ["binder"], ["call", "transfer"])
        elif m == "set_prop":
            self.add_allow(st, [a[0]], [a[1]], ["property_service"], ["set"])
            self.add_allow(st, [a[0]], [a[1]], ["file"], ["read", "open", "getattr", "map"])
            self.setprops.add((a[0], a[1], st.cond))
        elif m == "get_prop":
            self.add_allow(st, [a[0]], [a[1]], ["file"], ["read", "open", "getattr", "map"])
        elif m == "hal_attribute_service":
            self.add_allow(st, [a[0] + "_client"], [a[1]], ["service_manager"], ["find"])
            self.add_allow(st, [a[0] + "_server"], [a[1]], ["service_manager"], ["add", "find"])
        elif m == "r_dir_file":
            self.add_allow(st, [a[0]], [a[1]], ["dir"], sorted(PERM_MACROS["r_dir_perms"]))
            self.add_allow(st, [a[0]], [a[1]], ["file", "lnk_file"], sorted(PERM_MACROS["r_file_perms"]))
        elif m == "init_daemon_domain":
            self.ref([a[0] + "_exec"], st)


def _setwords(s):
    return s.replace("{", " ").replace("}", " ").split()


class Universe:
    """Expands names/attributes/sets to concrete type names for one build (user or userdebug)."""

    def __init__(self, model, debug):
        self.debug = debug
        attrs_of = {}
        for table in (model.attrs_of, model.attrs_dbg) if debug else (model.attrs_of,):
            for t, a in table.items():
                attrs_of.setdefault(t, set()).update(a)
        for d in AOSP_DOMAINS:
            attrs_of.setdefault(d, set()).add("domain")
        for d in AOSP_COREDOMAINS:
            attrs_of.setdefault(d, set()).add("coredomain")
        for d in AOSP_APPS:
            attrs_of.setdefault(d, set()).add("appdomain")
        for t, a in AOSP_TYPES.items():
            attrs_of.setdefault(t, set()).update(a)
        declared_attrs = {n for n, ds in model.decls.items() if any(d[0] == "attribute" for d in ds)}
        self.attributes = set(AOSP_ATTRIBUTES) | declared_attrs
        types = {n for n, ds in model.decls.items() if any(d[0] == "type" for d in ds)}
        types |= set(AOSP_DOMAINS) | set(AOSP_TYPES)
        # A typeattribute on an undeclared name still makes it a (pending) type.
        types |= {t for t in attrs_of if t not in self.attributes}
        self.types = types
        self.members = {}
        for t in types:
            for a in attrs_of.get(t, ()):
                self.members.setdefault(a, set()).add(t)

    def name(self, n):
        if n == "*":
            return set(self.types)
        if n in self.attributes:
            return set(self.members.get(n, ()))
        return {n}

    def expand(self, items):
        inc, exc = set(), set()
        for it in items:
            m = re.fullmatch(r"userdebug_or_eng\((.*)\)", it)
            if m:
                if not self.debug:
                    continue
                for w in m.group(1).split():
                    (exc if w.startswith("-") else inc).update(self.name(w.lstrip("-")))
                continue
            if it.startswith("-"):
                exc |= self.name(it[1:])
            else:
                inc |= self.name(it)
        return inc - exc


def expand_classes(items):
    out = set()
    for c in items:
        out |= CLASS_MACROS.get(c, {c})
    return out


def expand_perms(items):
    out = set()
    for p in items:
        out |= PERM_MACROS.get(p, {p})
    return out


# --------------------------------------------------------------------------------------------
# Checks
# --------------------------------------------------------------------------------------------

class Report:
    def __init__(self):
        self.errors = []
        self.notes = []

    def err(self, rule, where, msg):
        self.errors.append({"rule": rule, "where": where, "msg": msg})

    def note(self, msg):
        self.notes.append(msg)


def _parse_spec_rules(text):
    stmts = parse_te(text, "<spec>", "vendor")
    return [parse_rule(s) for s in stmts]


def check(pol, variant="default", with_fm=False):
    rep = Report()
    model = Model(pol)
    for n in model.notes:
        rep.note(n)
    for m, st in model.unknown_macros:
        rep.note("%s: macro %s() not modelled; its effects are not checked here" % (st.where(), m))

    # decl ---------------------------------------------------------------------------------
    for name, ds in sorted(model.decls.items()):
        if len(ds) > 1:
            rep.err("decl", ds[1][2], "%s declared %d times (%s)" % (
                name, len(ds), ", ".join(d[2] for d in ds)))
        if name in AOSP_NAMES:
            rep.err("decl", ds[0][2], "%s is an AOSP name and must not be redeclared" % name)

    def decl_part(name):
        ds = model.decls.get(name)
        return ds[0][1] if ds else None

    # placement ------------------------------------------------------------------------------
    for name in PUBLIC_NAMES:
        p = decl_part(name)
        if p is not None and p != "public":
            rep.err("placement", model.decls[name][0][2], "%s must be declared in system_ext/public, not %s" % (
                name, p))
    for name in VENDOR_NAMES:
        p = decl_part(name)
        if p is not None and p != "vendor":
            rep.err("placement", model.decls[name][0][2], "%s must be declared in vendor policy, not %s" % (name, p))
    private_only = {n for n, ds in model.decls.items() if all(d[1] == "private" for d in ds)}
    for n, st in model.refs:
        if st.part == "vendor" and n in private_only:
            rep.err("placement", st.where(), "vendor policy names %s, declared only in system_ext/private" % n)
        if st.part == "public" and n in private_only:
            rep.err("placement", st.where(), "system_ext/public names private %s" % n)
    vendor_only = {n for n, ds in model.decls.items() if all(d[1] == "vendor" for d in ds)}
    for n, st in model.refs:
        if st.part in ("public", "private") and n in vendor_only:
            rep.err("placement", st.where(), "system_ext policy names vendor type %s (vendor types are not "
                    "visible to platform policy; the rule belongs in vendor policy)" % n)
    for r in model.allows + model.xallows:
        st = r.stmt
        if st.part == "vendor" and set(r.src) & set(CORE_SOURCES) and not set(r.tgt) & vendor_only:
            rep.err("placement", st.where(), "rule with source %s and only platform-visible targets belongs in "
                    "system_ext/private: %s" % ("/".join(sorted(set(r.src) & set(CORE_SOURCES))), st.text))
    for st in pol.stmts:
        if st.part == "vendor" and st.kind == "typeattribute" and any(t[1] == "coredomain" for t in st.args):
            rep.err("placement", st.where(), "vendor policy adds coredomain: %s" % st.text)
        if st.part == "vendor" and st.kind.startswith("macro:hal_client_domain") and st.args[0] in CORE_SOURCES:
            rep.err("placement", st.where(), "client rule for %s belongs in system_ext/private" % st.args[0])

    # undeclared -----------------------------------------------------------------------------
    declared = set(model.decls)
    seen = set()
    for n, st in model.refs:
        if n in declared or n in AOSP_NAMES or n in seen:
            continue
        if n in PERM_MACROS or n in CLASS_MACROS:
            continue
        seen.add(n)
        rep.err("undeclared", st.where(), "%s is referenced but declared nowhere in the assembled policy" % n)
    for kind in ("file", "genfs", "property", "service"):
        for key, typ, norm, where, part in pol.contexts[kind]:
            if typ not in declared and typ not in AOSP_NAMES and typ not in seen:
                seen.add(typ)
                rep.err("undeclared", where, "context type %s is declared nowhere" % typ)

    # required declarations ------------------------------------------------------------------
    for name in PUBLIC_NAMES + VENDOR_NAMES:
        if name not in declared:
            rep.err("required", "-", "%s (init-selinux §4.1-§4.4) is not declared" % name)

    # neverallow presence --------------------------------------------------------------------
    present = {}
    for r in model.never:
        present.setdefault(r.key(), []).append(r.stmt.where())
    for r in _parse_spec_rules(REQUIRED_NEVERALLOWS):
        locs = present.get(r.key())
        if locs:
            if len(locs) > 1:
                rep.note("identical §4.5 rule at %s" % ", ".join(locs))
            continue
        cover = _aosp_exception_cover(r, model.never)
        if cover is None:
            rep.err("neverallow", "-", "§4.5 rule missing: %s" % " ".join(r.stmt.text.split()))
        else:
            rep.note("§4.5 rule %s is carried with AOSP base-grant exceptions %s at %s (§4.5 allows these; "
                     "record them in the AV-5 report)" % (" ".join(r.stmt.text.split()),
                                                          " ".join(sorted(cover[0])), ", ".join(cover[1])))

    # neverallow evaluation ------------------------------------------------------------------
    for debug in (False, True):
        U = Universe(model, debug)
        build = "userdebug" if debug else "user"
        allows = [a for a in model.allows if debug or a.stmt.cond is None]
        xallows = [a for a in model.xallows if debug or a.stmt.cond is None]
        exp_allow = []
        for a in allows:
            src = U.expand(a.src)
            tgt = set()
            for t in a.tgt:
                tgt |= ({"self"} if t == "self" else U.expand([t]))
            exp_allow.append((a, src, tgt, expand_classes(a.cls), expand_perms(a.perms)))
        exp_x = []
        for a in xallows:
            src = U.expand(a.src)
            tgt = set()
            for t in a.tgt:
                tgt |= ({"self"} if t == "self" else U.expand([t]))
            exp_x.append((a, src, tgt, expand_classes(a.cls), parse_ioctls(a.perms)))
        for n in model.never:
            nsrc = U.expand(n.src)
            ntgt_self = "self" in n.tgt
            ntgt = U.expand([t for t in n.tgt if t != "self"])
            ncls = expand_classes(n.cls)
            if not n.xperm:
                nperms = expand_perms(n.perms)
                for a, src, tgt, cls, perms in exp_allow:
                    if not (cls & ncls):
                        continue
                    hit_p = (perms - nperms) if n.pneg else (perms & nperms) if "*" not in n.perms else perms
                    if not hit_p:
                        continue
                    for s in src & nsrc:
                        tt = {s if t == "self" else t for t in tgt}
                        hit_t = (tt & ntgt) | ({s} if ntgt_self and s in tt else set())
                        if hit_t:
                            rep.err("violation", a.stmt.where(), "%s build: %s grants %s %s:%s %s, forbidden by %s" % (
                                build, a.stmt.text, s, sorted(hit_t)[0], "/".join(sorted(cls & ncls)),
                                " ".join(sorted(hit_p)), n.stmt.where()))
                            break
                continue
            forbidden_all = parse_ioctls(n.perms)
            for a, src, tgt, cls, cmds in exp_x:
                if not (cls & ncls):
                    continue
                bad = (cmds - forbidden_all) if n.pneg else (cmds & forbidden_all)
                if bad and (src & nsrc) and (tgt & ntgt):
                    rep.err("violation", a.stmt.where(), "%s build: ioctl %s outside the bound of %s" % (
                        build, " ".join("0x%04x" % c for c in sorted(bad)), n.stmt.where()))
            # allow ... ioctl without any allowxperm grants every command.
            for a, src, tgt, cls, perms in exp_allow:
                if "ioctl" not in perms or not (cls & ncls):
                    continue
                for s in src & nsrc:
                    for t in tgt & ntgt:
                        covered = any(s in xs and t in xt and (cls & xc) for _, xs, xt, xc, _ in exp_x)
                        if not covered:
                            rep.err("ioctl", a.stmt.where(), "%s build: %s gets ioctl on %s without an allowxperm "
                                    "(every command allowed; bound %s)" % (build, s, t, n.stmt.where()))

    # ioctl exact sets -----------------------------------------------------------------------
    grants = {}
    for a in model.xallows:
        for s in a.src:
            for t in a.tgt:
                grants.setdefault((s, t), set()).update(parse_ioctls(a.perms))
    for (s, t), want in IOCTL_EXACT.items():
        got = grants.get((s, t))
        if got is not None and got != want:
            rep.err("ioctl", "-", "%s on %s: allowxperm %s, §4.4 requires exactly %s" % (
                s, t, _hex(got), _hex(want)))
        if got is None and s in declared and t in declared:
            rep.err("ioctl", "-", "%s has no allowxperm on %s (§4.4 requires %s)" % (s, t, _hex(want)))
    for (s, t), got in grants.items():
        if t in IOCTL_SUBSET and (s, t) not in IOCTL_EXACT and not got <= IOCTL_SUBSET[t]:
            rep.err("ioctl", "-", "%s on %s: %s is not a subset of %s" % (s, t, _hex(got), _hex(IOCTL_SUBSET[t])))
        if t in BOUNDED_TYPES and (s, t) not in IOCTL_EXACT and t not in IOCTL_SUBSET and t != "sprd_camera_device":
            rep.err("ioctl", "-", "%s is not a §4.4 ioctl user of %s" % (s, t))
        if t == "sprd_camera_device" and s != "hal_reversecam_default":
            rep.err("ioctl", "-", "%s is not a §4.4 ioctl user of sprd_camera_device" % s)
        if t == "i2c4_device" and s != "librehu_app" and not with_fm:
            rep.err("ioctl", "-", "%s ioctls on i2c4_device before RD-1 (only librehu_app)" % s)

    # recovery exceptions ---------------------------------------------------------------------
    block_types = {"fyt_perunit_block_device", "fyt_protected_block_device", "fyt_wcn_block_device",
                   "agdsp_block_device", "fyt_prodnv_block_device", "fyt_socko_block_device"}
    for n in model.never:
        if "-recovery" in n.src:
            if not (set(n.tgt) <= block_types and set(n.cls) == {"blk_file"}
                    and not n.pneg and set(n.perms) <= {"write", "append"}):
                rep.err("recovery", n.stmt.where(), "recovery may be exempted only from block-device write rules: %s"
                        % n.stmt.text)
        if (set(n.tgt) & {"fyt_perunit_block_device", "fyt_protected_block_device"}
                and set(n.perms) & {"open", "read", "ioctl"} and n.src != ["*"]):
            _, exc = _src_parts(n.src)
            bad = exc - {"init"}
            if bad or "recovery" in exc:
                rep.err("recovery", n.stmt.where(), "the per-unit/protected open/read/ioctl rule exempts %s: %s"
                        % (" ".join(sorted(bad | (exc & {"recovery"}))), n.stmt.text))
    for a in model.allows + model.xallows:
        if "recovery" in a.src or "recovery" in a.tgt:
            rep.err("recovery", a.stmt.where(), "project policy grants recovery (TARGET_NO_RECOVERY): %s" % a.stmt.text)

    # contexts ---------------------------------------------------------------------------------
    for kind in ("file", "genfs", "property", "service"):
        seen_k = {}
        for key, typ, norm, where, part in pol.contexts[kind]:
            if key in seen_k:
                rep.err("contexts", where, "%s context for %s already at %s" % (kind, key, seen_k[key]))
            else:
                seen_k[key] = where
            if kind in ("property", "service", "genfs") and part != "vendor":
                rep.err("contexts", where, "%s contexts belong in vendor policy (§4.1)" % kind)
    for kind, spec in (("property", REQUIRED_PROPERTY_CONTEXTS), ("service", REQUIRED_SERVICE_CONTEXTS)):
        lines = [" ".join(x.split()) for x in spec.strip().splitlines()]
        have = [c[2] for c in pol.contexts[kind]]
        for want in lines:
            cnt = have.count(want)
            if cnt != 1:
                rep.err("contexts", "-", "%s line present %d times (want 1): %s" % (kind, cnt, want))
    for typ, (macro, _) in PROPERTY_TYPES.items():
        got = model.prop_macro.get(typ)
        if got and got[0] != macro:
            rep.err("contexts", "-", "%s declared with %s, §4.3 requires %s" % (typ, got[0], macro))
        elif not got and typ in declared:
            rep.err("contexts", model.decls[typ][0][2], "%s must be declared with %s()" % (typ, macro))
    for typ in SERVICE_TYPES:
        ds = model.decls.get(typ)
        if ds and not {"hal_service_type", "service_manager_type"} <= set(ds[0][3] or ()):
            rep.err("contexts", ds[0][2], "%s must be hal_service_type, service_manager_type" % typ)

    librehu_seapp = [(norm, where) for _, domain, norm, where, _ in pol.contexts["seapp"]
                     if domain == "librehu_app"]
    for norm, where in librehu_seapp:
        if norm != LIBREHU_SEAPP:
            rep.err("seapp", where, "librehu_app seapp line must be exactly: %s" % LIBREHU_SEAPP)
    if len(librehu_seapp) > 1:
        rep.err("seapp", "-", "librehu_app seapp line appears %d times" % len(librehu_seapp))

    # partitions -------------------------------------------------------------------------------
    by_name = {}
    for key, typ, norm, where, part in pol.contexts["file"]:
        path = key[0]
        m = re.search(r"by-name/\(?([A-Za-z0-9_|]+)\)?$", path)
        if m:
            for p in m.group(1).split("|"):
                by_name.setdefault(p, []).append((typ, where))
    for node in PROTECTED_NODES:
        hits = []
        for key, typ, norm, where, part in pol.contexts["file"]:
            try:
                if re.fullmatch(key[0], node):
                    hits.append((typ, where))
            except re.error:
                continue
        if not hits:
            rep.err("partitions", "-", "no file_contexts label matches %s (want fyt_protected_block_device)" % node)
        for typ, where in hits:
            if typ != "fyt_protected_block_device":
                rep.err("partitions", where, "%s labelled %s, must be fyt_protected_block_device" % (node, typ))
    all_partition_labels = dict(PARTITION_LABELS)
    all_partition_labels.update(AOSP_PARTITION_LABELS)
    for p, want in sorted(all_partition_labels.items()):
        got = by_name.get(p)
        if not got:
            rep.err("partitions", "-", "no by-name file_contexts label for %s (want %s)" % (p, want))
            continue
        for typ, where in got:
            if typ != want:
                rep.err("partitions", where, "%s labelled %s, §4.2 requires %s" % (p, typ, want))
    for p, got in by_name.items():
        if p not in all_partition_labels:
            for typ, where in got:
                if typ in block_types:
                    rep.err("partitions", where, "%s is not a §4.2 %s partition" % (p, typ))

    # setprop ----------------------------------------------------------------------------------
    setters = {(d, t) for d, t, cond in model.setprops if cond is None}
    for typ, (_, who) in PROPERTY_TYPES.items():
        for d in who:
            if (d, typ) not in setters:
                rep.err("setprop", "-", "%s needs set_prop(%s, %s) (§4.3)" % (d, d, typ))

    # FM-WL1 shape -----------------------------------------------------------------------------
    U = Universe(model, False)
    wl = {}
    for a in model.allows:
        if a.stmt.cond is not None:
            continue
        src = U.expand(a.src)
        perms = expand_perms(a.perms)
        cls = expand_classes(a.cls)
        for d in ("vendor_init", "fyt_mcu"):
            if d not in src:
                continue
            if "sysfs_wake_lock" in U.expand(a.tgt) and "file" in cls and perms & {"write", "append"}:
                wl.setdefault(d, set()).add("write")
                wl.setdefault((d, "where"), []).append(a.stmt.where())
            if ("self" in a.tgt or d in a.tgt) and "capability2" in cls and "block_suspend" in perms:
                wl.setdefault(d, set()).add("block_suspend")
                wl.setdefault((d, "where"), []).append(a.stmt.where())
    for d in ("vendor_init", "fyt_mcu"):
        got = wl.get(d, set())
        if variant == "default" and got:
            rep.err("fmwl1", ", ".join(wl[(d, "where")]), "default variant grants %s %s; the restart bridge "
                    "belongs only to the FM-WL1 variant" % (d, " and ".join(sorted(got))))
        if variant == "fmwl1" and got != {"write", "block_suspend"}:
            rep.err("fmwl1", "-", "FM-WL1 variant: %s needs sysfs_wake_lock write and block_suspend, has %s" % (
                d, sorted(got) or "none"))

    # FM boundary -------------------------------------------------------------------------------
    if not with_fm:
        for t, attrs in model.attrs_of.items():
            if attrs & {"hal_broadcastradio", "hal_broadcastradio_server"}:
                rep.err("fm", "-", "%s is a broadcastradio HAL domain but RD-1 is open (no --with-fm)" % t)
        for st in pol.stmts:
            if "fm_hal_group" in st.text:
                rep.err("fm", st.where(), "unresolved <fm_hal_group> placeholder")

    rep.model = model
    return rep


def _src_parts(items):
    base, exc = set(), set()
    for it in items:
        if it.startswith("-"):
            exc.add(it[1:])
        elif it == "*":
            base.add("domain")
        else:
            base.add(it)
    return base, exc


def _aosp_exception_cover(spec, rules):
    """Rules equal to `spec` except for explicitly cited Android 15 base-policy exclusions.
    Returns (extra exclusions, locations) when they cover every permission, else None."""
    sbase, sexc = _src_parts(spec.src)
    signature = (tuple(sorted(spec.tgt)), tuple(sorted(spec.cls)), tuple(sorted(spec.perms)))
    allowed_extras = AOSP_NEVERALLOW_EXCEPTIONS.get(signature, set())
    perms, extra, where = set(), set(), []
    for n in rules:
        if (n.kind != spec.kind or set(n.tgt) != set(spec.tgt) or set(n.cls) != set(spec.cls)
                or n.pneg != spec.pneg):
            continue
        if not n.xperm and not set(n.perms) <= set(spec.perms):
            continue
        if n.xperm and set(n.perms) != set(spec.perms):
            continue
        nbase, nexc = _src_parts(n.src)
        add = nexc - sexc
        if nbase != sbase or not sexc <= nexc or not add <= allowed_extras:
            continue
        perms |= set(n.perms)
        extra |= {"-" + a for a in add}
        where.append(n.stmt.where())
    return (extra, where) if perms == set(spec.perms) and where else None


def _hex(s):
    return "{ %s }" % " ".join("0x%04x" % c for c in sorted(s))


def load(vendor=(), public=(), private=()):
    pol = Policy()
    for d in vendor:
        pol.load_dir(d, "vendor")
    for d in public:
        pol.load_dir(d, "public")
    for d in private:
        pol.load_dir(d, "private")
    return pol


def format_report(rep, label="sepolicy"):
    lines = ["ERROR [%s] %s: %s" % (e["rule"], e["where"], e["msg"]) for e in rep.errors]
    lines += ["note: %s" % n for n in rep.notes]
    lines.append("%s: %s (%d error%s); %s" % (label, "FAIL" if rep.errors else "structural PASS",
                                             len(rep.errors), "" if len(rep.errors) == 1 else "s", GATE_NOTE))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--vendor", action="append", default=[], metavar="DIR")
    ap.add_argument("--public", action="append", default=[], metavar="DIR")
    ap.add_argument("--private", action="append", default=[], metavar="DIR")
    ap.add_argument("--variant", choices=("default", "fmwl1"), default="default")
    ap.add_argument("--with-fm", action="store_true", help="RD-1 closed: the FM fragment is assembled")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if not (args.vendor or args.public or args.private):
        ap.error("no policy directory given")
    try:
        rep = check(load(args.vendor, args.public, args.private), args.variant, args.with_fm)
    except (Error, OSError) as e:
        print("check-sepolicy: %s" % e, file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"errors": rep.errors, "notes": rep.notes, "gate": GATE_NOTE}, indent=1))
    else:
        print(format_report(rep))
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
