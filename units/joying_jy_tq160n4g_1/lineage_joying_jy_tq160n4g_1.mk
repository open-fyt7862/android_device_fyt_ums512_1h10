#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#

# 64-bit primary + 32-bit secondary zygote (ro.zygote=zygote64_32).
# com.syu.ms and most com.syu.* apps run in the 32-bit zygote
# (docs:fyt-software/car-stack-runtime.md "App processes started at boot"; docs:fyt-software/firmware-inventory.md).
# Do NOT switch to core_64_bit_only.mk.
$(call inherit-product, $(SRC_TARGET_DIR)/product/core_64_bit.mk)
$(call inherit-product, $(SRC_TARGET_DIR)/product/full_base.mk)

# Shared FYT 6315 product config, then this unit's files.
$(call inherit-product, device/fyt/ums512_1h10/common/common.mk)
$(call inherit-product, device/fyt/ums512_1h10/units/joying_jy_tq160n4g_1/device.mk)

# LineageOS: no telephony stack (the LTE modem is not a Stage 2 goal), tablet-style UI.
$(call inherit-product, vendor/lineage/config/common_full_tablet_wifionly.mk)

PRODUCT_NAME := lineage_joying_jy_tq160n4g_1
# ro.product.device must stay ums512_1h10: the stock updater and our OTA both assert it
# (stock updater-script line 1; docs:boot-and-flashing/official-firmware.md).
PRODUCT_DEVICE := ums512_1h10
# Brand/model/manufacturer mirror the stock unit (BoardConfig.mk) (the stock unit's getprop,
# ro.product.{brand,model,manufacturer}). FYT apps are not known to check them, but matching stock
# removes one variable from the first boot.
include device/fyt/ums512_1h10/common/fyt-unit.mk
PRODUCT_BRAND := $(FYT_UNIT_PRODUCT_BRAND)
PRODUCT_MODEL := $(FYT_UNIT_PRODUCT_MODEL)
PRODUCT_MANUFACTURER := $(FYT_UNIT_PRODUCT_MANUFACTURER)

PRODUCT_GMS_CLIENTID_BASE := android-sprd

# Stock had PRODUCT_CHARACTERISTICS=default (product/build.prop ro.build.characteristics=default).
PRODUCT_CHARACTERISTICS := default
