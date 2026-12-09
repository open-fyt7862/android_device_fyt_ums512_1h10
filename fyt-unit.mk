#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Reads the build options and the selected unit once. Included by BoardConfig.mk, device.mk, Android.mk
# and lineage_ums512_1h10.mk; safe to include more than once.

ifndef FYT_UNIT_LOADED
FYT_UNIT_LOADED := true

FYT_DEVICE_PATH := device/fyt/ums512_1h10
-include $(FYT_DEVICE_PATH)/fyt-config.local.mk
include $(FYT_DEVICE_PATH)/fyt-config.mk

FYT_UNIT_DIR := $(FYT_DEVICE_PATH)/units/$(FYT_UNIT)
ifeq ($(wildcard $(FYT_UNIT_DIR)/unit.mk),)
$(error FYT_UNIT '$(FYT_UNIT)' not found. Units: $(notdir $(patsubst %/unit.mk,%,$(wildcard $(FYT_DEVICE_PATH)/units/*/unit.mk))))
endif
include $(FYT_UNIT_DIR)/unit.mk

# The unit's stock binaries (vendor repo).
FYT_UNIT_VENDOR_DIR := vendor/fyt/ums512_1h10/units/$(FYT_UNIT)
FYT_PREBUILT_PATH := $(FYT_UNIT_VENDOR_DIR)/prebuilt

# Every unit must set these.
$(foreach v,STOCK_BUILD FIRMWARE FIRMWARE_SHA256 PANEL DENSITY AAPT_PREF_CONFIG SUPER_SIZE ELABLE_SIZE BOOT_SIZE RECOVERY_SIZE CACHE_SIZE \
    DTBO_SIZE PRODUCT_BRAND PRODUCT_MODEL PRODUCT_MANUFACTURER, \
    $(if $(FYT_UNIT_$(v)),,$(error $(FYT_UNIT_DIR)/unit.mk does not set FYT_UNIT_$(v))))
$(foreach f,system.prop goodix-ts.kl apps-disabled.txt proprietary-files.txt, \
    $(if $(wildcard $(FYT_UNIT_DIR)/$(f)),,$(error $(FYT_UNIT_DIR)/$(f) is missing)))

# com.syu.ms picks its MCU protocol and baud rate from ro.fyt.mcu_type; patch P0 no longer hard-codes it.
ifeq ($(shell grep -E '^ro\.fyt\.mcu_type=[0-9]+$$' $(FYT_UNIT_DIR)/system.prop),)
$(error $(FYT_UNIT_DIR)/system.prop must set ro.fyt.mcu_type=<n> (getprop ro.fyt.mcu_type on the stock unit))
endif
endif
