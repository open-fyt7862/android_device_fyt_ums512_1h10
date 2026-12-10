#!/usr/bin/env python3
"""Build the two USB-stick folders for the LineageOS flash: the LineageOS stick and the restore stick.

Both sticks hold exactly three files: 6315_1.zip (the package), lsec6315update (FYT's updater, copied
from the official firmware) and updatecfg.txt with ONLY "twipe_data" (wipe /data, never twipe_all).

  lineage  The LineageOS OTA from the build (fyt-lineage-ota.zip, see tools/build-host/build.sh), with its
           update-binary replaced by FYT's official one and re-signed with the AOSP testkey. Refuses an OTA
           that isn't testkey-signed, writes a raw partition other than boot, or runs a program.
  restore  The selected unit's stock boot + super (system, product, vendor, elable), taken from the exact
           official package pinned by `units/<unit>/BoardConfig.mk` and re-signed with the AOSP testkey. Unlike the
           official 6315_1.zip it does NOT write the bootloader chain (spl/uboot/sml/tos/teecfg), dtbo, modems,
           NV (nvmerge) or socko, and does not run SetDeviceOemUIRotation. Reviews 2026-12-08: boot-flash F8,
           first-boot red team risk 5. The official images are byte-identical to the selected unit's recorded
           backup for system/vendor/elable/socko, so this returns only the partitions this project changes.

usage:
  build_sticks.py restore --unit <unit> --pkg "OfficialFirmwares/<package>.zip" --out sticks/restore-stock
  build_sticks.py lineage --unit <unit> --pkg "OfficialFirmwares/<package>.zip" --ota fyt-lineage-ota.zip \
                          --out sticks/lineage
"""
import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
BY_NAME = "/dev/block/platform/soc/soc:ap-apb/71400000.sdio/by-name"
BOOT_DEV = f"{BY_NAME}/boot"
MARKER = b"signed by SignApk\x00"
UPDATECFG = b"test\ntwipe_data\n\n"  # official format is "test\ntwipe_all\n\n"; we only wipe /data
DYNAMIC = ("product", "vendor", "system", "elable")  # same order as the official updater-script
FAT32_MAX = (1 << 32) - 1
POST_TIMESTAMP = 1800000000  # same as tools/ota/build_bootonly.py, accepted by FYT recovery on this unit
UPDATE_BINARY = "META-INF/com/google/android/update-binary"
UPDATER_SCRIPT = "META-INF/com/google/android/updater-script"
METADATA = "META-INF/com/android/metadata"
OTACERT = "META-INF/com/android/otacert"
# Edify functions FYT's official update-binary is known to have: every function the official 35420
# updater-script calls, plus names found as exact strings in the binary (is_mounted, range_sha1,
# is_substring, less_than_int, greater_than_int, block_image_verify). Names that could not be proven
# (unmount, concat, sha1_check, ...) are left out on purpose: the stick build then fails on the Mac
# instead of the install failing in the car. if/then/else/endif are keywords, not calls.
FYT_UPDATER_FUNCTIONS = {
    "getprop", "abort", "ui_print", "assert", "show_progress", "set_progress",
    "package_extract_file", "update_dynamic_partitions", "map_partition", "block_image_update",
    "run_programex", "last_run_status",
    "is_mounted", "range_sha1", "is_substring", "less_than_int", "greater_than_int", "block_image_verify",
}

RESTORE_SCRIPT = (
    'getprop("ro.product.device") == "ums512_1h10" || abort("E3004: This package is for '
    '\\"ums512_1h10\\" devices; this is a \\"" + getprop("ro.product.device") + "\\".");\n'
    'ui_print("restore stick: selected unit stock boot + super only");\n'
    'ui_print("bootloader, dtbo, modem, NV and socko are not touched");\n'
    'show_progress(0.100000, 0);\n'
    'assert(update_dynamic_partitions(package_extract_file("dynamic_partitions_op_list")));\n'
)
for _p in DYNAMIC:
    RESTORE_SCRIPT += (
        f'ui_print("writing {_p}...");\n'
        'show_progress(0.200000, 0);\n'
        f'block_image_update(map_partition("{_p}"), package_extract_file("{_p}.transfer.list"), '
        f'"{_p}.new.dat.br", "{_p}.patch.dat") ||\n'
        f'  abort("E2001: Failed to update {_p} image.");\n'
    )
