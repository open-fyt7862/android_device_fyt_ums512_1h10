#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Product configuration for FYT 6315 board ums512_1h10. Unit-specific values come from units/<unit>/.
# Evidence keys: see BoardConfig.mk header.
#

LOCAL_PATH := device/fyt/ums512_1h10/common

# Launched with Android 10 (vendor build.prop ro.product.first_api_level=29).
PRODUCT_SHIPPING_API_LEVEL := 29

# The stock vendor is VNDK 29 (ro.vndk.version=29). LineageOS 21 (ap2a) no longer builds a "current" VNDK
# (RELEASE_DEPRECATE_VNDK=True), so ship the v29 snapshot as an APEX: media_system_ext.mk installs
# vndk_apex_snapshot_package, which requires com.android.vndk.v<N> for each N listed here
# (build/make/target/product/gsi/Android.mk). The APEX module is packages/modules/vndk/apex
# com.android.vndk.v29 (system_ext_specific), built from prebuilts/vndk/v29 (in the LineageOS 21 manifest).
PRODUCT_EXTRA_VNDK_VERSIONS := 29

# Dynamic partitions, non-A/B, no retrofit (R07, LPD).
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# Build options and the unit selected by the lunch target (units/<unit>/BoardConfig.mk).
include $(LOCAL_PATH)/fyt-unit.mk

# Display: the unit's panel and density (units/<unit>/BoardConfig.mk; the density itself is in the stock vendor build.prop).
PRODUCT_AAPT_CONFIG := normal large
PRODUCT_AAPT_PREF_CONFIG := $(FYT_UNIT_AAPT_PREF_CONFIG)

# Overlays (minimal; FYT's own framework-res values are not ported yet). Static overlays as on 17.1:
# neither this tree nor vendor/lineage 21 sets PRODUCT_ENFORCE_RRO_TARGETS, so the values are compiled
# into framework-res.apk / SettingsProvider.apk (tools/build-host/postbuild-check.sh reads them there).
# PRODUCT_PACKAGE_OVERLAYS, not DEVICE_: LineageOS 21 adds its own overlay with PRODUCT_PACKAGE_OVERLAYS,
# which outranks every DEVICE_PACKAGE_OVERLAYS entry (first LineageOS 21 build: its
# config_enableAutoPowerModes=true won over ours, turning Doze back on). This file is inherited before
# vendor/lineage's config in the lunch file, so our entry comes first and wins.
PRODUCT_PACKAGE_OVERLAYS += $(LOCAL_PATH)/overlay


# Optional ADB key baked in (userdebug builds only): put your ~/.android/adbkey.pub in prebuilt/adb_keys
# (git-ignored, one public key per line) so ADB works right after a /data wipe without tapping "Allow".
ifneq ($(wildcard $(FYT_DEVICE_PATH)/prebuilt/adb_keys),)
PRODUCT_ADB_KEYS := $(FYT_DEVICE_PATH)/prebuilt/adb_keys
endif

# -----------------------------------------------------------------------------
# fstab
# First-stage: init reads /fstab.$(ro.hardware) from the boot ramdisk, exactly where stock keeps it
# (the stock boot ramdisk's fstab.ums512_1h10). Second stage uses the STOCK
# /vendor/etc/fstab.ums512_1h10 via vendor init.common.rc:64 "mount_all /vendor/etc/fstab.${ro.hardware}";
# vendor is prebuilt, so that file is not installed from here.
# -----------------------------------------------------------------------------
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/rootdir/etc/fstab.ums512_1h10:$(TARGET_COPY_OUT_RAMDISK)/fstab.ums512_1h10

# -----------------------------------------------------------------------------
# init: only what stock SYSTEM-side init did and our system must reproduce (/oem layout).
# All FYT services live in the kept vendor (init.syu.rc, lsec.carplay.rc, init.mapgoo.rc; R09).
# -----------------------------------------------------------------------------
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/init/init.fyt.rc:$(TARGET_COPY_OUT_SYSTEM)/etc/init/init.fyt.rc

