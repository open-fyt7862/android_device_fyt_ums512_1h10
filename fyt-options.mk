#
# SPDX-License-Identifier: Apache-2.0
#
# Product options, tree locations and their fail-closed checks for lineage_ums512_1h10
# (kernel-5.15/specs/android-vendor.md, init-selinux.md, build-and-validation.md §4.5).
#
# Included by device.mk (product config) and BoardConfig.mk (board config); the guard makes the
# second include a no-op. Every gate switch must be set with `:=` in lineage_ums512_1h10.mk,
# never from the environment or the command line, so a build's options are visible in git.
#

ifndef FYT_OPTIONS_MK_INCLUDED
FYT_OPTIONS_MK_INCLUDED := true

# -----------------------------------------------------------------------------
# Tree locations (inside the lineage-22.2 tree; prepared by the Android sync step, never by repo)
# -----------------------------------------------------------------------------
# FYT_SRC_DIR holds copied integration tools (Soong does not follow source symlinks by default):
#   tools/      <- kernel-5.15/tools
#   librehu/    <- kernel-5.15/android/librehu (only after PIN-1)
# Each owned userspace component is copied from its external submodule to a separate Android-tree
# directory. The device tree is copied separately to device/fyt/ums512_1h10.
FYT_DEVICE_PATH := device/fyt/ums512_1h10
include $(FYT_DEVICE_PATH)/fyt-unit.mk
FYT_SRC_DIR := vendor/librehu/fyt6315
FYT_FYTMCUD_DIR := vendor/librehu/fytmcud
FYT_REVERSECAM_DIR := vendor/librehu/reversecam
FYT_AGDSPD_DIR := vendor/librehu/agdspd
FYT_AUDIO_HAL_DIR := vendor/librehu/fyt-audio-hal
FYT_BLUETOOTH_HAL_DIR := vendor/librehu/fyt-bluetooth-hal
FYT_TOOLS_DIR := $(FYT_SRC_DIR)/tools
FYT_LIBREHU_DIR := $(FYT_SRC_DIR)/librehu

# Kernel artefacts staged from ~/k515 (LineageOS "<device>-kernel" convention):
#   Image.reloc                 mkshim.py output (boot-image.md §3)
#   dtb/$(FYT_UNIT_DTB)          the selected unit's only product DTB
#   modules/*.ko                every vendor module (android-vendor.md §3)
#   modules/{m0,m1,m2}.list     gen-modules-rc.py output
#   modules/fyt.modules.rc      gen-modules-rc.py output
FYT_KERNEL_STAGE := device/fyt/ums512_1h10-kernel

# Stock configuration inputs are unit-scoped by fyt-unit.mk and never committed with private bytes.

# -----------------------------------------------------------------------------
# Helpers
# -----------------------------------------------------------------------------
# Each helper is a no-op when expanded without an argument, so tools that expand every variable
# (tools/check-android-device.py) do not trip the $(error) inside it.
#
# $(call fyt-require-bool,VAR): VAR set in a makefile (not env/command line) to true or false.
fyt-require-bool = $(if $(1),$(strip \
  $(if $(filter file override,$(origin $(1))),,\
    $(error fyt: $(1) must be set with := in lineage_ums512_1h10.mk (origin: $(origin $(1))))) \
  $(if $(filter true false,$($(1))),,\
    $(error fyt: $(1) must be true or false, got '$($(1))'))))

# $(call fyt-require-defined,VAR): VAR set in a makefile (may be empty).
fyt-require-defined = $(if $(1),$(strip \
  $(if $(filter file override,$(origin $(1))),,\
    $(error fyt: $(1) must be set with := in lineage_ums512_1h10.mk (origin: $(origin $(1)))))))

# $(call fyt-require-file,PATH,WHY) / $(call fyt-require-dir,PATH,WHY): fail when missing.
fyt-require-file = $(if $(1),$(if $(wildcard $(1)),,$(error fyt: missing file $(1) ($(2)))))
fyt-require-dir = $(if $(1),$(if $(wildcard $(1)/.),,$(error fyt: missing directory $(1) ($(2)))))

# $(call fyt-require-empty,VAR,WHY): a package list that its gate leaves off must be empty.
fyt-require-empty = $(if $(1),$(if $(strip $($(1))),$(error fyt: $(1) must be empty ($(2)))))

# -----------------------------------------------------------------------------
# Build variant (android-vendor.md §1: userdebug for AN-1, user for AN-2 and release)
# -----------------------------------------------------------------------------
ifeq ($(filter user userdebug,$(TARGET_BUILD_VARIANT)),)
$(error fyt: TARGET_BUILD_VARIANT '$(TARGET_BUILD_VARIANT)' is not supported; use user or userdebug (no eng; boot-image.md §5.2 has no eng bootargs profile))
endif

# -----------------------------------------------------------------------------
# Gate switches (all explicit; defaults live in lineage_ums512_1h10.mk)
# -----------------------------------------------------------------------------
FYT_BOOL_OPTIONS := \
    FYT_WITH_FM_RADIO \
    FYT_WITH_LIBREHU_SERVICE \
    FYT_GATE_REVERSECAM_CAPTURE \
    FYT_GATE_REVERSECAM_DISPLAY \
    FYT_GATE_REVERSECAM_EARLY_KMS
FYT_LIST_OPTIONS := \
    FYT_MCU_VARIANT \
    BOARD_BT_PATH_B \
    FYT_MINIGBM_MAPPER \
    FYT_FM_HAL_DIR \
    FYT_FM_PACKAGES

