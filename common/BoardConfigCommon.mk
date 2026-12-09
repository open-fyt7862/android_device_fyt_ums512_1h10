#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# BoardConfig for FYT 6315 / Unisoc UIS7862A = UMS512 / T618, board ums512_1h10.
# LineageOS 17.1 (Android 10). Unit-specific sizes, identity and prebuilts come from units/<unit>/.
#
# Evidence keys used in comments. "docs:<path>" = a page in
# https://github.com/open-fyt7862/joying-jy-tq160n4g-1 (hardware notes for this unit).
#   R07 = docs:hardware/soc-and-board.md and docs:boot-and-flashing/boot-chain.md
#   R08 = docs:fyt-software/car-stack-runtime.md   R09 = docs:fyt-software/firmware-inventory.md
#   R04 = docs:boot-and-flashing/official-firmware.md
#   OPL = dynamic_partitions_op_list inside the official 6315_1.zip
#   LPD = `lpdump` on a stock unit            SZ = partition sizes on a stock unit (512-byte sectors)
#   (both summarised in docs:boot-and-flashing/partitions.md)
#

# Shared board config for every FYT 6315 unit. Included by ../BoardConfig.mk after common/fyt-unit.mk has
# loaded the unit (FYT_UNIT_* variables, FYT_PREBUILT_PATH).

# -----------------------------------------------------------------------------
# Architecture (R07: 6x Cortex-A55 + 2x Cortex-A75, ARMv8.2; R07 BoardConfig values)
# -----------------------------------------------------------------------------
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-2a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_ABI2 :=
TARGET_CPU_VARIANT := cortex-a55
TARGET_CPU_VARIANT_RUNTIME := cortex-a55

# 32-bit secondary arch is mandatory: com.syu.ms is armeabi-v7a (R09, R08).
TARGET_2ND_ARCH := arm
TARGET_2ND_ARCH_VARIANT := armv8-2a
TARGET_2ND_CPU_ABI := armeabi-v7a
TARGET_2ND_CPU_ABI2 := armeabi
TARGET_2ND_CPU_VARIANT := cortex-a55
TARGET_2ND_CPU_VARIANT_RUNTIME := cortex-a55

# -----------------------------------------------------------------------------
# Platform / bootloader
# -----------------------------------------------------------------------------
# ro.board.platform=ums512 (getprop)
TARGET_BOARD_PLATFORM := ums512
# ro.boot.hardware=ums512_1h10 (R07)
TARGET_BOOTLOADER_BOARD_NAME := ums512_1h10
# never touch SPL/U-Boot/SML/TOS (R04 "What it writes")
TARGET_NO_BOOTLOADER := true
# stock updater asserts ro.product.device (R04)
TARGET_OTA_ASSERT_DEVICE := ums512_1h10

# vendor build.prop ro.sf.lcd_density=160; panel 1280x720 (R07)
TARGET_SCREEN_DENSITY := $(FYT_UNIT_DENSITY)

# -----------------------------------------------------------------------------
# Kernel: STOCK kernel #428 + STOCK DTB, both taken from the stock boot.img (vendor repo prebuilt/README.md).
# No kernel source exists (R07, docs:porting/overview-kernel-4.14.md); socko modules are MODVERSIONS-bound to it.
# -----------------------------------------------------------------------------
# Stock binaries come from the vendor repo: vendor/fyt/ums512_1h10/units/$(FYT_UNIT)/prebuilt (FYT_PREBUILT_PATH,
# set in fyt-unit.mk).
TARGET_PREBUILT_KERNEL := $(FYT_PREBUILT_PATH)/kernel
# raw arm64 Image ("ARMd" magic), not gzip
BOARD_KERNEL_IMAGE_NAME := Image

# DTB goes into the v2 header's dtb section (R07: DTB at 0x01371000, 168659 bytes).
# The build concatenates $(BOARD_PREBUILT_DTBIMAGE_DIR)/*.dtb into $(PRODUCT_OUT)/dtb.img
# (build/make/core/Makefile, BOARD_INCLUDE_DTB_IN_BOOTIMG).
BOARD_INCLUDE_DTB_IN_BOOTIMG := true
BOARD_PREBUILT_DTBIMAGE_DIR := $(FYT_PREBUILT_PATH)/dtb

