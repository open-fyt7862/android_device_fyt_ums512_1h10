#
# SPDX-License-Identifier: Apache-2.0
#
# BoardConfig for ums512_1h10: FYT 6315 / Unisoc UIS7862A (ums512) on Linux 5.15,
# LineageOS 22.2 (Android 15). Values marked "spec" are the fixed list of
# kernel-5.15/specs/android-vendor.md §1 (IR-F15); anything else carries its own reason.
#

# DEVICE_PATH names every include below: a command-line, `make -e` or `override` value would win over
# this := (an environment value does not).
$(if $(filter-out undefined file environment,$(origin DEVICE_PATH)),$(error fyt: DEVICE_PATH has origin '$(origin DEVICE_PATH)'; only the device makefiles may set it))
DEVICE_PATH := device/fyt/ums512_1h10
ifneq ($(DEVICE_PATH),device/fyt/ums512_1h10)
$(error fyt: DEVICE_PATH is '$(DEVICE_PATH)', not device/fyt/ums512_1h10)
endif

include $(DEVICE_PATH)/fyt-options.mk

# Unit-selected display density; panel timings remain in the gated product DTS.
TARGET_SCREEN_DENSITY := $(FYT_UNIT_DENSITY)

# -----------------------------------------------------------------------------
# Architecture: arm64 + 32-bit secondary (core_64_bit.mk, zygote64_32; android-vendor.md §1).
# 6x Cortex-A55 + 2x Cortex-A75 (ARMv8.2); same values as the Stage 2 tree.
# -----------------------------------------------------------------------------
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-2a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_ABI2 :=
TARGET_CPU_VARIANT := cortex-a55
TARGET_CPU_VARIANT_RUNTIME := cortex-a55

TARGET_2ND_ARCH := arm
TARGET_2ND_ARCH_VARIANT := armv8-2a
TARGET_2ND_CPU_ABI := armeabi-v7a
TARGET_2ND_CPU_ABI2 := armeabi
TARGET_2ND_CPU_VARIANT := cortex-a55
TARGET_2ND_CPU_VARIANT_RUNTIME := cortex-a55

# -----------------------------------------------------------------------------
# Platform and bootloader. ro.boot.hardware=ums512_1h10 comes from the DTB bootargs and selects
# fstab.ums512_1h10 / ueventd lines. The stock bootloader is never built or written.
# -----------------------------------------------------------------------------
TARGET_BOARD_PLATFORM := ums512
TARGET_BOOTLOADER_BOARD_NAME := ums512_1h10
TARGET_NO_BOOTLOADER := true

