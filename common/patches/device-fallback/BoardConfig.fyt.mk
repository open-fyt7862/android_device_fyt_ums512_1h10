# Lines the device tree (device/fyt/ums512_1h10/BoardConfig.mk) needs for P0/P0b.
# Include this file or copy the lines.

# Mount points the stock first-stage fstab (kept boot ramdisk) mounts into:
# by-name/oem -> /fem, logical elable -> /elable; init.syu.rc mounts /lsecfs.
BOARD_ROOT_EXTRA_FOLDERS += fem elable lsecfs

# P0 (system/core patch): /oem becomes a symlink to /dev/oem_link instead of a directory.
# Leave unset when using only the device fallback (fyt-oem.rc bind-mounts /fem on /oem).
BOARD_FYT_OEM_LINK := true

# P0b (system/sepolicy patch): add the FYT/Unisoc platform types as system_ext policy.
# They reach system_ext_sepolicy.cil, and fyt/private/compat/29.0/29.0.cil reaches
# system_ext/etc/selinux/mapping/29.0.cil, without touching the plat policy (so
# sepolicy_freeze_test stays green). Android 14 rejects the old
# BOARD_PLAT_{PUBLIC,PRIVATE}_SEPOLICY_DIR names (KATI_obsolete_var in build/make
# core/config.mk); the same rename applies to every other user of them in the device tree.
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS  += system/sepolicy/fyt/public
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += system/sepolicy/fyt/private

# Keep the stock vendor sepolicy (prebuilt vendor image, vendor plat_sepolicy_vers 29.0).
BOARD_SEPOLICY_VERS := 29.0

# Fallback only (device.mk), if P0 is not applied:
# PRODUCT_COPY_FILES += \
#     $(LOCAL_PATH)/rootdir/etc/init/fyt-oem.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/fyt-oem.rc \
#     $(LOCAL_PATH)/rootdir/bin/fyt_props.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_props.sh