$(foreach v,$(FYT_BOOL_OPTIONS),$(call fyt-require-bool,$(v)))
$(foreach v,$(FYT_LIST_OPTIONS),$(call fyt-require-defined,$(v)))

# PB-1 (android-vendor.md §2.1): stable-C mapper 5.0 if the pinned minigbm provides it, else HIDL 4.0.
ifeq ($(filter stablec hidl4,$(FYT_MINIGBM_MAPPER)),)
$(error fyt: FYT_MINIGBM_MAPPER must be stablec or hidl4, got '$(FYT_MINIGBM_MAPPER)')
endif

# FM-WL1 and Bluetooth path: sepolicy/fyt-variant.mk validates FYT_MCU_VARIANT (default|fmwl1) and
# BOARD_BT_PATH_B and sets FYT_MCU_PACKAGE; sepolicy/sepolicy.mk adds fm-wl1/ policy from the same
# switch. The two daemon modules are mutually exclusive (init-selinux.md §3.3).
$(call fyt-require-file,$(FYT_DEVICE_PATH)/sepolicy/fyt-variant.mk,variant switches)
include $(FYT_DEVICE_PATH)/sepolicy/fyt-variant.mk
FYT_FYTMCUD_PACKAGE := $(FYT_MCU_PACKAGE)
FYT_FYTMCUD_OTHER_PACKAGE := $(filter-out $(FYT_MCU_PACKAGE),fytmcud fytmcud_fmwl1)
ifeq ($(FYT_MCU_VARIANT)$(TARGET_BUILD_VARIANT),defaultuser)
$(error fyt: user build blocked: FYT_MCU_VARIANT := fmwl1 is required for the MCU restart wake-lock floor)
endif

# Release eligibility: reverse camera is mandatory and LibreHU-service owns the car integration.
# These errors intentionally leave userdebug buildable for AN-1 while preventing a user image from
# being mistaken for a car-ready release before the named gates close.
ifeq ($(TARGET_BUILD_VARIANT),user)
ifneq ($(FYT_WITH_LIBREHU_SERVICE),true)
$(error fyt: user build blocked until PIN-1 enables LibreHU-service)
endif
ifneq ($(FYT_GATE_REVERSECAM_CAPTURE),true)
$(error fyt: user build blocked until RV-IOC1/C-2 enable reverse-camera capture)
endif
ifneq ($(FYT_GATE_REVERSECAM_DISPLAY),true)
$(error fyt: user build blocked until RV-SF1/RV-PM1 enable reverse-camera display)
endif
endif

# FM radio (RD-1, init-selinux.md §4.6; radio-hal/INTERFACES.md §7). Off until the 5.15 owner
# accepts RD-1. On: the FM agent's checkout (sepolicy under android/sepolicy/vendor) and its packages
# (the HAL module plus the LibreHU-FM app), and LibreHU-service, which owns the audio-source claim.
FYT_FM_HAL_PACKAGE := android.hardware.broadcastradio-service.tef668x
ifeq ($(FYT_WITH_FM_RADIO),true)
ifeq ($(strip $(FYT_FM_HAL_DIR)),)
$(error fyt: FYT_WITH_FM_RADIO := true needs FYT_FM_HAL_DIR (tef668x-radio-hal checkout))
endif
ifeq ($(filter $(FYT_FM_HAL_PACKAGE),$(FYT_FM_PACKAGES)),)
$(error fyt: FYT_FM_PACKAGES must contain $(FYT_FM_HAL_PACKAGE) (radio-hal/INTERFACES.md §7))
endif
ifeq ($(filter-out $(FYT_FM_HAL_PACKAGE),$(FYT_FM_PACKAGES)),)
$(error fyt: FYT_FM_PACKAGES must also name the LibreHU-FM app module (radio-hal/INTERFACES.md §7))
endif
ifneq ($(FYT_WITH_LIBREHU_SERVICE),true)
$(error fyt: FYT_WITH_FM_RADIO := true needs FYT_WITH_LIBREHU_SERVICE := true (source claims, radio-hal/INTERFACES.md §6))
endif
else
$(call fyt-require-empty,FYT_FM_HAL_DIR,FM radio is off)
$(call fyt-require-empty,FYT_FM_PACKAGES,FM radio is off)
endif

# Reverse-camera adapter ownership lives in the reversecam submodule. The product provides only the
# three boolean gate results; the component fixes module names, overrides and fail-closed errors.
REVERSECAM_GATE_CAPTURE := $(FYT_GATE_REVERSECAM_CAPTURE)
REVERSECAM_GATE_DISPLAY := $(FYT_GATE_REVERSECAM_DISPLAY)
REVERSECAM_GATE_EARLY_KMS := $(FYT_GATE_REVERSECAM_EARLY_KMS)
FYT_REVERSECAM_ADAPTERS_MK := $(FYT_REVERSECAM_DIR)/android/reversecam-adapters.mk
$(call fyt-require-file,$(FYT_REVERSECAM_ADAPTERS_MK),reverse-camera adapter contract)
include $(FYT_REVERSECAM_ADAPTERS_MK)

# LibreHU-service (PIN-1, build-and-validation.md §3): not in the build until the fork commit is
# pinned. Its product makefile comes from kernel-5.15/android/librehu/.
FYT_LIBREHU_APP_MODULE := LibreHuService
FYT_LIBREHU_PRODUCT_MK := $(FYT_LIBREHU_DIR)/librehu.mk

endif # FYT_OPTIONS_MK_INCLUDED