# -----------------------------------------------------------------------------
# Kernel: prebuilt artefacts staged in FYT_KERNEL_STAGE by tools/stage-kernel.py from explicit
# kernel build outputs (build-and-validation.md §4.2-§4.5). The stage is accepted only while its
# SHA256 manifest matches every staged byte, the selected unit and this tree's gen/check tools.
# -----------------------------------------------------------------------------
$(call fyt-require-file,$(FYT_STAGE_KERNEL),kernel staging tool)
$(call fyt-require-file,$(FYT_KERNEL_STAGE_MANIFEST),written by tools/stage-kernel.py stage)
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,kernel stage verification ($(FYT_KERNEL_STAGE_VERIFY_CMD)),$(FYT_KERNEL_STAGE_VERIFY_CMD))
endif
$(call fyt-require-file,$(FYT_KERNEL_STAGE)/Image.reloc,mkshim.py output staged by tools/stage-kernel.py)
$(call fyt-require-file,$(FYT_KERNEL_STAGE)/dtb/$(FYT_UNIT_DTB),unit DTB staged by tools/stage-kernel.py)
ifneq ($(wildcard $(FYT_KERNEL_STAGE)/dtb/*.dtb),$(FYT_KERNEL_STAGE)/dtb/$(FYT_UNIT_DTB))
$(error fyt: $(FYT_KERNEL_STAGE)/dtb/ must hold exactly $(FYT_UNIT_DTB))
endif

TARGET_PREBUILT_KERNEL := $(FYT_KERNEL_STAGE)/Image.reloc
BOARD_PREBUILT_DTBIMAGE_DIR := $(FYT_KERNEL_STAGE)/dtb

# All non-built-in drivers, loaded only by fyt-modload from m0/m1/m2.list (android-vendor.md §3).
# No first-stage, vendor-ramdisk or vendor_dlkm module list exists (boot-image.md §6).
BOARD_VENDOR_KERNEL_MODULES := $(sort $(wildcard $(FYT_KERNEL_STAGE)/modules/*.ko))
ifeq ($(strip $(BOARD_VENDOR_KERNEL_MODULES)),)
$(error fyt: no kernel modules in $(FYT_KERNEL_STAGE)/modules/)
endif

# The header cmdline never reaches the kernel; bootargs live in the DTB (boot-image.md §2, §5.2).
BOARD_KERNEL_CMDLINE :=

# -----------------------------------------------------------------------------
# Boot image: header v2, packed by fyt-mkboot.py (spec; boot-image.md §2)
# -----------------------------------------------------------------------------
BOARD_BOOT_HEADER_VERSION := 2
BOARD_KERNEL_PAGESIZE := 2048
BOARD_BOOTIMAGE_PARTITION_SIZE := 36700160
BOARD_INCLUDE_DTB_IN_BOOTIMG := true
BOARD_USES_RECOVERY_AS_BOOT := false
BOARD_RAMDISK_USE_LZ4 := true
BOARD_CUSTOM_BOOTIMG := true
BOARD_CUSTOM_BOOTIMG_MK := $(DEVICE_PATH)/fyt-bootimg.mk
$(call fyt-require-file,$(BOARD_CUSTOM_BOOTIMG_MK),boot pack hook)

# The stock FYT recovery stays the only recovery (boot-image.md §8).
TARGET_NO_RECOVERY := true
AB_OTA_UPDATER := false
# No verified boot on this unit (boot-image C10).
BOARD_AVB_ENABLE := false

# -----------------------------------------------------------------------------
# Partitions (spec; SP-1 closed from lpdump). Not built: recovery, vendor_boot, init_boot,
# vendor_dlkm, odm.
# -----------------------------------------------------------------------------
BOARD_SUPER_PARTITION_SIZE := 4299161600
BOARD_SUPER_PARTITION_GROUPS := group_unisoc
BOARD_GROUP_UNISOC_SIZE := 4294967296
BOARD_GROUP_UNISOC_PARTITION_LIST := system system_ext vendor product

TARGET_COPY_OUT_SYSTEM_EXT := system_ext
TARGET_COPY_OUT_VENDOR := vendor
TARGET_COPY_OUT_PRODUCT := product
BOARD_SYSTEMIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_SYSTEM_EXTIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_PRODUCTIMAGE_FILE_SYSTEM_TYPE := erofs

# /metadata holds the FBE metadata key (init-selinux.md §2; boot-image.md §7.2 first-stage mount).
BOARD_USES_METADATA_PARTITION := true

# -----------------------------------------------------------------------------
# Wi-Fi (android-vendor.md §2.1): nl80211 with wpa_supplicant's Soong-visible fallback driver
# command library. The sprd private implementation is Android.mk-only at its pin and must not be
# named until it has a reviewed Soong port. No BOARD_WLAN_DEVICE, so the AIDL Wi-Fi HAL uses the
# fallback legacy HAL.
# -----------------------------------------------------------------------------
WPA_SUPPLICANT_VERSION := VER_0_8_X
BOARD_WPA_SUPPLICANT_DRIVER := NL80211
# hostapd is built only with a driver set; no private library is specified for it.
BOARD_HOSTAPD_DRIVER := NL80211
# Installs the AIDL supplicant service .rc with the wpa_supplicant module.
WIFI_HIDL_UNIFIED_SUPPLICANT_SERVICE_RC_ENTRY := true

# -----------------------------------------------------------------------------
# Graphics: Mesa Panfrost GLES only, 32- and 64-bit (G-2), only in the PB-1 experiment. With the
# `aosp` fallback no BOARD_MESA3D_* value is set (fyt-options.mk explains both values).
# -----------------------------------------------------------------------------
ifeq ($(FYT_PB1_MESA),panfrost)
BOARD_MESA3D_USES_MESON_BUILD := true
BOARD_MESA3D_GALLIUM_DRIVERS := panfrost
BOARD_MESA3D_VULKAN_DRIVERS :=
endif

# -----------------------------------------------------------------------------
# VINTF (android-vendor.md §2.4; init-selinux.md §5)
# -----------------------------------------------------------------------------
DEVICE_MANIFEST_FILE := $(DEVICE_PATH)/manifest.xml
# Device matrix: vendor.librehu.fytmcu. The reverse HAL's entry is the component's own file (gate
# FCM-A16: an Android 16 tree uses vendor.librehu.reversecam.fcm.a16.xml instead).
DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE += \
    $(DEVICE_PATH)/framework_compatibility_matrix.xml \
    $(FYT_REVERSECAM_DIR)/android/hal/vendor.librehu.reversecam.fcm.xml
$(foreach f,$(DEVICE_FRAMEWORK_COMPATIBILITY_MATRIX_FILE),$(call fyt-require-file,$(f),compatibility matrix))

# manifest.xml `version` is the libvintf meta-version of the pinned tree, not the FCM level
# (IR-F16). Fail when the pinned system/libvintf disagrees with the file.
# Host evaluators without $(shell) (tools/check-android-device.py, which takes --meta-version
# instead) skip this block; Kati always runs it.
FYT_VINTF_CONSTANTS := system/libvintf/include/vintf/constants.h
ifeq ($(shell echo ok),ok)
$(call fyt-require-file,$(FYT_VINTF_CONSTANTS),libvintf meta-version source)
FYT_VINTF_META_VERSION := $(shell sed -n 's/^constexpr Version kMetaVersion{\([0-9]*\), *\([0-9]*\)};.*/\1.\2/p' $(FYT_VINTF_CONSTANTS))
FYT_DEVICE_MANIFEST_VERSION := $(shell sed -n 's/^<manifest version="\([0-9.]*\)" type="device" target-level="8">$$/\1/p' $(DEVICE_PATH)/manifest.xml)
FYT_DEVICE_FCM_VERSION := $(shell sed -n 's/^<compatibility-matrix version="\([0-9.]*\)" type="framework">$$/\1/p' $(DEVICE_PATH)/framework_compatibility_matrix.xml)
ifeq ($(strip $(FYT_VINTF_META_VERSION)),)
$(error fyt: kMetaVersion not found in $(FYT_VINTF_CONSTANTS))
endif
ifneq ($(FYT_DEVICE_MANIFEST_VERSION),$(FYT_VINTF_META_VERSION))
$(error fyt: manifest.xml version '$(FYT_DEVICE_MANIFEST_VERSION)' != libvintf kMetaVersion $(FYT_VINTF_META_VERSION), or the manifest line is not '<manifest version="M" type="device" target-level="8">')
endif
ifneq ($(FYT_DEVICE_FCM_VERSION),$(FYT_VINTF_META_VERSION))
$(error fyt: framework_compatibility_matrix.xml version '$(FYT_DEVICE_FCM_VERSION)' != libvintf kMetaVersion $(FYT_VINTF_META_VERSION))
endif
endif # $(shell) available

# -----------------------------------------------------------------------------
# SELinux and filesystem config (init-selinux.md §4.1). sepolicy/sepolicy.mk owns the device and
# component directories, the fm-wl1/ switch (FYT_MCU_VARIANT), BT path B and TARGET_FS_CONFIG_GEN.
# It needs the component directories from fyt-options.mk. Only the FM agent's fragment is added here.
# -----------------------------------------------------------------------------
$(call fyt-require-file,$(DEVICE_PATH)/sepolicy/sepolicy.mk,policy aggregation)
include $(DEVICE_PATH)/sepolicy/sepolicy.mk

ifeq ($(FYT_WITH_FM_RADIO),true)
# The FM agent's fragment, only after RD-1 (init-selinux.md §4.6). It declares no type of §4.2-§4.3.
FYT_FM_SEPOLICY_DIR := $(FYT_FM_HAL_DIR)/android/sepolicy/vendor
$(call fyt-require-dir,$(FYT_FM_SEPOLICY_DIR),FM agent sepolicy)
ifneq ($(filter $(FYT_FM_SEPOLICY_DIR),$(BOARD_VENDOR_SEPOLICY_DIRS)),)
$(error fyt: $(FYT_FM_SEPOLICY_DIR) is already in BOARD_VENDOR_SEPOLICY_DIRS)
endif
BOARD_VENDOR_SEPOLICY_DIRS += $(FYT_FM_SEPOLICY_DIR)
endif
ifneq ($(FYT_WITH_FM_RADIO),true)
ifneq ($(filter %broadcastradio% %tef668x%,$(BOARD_VENDOR_SEPOLICY_DIRS)),)
$(error fyt: FM policy in BOARD_VENDOR_SEPOLICY_DIRS without FYT_WITH_FM_RADIO)
endif
endif

# SE-2 (sepolicy/xcertplay/README.md): no CarPlay policy in any build, checked on the directory lists
# of every policy variable (Android.mk repeats it after every BoardConfig, Lineage's included): every
# listed directory exists, none is named or resolves to an xcertplay path in any letter case, and no
# file in one names the CarPlay domain, seinfo, signer or package (a copy of the gated files under
# another name). fyt-options.mk already refuses FYT_WITH_XCERTPLAY := true.
FYT_ALL_POLICY_DIRS := $(strip $(foreach v,$(FYT_POLICY_DIR_VARS),$($(v))))
$(call fyt-require-origin,FYT_ALL_POLICY_DIRS,file,set only by BoardConfig.mk)
ifneq ($(findstring xcertplay,$(FYT_ALL_POLICY_DIRS) $(call fyt-lc,$(FYT_ALL_POLICY_DIRS))),)
$(error fyt: xcertplay policy listed before SE-2: $(FYT_ALL_POLICY_DIRS))
endif
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,SE-2 xcertplay policy guard ($(FYT_XCERTPLAY_CHECK_CMD) <policy dirs>),$(FYT_XCERTPLAY_CHECK_CMD) $(FYT_ALL_POLICY_DIRS))
endif

# -----------------------------------------------------------------------------
# Final product checks (PRODUCT_* are resolved before board config). Fail closed.
# -----------------------------------------------------------------------------
# Candidate/release: the gate values must still equal fyt-build.mk's record after every makefile ran.
ifneq ($(FYT_BUILD_KIND),developer)
$(call fyt-check-recorded-options)
endif

# Android source patches: every patched project must be exactly at its recorded result tree
# (patches/series.lock), applied by patches/apply.sh.
$(call fyt-require-file,$(FYT_PATCH_TOOL),patch tool)
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,Android patch verification ($(FYT_PATCH_VERIFY_CMD)),$(FYT_PATCH_VERIFY_CMD))
endif