# -----------------------------------------------------------------------------
# Build 3 (2026-12-09 findings on the unit)
# -----------------------------------------------------------------------------
# First-boot setup: FYT apps to turn off, LibreHU launcher as HOME, battery icon hidden.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/rootdir/bin/fyt_firstboot.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_firstboot.sh

# Build 5: wired CarPlay needs IPv6 policy rules for usb0.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/rootdir/bin/fyt_usb0_route.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_usb0_route.sh

# Home Wi-Fi seed (bring-up). prebuilt/wifi/WifiConfigStore.xml is git-ignored (it holds the network
# password); config.fs makes it 0600 root on the system image so apps can't read it.
ifneq ($(wildcard $(FYT_DEVICE_PATH)/prebuilt/wifi/WifiConfigStore.xml),)
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/rootdir/bin/fyt_wifi_seed.sh:$(TARGET_COPY_OUT_SYSTEM)/bin/fyt_wifi_seed.sh \
    $(FYT_DEVICE_PATH)/prebuilt/wifi/WifiConfigStore.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/fyt/WifiConfigStore.xml
endif

# Hard-wired unit: car apps and the launcher out of Doze / app standby.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/fyt-power-whitelist.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/sysconfig/fyt-power-whitelist.xml

# -----------------------------------------------------------------------------
# App selection (fyt-config.mk)
# -----------------------------------------------------------------------------
# Home app. FYT_LAUNCHER=librehu: the LibreHU launcher ('main' edition), fetched by prebuilt/fetch-librehu.sh
# (pinned sha256 and certificate, git-ignored), privileged permissions allowlisted.
ifeq ($(FYT_LAUNCHER),librehu)
ifeq ($(wildcard $(FYT_DEVICE_PATH)/prebuilt/librehu/LibreHU-Launcher.apk),)
$(error FYT_LAUNCHER=librehu but prebuilt/librehu/LibreHU-Launcher.apk is missing: run prebuilt/fetch-librehu.sh)
endif
PRODUCT_PACKAGES += \
    LibreHULauncher
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/configs/privapp-permissions-librehu.xml:$(TARGET_COPY_OUT_SYSTEM)/etc/permissions/privapp-permissions-librehu.xml
else ifneq ($(FYT_LAUNCHER),trebuchet)
$(error FYT_LAUNCHER must be trebuchet or librehu, not '$(FYT_LAUNCHER)')
endif

# LineageOS apps left out: an empty module that overrides them (Android.mk, FytRemovedApps).
ifneq ($(strip $(FYT_REMOVE_LINEAGE_APPS)),)
PRODUCT_PACKAGES += \
    FytRemovedApps
endif

# Shared FYT defaults and unit-specific additions stay separate so a Bluetooth type, launcher or optional
# service choice from one unit cannot leak into another unit's image.
PRODUCT_COPY_FILES += \
    $(LOCAL_PATH)/fyt-apps-disabled.txt:$(TARGET_COPY_OUT_SYSTEM)/etc/fyt/apps-disabled-common.txt \
    $(FYT_DISABLED_APPS_FILE):$(TARGET_COPY_OUT_SYSTEM)/etc/fyt/apps-disabled-unit.txt

# "FYT Settings" label for com.syu.settings (overlay/fyt-settings-label/).
ifeq ($(FYT_RENAME_FYT_SETTINGS),true)
PRODUCT_PACKAGES += \
    FytSettingsLabelOverlay
endif

# -----------------------------------------------------------------------------
# Packages
# -----------------------------------------------------------------------------
# AOSP libraries the carried FYT blobs need that LineageOS does not install into /system by default.
# DT_NEEDED closure of proprietary-files.txt against stock (the stock ELF dependency list): everything else
# (libaudioclient, libmedia, libbinder, libgui, libhidlbase, libfmq, libcamera_client, libmediandk,
# libcamera2ndk, libhardware_legacy, libstdc++ ...) was part of a normal 17.1 system. On 14 some of these
# are no longer installed into /system/lib (e.g. libmedia, libcamera_client); see README "LineageOS 21
# port status" for the re-check that has to run on the first 14 system image.
#   libtinyalsa (32-bit): NEEDED by /system/bin/blink (FYT BT stack, R09).
PRODUCT_PACKAGES += \
    libtinyalsa \
    tinymix \
    tinyplay

