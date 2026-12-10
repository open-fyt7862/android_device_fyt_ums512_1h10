# Policy directory aggregation (init-selinux.md §4.1). Included once by BoardConfig.mk in place of
# the three *_SEPOLICY_DIRS lines of android-vendor.md §1. BoardConfig.mk adds only the FM fragment.
#
# Inputs:
#   DEVICE_PATH         device/fyt/ums512_1h10 (set by BoardConfig.mk)
#   FYT_{FYTMCUD,REVERSECAM,AGDSPD,AUDIO_HAL,BLUETOOTH_HAL}_DIR
#                       Android-tree copies of the corresponding external submodules.
#                       None has a default: a wrong guess would silently drop component policy.
#   FYT_MCU_VARIANT, BOARD_BT_PATH_B   see fyt-variant.mk
#
# Not aggregated, by contract: the FM agent's fragment (only after RD-1, init-selinux.md §4.6), the
# early-KMS fallback policy (not built). The FM agent directory is added separately after RD-1.

ifneq ($(DEVICE_PATH),device/fyt/ums512_1h10)
  $(error sepolicy.mk: DEVICE_PATH is '$(DEVICE_PATH)', not device/fyt/ums512_1h10)
endif
ifndef FYT_FYTMCUD_DIR
  $(error sepolicy.mk: FYT_FYTMCUD_DIR is not set (copy of external/fytmcud in the Android tree))
endif
ifndef FYT_REVERSECAM_DIR
  $(error sepolicy.mk: FYT_REVERSECAM_DIR is not set)
endif
ifndef FYT_AGDSPD_DIR
  $(error sepolicy.mk: FYT_AGDSPD_DIR is not set)
endif
ifndef FYT_AUDIO_HAL_DIR
  $(error sepolicy.mk: FYT_AUDIO_HAL_DIR is not set)
endif
ifndef FYT_BLUETOOTH_HAL_DIR
  $(error sepolicy.mk: FYT_BLUETOOTH_HAL_DIR is not set)
endif
# FYT_HAVE_SHELL (below) comes from fyt-helpers.mk; without it the placeholder scan would be skipped.
ifndef FYT_HELPERS_MK_INCLUDED
  $(error sepolicy.mk: include fyt-options.mk (and with it fyt-helpers.mk) first)
endif

include $(DEVICE_PATH)/sepolicy/fyt-variant.mk

# ---- Generated placeholders ----------------------------------------------------------------------
# Unknown partition numbers and sysfs paths are written as @GEN:<gate>:<key>@ and filled from gate
# records. Any left in an installed or policy input stops every build variant; there is no override.
# FYT_GEN_SCAN_CMD (fyt-options.mk) runs tools/check-inputs.py placeholders over FYT_GEN_SCAN_ROOTS:
# this repository except tools/, tests/ and the other units, the selected unit, the whole kernel stage
# and every component checkout in the build except its tests/, following symlinks. Android.mk runs it
# again before any file this device or its kernel stage installs. It exits 0 (none), 1 (placeholders found) or 2 (missing or unreadable input). Only 0
# passes: a scan that could not read its inputs proves nothing. The exit status is the last word.
# Host evaluators without $(shell) skip this; check-android-device.py scans installed inputs itself.
ifndef FYT_GEN_SCAN_CMD
  $(error sepolicy.mk: FYT_GEN_SCAN_CMD is not set (fyt-options.mk))
endif
ifeq ($(FYT_HAVE_SHELL),ok)
FYT_GEN_SCAN := $(shell $(FYT_GEN_SCAN_CMD) 2>&1; echo "FYT_GEN_SCAN_STATUS=$$?")
FYT_GEN_SCAN_STATUS := $(lastword $(FYT_GEN_SCAN))
FYT_GEN_PLACEHOLDER_FILES := $(filter-out FYT_GEN_SCAN_STATUS=%,$(FYT_GEN_SCAN))
# A command-line FYT_GEN_SCAN_STATUS=FYT_GEN_SCAN_STATUS=0 would otherwise stand in for the scan.
$(foreach v,FYT_GEN_SCAN FYT_GEN_SCAN_STATUS FYT_GEN_PLACEHOLDER_FILES,\
  $(call fyt-require-origin,$(v),file,set only by sepolicy.mk from the scan))
ifeq ($(FYT_GEN_SCAN_STATUS),FYT_GEN_SCAN_STATUS=1)
  $(error sepolicy.mk: unresolved @GEN placeholders in: $(FYT_GEN_PLACEHOLDER_FILES) (see sepolicy/README.md §5))
endif
ifneq ($(FYT_GEN_SCAN_STATUS),FYT_GEN_SCAN_STATUS=0)
  $(error sepolicy.mk: @GEN placeholder scan failed ($(FYT_GEN_SCAN_STATUS)): $(FYT_GEN_PLACEHOLDER_FILES))
endif
endif

# ---- Device policy -------------------------------------------------------------------------------
SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS  += $(DEVICE_PATH)/sepolicy/system_ext/public
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/system_ext/private
BOARD_VENDOR_SEPOLICY_DIRS       += $(DEVICE_PATH)/sepolicy/vendor

# ---- Component policy (each directory exactly once) ----------------------------------------------
FYT_COMPONENT_SYSTEM_EXT_PUBLIC := \
    $(FYT_REVERSECAM_DIR)/android/sepolicy/system_ext/public \
    $(FYT_FYTMCUD_DIR)/android/sepolicy/system_ext/public
FYT_COMPONENT_SYSTEM_EXT_PRIVATE := \
    $(FYT_REVERSECAM_DIR)/android/sepolicy/system_ext/private \
    $(FYT_FYTMCUD_DIR)/android/sepolicy/system_ext/private
