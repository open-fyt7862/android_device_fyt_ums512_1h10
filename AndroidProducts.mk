#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# One lunch target per unit: units/<unit>/lineage_<unit>.mk  ->  lunch lineage_<unit>-userdebug

FYT_PRODUCT_MAKEFILES := $(sort $(wildcard $(LOCAL_DIR)/units/*/lineage_*.mk))

PRODUCT_MAKEFILES := $(FYT_PRODUCT_MAKEFILES)

COMMON_LUNCH_CHOICES := \
    $(foreach p,$(notdir $(basename $(FYT_PRODUCT_MAKEFILES))),$(p)-userdebug $(p)-user $(p)-eng)
