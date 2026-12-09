# Lines the device tree (device/fyt/ums512_1h10/BoardConfig.mk) needs for P0/P0b.
# Include this file or copy the lines.

# Mount points the stock first-stage fstab (kept boot ramdisk) mounts into:
# by-name/oem -> /fem, logical elable -> /elable; init.syu.rc mounts /lsecfs.
# (already set in BoardConfig.mk: BOARD_ROOT_EXTRA_FOLDERS := elable fem lsecfs)

# P0 (system/core patch): /oem becomes a symlink to /dev/oem_link instead of a directory.
# Leave unset when using only the device fallback (fyt-oem.rc bind-mounts /fem on /oem).
BOARD_FYT_OEM_LINK := true

# P0b (system/sepolicy patch): add the FYT/Unisoc platform types as board platform
# policy, so they reach plat_sepolicy.cil and mapping/29.0.cil without tripping
# sepolicy_freeze_test or the 26.0/27.0/28.0 compat tests.
BOARD_PLAT_PUBLIC_SEPOLICY_DIR  += system/sepolicy/fyt/public
BOARD_PLAT_PRIVATE_SEPOLICY_DIR += system/sepolicy/fyt/private

# Keep the stock vendor sepolicy (prebuilt vendor image, vendor plat_sepolicy_vers 29.0).
BOARD_SEPOLICY_VERS := 29.0

# Fallback only (device.mk), if P0 is not applied:
# PRODUCT_COPY_FILES += \
#     $(LOCAL_PATH)/rootdir/etc/init/fyt-oem.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/fyt-oem.rc \
#     $(LOCAL_PATH)/rootdir/bin/fyt_props.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_props.sh
