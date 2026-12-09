# Load exactly one FYT 6315 unit. Shared device code must not contain model-specific values.
ifndef FYT_UNIT_LOADED
FYT_UNIT_LOADED := true

FYT_DEVICE_PATH := device/fyt/ums512_1h10
-include $(FYT_DEVICE_PATH)/fyt-config.local.mk
include $(FYT_DEVICE_PATH)/fyt-config.mk

FYT_UNIT_DIR := $(FYT_DEVICE_PATH)/units/$(FYT_UNIT)
ifeq ($(wildcard $(FYT_UNIT_DIR)/unit.mk),)
$(error FYT_UNIT '$(FYT_UNIT)' not found; expected $(FYT_UNIT_DIR)/unit.mk)
endif
include $(FYT_UNIT_DIR)/unit.mk

$(foreach v,PRODUCT_BRAND PRODUCT_MODEL PRODUCT_MANUFACTURER PANEL DENSITY AAPT_PREF_CONFIG STOCK_BUILD DTB, \
    $(if $(strip $(FYT_UNIT_$(v))),,$(error $(FYT_UNIT_DIR)/unit.mk does not set FYT_UNIT_$(v))))

FYT_UNIT_VENDOR_DIR := vendor/fyt/ums512_1h10/units/$(FYT_UNIT)
FYT_STOCK_FILES_DIR := $(FYT_UNIT_VENDOR_DIR)/proprietary

endif
