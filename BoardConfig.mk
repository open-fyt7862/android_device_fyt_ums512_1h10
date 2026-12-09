#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Every FYT 6315 unit keeps the codename ums512_1h10 (FYT recovery only installs packages for
# pre-device=ums512_1h10), so the build finds only this BoardConfig.mk. It loads the unit selected by the
# lunch target (units/<unit>/BoardConfig.mk, via common/fyt-unit.mk), then the shared board config.

DEVICE_PATH := device/fyt/ums512_1h10

include $(DEVICE_PATH)/common/fyt-unit.mk
include $(DEVICE_PATH)/common/BoardConfigCommon.mk
