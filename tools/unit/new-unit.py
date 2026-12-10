#!/usr/bin/env python3
# Copyright (C) 2026 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
"""Make a unit for this device tree from an official FYT 6315 firmware package.

usage:
  new-unit.py <official firmware zip> <unit-name>      # images, pinned blob list, unit makefile drafts
  new-unit.py --images-only --out <dir> <official zip>  # just the stock images (+ check SHA256SUMS in <dir>)

Writes, for a new unit:
  vendor/fyt/ums512_1h10/units/<unit>/prebuilt/   kernel, dtb/ums512_1h10.dtb, dtbo.img, vendor.img, elable.img,
                                                  socko.img, SHA256SUMS
  device/fyt/ums512_1h10/units/<unit>/            proprietary-files.txt (template + this firmware's sha1 pins),
                                                  BoardConfig.mk (draft: fill in the TODO lines), device.mk,
                                                  lineage_<unit>.mk (lunch target), system.prop (draft)
The unit name is lower case letters, digits and underscores (brand_model, e.g. joying_jy_tq160n4g_1); it
becomes the lunch target lineage_<unit>-ap2a-userdebug.
Then run device/fyt/ums512_1h10/extract-files.sh --unit <unit> <vendor dir>/units/<unit>/prebuilt/system.img.

Linux only (reads ext4 images with debugfs from e2fsprogs). Needs the Python "brotli" module or the brotli
command. Reads only the package you give it; writes only the two unit folders (never an existing one).
"""
import argparse, hashlib, json, os, re, shutil, struct, subprocess, sys, tempfile, zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
DEV = os.path.normpath(os.path.join(HERE, "../.."))          # device/fyt/ums512_1h10
TOP = os.path.normpath(os.path.join(DEV, "../../.."))       # LineageOS tree root
VEN = os.path.join(TOP, "vendor/fyt/ums512_1h10")
IMAGES = ("system", "vendor", "elable", "socko")
BLOCK = 4096


def die(msg):
    sys.exit("new-unit: " + msg)


def unbrotli(data):
    try:
        import brotli
        return brotli.decompress(data)
    except ImportError:
        return subprocess.run(["brotli", "-d", "-c"], input=data, stdout=subprocess.PIPE, check=True).stdout


def sdat2img(transfer_list, new_dat, out):
    """Rebuild a raw image from a block OTA's transfer list and new.dat (only full-OTA 'new' commands)."""
    # Line 2 counts only the blocks written; the image size is the highest block any command touches
    # (new, erase and zero ranges), as in the usual sdat2img.
    lines = transfer_list.decode().splitlines()
    cmds = []
    for line in lines[2:]:
        cmd, _, arg = line.partition(" ")
        if cmd in ("new", "erase", "zero") and "," in arg:
            nums = [int(x) for x in arg.split(",")[1:]]
            cmds.append((cmd, list(zip(nums[0::2], nums[1::2]))))
    total = max(end for _, ranges in cmds for _, end in ranges)
    with open(out, "wb") as f:
        f.truncate(total * BLOCK)
        pos = 0
        for cmd, ranges in cmds:
            if cmd != "new":
                continue
            for start, end in ranges:
                n = (end - start) * BLOCK
                f.seek(start * BLOCK)
                f.write(new_dat[pos:pos + n])
                pos += n


def split_boot(boot, outdir):
    """Kernel and DTB out of a boot image header v2 (page-aligned sections)."""
    if boot[:8] != b"ANDROID!":
        die("boot.img is not an Android boot image")
    ksz, _, rsz, _, ssz, _, _, page, ver = struct.unpack_from("<9I", boot, 8)
    if ver != 2:
        die("boot.img header v%d, expected v2" % ver)
    rdsz, = struct.unpack_from("<I", boot, 1632)
    dtbsz, = struct.unpack_from("<I", boot, 1648)
    pages = lambda n: (n + page - 1) // page * page
    off = page
    kernel = boot[off:off + ksz]; off += pages(ksz) + pages(rsz) + pages(ssz) + pages(rdsz)
    dtb = boot[off:off + dtbsz]
    os.makedirs(os.path.join(outdir, "dtb"), exist_ok=True)
    open(os.path.join(outdir, "kernel"), "wb").write(kernel)
    open(os.path.join(outdir, "dtb/ums512_1h10.dtb"), "wb").write(dtb)