FYT_COMPONENT_VENDOR := \
    $(FYT_AGDSPD_DIR)/android/sepolicy/vendor \
    $(FYT_REVERSECAM_DIR)/android/sepolicy/vendor \
    $(FYT_AUDIO_HAL_DIR)/android/sepolicy/vendor \
    $(FYT_BLUETOOTH_HAL_DIR)/android/sepolicy/vendor \
    $(FYT_FYTMCUD_DIR)/android/sepolicy/vendor

$(foreach d,$(FYT_COMPONENT_SYSTEM_EXT_PUBLIC) $(FYT_COMPONENT_SYSTEM_EXT_PRIVATE) $(FYT_COMPONENT_VENDOR),\
  $(if $(wildcard $(d)/*),,$(error sepolicy.mk: component policy directory missing or empty: $(d))))

SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS  += $(FYT_COMPONENT_SYSTEM_EXT_PUBLIC)
SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(FYT_COMPONENT_SYSTEM_EXT_PRIVATE)
BOARD_VENDOR_SEPOLICY_DIRS       += $(FYT_COMPONENT_VENDOR)

FYT_LIBREHU_SEPOLICY_DIR := $(DEVICE_PATH)/sepolicy/librehu/system_ext/private
ifeq ($(FYT_WITH_LIBREHU_SERVICE),true)
  $(if $(wildcard $(FYT_LIBREHU_SEPOLICY_DIR)/*),,\
    $(error sepolicy.mk: LibreHU policy directory missing or empty: $(FYT_LIBREHU_SEPOLICY_DIR)))
  SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(FYT_LIBREHU_SEPOLICY_DIR)
else
  ifneq ($(filter %/sepolicy/librehu/system_ext/private,$(SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS)),)
    $(error sepolicy.mk: LibreHU seapp policy listed while FYT_WITH_LIBREHU_SERVICE is false)
  endif
endif

# CarPlay (SE-2): sepolicy/xcertplay/ is staged for review and in no build until SE-2 (sepolicy/xcertplay/README.md).
# No policy directory list (the prebuilt system_ext/product policy included) may name an xcertplay
# directory, in any letter case or at any depth. BoardConfig.mk repeats this and also checks real paths
# and file contents; Android.mk repeats both on the final lists, after every BoardConfig.
FYT_POLICY_DIR_VARS := SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS BOARD_VENDOR_SEPOLICY_DIRS \
    BOARD_ODM_SEPOLICY_DIRS BOARD_SEPOLICY_DIRS PRODUCT_PUBLIC_SEPOLICY_DIRS PRODUCT_PRIVATE_SEPOLICY_DIRS \
    BOARD_PLAT_PUBLIC_SEPOLICY_DIR BOARD_PLAT_PRIVATE_SEPOLICY_DIR \
    BOARD_SYSTEM_EXT_PREBUILT_DIR BOARD_PRODUCT_PREBUILT_DIR
$(call fyt-require-origin,FYT_POLICY_DIR_VARS,file,set only by sepolicy.mk)
ifneq ($(findstring xcertplay,$(foreach v,$(FYT_POLICY_DIR_VARS),$($(v))) $(call fyt-lc,$(foreach v,$(FYT_POLICY_DIR_VARS),$($(v))))),)
  $(error sepolicy.mk: xcertplay policy listed before SE-2)
endif

# ---- Mutually exclusive variants -----------------------------------------------------------------
FYT_FMWL1_SEPOLICY_DIR := $(FYT_FYTMCUD_DIR)/android/sepolicy/fm-wl1
ifeq ($(FYT_MCU_VARIANT),fmwl1)
  BOARD_VENDOR_SEPOLICY_DIRS += $(FYT_FMWL1_SEPOLICY_DIR)
endif

FYT_BT_PATH_B_SEPOLICY_DIR := $(DEVICE_PATH)/sepolicy/vendor-bt-path-b
ifeq ($(BOARD_BT_PATH_B),true)
  BOARD_VENDOR_SEPOLICY_DIRS += $(FYT_BT_PATH_B_SEPOLICY_DIR)
endif

# A variant directory must never be present without its switch (for example added by hand elsewhere).
ifneq ($(FYT_MCU_VARIANT),fmwl1)
  ifneq ($(filter $(FYT_FMWL1_SEPOLICY_DIR) %/fytmcud/android/sepolicy/fm-wl1,$(BOARD_VENDOR_SEPOLICY_DIRS)),)
    $(error sepolicy.mk: fm-wl1 policy is in BOARD_VENDOR_SEPOLICY_DIRS but FYT_MCU_VARIANT=$(FYT_MCU_VARIANT))
  endif
endif
ifneq ($(BOARD_BT_PATH_B),true)
  ifneq ($(filter %/sepolicy/vendor-bt-path-b,$(BOARD_VENDOR_SEPOLICY_DIRS)),)
    $(error sepolicy.mk: path-B policy is in BOARD_VENDOR_SEPOLICY_DIRS but BOARD_BT_PATH_B is not true)
  endif
endif

# Every directory appears once (a repeated directory would duplicate its type declarations).
FYT_ALL_SEPOLICY_DIRS := $(SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS) $(SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS) $(BOARD_VENDOR_SEPOLICY_DIRS)
ifneq ($(words $(FYT_ALL_SEPOLICY_DIRS)),$(words $(sort $(FYT_ALL_SEPOLICY_DIRS))))
  $(error sepolicy.mk: a sepolicy directory is listed twice: $(FYT_ALL_SEPOLICY_DIRS))
endif

# ---- Filesystem config ---------------------------------------------------------------------------
TARGET_FS_CONFIG_GEN += $(DEVICE_PATH)/config.fs