# dtbo: stock image, one overlay, dtbo_idx=0 (R07). Not written by our OTA; kept so target-files
# and recovery (BOARD_INCLUDE_RECOVERY_DTBO) carry the same bytes the unit already has.
BOARD_PREBUILT_DTBOIMAGE := $(FYT_PREBUILT_PATH)/dtbo.img
# dtbo = 16384 sectors (SZ)
BOARD_DTBOIMG_PARTITION_SIZE := $(FYT_UNIT_DTBO_SIZE)
BOARD_INCLUDE_RECOVERY_DTBO := true

# Boot image header v2 identical to stock (R07, re-read from
# the stock boot.img header: base 0, kernel 0x8000, ramdisk 0x05400000, second 0xf00000,
# tags 0x100, dtb 0x01371000, page 2048, header_version 2).
# mkbootimg (system/core/mkbootimg, lineage-17.1) computes each address as base + offset and
# defaults to base 0x10000000 / ramdisk 0x01000000 / dtb 0x01f00000, so every value is explicit.
BOARD_BOOTIMG_HEADER_VERSION := 2
BOARD_KERNEL_BASE := 0x00000000
BOARD_KERNEL_PAGESIZE := 2048
BOARD_KERNEL_OFFSET := 0x00008000
BOARD_RAMDISK_OFFSET := 0x05400000
BOARD_SECOND_OFFSET := 0x00f00000
BOARD_KERNEL_TAGS_OFFSET := 0x00000100
BOARD_DTB_OFFSET := 0x01371000
BOARD_MKBOOTIMG_ARGS += --header_version $(BOARD_BOOTIMG_HEADER_VERSION)
BOARD_MKBOOTIMG_ARGS += --kernel_offset $(BOARD_KERNEL_OFFSET)
BOARD_MKBOOTIMG_ARGS += --ramdisk_offset $(BOARD_RAMDISK_OFFSET)
BOARD_MKBOOTIMG_ARGS += --second_offset $(BOARD_SECOND_OFFSET)
BOARD_MKBOOTIMG_ARGS += --tags_offset $(BOARD_KERNEL_TAGS_OFFSET)
BOARD_MKBOOTIMG_ARGS += --dtb_offset $(BOARD_DTB_OFFSET)

# Header cmdline. Stock header: "console=ttyS1,115200n8 buildvariant=user". The build appends
# "buildvariant=$(TARGET_BUILD_VARIANT)" itself (core/Makefile INTERNAL_KERNEL_CMDLINE), so only the
# console part is set here. U-Boot IGNORES the header cmdline: the kernel runs with the DTB
# /chosen/bootargs (incl. androidboot.selinux=permissive, androidboot.boot_devices=
# soc/soc:ap-apb/71400000.sdio) plus U-Boot's own additions (R07). Changing this line changes nothing
# on the unit; edit the DTB bootargs instead.
BOARD_KERNEL_CMDLINE := console=ttyS1,115200n8

# Ramdisk must be gzip: the kernel has CONFIG_RD_GZIP=y only, no LZ4 (the stock kernel's /proc/config.gz).
# gzip is the 17.1 default; do not enable an lz4 ramdisk.

# -----------------------------------------------------------------------------
# Partitions (SZ x 512). Not A/B (R07), no Virtual A/B (no DM_SNAPSHOT, R07).
# -----------------------------------------------------------------------------
# 64 * pagesize
BOARD_FLASH_BLOCK_SIZE := 131072
# boot     = 71680 sectors (35 MiB)
BOARD_BOOTIMAGE_PARTITION_SIZE := $(FYT_UNIT_BOOT_SIZE)
# recovery = 81920 sectors (40 MiB)
BOARD_RECOVERYIMAGE_PARTITION_SIZE := $(FYT_UNIT_RECOVERY_SIZE)
# cache    = 307200 sectors (150 MiB)
BOARD_CACHEIMAGE_PARTITION_SIZE := $(FYT_UNIT_CACHE_SIZE)
BOARD_CACHEIMAGE_FILE_SYSTEM_TYPE := ext4
# /metadata first_stage_mount (stock fstab)
BOARD_USES_METADATA_PARTITION := true

TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
# stock /data is f2fs, unencrypted (R09)
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
# userdata size deliberately unset: we never build/flash a 51 GiB userdata.img.

TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
# kernel has no erofs (R07)
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := ext4
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := ext4

# Root-of-system mount points/dirs that stock system.img has and AOSP does not (the stock system.img file list:
# /elable, /fem, /lsecfs are directories). /elable and /fem are first-stage mount points; /lsecfs is
# mounted by vendor init.syu.rc:14-15 which cannot mkdir on the read-only system-as-root.
# /oem: with patch P0 and BOARD_FYT_OEM_LINK := true (BoardConfig.fyt.mk) it is a symlink to /dev/oem_link,
# as on stock.
BOARD_ROOT_EXTRA_FOLDERS := elable fem lsecfs

# -----------------------------------------------------------------------------
# Dynamic partitions: super = 8396800 sectors = 4299161600 B (SZ; LPD "Size: 4299161600 bytes").
# Group group_unisoc with maximum 4299161600 (OPL "add_group group_unisoc 4299161600"; LPD). 2 metadata
# slots, metadata max 65536 (LPD) - the 17.1 defaults for a non-A/B super.
# Stock members: product 1141448704, vendor 352792576, system 1167896576, elable 52436992 (OPL).
#
# system + product are built; vendor is BOARD_PREBUILT_VENDORIMAGE; elable has NO build-system knob in
# 17.1 (there is no BOARD_CUSTOMIMAGES / arbitrary logical partition support in Android 10), so it is
# deliberately NOT in BOARD_GROUP_UNISOC_PARTITION_LIST (the size check and lpmake would look for an
# INSTALLED_ELABLEIMAGE_TARGET that cannot exist). Instead:
#   1. Android.mk ships prebuilt/elable.img via add-radio-file -> target-files RADIO/elable.img
#   2. releasetools.py (TARGET_RELEASETOOLS_EXTENSIONS) adds "elable" (and the prebuilt "vendor") to the
#      OTA's dynamic partition list and returns BlockDifferences for both from FullOTA_GetBlockDifferences,
#      so the op list re-creates all four partitions in group_unisoc like the stock OTA does.
# -----------------------------------------------------------------------------
BOARD_SUPER_PARTITION_SIZE := $(FYT_UNIT_SUPER_SIZE)
BOARD_SUPER_PARTITION_GROUPS := group_unisoc
BOARD_GROUP_UNISOC_SIZE := $(FYT_UNIT_SUPER_SIZE)
BOARD_GROUP_UNISOC_PARTITION_LIST := system vendor product
# The build only sums system+vendor+product; keep 1 MiB (lp metadata, first extent at sector 2048 per LPD)
# plus the 52436992 B elable out of the budget: 4299161600 - 1048576 - 52436992.
BOARD_SUPER_PARTITION_ERROR_LIMIT := $(shell expr $(FYT_UNIT_SUPER_SIZE) - 1048576 - $(FYT_UNIT_ELABLE_SIZE))

# Vendor: selected unit's stock vendor.img, kept byte-identical and verified by its SHA256SUMS.
BOARD_PREBUILT_VENDORIMAGE := $(FYT_PREBUILT_PATH)/vendor.img

# OTA: device hooks for vendor + elable (see above).
TARGET_RELEASETOOLS_EXTENSIONS := $(FYT_COMMON_PATH)

# -----------------------------------------------------------------------------
# Verified boot: none. No AVB footer on boot, no avb flags in the first-stage fstab, no vbmeta in the
# stock OTA, U-Boot only reports "green" (R07). vbmeta* are never written.
# -----------------------------------------------------------------------------
BOARD_AVB_ENABLE := false

# -----------------------------------------------------------------------------
# Recovery
# A LineageOS recovery.img is BUILT but NEVER FLASHED:
#  - 17.1's non-A/B full OTA generator asserts a recovery patch exists (ota_from_target_files
#    WriteFullOTAPackage: "assert HasRecoveryPatch(input_zip)"), so TARGET_NO_RECOVERY := true would make
#    `mka bacon` fail.
#  - The OTA itself does not write /recovery (only super + boot).
#  - LineageOS gates /system/bin/install-recovery.sh behind persist.sys.recovery_update=true
#    (system/core rootdir/init.rc "on property:persist.sys.recovery_update=true start flash_recovery");
#    system.prop pins it false.
# The FYT lsec_recovery must stay: it is what installs the USB-stick package (R04, docs:boot-and-flashing/guide-root.md).
# -----------------------------------------------------------------------------
TARGET_RECOVERY_FSTAB := $(FYT_COMMON_PATH)/rootdir/etc/fstab.ums512_1h10
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
BOARD_HAS_LARGE_FILESYSTEM := true
BOARD_HAS_NO_SELECT_BUTTON := true

