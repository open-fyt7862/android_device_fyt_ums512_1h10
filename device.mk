#
# SPDX-License-Identifier: Apache-2.0
#
# Device configuration for ums512_1h10 (kernel-5.15/specs/android-vendor.md).
# Gate switches are set in lineage_ums512_1h10.mk and validated by fyt-options.mk.
#

# DEVICE_PATH names every include below: a command-line, `make -e` or `override` value would win over
# this := (an environment value does not).
$(if $(filter-out undefined file environment,$(origin DEVICE_PATH)),$(error fyt: DEVICE_PATH has origin '$(origin DEVICE_PATH)'; only the device makefiles may set it))
DEVICE_PATH := device/fyt/ums512_1h10
ifneq ($(DEVICE_PATH),device/fyt/ums512_1h10)
$(error fyt: DEVICE_PATH is '$(DEVICE_PATH)', not device/fyt/ums512_1h10)
endif

include $(DEVICE_PATH)/fyt-options.mk

PRODUCT_AAPT_CONFIG := normal large
PRODUCT_AAPT_PREF_CONFIG := $(FYT_UNIT_AAPT_PREF_CONFIG)

# The unit launched with Android 10 (android-vendor.md §1). The FCM level is target-level="8" in
# manifest.xml, not derived from this value.
PRODUCT_SHIPPING_API_LEVEL := 29

# First-boot safety defaults. Bluetooth stays off while the Marlin3 transport is fail-closed
# (BT-A1); the overlay changes no runtime setting after the user has made a choice.
PRODUCT_PACKAGE_OVERLAYS += $(DEVICE_PATH)/overlay

# Non-A/B with a dynamic `super` (sizes and group in BoardConfig.mk).
PRODUCT_USE_DYNAMIC_PARTITIONS := true

# AOSP/public HALs, project components, and files installed by path.
include $(DEVICE_PATH)/fyt-hals.mk
include $(DEVICE_PATH)/fyt-components.mk
include $(DEVICE_PATH)/fyt-vendor-files.mk

# -----------------------------------------------------------------------------
# Release-variant rules (android-vendor.md §1, SS-F26). The `user` bootargs carry no
# androidboot.selinux= token (fyt-bootimg.mk profile A; V-BI-13).
# -----------------------------------------------------------------------------
ifeq ($(TARGET_BUILD_VARIANT),user)
PRODUCT_SYSTEM_PROPERTIES += \
    ro.adb.secure=1 \
    persist.sys.usb.config=none
endif
