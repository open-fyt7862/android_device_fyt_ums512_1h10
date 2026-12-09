#
# SPDX-License-Identifier: Apache-2.0
#
# Built with `breakfast ums512_1h10 userdebug|user` (build-and-validation.md §4.5), which lunches
# lineage_ums512_1h10-<release>-<variant> with the release from vendor/lineage
# vars/aosp_target_release (bp1a on lineage-22.2). No eng: fyt-options.mk refuses it.
#

PRODUCT_MAKEFILES := \
    $(LOCAL_DIR)/lineage_ums512_1h10.mk

COMMON_LUNCH_CHOICES := \
    lineage_ums512_1h10-bp1a-userdebug \
    lineage_ums512_1h10-bp1a-user
