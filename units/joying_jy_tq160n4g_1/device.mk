#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Product files specific to the Joying JY-TQ160N4G-1. Inherited by lineage_joying_jy_tq160n4g_1.mk after
# common/common.mk. FYT_UNIT_DIR and FYT_UNIT_VENDOR_DIR come from common/fyt-unit.mk.

# Side touch keys (goodix-ts 250/251) as AOSP HOME/BACK until P3/P5a.
PRODUCT_COPY_FILES += \
    $(FYT_UNIT_DIR)/goodix-ts.kl:$(TARGET_COPY_OUT_SYSTEM)/usr/keylayout/goodix-ts.kl

# This unit's FYT blobs (vendor repo, units/joying_jy_tq160n4g_1/).
$(call inherit-product, $(FYT_UNIT_VENDOR_DIR)/ums512_1h10-vendor.mk)
