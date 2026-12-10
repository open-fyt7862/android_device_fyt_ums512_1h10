#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# One lunch target per unit: units/<unit>/lineage_<unit>.mk  ->  lunch lineage_<unit>-ap2a-userdebug
# Android 14 lunch takes <product>-<release>-<variant> (build/make/envsetup.sh). LineageOS 21 has one
# release config, ap2a (vendor/lineage/release/release_config_map.mk, vendor/lineage/vars/aosp_target_release);
# `breakfast <unit>` picks it by itself. The menu lists the full three-part names.

FYT_PRODUCT_MAKEFILES := $(sort $(wildcard $(LOCAL_DIR)/units/*/lineage_*.mk))

PRODUCT_MAKEFILES := $(FYT_PRODUCT_MAKEFILES)

FYT_RELEASE := ap2a
COMMON_LUNCH_CHOICES := \
    $(foreach p,$(notdir $(basename $(FYT_PRODUCT_MAKEFILES))),$(p)-$(FYT_RELEASE)-userdebug $(p)-$(FYT_RELEASE)-user $(p)-$(FYT_RELEASE)-eng)