RESTORE_SCRIPT += (
    'ui_print("writing boot...");\n'
    f'package_extract_file("boot.img", "{BOOT_DEV}");\n'
    'set_progress(1.000000);\n'
)

RESTORE_ENTRIES = (
    ["META-INF/com/android/metadata", "META-INF/com/android/otacert",
     "META-INF/com/google/android/update-binary", "dynamic_partitions_op_list", "boot.img"]
    + [f"{p}.{s}" for p in DYNAMIC for s in ("transfer.list", "new.dat.br", "patch.dat")]
)


def sign_in_place(path, key, cert):
    """Whole-file signapk -w signature, streamed (packages are >1 GB).

    Same layout as tools/ota/build_bootonly.py: detached SHA-1 PKCS#7 over the zip up to the EOCD
    comment-length field, stored in the zip comment with the signapk footer.
    """
    size = os.path.getsize(path)
    with open(path, "rb") as f:
        f.seek(size - 22)
        eocd = f.read(22)
    if eocd[:4] != b"PK\x05\x06" or eocd[20:22] != b"\x00\x00":
        sys.exit("sign: EOCD not at the tail, or the zip already has a comment")
    region_len = size - 2
    with open(path, "r+b") as f:
        f.truncate(region_len)  # the signed region ends right before the comment length
    with tempfile.TemporaryDirectory() as td:
        p7 = os.path.join(td, "sig.p7")
        subprocess.run(["openssl", "smime", "-sign", "-binary", "-noattr", "-md", "sha1",
                        "-in", path, "-inkey", key, "-signer", cert, "-outform", "DER", "-out", p7],
                       check=True, capture_output=True)
        pkcs7 = open(p7, "rb").read()
        r = subprocess.run(["openssl", "cms", "-verify", "-inform", "DER", "-in", p7, "-content", path,
                            "-certfile", cert, "-noverify", "-binary", "-out", os.devnull],
                           capture_output=True, text=True)
        if "Verification successful" not in r.stderr:
            sys.exit("sign: self-check verify failed: " + r.stderr.strip())
    comment_size = len(MARKER) + len(pkcs7) + 6
    footer = struct.pack("<H", len(pkcs7) + 6) + b"\xff\xff" + struct.pack("<H", comment_size)
    with open(path, "ab") as f:
        f.write(struct.pack("<H", comment_size) + MARKER + pkcs7 + footer)
    # Re-parse the footer the way recovery's verify_file does.
    with open(path, "rb") as f:
        f.seek(-6, 2)
        ft = f.read(6)
        cs = ft[4] | (ft[5] << 8)
        f.seek(-(cs + 22), 2)
        if ft[2:4] != b"\xff\xff" or f.read(4) != b"PK\x05\x06":
            sys.exit("sign: comment footer does not point at the EOCD")


def unit_value(unit, key):
    """Read one required FYT_UNIT_* value from the selected unit's BoardConfig.mk."""
    mk = os.path.join(HERE, "../../units", unit, "BoardConfig.mk")
    if not os.path.exists(mk):
        sys.exit("no unit %s (%s)" % (unit, mk))
    m = re.search(r"^FYT_UNIT_%s\s*:?=\s*(\S.*)$" % re.escape(key), open(mk).read(), re.M)
    if not m or not m.group(1).strip():
        sys.exit("%s does not set FYT_UNIT_%s" % (mk, key))
    return m.group(1).strip()