# -----------------------------------------------------------------------------
# Treble / VNDK: stock vendor is FCM target-level 4, VNDK 29 (R04 Treble; getprop ro.vndk.version=29).
# "current" on 17.1 installs /system/lib{,64}/vndk-29 + ld.config.29.txt (PLATFORM_VNDK_VERSION=29).
# PRODUCT_TARGET_VNDK_VERSION does not exist in Android 10 (it is an Android 11+ knob).
# -----------------------------------------------------------------------------
BOARD_VNDK_VERSION := current

# -----------------------------------------------------------------------------
# Properties. PRODUCT_PROPERTY_OVERRIDES land in /vendor/build.prop on Q, and vendor is prebuilt, so all
# device props live in system.prop (installed into /system/build.prop).
# -----------------------------------------------------------------------------
TARGET_SYSTEM_PROP += $(FYT_COMMON_PATH)/system.prop
TARGET_SYSTEM_PROP += $(FYT_UNIT_DIR)/system.prop

# Developer access (ADB at boot + Wi-Fi ADB on 5555): off by default, see fyt-config.mk.
ifeq ($(FYT_DEV_ACCESS),true)
TARGET_SYSTEM_PROP += $(FYT_COMMON_PATH)/system-dev.prop
endif

# -----------------------------------------------------------------------------
# SELinux. Stock vendor policy declares FYT platform-public types (sqlwarn, sqlactive, sqlfmserver,
# lsec_prop, lsec_service, syu_service, lsec_device, lsec_block_device, sysfs_lsec) in
# vendor/etc/selinux/plat_pub_versioned.cil (R09). They are written by a separate worker into
# sepolicy/public and sepolicy/private; picked up only once .te/.cil/contexts files exist there.
# Kernel runs permissive via DTB bootargs (R07) but the split policy must still COMPILE at boot.
# -----------------------------------------------------------------------------
ifneq ($(wildcard $(FYT_COMMON_PATH)/sepolicy/public/*),)
BOARD_PLAT_PUBLIC_SEPOLICY_DIR += $(FYT_COMMON_PATH)/sepolicy/public
endif
ifneq ($(wildcard $(FYT_COMMON_PATH)/sepolicy/private/*),)
BOARD_PLAT_PRIVATE_SEPOLICY_DIR += $(FYT_COMMON_PATH)/sepolicy/private
endif
# Audio: stock vendor ships audio_policy_configuration.xml; Android 10's AudioPolicyManager only
# builds with the XML format (first build failed on '#error ... legacy .conf configuration format').
USE_XML_AUDIO_POLICY_CONF := 1

# File modes (config.fs): the Wi-Fi seed is 0600 root.
TARGET_FS_CONFIG_GEN := $(FYT_COMMON_PATH)/config.fs

# FYT patch support (patches/README.md): /oem symlink (P0), FYT platform SELinux types (P0b).
include $(FYT_COMMON_PATH)/BoardConfig.fyt.mk

# Uncomment if the first userdebug build stops on FYT neverallow violations (temporary only):
# SELINUX_IGNORE_NEVERALLOWS := true

# -----------------------------------------------------------------------------
# Build quirks
# -----------------------------------------------------------------------------
# The extracted FYT blobs include libusb.so / libmdnssd-client.so (PRODUCT_COPY_FILES). If any LineageOS
# module also pulls an AOSP libusb into /system, Kati reports a duplicate rule; allow it so the pinned
# stock copy (the one carlink was linked against) wins as the later rule.
BUILD_BROKEN_DUP_RULES := true

# Proprietary board config written by setup-makefiles.sh (may be empty). Only the lunch unit's copy is read
# (FYT_UNIT_VENDOR_DIR from fyt-unit.mk), so it needs no guard of its own.
-include $(FYT_UNIT_VENDOR_DIR)/BoardConfigVendor.mk