# Private stock inputs: every installed stock file (FYT_STOCK_FILES) is a record the vendor verifier
# hashes on this Bluetooth path (verifier-contract.json, private-inputs.json), and every required input
# is present, pinned and byte-identical for this unit and stock build. Android.mk repeats both checks
# before the files are installed.
$(call fyt-require-file,$(FYT_VENDOR_VERIFY),vendor private-input verifier)
$(call fyt-require-file,$(FYT_VENDOR_CONTRACT),vendor verifier contract)
$(call fyt-require-file,$(FYT_CHECK_STOCK_FILES),stock file coverage check)
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,stock file coverage ($(FYT_CHECK_STOCK_FILES_CMD)),$(FYT_CHECK_STOCK_FILES_CMD))
$(call fyt-run-check,private-input verification ($(FYT_VENDOR_VERIFY_CMD)),$(FYT_VENDOR_VERIFY_CMD))
endif

# PB-1: Mesa packages and board values only with the experiment.
ifeq ($(FYT_PB1_MESA),panfrost)
ifneq ($(filter-out $(PRODUCT_PACKAGES),$(FYT_MESA_PACKAGES)),)
$(error fyt: PB-1 panfrost selected but Mesa packages are missing: $(filter-out $(PRODUCT_PACKAGES),$(FYT_MESA_PACKAGES)))
endif
else
ifneq ($(filter $(FYT_MESA_PACKAGES),$(PRODUCT_PACKAGES)),)
$(error fyt: Mesa GLES packages listed with FYT_PB1_MESA := aosp: $(filter $(FYT_MESA_PACKAGES),$(PRODUCT_PACKAGES)))
endif
endif