def unit_stock_build(unit):
    return unit_value(unit, "STOCK_BUILD")


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def read_official(pkg):
    with zipfile.ZipFile(pkg) as outer:
        names = outer.namelist()
        if "6315_1.zip" not in names or "lsec6315update" not in names:
            sys.exit(f"refusing: {pkg} has no 6315_1.zip / lsec6315update")
        updater = outer.read("lsec6315update")
    return updater


def drop_property_files(meta):
    """ota-property-files holds byte offsets into the zip it came from; after a repack they are wrong."""
    return b"".join(l for l in meta.splitlines(keepends=True) if not l.startswith(b"ota-property-files="))


def fyt_compatible_script(script):
    """Make a LineageOS full-OTA updater-script runnable by FYT's official update-binary.

    17.1 and 21 (non_ab_ota.py WriteFullOTAPackage) always emit package_extract_dir("install",
    "/tmp/install") and set_metadata_recursive("/tmp/install...") (21: for /tmp/install and
    /tmp/install/bin) for LineageOS's backuptool, even with --backup=false. 21 also stores recovery.img in
    the package; it is only written by two-step packages, which we never build. FYT's binary has neither
    function (re-review round 3, boot-flash R3-1), and nothing else uses /tmp/install once backuptool is
    off. Drop those statements, then refuse the package if it still calls a function the FYT binary lacks.
    """
    out = []
    for line in script.splitlines():
        s = line.strip()
        if s.startswith('package_extract_dir("install"') or s.startswith('set_metadata_recursive("/tmp/install'):
            continue
        out.append(line)
    new = "\n".join(out) + "\n"
    bare = re.sub(r'"(?:\\.|[^"\\])*"', '""', new)  # strip string literals before looking for calls
    called = set(re.findall(r"\b([A-Za-z_][A-Za-z0-9_]*)\s*\(", bare))
    unknown = called - FYT_UPDATER_FUNCTIONS
    if unknown:
        sys.exit(f"refusing: updater-script calls functions FYT's update-binary may not have: {sorted(unknown)}")
    return new


def read_official_update_binary(pkg, work):
    """FYT's own update-binary from the official 6315_1.zip (the one this recovery has always run)."""
    with zipfile.ZipFile(pkg) as outer:
        outer.extract("6315_1.zip", work)
    inner = os.path.join(work, "6315_1.zip")
    try:
        with zipfile.ZipFile(inner) as ota:
            return ota.read(UPDATE_BINARY)
    finally:
        os.remove(inner)


