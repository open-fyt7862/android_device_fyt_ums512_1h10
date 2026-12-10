# Lines the device tree (device/fyt/ums512_1h10/BoardConfig.mk) needs for P0/P0b.
# Include this file or copy the lines.

# Mount points the stock first-stage fstab (kept boot ramdisk) mounts into:
# by-name/oem -> /fem, logical elable -> /elable; init.syu.rc mounts /lsecfs.
# (already set in BoardConfig.mk: BOARD_ROOT_EXTRA_FOLDERS := elable fem lsecfs)

# P0 (system/core patch): /oem becomes a symlink to /dev/oem_link instead of a directory.
# Leave unset when using only the device fallback (fyt-oem.rc bind-mounts /fem on /oem).
BOARD_FYT_OEM_LINK := true

# P0b (system/sepolicy patch): the FYT/Unisoc platform types the stock vendor policy expects.
# 17.1 added them through BOARD_PLAT_{PUBLIC,PRIVATE}_SEPOLICY_DIR. Those variables are obsolete on
# Android 14 (hard error in build/make/core/config.mk: "Use SYSTEM_EXT_*_SEPOLICY_DIRS instead").
# Only the variable names are ported here. How the types reach the 29.0 mapping on 14 (system_ext
# mapping + compat files, or the platform policy itself) is decided by the P0b port in common/patches/;
# if that port puts the types into system/sepolicy/public and private directly, drop these two lines.
ifneq ($(wildcard system/sepolicy/fyt/public/*),)
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS  += system/sepolicy/fyt/public
endif
ifneq ($(wildcard system/sepolicy/fyt/private/*),)
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += system/sepolicy/fyt/private
endif

# The stock vendor policy is version 29.0 (prebuilt vendor, vendor/etc/selinux/plat_sepolicy_vers.txt).
# 17.1 set BOARD_SEPOLICY_VERS := 29.0; on 14 it is read-only and equals PLATFORM_SEPOLICY_VERSION
# (build/make/core/config.mk), so it is not set. The system side still ships mapping/29.0.cil.

# Fallback only (device.mk), if P0 is not applied:
# PRODUCT_COPY_FILES += \
#     $(LOCAL_PATH)/rootdir/etc/init/fyt-oem.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/fyt-oem.rc \
#     $(LOCAL_PATH)/rootdir/bin/fyt_props.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_props.sh