# Product makefiles are imported in isolated scopes, so signing-key checks belong here after the
# merged PRODUCT_DEFAULT_DEV_CERTIFICATE is visible, not in device.mk/fyt-options.mk.
ifeq ($(TARGET_BUILD_VARIANT),user)
ifeq ($(strip $(PRODUCT_DEFAULT_DEV_CERTIFICATE)),)
$(error fyt: user build blocked until PRODUCT_DEFAULT_DEV_CERTIFICATE names a private release key)
endif
ifneq ($(findstring /testkey,$(PRODUCT_DEFAULT_DEV_CERTIFICATE)),)
$(error fyt: user build blocked: AOSP/Lineage test keys may not authorize LibreHU MCU/CAN control)
endif
endif

# Exactly one fytmcud variant, the one FYT_MCU_VARIANT selects.
ifeq ($(filter $(FYT_FYTMCUD_PACKAGE),$(PRODUCT_PACKAGES)),)
$(error fyt: $(FYT_FYTMCUD_PACKAGE) missing from PRODUCT_PACKAGES)
endif
ifneq ($(filter $(FYT_FYTMCUD_OTHER_PACKAGE),$(PRODUCT_PACKAGES)),)
$(error fyt: $(FYT_FYTMCUD_OTHER_PACKAGE) is in PRODUCT_PACKAGES but FYT_MCU_VARIANT := $(FYT_MCU_VARIANT) selects $(FYT_FYTMCUD_PACKAGE))
endif

