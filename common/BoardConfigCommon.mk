#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# BoardConfig for FYT 6315 / Unisoc UIS7862A = UMS512 / T618, board ums512_1h10.
# LineageOS 21 (Android 14, release ap2a) on the stock FYT Android 10 vendor and 4.14 kernel.
# Unit-specific sizes, identity and prebuilts come from units/<unit>/.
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
# LineageOS 21 kernel recipe (vendor/lineage/build/tasks/kernel.mk): TARGET_PREBUILT_KERNEL is used only when
# TARGET_KERNEL_SOURCE (default kernel/fyt/ums512_1h10) does not exist; it then prints a "prebuilt kernel is
# deprecated" warning and copies the file. Never add a kernel/fyt/ums512_1h10 project to the manifest.
# The version cannot be read from a source Makefile, so state it (kernel.mk uses it for the GKI suffix only).
TARGET_KERNEL_VERSION := 4.14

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
# mkbootimg (system/tools/mkbootimg on 14) computes each address as base + offset and
# defaults to base 0x10000000 / ramdisk 0x01000000 / dtb 0x01f00000, so every value is explicit.
# Android 11+ name: BOARD_BOOT_HEADER_VERSION (17.1 used BOARD_BOOTIMG_HEADER_VERSION). The build reads it to
# decide on vendor_boot (only for >= 3, build/make/core/board_config.mk); mkbootimg gets the version only from
# BOARD_MKBOOTIMG_ARGS below. v2 = no vendor_boot, no init_boot, ramdisk with first-stage init in boot.img.
BOARD_BOOT_HEADER_VERSION := 2
BOARD_KERNEL_BASE := 0x00000000
BOARD_KERNEL_PAGESIZE := 2048
BOARD_KERNEL_OFFSET := 0x00008000
BOARD_RAMDISK_OFFSET := 0x05400000
BOARD_SECOND_OFFSET := 0x00f00000
BOARD_KERNEL_TAGS_OFFSET := 0x00000100
BOARD_DTB_OFFSET := 0x01371000
BOARD_MKBOOTIMG_ARGS += --header_version $(BOARD_BOOT_HEADER_VERSION)
BOARD_MKBOOTIMG_ARGS += --kernel_offset $(BOARD_KERNEL_OFFSET)
BOARD_MKBOOTIMG_ARGS += --ramdisk_offset $(BOARD_RAMDISK_OFFSET)
BOARD_MKBOOTIMG_ARGS += --second_offset $(BOARD_SECOND_OFFSET)
BOARD_MKBOOTIMG_ARGS += --tags_offset $(BOARD_KERNEL_TAGS_OFFSET)
BOARD_MKBOOTIMG_ARGS += --dtb_offset $(BOARD_DTB_OFFSET)

# Header cmdline. Stock header: "console=ttyS1,115200n8 buildvariant=user". 17.1 appended
# "buildvariant=$(TARGET_BUILD_VARIANT)" itself; the Android 14 build no longer does (no "buildvariant"
# in build/make/core/Makefile). Only the console part is set here. U-Boot IGNORES the header cmdline: the kernel runs with the DTB
# /chosen/bootargs (incl. androidboot.selinux=permissive, androidboot.boot_devices=
# soc/soc:ap-apb/71400000.sdio) plus U-Boot's own additions (R07). Changing this line changes nothing
# on the unit; edit the DTB bootargs instead.
BOARD_KERNEL_CMDLINE := console=ttyS1,115200n8

# Ramdisk must be gzip: the kernel has CONFIG_RD_GZIP=y only, no LZ4 (the stock kernel's /proc/config.gz).
# gzip is still the default on 14 (build/make/core/Makefile COMPRESSION_COMMAND); never set BOARD_RAMDISK_USE_LZ4.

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
# No system_ext partition in super (stock has none): system_ext stays the default system/system_ext, a
# directory inside system.img (build/make/core/board_config.mk). Android 14 puts e.g. the VNDK APEX,
# Settings, SystemUI and Trebuchet there.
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
# slots, metadata max 65536 (LPD) - the build defaults for a non-A/B super.
# Stock members: product 1141448704, vendor 352792576, system 1167896576, elable 52436992 (OPL).
#
# system + product are built; vendor is BOARD_PREBUILT_VENDORIMAGE; elable has NO build-system knob in
# 17.1 (there is no BOARD_CUSTOMIMAGES / arbitrary logical partition support in Android 10), so it is
# deliberately NOT in BOARD_GROUP_UNISOC_PARTITION_LIST (the size check and lpmake would look for an
# INSTALLED_ELABLEIMAGE_TARGET that cannot exist). Android 14 has BOARD_CUSTOMIMAGES_PARTITION_LIST, but that
# only builds images, it does not add them to super or to the non-A/B OTA. The 17.1 method is kept:
#   1. Android.mk ships prebuilt/elable.img via add-radio-file -> target-files RADIO/elable.img
#   2. releasetools.py (TARGET_RELEASETOOLS_EXTENSIONS) adds "elable" (and the prebuilt "vendor") to the
#      OTA's dynamic partition list and returns BlockDifferences for both from FullOTA_GetBlockDifferences,
#      so the op list re-creates all four partitions in group_unisoc like the stock OTA does.
# -----------------------------------------------------------------------------
BOARD_SUPER_PARTITION_SIZE := $(FYT_UNIT_SUPER_SIZE)
BOARD_SUPER_PARTITION_GROUPS := group_unisoc
# Android 14's check_partition_sizes.py requires the sum of the group sizes to be strictly smaller than
# super (17.1 had group == super). Keep 4 MiB for the lp metadata, as the realme ums512 LineageOS 21 tree does.
BOARD_GROUP_UNISOC_SIZE := $(shell expr $(FYT_UNIT_SUPER_SIZE) - 4194304)
BOARD_GROUP_UNISOC_PARTITION_LIST := system vendor product
# The build only sums system+vendor+product, but the OTA also puts the 52436992 B elable into group_unisoc
# (releasetools.py), so the three must fit in the group minus elable.
BOARD_SUPER_PARTITION_ERROR_LIMIT := $(shell expr $(FYT_UNIT_SUPER_SIZE) - 4194304 - $(FYT_UNIT_ELABLE_SIZE))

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
#  - Android 14's non-A/B full OTA generator (build/make/tools/releasetools/non_ab_ota.py
#    WriteFullOTAPackage) always reads IMAGES/recovery.img and stores it in the package as recovery.img,
#    so TARGET_NO_RECOVERY := true would make `mka bacon` fail. With a prebuilt vendor image no
#    recovery-from-boot patch is made (common.py MakeRecoveryPatch) and HasRecoveryPatch() returns true.
#  - The OTA itself does not write /recovery (only super + boot; recovery.img is only written in a
#    two-step package, which we never build).
#  - persist.sys.recovery_update stays false (system.prop) in case anything installs install-recovery.sh.
# The FYT lsec_recovery must stay: it is what installs the USB-stick package (R04, docs:boot-and-flashing/guide-root.md).
# -----------------------------------------------------------------------------
TARGET_RECOVERY_FSTAB := $(FYT_COMMON_PATH)/rootdir/etc/fstab.ums512_1h10
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
BOARD_HAS_LARGE_FILESYSTEM := true
BOARD_HAS_NO_SELECT_BUTTON := true

