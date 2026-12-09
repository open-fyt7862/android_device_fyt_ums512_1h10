#!/usr/bin/env bash
# Put the project's device tree and patches into the LineageOS tree on the build host,
# extract the FYT blobs, and check the build configuration (no compile).
#
# Runs inside the lineage-build WSL distro. Expects the transfer folder made by the Mac side:
#   /mnt/d/android-build/xfer/repo/      (device/, patches/ from the project repo)
#   /mnt/d/android-build/xfer/prebuilt/  (kernel, dtb/, dtbo.img, vendor.img, elable.img, socko.img)
#   /mnt/d/android-build/xfer/system.img (stock 35420 system image, for extract-files.sh)
# Log: ~/android/prepare.log
set -uo pipefail
source ~/.profile
X=/mnt/d/android-build/xfer
TOP=~/android/lineage
DT=$TOP/device/fyt/ums512_1h10
LOG=~/android/prepare.log
exec > >(tee "$LOG") 2>&1

echo "== prepare $(date)"
# 1. Device tree (copy, not symlink: the tree must live on the Linux filesystem)
mkdir -p "$DT"
rsync -a --delete --exclude prebuilt/ "$X/repo/device/fyt/ums512_1h10/" "$DT/"
mkdir -p "$DT/prebuilt"
rsync -a "$X/repo/device/fyt/ums512_1h10/prebuilt/" "$DT/prebuilt/"
rsync -a "$X/prebuilt/" "$DT/prebuilt/"
sha256sum "$DT"/prebuilt/kernel "$DT"/prebuilt/dtb/*.dtb "$DT"/prebuilt/*.img

# 1b. Local manifest (drops FMRadio, see local_manifest.xml)
mkdir -p "$TOP/.repo/local_manifests"
cp "$X/local_manifest.xml" "$TOP/.repo/local_manifests/fyt.xml"
rm -rf "$TOP/packages/apps/FMRadio"

# 2. Patches
rsync -a --delete "$X/repo/patches/" ~/android/patches/
bash ~/android/patches/apply.sh "$TOP" || { echo "== PATCHES FAILED"; exit 1; }

# 3. FYT blobs into vendor/fyt/ums512_1h10 (from the stock system.img, via debugfs)
cd "$DT"
bash ./extract-files.sh "$X/system.img" || { echo "== EXTRACT FAILED"; exit 1; }
ls "$TOP/vendor/fyt/ums512_1h10"

# 4. Configuration check only
cd "$TOP"
set +u  # envsetup.sh and lunch use unset variables
source build/envsetup.sh >/dev/null
lunch lineage_ums512_1h10-userdebug || { echo "== LUNCH FAILED"; exit 1; }
# 5. Keep the build wrapper in step with the repo (build.sh also re-makes the OTA without backuptool).
install -m 0755 "$X/build.sh" ~/bin/lineage-build
echo "== prepare done $(date)"
