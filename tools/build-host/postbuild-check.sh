#!/usr/bin/env bash
# Read-only checks on a finished build, before anything goes on a USB stick.
# Collects the "after the build" checks from the 2026-12-08 reviews.
# Usage: bash tools/build-host/postbuild-check.sh [ota.zip]
#   LINEAGE_TOP  source tree (default ~/android/lineage); FYT_UNIT  unit to check (default: from the build)
# Prints PASS / FAIL / INFO per check and a summary. Changes nothing in the tree.
# LineageOS 21 (Android 14) layout: system_ext is /system/system_ext (SE=$P/system/system_ext), target-files
# are an extracted directory (no zip), mkbootimg lives in system/tools/mkbootimg.
set -uo pipefail
TOP=${LINEAGE_TOP:-$HOME/android/lineage}
P=$TOP/out/target/product/ums512_1h10
DT=$TOP/device/fyt/ums512_1h10
# Unit: FYT_UNIT from the environment, else the lunch target (TARGET_PRODUCT), else the built product
# (ro.build.product is the device; the product name is in system/build.prop as ro.product.system.name).
UNIT=${FYT_UNIT:-}
[ -n "$UNIT" ] || { [ -n "${TARGET_PRODUCT:-}" ] && UNIT=${TARGET_PRODUCT#lineage_}; }
[ -n "$UNIT" ] || UNIT=$(sed -n 's/^ro\.product\.system\.name=lineage_//p' "$P/system/build.prop" 2>/dev/null)
[ -d "$DT/units/$UNIT" ] || { echo "FAIL  unknown unit '$UNIT' (set FYT_UNIT or lunch first)"; exit 1; }
echo "INFO  unit $UNIT"
SE=$P/system/system_ext   # no system_ext partition: it is a directory of system.img
VP=$TOP/vendor/fyt/ums512_1h10/units/$UNIT/prebuilt   # the unit's stock kernel, DTB, vendor.img (vendor repo)
OTA=${1:-$P/fyt-lineage-ota.zip}
W=$(mktemp -d)
trap 'rm -rf "$W"' EXIT
fails=0
pass() { echo "PASS  $*"; }
fail() { echo "FAIL  $*"; fails=$((fails + 1)); }
info() { echo "INFO  $*"; }

cd "$TOP" || exit 1
[ -f "$OTA" ] || { echo "no OTA at $OTA"; exit 1; }
info "OTA $OTA ($(stat -c %s "$OTA") bytes)"

# 1. What the package writes: only boot + the four logical partitions in super (boot-flash review).
unzip -p "$OTA" dynamic_partitions_op_list > "$W/ops" 2>/dev/null
if [ -s "$W/ops" ]; then
  info "op list:"; sed 's/^/        /' "$W/ops"
  bad=$(grep -E '^(add|resize|remove) ' "$W/ops" | awk '{print $2}' | grep -v -x -E 'system|product|vendor|elable' | sort -u)
  [ -z "$bad" ] && pass "op list touches only system/product/vendor/elable" || fail "op list touches: $bad"
else
  fail "no dynamic_partitions_op_list in the OTA"
fi
unzip -p "$OTA" META-INF/com/google/android/updater-script > "$W/us"
targets=$(grep -oE 'by-name/[a-z_0-9]+|map_partition\("[a-z_0-9]+"\)' "$W/us" | sort -u | tr '\n' ' ')
info "updater-script targets: $targets"
others=$(grep -oE 'by-name/[a-z_0-9]+' "$W/us" | sort -u | grep -v -x 'by-name/boot')
[ -z "$others" ] && pass "only raw partition written is boot" || fail "raw partitions written: $others"
grep -q 'run_program' "$W/us" && fail "updater-script has run_program (backuptool still in?)" || pass "no run_program (no backuptool)"
grep -qE 'format\(|wipe' "$W/us" && info "updater-script formats/wipes something: $(grep -nE 'format\(|wipe' "$W/us")" || info "updater-script does not wipe (wipe comes from updatecfg.txt twipe_data)"
info "metadata:"; unzip -p "$OTA" META-INF/com/android/metadata | sed 's/^/        /'

# 2. boot.img: stock kernel and DTB, stock header values.
unzip -o -q "$OTA" boot.img -d "$W"
# Android 14 keeps the unpacker in system/tools/mkbootimg (17.1: system/core/mkbootimg).
python3 system/tools/mkbootimg/unpack_bootimg.py --boot_img "$W/boot.img" --out "$W/u" > "$W/hdr" 2>&1
if [ ! -s "$W/u/kernel" ]; then
  fail "could not unpack boot.img:"; sed 's/^/        /' "$W/hdr"
fi

# Stock header values (BoardConfig.mk; R07). unpack_bootimg prints addresses as base + offset, base 0.
# Android 14 unpack_bootimg format_pretty_text: load addresses %#010x, dtb address %#018x (17.1 printed %#x).
for want in 'boot image header version: 2' 'page size: 2048' 'kernel load address: 0x00008000' \
            'ramdisk load address: 0x05400000' \
            'kernel tags load address: 0x00000100' 'dtb address: 0x0000000001371000'; do
  grep -qx "$want" "$W/hdr" && pass "header: $want" || fail "header mismatch, expected '$want'"
done
cmp -s "$W/u/kernel" "$VP/kernel" && pass "boot kernel = stock prebuilt" || fail "boot kernel differs from prebuilt/kernel"
cmp -s "$W/u/dtb" "$VP"/dtb/*.dtb && pass "boot dtb = stock prebuilt" || fail "boot dtb differs from prebuilt/dtb"
mkdir -p "$W/rd" && (cd "$W/rd" && gzip -dc "$W/u/ramdisk" | cpio -idm --quiet 2>/dev/null)
grep -q recovery_keep_fyt "$W/rd/fstab.ums512_1h10" 2>/dev/null && pass "ramdisk fstab /recovery points at the dummy device" || fail "ramdisk fstab /recovery not changed"

# 3. Fixes that must be in the system image.
[ -e "$P/system/priv-app/DeviceTest" ] && fail "DeviceTest still installed (system_server crash; run m installclean)" || pass "DeviceTest not installed"
[ -f "$P/root/adb_keys" ] || [ -f "$P/system/adb_keys" ] && pass "adb_keys installed" || fail "adb_keys missing (no ADB after the wipe)"
[ -f "$P/system/bin/bootwatcher" ] && pass "/system/bin/bootwatcher installed (vendor service starts it)" || fail "/system/bin/bootwatcher missing"
grep -q 'persist.sys.dis_btwatcher' "$P/system/build.prop" && info "bootwatcher is DISABLED in this image (persist.sys.dis_btwatcher in build.prop)" || info "bootwatcher is ON (fires at ~341 s if boot does not complete)"
# The device's labels are system_ext policy on 14 (SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS).
for d in elable fem lsecfs; do
  grep -qhE "^/$d[[:space:]]" "$P/system/etc/selinux/plat_file_contexts" "$SE/etc/selinux/system_ext_file_contexts" 2>/dev/null \
    && pass "/$d labelled in plat/system_ext file_contexts" || fail "/$d has no file label"
done
# VNDK 29 for the stock vendor: the v29 snapshot APEX (PRODUCT_EXTRA_VNDK_VERSIONS := 29).
ls "$SE"/apex/com.android.vndk.v29* >/dev/null 2>&1 && pass "com.android.vndk.v29 APEX in /system/system_ext/apex" \
  || fail "com.android.vndk.v29 APEX missing (stock vendor libraries will not link)"
grep -q '^service.adb.tcp.port=5555' "$P/system/build.prop" && pass "Wi-Fi ADB port set" || fail "service.adb.tcp.port missing"
# Android 14 has no system prop.default; ro.adb.secure lands in system/build.prop (vendor/lineage).
grep -q '^ro.adb.secure=1' "$P/system/build.prop" "$P/system/etc/prop.default" 2>/dev/null && pass "ro.adb.secure=1 (key auth on)" || fail "ro.adb.secure is not 1"
grep -q 'init_fatal_reboot_target = "recovery"' system/core/init/reboot_utils.cpp && pass "P0c in source (fatal init -> recovery)" || fail "P0c not applied in system/core"
# ...and in the binaries that were built (first-stage init lives in the ramdisk, second stage in /system).
[ "$P/system/bin/init" -nt system/core/init/reboot_utils.cpp ] && pass "system/bin/init rebuilt after the P0c change" || fail "system/bin/init is older than reboot_utils.cpp"
# Android 14 mkbootimg writes second address 0 when there is no second image (stock: second size 0 too, so
# U-Boot never reads it). Accept either value.
grep -q -E 'second bootloader load address: 0x0*(00f00000|0)$' "$W/hdr" \
  && pass "header: second bootloader address (0 or stock 0x00f00000, no second image)" \
  || info "header: second bootloader address not checked"
# First-stage init is /init in the boot ramdisk (round 3, R3-4): check the one inside the OTA's boot.img.
if [ -f "$W/rd/init" ]; then
  # Android 14 builds this string with immediate stores, so it is not a literal in the binary; the
  # source check and the timestamp check below cover P0c. Only check that /init is first-stage init.
  LC_ALL=C grep -a -q "first_stage" "$W/rd/init" && pass "first-stage init present in boot ramdisk" || fail "boot ramdisk /init looks wrong"
  [ "$P/ramdisk/init" -nt system/core/init/reboot_utils.cpp ] 2>/dev/null && pass "ramdisk init rebuilt after the P0c change" || fail "ramdisk init is older than reboot_utils.cpp"
else
  fail "no /init in the boot ramdisk"
fi
# Every carried FYT file must be in the image byte-for-byte as pinned in units/<unit>/proprietary-files.txt. This
# catches an AOSP/LineageOS module replacing a blob at the same path (libusb, libfmjni) and files left
# in out/ by an earlier build (2026-12-09: DeviceTest and an old libfmjni survived until installclean).
TFS=$(ls -td "$P"/obj/PACKAGING/target_files_intermediates/*-target_files*/SYSTEM 2>/dev/null | head -1)
if [ -n "$TFS" ]; then
  bad=0; n=0
  while IFS= read -r line; do
    case "$line" in ''|\#*) continue;; esac
    spec=${line#-}; pin=${spec##*|}; spec=${spec%%|*}; spec=${spec%%;*}
    dest=${spec#*:}  # "src:dest" installs src at dest
    [ "$pin" = "$spec" ] && continue  # no pin on this line
    f="$TFS/$dest"; n=$((n + 1))
    if [ ! -f "$f" ]; then echo "        missing: $dest"; bad=$((bad + 1)); continue; fi
    got=$(sha1sum "$f" | cut -d' ' -f1)
    [ "$got" = "$pin" ] || { echo "        sha1 differs: $dest"; bad=$((bad + 1)); }
  done < "$DT/units/$UNIT/proprietary-files.txt"
  [ "$bad" -eq 0 ] && pass "all $n pinned FYT files are in the image unchanged" || fail "$bad of $n pinned FYT files missing or changed (above)"
else
  fail "no extracted target-files SYSTEM dir to check the FYT files against"
fi
for f in priv-app/DeviceTest lib64/librkinfoDeviceTest.so app/FMRadio priv-app/FMRadio; do
  [ -e "$TFS/$f" ] && fail "$f is in the image (should be gone)"
done

# Build 2 config (2026-12-09): nav bar prop and the overlay values compiled into the apks.
grep -q '^qemu.hw.mainkeys=0' "$P/system/build.prop" && pass "qemu.hw.mainkeys=0 (navigation bar on, P10a)" || fail "qemu.hw.mainkeys=0 missing"
A2=out/host/linux-x86/bin/aapt2
res_val() { "$A2" dump resources "$1" 2>/dev/null | grep -A1 -E "(bool|integer)/$2( |$)" | tail -1 | tr -d ' '; }
v=$(res_val "$P/system/framework/framework-res.apk" config_disableUsbPermissionDialogs)
echo "$v" | grep -q true && pass "framework-res config_disableUsbPermissionDialogs=true (P8a)" || fail "config_disableUsbPermissionDialogs not true: '$v'"
SP=$(ls "$P"/system/priv-app/SettingsProvider/SettingsProvider.apk 2>/dev/null)
v=$(res_val "$SP" def_bluetooth_on)
echo "$v" | grep -q false && pass "SettingsProvider def_bluetooth_on=false (P9a)" || fail "def_bluetooth_on not false: '$v'"
v=$(res_val "$SP" def_screen_off_timeout)
echo "$v" | grep -q 2147483647 && pass "SettingsProvider def_screen_off_timeout=2147483647 (P4b)" || fail "def_screen_off_timeout not set: '$v'"

# ---- LineageOS 21 on 4.14 ----
grep -q 'isAtLeastKernelVersion(4, 14, 0)) return 1' packages/modules/Connectivity/netbpfload/NetBpfLoad.cpp \
  && fail "netbpfload still exits without BPF JIT (Connectivity 0002 not applied): the unit would reboot loop" \
  || pass "netbpfload ignores the missing BPF JIT sysctl (Connectivity 0002)"
grep -q 'com\\.syu\\.ipc' build/soong/scripts/check_boot_jars/package_allowed_list.txt \
  && pass "com.syu.ipc on the boot jar allow list (build/soong 0001)" || fail "com.syu.ipc not on the boot jar allow list"
grep -q '^ *//exit(1);' system/netd/server/main.cpp && pass "netd keeps running after a BPF init failure (system/netd 0001)" \
  || fail "system/netd 0001 not applied"

# ---- Build 3 (2026-12-09) ----
grep -q 'fytPs != null && fytPs.isSystem()' frameworks/base/services/core/java/com/android/server/pm/permission/PermissionManagerServiceImpl.java \
  && pass "P0d in source (no legacy permission review for system apps)" || fail "P0d not applied in frameworks/base"
grep -v '^[[:space:]]*#' "$P/system/etc/init/init.fyt.rc" | grep -q 'host_dev' && fail "init.fyt.rc still switches the USB role (host_dev)" || pass "no USB role switch in init.fyt.rc"
# ---- Build 4 ----
# Reverse camera: nativecamera must start once the camera HAL runs, through fyt_nativecamera (libgui shim
# preloaded; common/shims/nativecamera/README.md).
grep -v '^[[:space:]]*#' "$P/system/etc/init/init.fyt.rc" | grep -A2 'init.svc.vendor.camera-provider-2-4=running' | grep -q 'start fyt_nativecamera$' \
  && pass "init.fyt.rc starts fyt_nativecamera after the camera provider" || fail "init.fyt.rc does not start fyt_nativecamera"
[ -x "$P/system/bin/nativecamera" ] && pass "system/bin/nativecamera installed" || fail "system/bin/nativecamera missing"
# Shim: installed, preloaded by the service, exports the 20 names (15 nativecamera imports incl. the
# android::LayerMetadata ctor + vtable, 4 Transaction ctors, LayerMetadata C2).
grep -v '^[[:space:]]*#' "$P/system/etc/init/init.fyt.rc" | grep -A7 '^service fyt_nativecamera /system/bin/nativecamera' \
  | grep -q 'setenv LD_PRELOAD /system/lib64/libnativecamera_shim.so' \
  && pass "fyt_nativecamera preloads libnativecamera_shim.so" || fail "fyt_nativecamera does not preload the shim"
NM=$(ls prebuilts/clang/host/linux-x86/llvm-binutils-stable/llvm-nm prebuilts/clang/host/linux-x86/clang-*/bin/llvm-nm 2>/dev/null | head -1)
if [ ! -f "$P/system/lib64/libnativecamera_shim.so" ]; then
  fail "system/lib64/libnativecamera_shim.so missing"
elif [ -z "$NM" ]; then
  info "libnativecamera_shim.so installed; no llvm-nm found to check its exports"
else
  n=$("$NM" -D --defined-only "$P/system/lib64/libnativecamera_shim.so" | awk '{print $3}' | grep -c -x -E \
    '_ZN7android21SurfaceComposerClient(C1Ev|7disposeEv|13createSurfaceERKNS_7String8EjjijPNS_14SurfaceControlENS_13LayerMetadataE|14getDisplayInfoERKNS_2spINS_7IBinderEEEPNS_11DisplayInfoE|23getInternalDisplayTokenEv)|_ZNK7android21SurfaceComposerClient9initCheckEv|_ZNK7android14SurfaceControl10getSurfaceEv|_ZN7android21SurfaceComposerClient11Transaction(11setPositionERKNS_2spINS_14SurfaceControlEEEff|4showERKNS_2spINS_14SurfaceControlEEE|5applyEb|7setCropERKNS_2spINS_14SurfaceControlEEERKNS_4RectE|7setSizeERKNS_2spINS_14SurfaceControlEEEjj|8setLayerERKNS_2spINS_14SurfaceControlEEEi|C1Ev|C2Ev|C1ERKS1_|C2ERKS1_)|_ZN7android13LayerMetadataC[12]Ev|_ZTVN7android13LayerMetadataE')
  [ "$n" -eq 20 ] && pass "libnativecamera_shim.so exports all 20 names" || fail "libnativecamera_shim.so exports $n of 20 names"
fi
# P4: ACC power patch in source, adb gadget bind off, POWER key does nothing.
grep -q 'suspendOverrideActive' frameworks/base/services/core/java/com/android/server/power/LsecPower.java 2>/dev/null \
  && grep -q 'return Integer.MAX_VALUE;' frameworks/base/services/core/java/com/android/server/power/PowerManagerService.java \
  && pass "P4 in source (LsecPower, no-overflow screen timeout)" || fail "P4 not applied in frameworks/base"
UC=$(ls "$P"/system/etc/init/hw/init.usb.configfs.rc "$P"/root/init.usb.configfs.rc 2>/dev/null | head -1)
if [ -n "$UC" ]; then
  grep -A3 'configuration "adb"' "$UC" | grep -q '^[[:space:]]*write /config/usb_gadget/g1/UDC' \
    && fail "init.usb.configfs.rc still binds the adb gadget" || pass "init.usb.configfs.rc: adb gadget bind off (as stock)"
else
  fail "init.usb.configfs.rc not found in the image"
fi
# App selection (fyt-config.mk): removed LineageOS apps, FYT Settings label overlay, disabled-apps list.
for app in AudioFX Aperture; do
  ls -d "$P"/system/app/$app "$P"/system/priv-app/$app "$P"/product/app/$app "$P"/product/priv-app/$app 2>/dev/null | grep -q . \
    && info "$app is in the image (not listed in FYT_REMOVE_LINEAGE_APPS?)" || pass "$app not in the image"
done
# Launcher: LineageOS's Trebuchet must be in the image (home app or Recents provider), and patch P11 must
# keep FYT's /oem Launcher3 (same package name) from hiding it.
{ [ -d "$P/product/priv-app/TrebuchetQuickStep" ] || [ -d "$SE/priv-app/TrebuchetQuickStep" ]; } \
  && pass "TrebuchetQuickStep installed (LineageOS launcher, Recents)" || fail "TrebuchetQuickStep missing from the image"
grep -q '^ro.fyt.oem.skip_apps=Launcher3$' "$P/system/build.prop" \
  && pass "ro.fyt.oem.skip_apps=Launcher3 (FYT's /oem launcher not scanned)" || fail "ro.fyt.oem.skip_apps=Launcher3 missing from build.prop"
grep -q 'ro.fyt.oem.skip_apps' frameworks/base/services/core/java/com/android/server/pm/InstallPackageHelper.java \
  && pass "P11 in source (PackageManager skips listed /oem apps)" || fail "P11 not applied in frameworks/base"
[ -f "$P/product/overlay/FytSettingsLabelOverlay.apk" ] \
  && pass "FYT Settings label overlay installed" || info "FYT Settings label overlay not installed (FYT_RENAME_FYT_SETTINGS=false?)"
grep -qx 'com.syu.gallery' "$P/system/etc/fyt/apps-disabled-common.txt" && info "shared apps-disabled list turns off com.syu.gallery" || true
# MCU type: from the unit's system.prop (patch P0 no longer hard-codes it).
want=$(sed -n 's/^ro\.fyt\.mcu_type=//p' "$DT/units/$UNIT/system.prop")
got=$(sed -n 's/^ro\.fyt\.mcu_type=//p' "$P/system/build.prop" | tail -1)
[ -n "$got" ] && [ "$got" = "$want" ] && pass "ro.fyt.mcu_type=$got in system build.prop (unit $UNIT)" || fail "ro.fyt.mcu_type is '$got' in build.prop, unit says '$want'"
grep -q -E '(property_set|InitPropertySet)\("ro.fyt.mcu_type"' system/core/init/property_service.cpp && fail "init still hard-codes ro.fyt.mcu_type (old patch P0?)" || pass "init does not hard-code ro.fyt.mcu_type"
# Build 5: wired CarPlay usb0 policy rules.
[ -f "$P/system/bin/fyt_usb0_route.sh" ] && pass "fyt_usb0_route.sh installed" || fail "fyt_usb0_route.sh missing"
grep -v '^[[:space:]]*#' "$P/system/etc/init/init.fyt.rc" | grep -q 'start fyt_usb0_route' \
  && pass "init.fyt.rc starts fyt_usb0_route" || fail "init.fyt.rc does not start fyt_usb0_route"
for kv in "integer config_shortPressOnPowerBehavior 0" "integer config_doublePressOnPowerBehavior 0"; do
  set -- $kv; v=$(res_val "$P/system/framework/framework-res.apk" "$2")
  if [ "$v" = "()$3" ]; then pass "framework-res $2=$3"; else fail "framework-res $2 is '$v', want $3"; fi
done
FR="$P/system/framework/framework-res.apk"
for kv in "bool config_disableLockscreenByDefault true" "bool config_enableAutoPowerModes false" \
          "integer config_lowBatteryWarningLevel 0" "integer config_criticalBatteryWarningLevel 0"; do
  set -- $kv; v=$(res_val "$FR" "$2")
  if [ "$v" = "()$3" ]; then pass "framework-res $2=$3"; else fail "framework-res $2 is '$v', want $3"; fi
done
KL="$P/system/usr/keylayout/goodix-ts.kl"
if [ -f "$KL" ]; then
  grep -v '^[[:space:]]*#' "$KL" | grep -q SQL_ && fail "goodix-ts.kl has FYT labels (Android would reject the file)" || pass "goodix-ts.kl installed, AOSP labels only"
else
  fail "goodix-ts.kl missing"
fi
for f in system/bin/fyt_firstboot.sh system/etc/fyt/apps-disabled-common.txt system/etc/fyt/apps-disabled-unit.txt system/etc/sysconfig/fyt-power-whitelist.xml; do
  [ -f "$P/$f" ] && pass "$f installed" || fail "$f missing"
done
if grep -qx 'com.android.launcher3' "$P/system/etc/fyt/apps-disabled-common.txt" "$P/system/etc/fyt/apps-disabled-unit.txt"; then
  fail "an apps-disabled list disables com.android.launcher3 (Recents provider)"
else
  pass "apps-disabled lists keep com.android.launcher3"
fi
# Wi-Fi seed: present, and 0600 root in the image's fs_config (it holds the password).
FSC=$(ls -td "$P"/obj/PACKAGING/target_files_intermediates/*-target_files*/META/filesystem_config.txt 2>/dev/null | head -1)
if [ -f "$P/system/etc/fyt/WifiConfigStore.xml" ]; then
  pass "Wi-Fi seed installed"
  [ -f "$P/system/bin/fyt_wifi_seed.sh" ] && pass "fyt_wifi_seed.sh installed" || fail "fyt_wifi_seed.sh missing"
  line=$(grep -E '^system/etc/fyt/WifiConfigStore.xml ' "$FSC" 2>/dev/null)
  echo "$line" | grep -qE ' 0 0 0?600( |$)' && pass "Wi-Fi seed is 0600 root in fs_config" || fail "Wi-Fi seed mode/owner wrong: '$line'"
else
  info "no Wi-Fi seed in this image (prebuilt/wifi/WifiConfigStore.xml absent)"
fi
# LibreHU launcher: the pinned APK, its allowlist, and every privileged permission it requests allowlisted.
LA="$P/system/priv-app/LibreHULauncher/LibreHULauncher.apk"
want_launcher=$(sed -nE 's/^FYT_LAUNCHER[[:space:]]*:?=[[:space:]]*([a-z0-9]+).*/\1/p' "$DT/fyt-config.local.mk" 2>/dev/null | tail -1)
if [ "${want_launcher:-trebuchet}" != "librehu" ] && [ -f "$LA" ]; then
  fail "LibreHU launcher is in out/ but FYT_LAUNCHER is ${want_launcher:-trebuchet} (stale file: m installclean)"
fi
if [ -f "$LA" ]; then
  [ "$(sha256sum "$LA" | cut -d' ' -f1)" = 32658ba80819e6fb3057697bfae2aaaa945baed372f34968fe48e4af03bd995e ] \
    && pass "LibreHU launcher = pinned APK (byte-identical)" || fail "LibreHU launcher bytes differ from the pinned APK"
  PX="$P/system/etc/permissions/privapp-permissions-librehu.xml"
  [ -f "$PX" ] && pass "LibreHU privapp allowlist installed" || fail "LibreHU privapp allowlist missing"
  "$A2" dump permissions "$LA" 2>/dev/null | sed -n "s/^uses-permission: name='\([^']*\)'.*/\1/p" | sort -u > "$W/lhu-perms"
  "$A2" dump xmltree --file AndroidManifest.xml "$FR" 2>/dev/null | python3 -c '
import re, sys
priv = set()
# One chunk per element: "E: <tag> (line=..)" followed by its "A: ..." attribute lines.
for chunk in re.split(r"\n\s*E: ", sys.stdin.read()):
    if not chunk.startswith("permission ("):
        continue
    name = re.search(r":name\(0x01010003\)=\"([^\"]+)\"", chunk)
    level = re.search(r":protectionLevel\(0x01010009\)=(?:\(type 0x11\))?(0x[0-9a-f]+)", chunk)
    if name and level and int(level.group(1), 16) & 0x10:
        priv.add(name.group(1))
print("\n".join(sorted(priv)))' > "$W/fw-priv"
  missing=$(comm -12 "$W/lhu-perms" "$W/fw-priv" | while read -r p; do grep -q "\"$p\"" "$PX" || echo "$p"; done)
  n=$(comm -12 "$W/lhu-perms" "$W/fw-priv" | wc -l)
  [ "$(wc -l < "$W/fw-priv")" -gt 50 ] || fail "could not read framework privileged permissions (parser)"
  [ -z "$missing" ] && pass "all $n privileged permissions of the LibreHU launcher are allowlisted" \
    || fail "privileged permissions missing from the allowlist (system_server would crash): $missing"
else
  info "LibreHU launcher not in this image (prebuilt/librehu/ absent)"
fi

# libopus: the CarPlay plugins link it from /system/lib64 (init-sepolicy review M5).
if [ -f "$P/system/lib64/libopus.so" ]; then pass "libopus in /system/lib64"; else fail "libopus missing from /system/lib64 (add libopus to PRODUCT_PACKAGES)"; fi

# Shims (common/shims/*/README.md, review R3).
# libaaudio_l: CarPlay plugin's libaaudio_l.so; must forward to 14 libaaudio and export FYT's two additions.
AL="$P/system/lib64/libaaudio_l.so"
if [ -f "$AL" ]; then
  readelf -d "$AL" 2>/dev/null | grep -q 'Shared library: \[libaaudio.so\]' && pass "libaaudio_l shim NEEDs libaaudio.so" || fail "libaaudio_l shim does not NEED libaaudio.so"
  for s in AAudioStreamBuilder_setOutputPreset AAudioStream_setVolume; do
    readelf --dyn-syms -W "$AL" 2>/dev/null | awk '$7 != "UND"' | grep -qw "$s" && pass "libaaudio_l exports $s" || fail "libaaudio_l does not export $s"
  done
else
  fail "libaaudio_l.so missing from /system/lib64 (CarplayService cannot link)"
fi
grep -v '^[[:space:]]*#' "$P/system/etc/init/init.fyt.rc" | grep -q 'symlink /mnt/fyt_carlink_lib /data/data/com.syu.carlink/lib' \
  && pass "init.fyt.rc points com.syu.carlink/lib at /mnt/fyt_carlink_lib" || fail "init.fyt.rc still links com.syu.carlink/lib elsewhere"
# libfyt_libbase_shim: built, not attached (nothing on LineageOS 21 loads libls_power_manager_native).
for a in lib lib64; do
  [ -f "$P/system/$a/libfyt_libbase_shim.so" ] && pass "$a/libfyt_libbase_shim.so installed" || fail "$a/libfyt_libbase_shim.so missing"
done
# blink (FYT BT phone/A2DP) on Android 14: libblink_audio shim + fixed-up blink (common/shims/libblink_audio).
LB=$TOP/prebuilts/clang/host/linux-x86/llvm-binutils-stable
BS=$P/system/lib/libblink_audio.so
if [ -f "$BS" ]; then pass "libblink_audio in /system/lib"; else fail "libblink_audio missing from /system/lib (PRODUCT_PACKAGES)"; fi
"$LB/llvm-readelf" -d "$P/system/bin/blink" 2>/dev/null | grep -q '\[libblink_audio\.so\]' \
  && pass "blink NEEDs libblink_audio.so" || fail "blink is not fixed up (vendor repo has the stock blink: re-run extract-files.sh)"
# The renamed (fytshim) and Android 10-only symbols blink imports (15) must all be exported by the shim.
"$LB/llvm-nm" -D -u "$P/system/bin/blink" 2>/dev/null | awk '{print $2}' \
  | grep -E '^_ZN?K?7fytshim|AudioTrackC1E19|AudioRecordC1E14|AudioRecord16getMinFrameCountEPjj14|setPhoneStateE12audio_mode_t$|MediaPlayerC1Ev$' \
  > "$W/blink-shim-syms"
miss=$(while read -r s; do "$LB/llvm-nm" -D --defined-only "$BS" 2>/dev/null | grep -q " $s\$" || echo "$s"; done < "$W/blink-shim-syms")
n=$(wc -l < "$W/blink-shim-syms")
[ -f "$BS" ] && [ "$n" -eq 15 ] && [ -z "$miss" ] && pass "libblink_audio exports the 15 symbols blink needs from it" \
  || fail "blink needs $n shim symbols (expected 15); not exported by libblink_audio: $miss"

# 4. Split SELinux policy compiles the way init compiles it at boot (init-sepolicy review M1).
VI=$VP/vendor.img
mkdir -p "$W/vsel"
debugfs -R "rdump /etc/selinux $W/vsel" "$VI" >/dev/null 2>&1
V=$W/vsel/selinux
if [ -f "$V/vendor_sepolicy.cil" ]; then
  # Same file set init's split-policy compile uses on 14 (system/core/init/selinux.cpp): platform +
  # its 29.0 mapping and compat file, system_ext and product policy with their 29.0 mappings, vendor.
  plat_compat=$(ls "$P"/system/etc/selinux/mapping/29.0.compat.cil 2>/dev/null)
  se=$(ls "$SE"/etc/selinux/system_ext_sepolicy.cil "$SE"/etc/selinux/mapping/29.0.cil "$SE"/etc/selinux/mapping/29.0.compat.cil 2>/dev/null | tr '\n' ' ')
  prod=$(ls "$P"/product/etc/selinux/product_sepolicy.cil "$P"/product/etc/selinux/mapping/29.0.cil 2>/dev/null | tr '\n' ' ')
  if out/host/linux-x86/bin/secilc -m -M true -G -N -c 30 \
      "$P/system/etc/selinux/plat_sepolicy.cil" "$P/system/etc/selinux/mapping/29.0.cil" $plat_compat $se \
      "$V/plat_pub_versioned.cil" "$V/vendor_sepolicy.cil" $prod \
      -o /dev/null -f /dev/null > "$W/secilc.log" 2>&1; then
    pass "secilc: system + stock vendor policy compiles"
  else
    fail "secilc failed (init would abort at boot):"; head -20 "$W/secilc.log" | sed 's/^/        /'
  fi
else
  fail "could not read /etc/selinux from prebuilt/vendor.img"
fi

echo
[ "$fails" -eq 0 ] && echo "== ALL CHECKS PASSED" || echo "== $fails CHECK(S) FAILED"
exit "$fails"