# -----------------------------------------------------------------------------
# Treble / VNDK: stock vendor is FCM target-level 4, VNDK 29 (R04 Treble; getprop ro.vndk.version=29).
# LineageOS 21 builds release ap2a, which sets RELEASE_DEPRECATE_VNDK=True (build/release
# build_config/ap2a.scl), so KEEP_VNDK is false (build/make/core/envsetup.mk) and BOARD_VNDK_VERSION is
# cleared again by build/make/core/config.mk. Do not set BOARD_VNDK_VERSION or PRODUCT_TARGET_VNDK_VERSION.
# The VNDK the stock vendor links against comes from the prebuilt v29 snapshot APEX instead
# (PRODUCT_EXTRA_VNDK_VERSIONS := 29 in common.mk -> com.android.vndk.v29 in /system/system_ext/apex).
# FCM: LineageOS 21's framework compatibility matrices start at level 5 (hardware/interfaces
# compatibility_matrices: the Q/level-4 matrix was removed upstream). The stock vendor manifest says
# target-level 4. Nothing here can change that; see README "LineageOS 21 port status".
# The stock vendor also declares Unisoc vendor.sprd.* HALs that are in no AOSP matrix. Listing them (optional)
# documents them; with a prebuilt vendor no build-time VINTF check runs, so it changes no check today.
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += $(FYT_COMMON_PATH)/vintf/framework_compatibility_matrix.xml
# -----------------------------------------------------------------------------

# -----------------------------------------------------------------------------
# Properties. PRODUCT_VENDOR_PROPERTIES / PRODUCT_PROPERTY_OVERRIDES land in /vendor/build.prop, and vendor is
# prebuilt, so all device props live in system.prop (installed into /system/build.prop).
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
# vendor/etc/selinux/plat_pub_versioned.cil (R09). The device dirs are picked up only once
# .te/.cil/contexts files exist there.
# Android 14: BOARD_PLAT_{PUBLIC,PRIVATE}_SEPOLICY_DIR are obsolete variables (a hard error,
# build/make/core/config.mk); device platform-side policy goes to SYSTEM_EXT_{PUBLIC,PRIVATE}_SEPOLICY_DIRS
# and ends up in /system/system_ext/etc/selinux. The vendor policy version is fixed at 29.0 by the stock
# vendor (vendor/etc/selinux/plat_sepolicy_vers.txt); the system side ships mapping/29.0.cil
# (system/sepolicy/private/compat/29.0). BOARD_SEPOLICY_VERS is read-only on 14 (= PLATFORM_SEPOLICY_VERSION).
# Kernel runs permissive via DTB bootargs (R07) but the split policy must still COMPILE at boot.
# -----------------------------------------------------------------------------
ifneq ($(wildcard $(FYT_COMMON_PATH)/sepolicy/public/*),)
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS += $(FYT_COMMON_PATH)/sepolicy/public
endif
ifneq ($(wildcard $(FYT_COMMON_PATH)/sepolicy/private/*),)
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(FYT_COMMON_PATH)/sepolicy/private
endif
# (USE_XML_AUDIO_POLICY_CONF from 17.1 is gone: Android 14 has only the XML audio policy format.)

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

# The FYT system blobs (bin/, lib/, lib64/) are installed with PRODUCT_COPY_FILES so they stay
# byte-identical to the pinned sha1s. Android 14 rejects ELF files in PRODUCT_COPY_FILES under bin/lib/lib64
# ("use cc_prebuilt_binary / cc_prebuilt_library_shared instead", build/make/core/Makefile
# check-elf-prebuilt-product-copy-files) unless this is set. The alternative (extract-utils
# TARGET_ENABLE_CHECKELF=true, Soong prebuilt modules) needs every NEEDED library of every FYT blob to
# resolve at build time; not done yet.
BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true

# Proprietary board config written by setup-makefiles.sh (may be empty). Only the lunch unit's copy is read
# (FYT_UNIT_VENDOR_DIR from fyt-unit.mk), so it needs no guard of its own.
-include $(FYT_UNIT_VENDOR_DIR)/BoardConfigVendor.mk