ifeq ($(FYT_WITH_LIBREHU_SERVICE),true)
ifeq ($(filter $(FYT_LIBREHU_APP_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: PIN-1 selected but privileged app module $(FYT_LIBREHU_APP_MODULE) is missing)
endif
else
ifneq ($(filter $(FYT_LIBREHU_APP_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: $(FYT_LIBREHU_APP_MODULE) listed before PIN-1)
endif
endif

# No CarPlay app before SE-2 (LibreHU-xcertplay-app, package org.librehu.carplay), from any makefile.
FYT_CARPLAY_PACKAGES := $(strip $(foreach p,$(PRODUCT_PACKAGES),$(if $(findstring xcertplay,$(p))$(findstring carplay,$(p))$(findstring CarPlay,$(p))$(findstring Carplay,$(p))$(findstring xcertplay,$(call fyt-lc,$(p)))$(findstring carplay,$(call fyt-lc,$(p))),$(p))))
$(call fyt-require-origin,FYT_CARPLAY_PACKAGES,file,set only by BoardConfig.mk)
ifneq ($(FYT_CARPLAY_PACKAGES),)
$(error fyt: CarPlay package(s) listed before SE-2: $(FYT_CARPLAY_PACKAGES))
endif

# FM packages only with RD-1.
ifeq ($(FYT_WITH_FM_RADIO),true)
ifneq ($(filter-out $(PRODUCT_PACKAGES),$(FYT_FM_PACKAGES)),)
$(error fyt: FM packages missing from PRODUCT_PACKAGES: $(filter-out $(PRODUCT_PACKAGES),$(FYT_FM_PACKAGES)))
endif
else
ifneq ($(filter android.hardware.broadcastradio%,$(PRODUCT_PACKAGES)),)
$(error fyt: broadcastradio package without FYT_WITH_FM_RADIO: $(filter android.hardware.broadcastradio%,$(PRODUCT_PACKAGES)))
endif
endif

# Reverse-camera base and adapter variants are mutually exclusive. The submodule owns the fixed
# variant names and refuses a true gate until the corresponding module exists.
ifeq ($(FYT_GATE_REVERSECAM_CAPTURE),true)
ifeq ($(filter $(REVERSECAM_CAPTURE_ADAPTER_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: capture gate selected but $(REVERSECAM_CAPTURE_ADAPTER_MODULE) is absent)
endif
ifneq ($(filter vendor.librehu.reversecam-service,$(PRODUCT_PACKAGES)),)
$(error fyt: fail-closed reversecam HAL listed together with its capture adapter)
endif
else
ifeq ($(filter vendor.librehu.reversecam-service,$(PRODUCT_PACKAGES)),)
$(error fyt: fail-closed reversecam HAL missing while capture gate is false)
endif
ifneq ($(filter $(REVERSECAM_CAPTURE_ADAPTER_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: capture adapter listed while capture gate is false)
endif
endif
ifeq ($(FYT_GATE_REVERSECAM_DISPLAY),true)
ifeq ($(filter $(REVERSECAM_DISPLAY_ADAPTER_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: display gate selected but $(REVERSECAM_DISPLAY_ADAPTER_MODULE) is absent)
endif
ifneq ($(filter reverseview,$(PRODUCT_PACKAGES)),)
$(error fyt: fail-closed reverseview listed together with its display adapter)
endif
else
ifeq ($(filter reverseview,$(PRODUCT_PACKAGES)),)
$(error fyt: fail-closed reverseview missing while display gate is false)
endif
ifneq ($(filter $(REVERSECAM_DISPLAY_ADAPTER_MODULE),$(PRODUCT_PACKAGES)),)
$(error fyt: display adapter listed while display gate is false)
endif
endif

# Intentionally absent HALs (android-vendor.md §2.3), from any inherited makefile.
FYT_ABSENT_PACKAGE_PATTERNS := \
    android.hardware.camera.provider% \
    android.hardware.gnss% \
    android.hardware.radio% \
    android.hardware.secure_element% \
    android.hardware.biometrics.% \
    android.hardware.vibrator% \
    android.hardware.sensors% \
    android.hardware.memtrack% \
    android.hardware.boot% \
    android.hardware.oemlock% \
    android.hardware.weaver% \
    android.hardware.authsecret% \
    android.hardware.identity% \
    android.hardware.nfc% \
    android.hardware.ir% \
    android.hardware.tv.% \
    android.hardware.automotive.% \
    android.hardware.renderscript% \
    android.hardware.soundtrigger% \
    android.hardware.tetheroffload% \
    android.hardware.neuralnetworks% \
    android.hardware.contexthub% \
    android.hardware.confirmationui% \
    android.hardware.uwb% \
    vulkan.%
ifneq ($(filter $(FYT_ABSENT_PACKAGE_PATTERNS),$(PRODUCT_PACKAGES)),)
$(error fyt: package(s) for intentionally absent HALs: $(filter $(FYT_ABSENT_PACKAGE_PATTERNS),$(PRODUCT_PACKAGES)))
endif

# No feature XML for absent hardware, and no Vulkan feature (android-vendor.md §2.3).
FYT_COPY_DESTS := $(foreach p,$(PRODUCT_COPY_FILES),$(word 2,$(subst :, ,$(p))))
FYT_COPY_FEATURE_XMLS := $(notdir $(filter %.xml,$(foreach d,$(FYT_COPY_DESTS),$(if $(findstring /permissions/,$(d)),$(d)))))
FYT_ABSENT_FEATURE_PATTERNS := \
    android.hardware.telephony% \
    android.hardware.camera% \
    android.hardware.location.gps.xml \
    android.hardware.vulkan.% \
    android.hardware.sensor.% \
    android.hardware.nfc% \
    android.hardware.fingerprint.xml \
    android.hardware.biometrics.% \
    android.hardware.consumerir.xml
ifneq ($(filter $(FYT_ABSENT_FEATURE_PATTERNS),$(FYT_COPY_FEATURE_XMLS)),)
$(error fyt: feature XML(s) for absent hardware: $(filter $(FYT_ABSENT_FEATURE_PATTERNS),$(FYT_COPY_FEATURE_XMLS)))
endif
