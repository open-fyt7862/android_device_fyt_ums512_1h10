#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),ums512_1h10)

include $(LOCAL_PATH)/fyt-unit.mk

# -----------------------------------------------------------------------------
# elable: FYT logical partition inside super (group_unisoc, 52436992 B; OPL, LPD). Android 10 and 14 have no
# build knob for an extra logical partition in a non-A/B super OTA, so the stock image travels as a "radio" file:
# add-radio-file copies it to $(PRODUCT_OUT)/elable.img and into target-files RADIO/elable.img, where
# releasetools.py picks it up and writes it to super like the stock OTA does.
# -----------------------------------------------------------------------------
# The image is in the vendor repo; add-radio-file takes a path relative to LOCAL_PATH.
$(call add-radio-file,../../../../$(FYT_PREBUILT_PATH)/elable.img)

# /system symlinks (fyt_system_symlinks) and FytSettingsLabelOverlay are Soong modules in Android.bp.

# -----------------------------------------------------------------------------
# LibreHU launcher ('main' edition, AGPL-3.0, https://github.com/LibreHU/LibreHU-Launcher-App), as the
# home app. Kept with LibreHU's own signature (PRESIGNED): its dex and .so files are stored and
# page-aligned (extractNativeLibs=false), so the build leaves the bytes alone. Not preopted, so the
# APK stays exactly as released. LineageOS's Trebuchet stays installed and provides Recents. Fetched by prebuilt/fetch-librehu.sh; privileged permissions in
# configs/privapp-permissions-librehu.xml.
# -----------------------------------------------------------------------------

ifeq ($(FYT_LAUNCHER),librehu)
include $(CLEAR_VARS)
LOCAL_MODULE := LibreHULauncher
LOCAL_MODULE_CLASS := APPS
LOCAL_MODULE_SUFFIX := $(COMMON_ANDROID_PACKAGE_SUFFIX)
LOCAL_SRC_FILES := ../prebuilt/librehu/LibreHU-Launcher.apk
LOCAL_CERTIFICATE := PRESIGNED
LOCAL_PRIVILEGED_MODULE := true
LOCAL_DEX_PREOPT := false
include $(BUILD_PREBUILT)
endif

# -----------------------------------------------------------------------------
# FytRemovedApps: installs nothing; LOCAL_OVERRIDES_PACKAGES drops the listed LineageOS apps from the
# image (FYT_REMOVE_LINEAGE_APPS in fyt-config.mk).
# -----------------------------------------------------------------------------
include $(CLEAR_VARS)
LOCAL_MODULE := FytRemovedApps
LOCAL_MODULE_CLASS := APPS
LOCAL_MODULE_TAGS := optional
LOCAL_OVERRIDES_PACKAGES := $(FYT_REMOVE_LINEAGE_APPS)
LOCAL_UNINSTALLABLE_MODULE := true
LOCAL_CERTIFICATE := PRESIGNED
LOCAL_SRC_FILES := /dev/null
include $(BUILD_PREBUILT)

endif
