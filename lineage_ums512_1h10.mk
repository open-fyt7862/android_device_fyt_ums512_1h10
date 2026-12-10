#
# SPDX-License-Identifier: Apache-2.0
#
# LineageOS 22.2 (Android 15) product for the FYT 6315 / UIS7862 head unit on Linux 5.15
# (kernel-5.15/specs/android-vendor.md §1).
#

# -----------------------------------------------------------------------------
# Gate switches. The only place they are set: fyt-options.mk refuses env/command-line values and
# invalid combinations; fyt-config.local.mk can name only the unit (fyt-unit.mk parses it, never
# includes it); a candidate/release commit refuses any value that differs from fyt-build.mk's record.
# Switch a gate on only after it has passed on the pinned tree.
# -----------------------------------------------------------------------------
# FM-WL1 (read by sepolicy/fyt-variant.mk): `default` installs the bench-only fytmcud; `fmwl1`
# installs fytmcud_fmwl1 (restart wake-lock bridge) plus sepolicy/fm-wl1/. Exactly one is installed.
FYT_MCU_VARIANT := default

# Bluetooth path (read by sepolicy/fyt-variant.mk): empty = path A. `true` = path B, only after the
# bluetooth.md §6 entry rule; fyt-vendor-files.mk refuses it until UE-1 fixes where its ueventd rule goes.
BOARD_BT_PATH_B :=

# RD-1: FM radio (tef668x HAL + LibreHU-FM). Off: no FM package, policy or VINTF entry in the build.
FYT_WITH_FM_RADIO := false
FYT_FM_HAL_DIR :=
FYT_FM_PACKAGES :=

# PIN-1: LibreHU-service fork (org.librehu.service).
FYT_WITH_LIBREHU_SERVICE := false

# Reverse camera device adapters (all fail-closed in the shipped HAL/reverseview until set).
FYT_GATE_REVERSECAM_CAPTURE := false
FYT_GATE_REVERSECAM_DISPLAY := false
FYT_GATE_REVERSECAM_EARLY_KMS := false

# PB-1: minigbm mapper form (stablec = stable-C mapper 5.0, hidl4 = HIDL mapper 4.0).
FYT_MINIGBM_MAPPER := stablec

# PB-1: Mesa source. `aosp` = lineage-22.2's own external/mesa3d (fallback; no Panfrost GLES).
# `panfrost` = the manifests/experiments/pb1-mesa-panfrost.xml experiment. See fyt-options.mk.
FYT_PB1_MESA := aosp

# SE-2: CarPlay app (org.librehu.carplay) and its xcertplay_app policy. Refused until SE-2.
FYT_WITH_XCERTPLAY := false

# -----------------------------------------------------------------------------
# Product inheritance
# -----------------------------------------------------------------------------
# 64-bit primary with the 32-bit zygote (zygote64_32): keeps 32-bit apps (android-vendor.md §1).
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)

# No telephony: the LTE modem is not supported, so no phone/radio stack (android-vendor.md §2.3).
$(call inherit-product, vendor/lineage/config/common_full_tablet_wifionly.mk)

$(call inherit-product, device/fyt/ums512_1h10/device.mk)

# -----------------------------------------------------------------------------
# Identity (must come after all inheritance)
# -----------------------------------------------------------------------------
include device/fyt/ums512_1h10/fyt-unit.mk
PRODUCT_NAME := lineage_ums512_1h10
PRODUCT_DEVICE := ums512_1h10
PRODUCT_BRAND := $(FYT_UNIT_PRODUCT_BRAND)
PRODUCT_MODEL := $(FYT_UNIT_PRODUCT_MODEL)
PRODUCT_MANUFACTURER := $(FYT_UNIT_PRODUCT_MANUFACTURER)