def debugfs_cat(img, path):
    r = subprocess.run(["debugfs", "-R", "cat " + path, img], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return r.stdout if r.returncode == 0 and r.stdout else None


def sha(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def prop(text, key):
    m = re.search(r"^%s=(.*)$" % re.escape(key), text or "", re.M)
    return m.group(1).strip() if m else ""


def read_package(pkg, work):
    with zipfile.ZipFile(pkg) as outer:
        names = outer.namelist()
        if "lsec6315update" not in names or "6315_1.zip" not in names:
            die("not an FYT 6315 package (needs 6315_1.zip and lsec6315update at the top)")
        outer.extract("6315_1.zip", work)
    inner = zipfile.ZipFile(os.path.join(work, "6315_1.zip"))
    meta = inner.read("META-INF/com/android/metadata").decode()
    if "pre-device=ums512_1h10" not in meta:
        die("package is not for ums512_1h10:\n" + meta)
    oplist = inner.read("dynamic_partitions_op_list").decode()
    if "add_group group_unisoc" not in oplist:
        die("op list has no group_unisoc")
    return inner, meta, oplist


def write_images(inner, out):
    os.makedirs(out, exist_ok=True)
    names = inner.namelist()
    for p in IMAGES:
        tl = inner.read(p + ".transfer.list")
        dat = unbrotli(inner.read(p + ".new.dat.br")) if p + ".new.dat.br" in names else inner.read(p + ".new.dat")
        sdat2img(tl, dat, os.path.join(out, p + ".img"))
        print("  %s.img" % p)
    split_boot(inner.read("boot.img"), out)
    open(os.path.join(out, "dtbo.img"), "wb").write(inner.read("dtbo.img"))
    files = ["kernel", "dtb/ums512_1h10.dtb", "dtbo.img", "elable.img", "vendor.img", "socko.img"]
    return ["%s  %s" % (sha(os.path.join(out, f), "sha256"), f) for f in files]


def pin_list(system_img, out):
    """Template proprietary-files.txt with this firmware's sha1 pins; returns missing entries."""
    tmp = tempfile.mkdtemp()
    lines, missing = [], []
    for line in open(os.path.join(DEV, "common", "proprietary-files.txt")).read().splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            lines.append(line); continue
        src = line.lstrip("-").split(";")[0].split(":")[0]
        dst = os.path.join(tmp, "f")
        subprocess.run(["debugfs", "-R", "dump -p /system/%s %s" % (src, dst), system_img],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if os.path.exists(dst) and os.path.getsize(dst) > 0:
            lines.append("%s|%s" % (line, sha(dst, "sha1"))); os.remove(dst)
        else:
            lines.append("# missing in this firmware: " + line); missing.append(src)
    shutil.rmtree(tmp)
    open(out, "w").write("\n".join(lines) + "\n")
    return missing


HEADER = "#\n# Copyright (C) 2026 The LineageOS Project\n#\n# SPDX-License-Identifier: Apache-2.0\n#\n"


def device_mk(unit):
    """units/<unit>/device.mk draft."""
    return HEADER + (
        "# Product files specific to unit %(u)s (drafted by tools/unit/new-unit.py).\n\n"
        "PRODUCT_COPY_FILES += \\\n"
        "    $(FYT_UNIT_DIR)/goodix-ts.kl:$(TARGET_COPY_OUT_SYSTEM)/usr/keylayout/goodix-ts.kl\n\n"
        "# This unit's FYT blobs (vendor repo, units/%(u)s/).\n"
        "$(call inherit-product, $(FYT_UNIT_VENDOR_DIR)/ums512_1h10-vendor.mk)\n") % dict(u=unit)


def lineage_mk(unit):
    """units/<unit>/lineage_<unit>.mk draft (the lunch target)."""
    return HEADER + (
        "# Lunch target for unit %(u)s: lunch lineage_%(u)s-ap2a-userdebug\n\n"
        "# 64-bit primary + 32-bit secondary zygote: com.syu.* apps run in the 32-bit zygote.\n"
        "$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)\n"
        "$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)\n\n"
        "$(call inherit-product, device/fyt/ums512_1h10/common/common.mk)\n"
        "$(call inherit-product, device/fyt/ums512_1h10/units/%(u)s/device.mk)\n\n"
        "$(call inherit-product, vendor/lineage/config/common_full_tablet_wifionly.mk)\n\n"
        "PRODUCT_NAME := lineage_%(u)s\n"
        "# Must stay ums512_1h10: FYT recovery only installs packages with pre-device=ums512_1h10.\n"
        "PRODUCT_DEVICE := ums512_1h10\n"
        "include device/fyt/ums512_1h10/common/fyt-unit.mk\n"
        "PRODUCT_BRAND := $(FYT_UNIT_PRODUCT_BRAND)\n"
        "PRODUCT_MODEL := $(FYT_UNIT_PRODUCT_MODEL)\n"
        "PRODUCT_MANUFACTURER := $(FYT_UNIT_PRODUCT_MANUFACTURER)\n\n"
        "PRODUCT_GMS_CLIENTID_BASE := android-sprd\n"
        "PRODUCT_CHARACTERISTICS := default\n") % dict(u=unit)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("package")
    ap.add_argument("unit", nargs="?")
    ap.add_argument("--images-only", action="store_true")
    ap.add_argument("--out", help="--images-only: folder for the images")
    a = ap.parse_args()
    if not shutil.which("debugfs") and not a.images_only:
        die("debugfs (e2fsprogs) not found")
    work = tempfile.mkdtemp()
    try:
        inner, meta, oplist = read_package(a.package, work)
        build = prop(meta, "post-build-incremental")
        if a.images_only:
            out = a.out or die("--images-only needs --out")
            sums = write_images(inner, out)
            known = os.path.join(out, "SHA256SUMS")
            if os.path.exists(known):
                want = set(l for l in open(known).read().splitlines() if l and not l.startswith("#"))
                bad = want - set(sums)
                if bad:
                    die("images differ from %s:\n  %s" % (known, "\n  ".join(sorted(bad))))
                print("all images match", known)
            else:
                open(known, "w").write("\n".join(sums) + "\n")
            return
        if not a.unit or not re.match(r"^[a-z0-9]+(_[a-z0-9]+)+$", a.unit) or len(a.unit) > 64:
            die("give a unit name like joying_jy_tq160n4g_1 (brand_model: lower case, digits, underscores)")
        dunit, vunit = os.path.join(DEV, "units", a.unit), os.path.join(VEN, "units", a.unit)
        for d in (dunit, vunit):
            if os.path.exists(d):
                die("%s already exists; remove it or pick another name" % d)
        pre = os.path.join(vunit, "prebuilt")
        print("images for build %s ->" % build, pre)
        sums = write_images(inner, pre)
        open(os.path.join(pre, "SHA256SUMS"), "w").write("\n".join(sums) + "\n")
        images = {}
        for line in sums:
            value, name = line.split(None, 1)
            images[name] = {"bytes": os.path.getsize(os.path.join(pre, name)), "sha256": value}
        provenance = {
            "schemaVersion": 1,
            "unit": a.unit,
            "board": "ums512_1h10",
            "stockBuild": build,
            "officialPackage": {"filename": os.path.basename(a.package),
                                "sha256": sha(a.package, "sha256"), "preDevice": "ums512_1h10"},
            "release": {"tag": None},
            "images": images,
            "notes": "Drafted from the named official firmware package; set the release tag before promotion.",
        }
        with open(os.path.join(vunit, "PROVENANCE.json"), "w") as output:
            json.dump(provenance, output, indent=2, sort_keys=True)
            output.write("\n")
        os.makedirs(dunit)
        system_img = os.path.join(pre, "system.img")
        missing = pin_list(system_img, os.path.join(dunit, "proprietary-files.txt"))
        sysprop = (debugfs_cat(system_img, "/system/build.prop") or b"").decode(errors="replace")
        venprop = (debugfs_cat(os.path.join(pre, "vendor.img"), "/build.prop") or b"").decode(errors="replace")
        size = lambda p: (re.search(r"^resize %s (\d+)" % p, oplist, re.M) or [None, ""])[1]
        group = (re.search(r"^add_group group_unisoc (\d+)", oplist, re.M) or [None, ""])[1]
        density = prop(venprop, "ro.sf.lcd_density")
        dpi = {"120": "ldpi", "160": "mdpi", "213": "tvdpi", "240": "hdpi", "320": "xhdpi"}.get(density, "mdpi")
        fw = os.path.basename(a.package)
        open(os.path.join(dunit, "BoardConfig.mk"), "w").write("""#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Unit %(u)s, drafted by tools/unit/new-unit.py from %(fw)s. Fill in every TODO.
# Selected by lunch lineage_%(u)s-ap2a-userdebug. See units/README.md for every variable.
FYT_UNIT_STOCK_BUILD := %(build)s
FYT_UNIT_FIRMWARE := %(fw)s
FYT_UNIT_FIRMWARE_SHA256 := %(fwsha)s
FYT_UNIT_PANEL := # TODO: e.g. 1280x720 (wm size on the stock unit)
FYT_UNIT_DENSITY := %(density)s
FYT_UNIT_AAPT_PREF_CONFIG := %(dpi)s
FYT_UNIT_SUPER_SIZE := %(group)s
FYT_UNIT_ELABLE_SIZE := %(elable)s
# TODO: from the stock unit: blockdev --getsize64 /dev/block/by-name/{boot,recovery,cache,dtbo}
FYT_UNIT_BOOT_SIZE :=
FYT_UNIT_RECOVERY_SIZE :=
FYT_UNIT_CACHE_SIZE :=
FYT_UNIT_DTBO_SIZE :=
FYT_UNIT_PRODUCT_BRAND := %(brand)s
FYT_UNIT_PRODUCT_MODEL := %(model)s
FYT_UNIT_PRODUCT_MANUFACTURER := %(manu)s
""" % dict(u=a.unit, fw=fw, build=build, fwsha=sha(a.package, "sha256"), density=density, dpi=dpi, group=group,
           elable=size("elable"), brand=prop(sysprop, "ro.product.system.brand"),
           model=prop(sysprop, "ro.product.system.model"), manu=prop(sysprop, "ro.product.system.manufacturer")))
        open(os.path.join(dunit, "device.mk"), "w").write(device_mk(a.unit))
        open(os.path.join(dunit, "lineage_%s.mk" % a.unit), "w").write(lineage_mk(a.unit))
        open(os.path.join(dunit, "system.prop"), "w").write(
            "# Unit props for %s. Fill every TODO before check-unit.py will accept this unit.\n"
            "# TODO: bezel overscan as left,top,right,bottom; use 0,0,0,0 when none.\n"
            "ro.fyt.unit.overscan=TODO\n"
            "# TODO: copy ro.fyt.*, sys.fyt.* and persist.fyt.* values from stock getprop,\n"
            "# /oem/app/config.txt and /oem/app/fyt.prop. ro.fyt.mcu_type is mandatory.\n" % a.unit)
        open(os.path.join(dunit, "goodix-ts.kl"), "w").write(
            "# TODO: capture this unit's side-key scan codes with getevent -lt.\n")
        open(os.path.join(dunit, "apps-disabled.txt"), "w").write(
            "# TODO: unit-specific additions only. For Bluetooth type 1, add com.syu.ps.\n")
        print("unit drafted:", dunit)
        if missing:
            print("blobs in the template but not in this firmware (commented out; check them):\n  " + "\n  ".join(missing))
        print("next: fill in the TODOs in %s/BoardConfig.mk and system.prop, check goodix-ts.kl, then\n"
              "  device/fyt/ums512_1h10/extract-files.sh --unit %s %s\n"
              "  lunch lineage_%s-ap2a-userdebug" % (dunit, a.unit, system_img, a.unit))
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
