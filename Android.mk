#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),ums512_1h10)

# -----------------------------------------------------------------------------
# elable: FYT logical partition inside super (group_unisoc, 52436992 B; OPL, LPD). Android 10 has no
# build knob for an extra logical partition, so the stock image travels as a "radio" file:
# add-radio-file copies it to $(PRODUCT_OUT)/elable.img and into target-files RADIO/elable.img, where
# releasetools.py picks it up and writes it to super like the stock OTA does.
# -----------------------------------------------------------------------------
# The image is in the vendor repo; add-radio-file takes a path relative to LOCAL_PATH.
$(call add-radio-file,../../../vendor/fyt/ums512_1h10/prebuilt/elable.img)

# -----------------------------------------------------------------------------
# /system symlinks present in stock system.img (device/fyt/ums512_1h10/proprietary-files.txt header;
# docs:fyt-software/firmware-inventory.md). On system-as-root, /system/<x> is $(TARGET_OUT)/<x>.
#   /system/socko, /system/odmko -> module mount points (ro.vendor.ko.mount.point=/mnt/vendor)
#   /system/blink_config.ini, blink_ring.mp3, config.ini -> /oem/... (FYT blink BT stack config)
#   /system/etc/ec.conf -> /oem/app/ec.conf (EasyConnection)
# -----------------------------------------------------------------------------
# Each link is a real target under $(TARGET_OUT) listed in ALL_DEFAULT_INSTALLED_MODULES, so the
# system image depends on it (a LOCAL_POST_INSTALL_CMD on a phony module has no such ordering).
# Format: <link target>:<path below $(TARGET_OUT)>
FYT_SYSTEM_SYMLINKS := \
    /mnt/vendor/socko:socko \
    /mnt/vendor/odmko:odmko \
    /oem/blink_config.ini:blink_config.ini \
    /oem/blink_ring.mp3:blink_ring.mp3 \
    /oem/config.ini:config.ini \
    /oem/app/ec.conf:etc/ec.conf

FYT_SYSTEM_SYMLINK_FILES :=
define fyt-system-symlink
$(TARGET_OUT)/$(2):
	@mkdir -p $$(dir $$@)
	@rm -rf $$@
	$$(hide) ln -sf $(1) $$@
FYT_SYSTEM_SYMLINK_FILES += $(TARGET_OUT)/$(2)
endef
$(foreach s,$(FYT_SYSTEM_SYMLINKS),\
    $(eval $(call fyt-system-symlink,$(call word-colon,1,$(s)),$(call word-colon,2,$(s)))))
ALL_DEFAULT_INSTALLED_MODULES += $(FYT_SYSTEM_SYMLINK_FILES)

include $(CLEAR_VARS)
LOCAL_MODULE := fyt_system_symlinks
LOCAL_MODULE_TAGS := optional
LOCAL_ADDITIONAL_DEPENDENCIES := $(FYT_SYSTEM_SYMLINK_FILES)
include $(BUILD_PHONY_PACKAGE)

# -----------------------------------------------------------------------------
# LibreHU launcher ('main' edition, AGPL-3.0, https://github.com/LibreHU/LibreHU-Launcher-App), as the
# home app. Kept with LibreHU's own signature (PRESIGNED): its dex and .so files are stored and
# page-aligned (extractNativeLibs=false), so the build leaves the bytes alone. Not preopted, so the
# APK stays exactly as released. Replaces LineageOS's Trebuchet (FYT's /oem Launcher3 still provides
# Recents). Fetched by prebuilt/fetch-librehu.sh; privileged permissions in
# configs/privapp-permissions-librehu.xml.
# -----------------------------------------------------------------------------
-include $(LOCAL_PATH)/fyt-config.local.mk
include $(LOCAL_PATH)/fyt-config.mk

ifeq ($(FYT_LAUNCHER),librehu)
include $(CLEAR_VARS)
LOCAL_MODULE := LibreHULauncher
LOCAL_MODULE_CLASS := APPS
LOCAL_MODULE_SUFFIX := $(COMMON_ANDROID_PACKAGE_SUFFIX)
LOCAL_SRC_FILES := prebuilt/librehu/LibreHU-Launcher.apk
LOCAL_CERTIFICATE := PRESIGNED
LOCAL_PRIVILEGED_MODULE := true
LOCAL_DEX_PREOPT := false
LOCAL_OVERRIDES_PACKAGES := TrebuchetQuickStep
include $(BUILD_PREBUILT)
endif

# -----------------------------------------------------------------------------
# FytRemovedApps: installs nothing; LOCAL_OVERRIDES_PACKAGES drops the listed LineageOS apps from the
# image (FYT_REMOVE_LINEAGE_APPS in fyt-config.mk). Trebuchet is always dropped: FYT ships its own
# com.android.launcher3 on /oem, which is scanned first, so Trebuchet (same package) never installs anyway.
# -----------------------------------------------------------------------------
include $(CLEAR_VARS)
LOCAL_MODULE := FytRemovedApps
LOCAL_MODULE_CLASS := APPS
LOCAL_MODULE_TAGS := optional
LOCAL_OVERRIDES_PACKAGES := $(FYT_REMOVE_LINEAGE_APPS) TrebuchetQuickStep
LOCAL_UNINSTALLABLE_MODULE := true
LOCAL_CERTIFICATE := PRESIGNED
LOCAL_SRC_FILES := /dev/null
include $(BUILD_PREBUILT)

# -----------------------------------------------------------------------------
# FytSettingsLabelOverlay: static resource overlay on FYT's settings app (com.syu.settings) so the launcher
# shows "FYT Settings" next to LineageOS's "Settings". Installed in /product/overlay (vendor is prebuilt).
# -----------------------------------------------------------------------------
ifeq ($(FYT_RENAME_FYT_SETTINGS),true)
include $(CLEAR_VARS)
LOCAL_PACKAGE_NAME := FytSettingsLabelOverlay
LOCAL_MANIFEST_FILE := overlay-rro/fyt-settings-label/AndroidManifest.xml
LOCAL_RESOURCE_DIR := $(LOCAL_PATH)/overlay-rro/fyt-settings-label/res
LOCAL_SDK_VERSION := current
LOCAL_PRODUCT_MODULE := true
include $(BUILD_RRO_PACKAGE)
endif

endif