def write_stick(out, package_path, updater, wipe=True):
    if os.path.getsize(package_path) > FAT32_MAX:
        sys.exit("refusing: package is over the FAT32 4 GiB file limit")
    if os.path.exists(out):
        if not os.path.isdir(out) or os.listdir(out):
            sys.exit("refusing: --out already exists and is not an empty directory: %s" % out)
        os.rmdir(out)
    os.makedirs(out)
    shutil.move(package_path, os.path.join(out, "6315_1.zip"))
    open(os.path.join(out, "lsec6315update"), "wb").write(updater)
    want = ["6315_1.zip", "lsec6315update"]
    if wipe:
        open(os.path.join(out, "updatecfg.txt"), "wb").write(UPDATECFG)
        want.append("updatecfg.txt")
    if sorted(os.listdir(out)) != want:
        sys.exit("self-check: unexpected files on the stick")
    h = hashlib.sha256()
    with open(os.path.join(out, "6315_1.zip"), "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    print("stick:", out)
    print("  6315_1.zip     ", os.path.getsize(os.path.join(out, "6315_1.zip")), "bytes, sha256", h.hexdigest())
    print("  lsec6315update ", len(updater), "bytes")
    print("  updatecfg.txt   twipe_data (wipes /data only)" if wipe else "  (no updatecfg.txt: /data is kept)")


def build_restore(a, key, cert, updater):
    work = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(a.out)) or ".")
    try:
        with zipfile.ZipFile(a.pkg) as outer:
            outer.extract("6315_1.zip", work)
        official = os.path.join(work, "6315_1.zip")
        pkg_path = os.path.join(work, "restore.zip")
        with zipfile.ZipFile(official) as src:
            otacert = src.read("META-INF/com/android/otacert").strip()
            if otacert != open(cert, "rb").read().strip():
                sys.exit("refusing: official package is not signed with the AOSP testkey we have")
            meta = src.read("META-INF/com/android/metadata").decode()
            build = unit_stock_build(a.unit)
            if "pre-device=ums512_1h10" not in meta or ("post-build-incremental=%s" % build) not in meta:
                sys.exit("refusing: official package is not ums512_1h10 build %s (unit %s)" % (build, a.unit))
            with zipfile.ZipFile(pkg_path, "w", allowZip64=False) as dst:
                for name in RESTORE_ENTRIES:
                    zi = src.getinfo(name)
                    data = src.read(name)
                    if name == "META-INF/com/android/metadata":
                        # ota-property-files holds byte offsets into the OFFICIAL zip; drop it, as the
                        # boot-only packages (proven on this recovery) do. post-timestamp is set to the
                        # value the root stick already proved on this unit (re-review boot-flash R4).
                        lines = []
                        for l in data.splitlines(keepends=True):
                            if l.startswith(b"ota-property-files="):
                                continue
                            if l.startswith(b"post-timestamp="):
                                l = b"post-timestamp=%d\n" % POST_TIMESTAMP
                            lines.append(l)
                        data = b"".join(lines)
                    if name == "boot.img" and a.boot:
                        data = open(a.boot, "rb").read()
                        if data[:8] != b"ANDROID!":
                            sys.exit("refusing: --boot is not an Android boot image")
                    nz = zipfile.ZipInfo(name, date_time=(2009, 1, 1, 0, 0, 0))
                    nz.compress_type = zi.compress_type
                    nz.external_attr = 0o644 << 16
                    dst.writestr(nz, data)
                    del data
                nz = zipfile.ZipInfo("META-INF/com/google/android/updater-script", date_time=(2009, 1, 1, 0, 0, 0))
                nz.compress_type = zipfile.ZIP_DEFLATED
                nz.external_attr = 0o644 << 16
                dst.writestr(nz, RESTORE_SCRIPT)
        os.remove(official)
        # Self-check the script before signing: only boot by-name, nothing from the boot chain.
        code = "\n".join(l for l in RESTORE_SCRIPT.splitlines() if not l.startswith("ui_print("))
        for bad in ("uboot", "mmcblk0boot", "sml", "trustos", "teecfg", "dtbo", "by-name/l_", "nvmerge",
                    "wcnmodem", "gnssmodem", "pm_sys", "socko", "run_program", "SetDeviceOem"):
            if bad in code:
                sys.exit(f"self-check: restore script mentions {bad}")
        if RESTORE_SCRIPT.count(BY_NAME) != 1:
            sys.exit("self-check: restore script writes a raw partition other than boot")
        sign_in_place(pkg_path, key, cert)
        with zipfile.ZipFile(pkg_path) as z:
            got = set(z.namelist())
        want = set(RESTORE_ENTRIES) | {"META-INF/com/google/android/updater-script"}
        if got != want:
            sys.exit(f"self-check: unexpected zip contents {sorted(got ^ want)}")
        write_stick(a.out, pkg_path, updater, wipe=not a.no_wipe)
        print("restore package writes: boot + super (" + ", ".join(DYNAMIC) + ")")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def build_lineage(a, key, cert, updater):
    """LineageOS stick: the build's OTA with FYT's official update-binary swapped in, re-signed.

    The 17.1 update-binary has never run under FYT recovery; the official one has, and it has every
    function the 17.1 block-OTA script uses (re-review 2026-12-08 boot-flash R3).
    """
    our_cert = open(cert, "rb").read().strip()
    with zipfile.ZipFile(a.ota) as z:
        names = z.namelist()
        if "META-INF/com/google/android/updater-script" not in names:
            sys.exit("refusing: --ota has no updater-script")
        if z.read(OTACERT).strip() != our_cert:
            sys.exit("refusing: --ota is not signed with the AOSP testkey (otacert differs)")
        script = z.read("META-INF/com/google/android/updater-script").decode()
        meta = z.read("META-INF/com/android/metadata").decode()
    if "pre-device=ums512_1h10" not in meta:
        sys.exit("refusing: OTA metadata is not for ums512_1h10")
    raw = {line.split("by-name/")[1].split('"')[0] for line in script.splitlines() if "by-name/" in line}
    if raw - {"boot"}:
        sys.exit(f"refusing: OTA writes raw partitions other than boot: {sorted(raw)}")
    if "run_program" in script:
        sys.exit("refusing: OTA runs a program (backuptool?); build it with --backup=false")
    work = tempfile.mkdtemp(dir=os.path.dirname(os.path.abspath(a.out)) or ".")
    try:
        official_binary = read_official_update_binary(a.pkg, work)
        pkg_path = os.path.join(work, "lineage.zip")
        new_script = fyt_compatible_script(script)
        with zipfile.ZipFile(a.ota) as src, zipfile.ZipFile(pkg_path, "w", allowZip64=False) as dst:
            for zi in src.infolist():
                if zi.filename == UPDATE_BINARY:
                    data = official_binary
                elif zi.filename == UPDATER_SCRIPT:
                    data = new_script.encode()
                elif zi.filename == METADATA:
                    data = drop_property_files(src.read(zi.filename))
                else:
                    data = src.read(zi.filename)
                nz = zipfile.ZipInfo(zi.filename, date_time=zi.date_time)
                nz.compress_type = zi.compress_type
                nz.external_attr = zi.external_attr
                dst.writestr(nz, data)
                del data
        sign_in_place(pkg_path, key, cert)
        with zipfile.ZipFile(pkg_path) as z:
            if z.read(UPDATE_BINARY) != official_binary:
                sys.exit("self-check: update-binary was not replaced")
            if sorted(z.namelist()) != sorted(names):
                sys.exit("self-check: entries changed while re-packing")
        write_stick(a.out, pkg_path, updater, wipe=not a.no_wipe)
        print("lineage package writes: boot + super (from its op list); update-binary = FYT official")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=("restore", "lineage"))
    ap.add_argument("--pkg", required=True, help="official Joying/FYT firmware zip (for lsec6315update and stock images)")
    ap.add_argument("--out", required=True, help="output stick folder (replaced)")
    ap.add_argument("--ota", help="lineage: the LineageOS OTA zip")
    ap.add_argument("--boot", help="restore: boot image to use instead of the official stock one")
    ap.add_argument("--no-wipe", action="store_true",
                    help="leave out updatecfg.txt (keeps /data). restore: only for the acceptance test on stock; lineage: update sticks after the first install")
    ap.add_argument("--unit", required=True, help="unit folder under units/; must match the official package")
    ap.add_argument("--keys", default=os.path.join(HERE, "../../keys"))
    a = ap.parse_args()
    key = os.path.join(a.keys, "testkey.key.pem")
    cert = os.path.join(a.keys, "testkey.x509.pem")
    for f in (a.pkg, key, cert):
        if not os.path.exists(f):
            sys.exit(f"missing: {f}")
    expected_firmware = unit_value(a.unit, "FIRMWARE_SHA256")
    actual_firmware = file_sha256(a.pkg)
    if actual_firmware != expected_firmware:
        sys.exit("refusing: official package hash for unit %s is %s, want %s" %
                 (a.unit, actual_firmware, expected_firmware))
    updater = read_official(a.pkg)
    if a.kind == "restore":
        build_restore(a, key, cert, updater)
    else:
        if not a.ota:
            sys.exit("lineage needs --ota")
        build_lineage(a, key, cert, updater)


if __name__ == "__main__":
    main()