# libusb + libmdnssd-client (NEEDED by carlink libcps_7862 / libcarplay_plugin_*, R09 point (a)):
# - libmdnssd-client: AOSP has none (external/mdnsresponder builds libmdnssd), so the pinned STOCK copy
#   is carried from proprietary-files.txt.
# - libusb: the first build showed AOSP's external/libusb module ("libusb") overrides the stock copy at
#   the same install path, so AOSP's is used (added to PRODUCT_PACKAGES at the end of this file) and the
#   stock lines in proprietary-files.txt are commented out. Both are libusb 1.0.

# /system symlinks that stock had (proprietary-files.txt header; R09).
PRODUCT_PACKAGES += \
    fyt_system_symlinks

# -----------------------------------------------------------------------------
# Android 14 on the stock 4.14 kernel and Android 10 vendor
# -----------------------------------------------------------------------------
# nativecamera (reverse camera) has DT_NEEDED libhidltransport.so and libhwbinder.so. Android 14 still
# builds both as empty compatibility libraries (symbols live in libhidlbase) but doesn't install them.
PRODUCT_PACKAGES += \
    libhidltransport \
    libhwbinder

# nativecamera also needs libgui calls that Android 14 removed or changed (Android 10 SurfaceComposerClient
# and Transaction layouts). The shim is preloaded by the fyt_nativecamera service in init.fyt.rc
# (common/shims/nativecamera/README.md).
PRODUCT_PACKAGES += \
    libnativecamera_shim

# blink (BT phone/A2DP, 32-bit) was built against the Android 10 AudioTrack/AudioRecord/MediaPlayer ABI.
# extract-files.sh points its DT_NEEDED libaudioclient.so at this shim (common/shims/libblink_audio).
PRODUCT_PACKAGES += \
    libblink_audio

# The stock kernel has no userfaultfd. Without this the boot image is compiled for the userfaultfd GC
# and ART recompiles the boot classpath on every boot.
PRODUCT_ENABLE_UFFD_GC := false

# FYT's /oem apps target SDK 17 and com.syu.ms is 32-bit only: Android 14 shows a warning dialog for each
# on launch. Platform apps on a head unit, so turn both dialogs off.
PRODUCT_SYSTEM_PROPERTIES += \
    debug.wm.disable_deprecated_target_sdk_dialog=1 \
    debug.wm.disable_deprecated_abi_dialog=1

# -----------------------------------------------------------------------------
# Proprietary FYT system files (extract-files.sh -> vendor/fyt/ums512_1h10)
# -----------------------------------------------------------------------------

# AOSP libusb replaces FYT's copy (same path, AOSP module wins). Needed by carlink's libcps_7862 /
# libcarplay_plugin_* (docs:fyt-software/firmware-inventory.md).
PRODUCT_PACKAGES += \
    libusb

# libopus: NEEDED by carlink's libcarplay_plugin_8581 / libcarplay_plugin_r14g / libcarplayplugin_r14g
# (strings in /oem/app/190000000_com.syu.carlink/lib/arm64). 17.1 may not install it into
# /system/lib64 on its own (review 2026-12-08 init-sepolicy M5); listing it is a no-op if it does.
PRODUCT_PACKAGES += \
    libopus

# Shims for FYT Android 10 binaries (common/shims/*/README.md, review R3).
# libaaudio_l: /system/lib64 stand-in for carlink's Android 10 libaaudio_l.so (CarPlay audio, A3);
#   init.fyt.rc keeps carlink's own copy off CarplayService's LD_LIBRARY_PATH.
# libfyt_libbase_shim: MappedFile::FromFd(int, ...) for libls_power_manager_native (A4). Built but not
#   attached: nothing on LineageOS 21 loads that library (see extract-files.sh).
PRODUCT_PACKAGES += \
    libaaudio_l \
    libfyt_libbase_shim
