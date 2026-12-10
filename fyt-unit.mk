# Load exactly one FYT 6315 unit. Shared device code must not contain model-specific values.
#
# The unit and the gate switches are fixed per build kind (fyt-build.mk):
#   developer  FYT_UNIT from, in order: the command line, fyt-config.local.mk (git-ignored), the
#              environment, fyt-config.mk. fyt-config.local.mk is never included: it is read by
#              tools/fyt-local-config.py, which accepts exactly one `FYT_UNIT := <unit>` line (plus
#              comments and blank lines) and refuses anything else, so the file can choose only the unit.
#   candidate, release
#              FYT_UNIT is FYT_BUILD_UNIT from fyt-build.mk. fyt-config.local.mk must not exist,
#              FYT_UNIT must not come from the environment or command line, and every
#              FYT_RECORDED_OPTIONS value must equal its FYT_BUILD_GATE_<switch> record.
$(if $(filter-out undefined file,$(origin FYT_UNIT_LOADED)),$(error fyt: include guard FYT_UNIT_LOADED has origin '$(origin FYT_UNIT_LOADED)'; only fyt-unit.mk may set it))
ifndef FYT_UNIT_LOADED
FYT_UNIT_LOADED := true

FYT_DEVICE_PATH := device/fyt/ums512_1h10
include $(FYT_DEVICE_PATH)/fyt-helpers.mk
$(call fyt-require-origin,FYT_DEVICE_PATH,file,set only by the device makefiles)

# Gate switches. All are set with := in lineage_ums512_1h10.mk (fyt-options.mk validates them), and a
# candidate/release commit records each one in fyt-build.mk.
FYT_BOOL_OPTIONS := \
    FYT_WITH_FM_RADIO \
    FYT_WITH_LIBREHU_SERVICE \
    FYT_WITH_XCERTPLAY \
    FYT_GATE_REVERSECAM_CAPTURE \
    FYT_GATE_REVERSECAM_DISPLAY \
    FYT_GATE_REVERSECAM_EARLY_KMS
FYT_LIST_OPTIONS := \
    FYT_MCU_VARIANT \
    BOARD_BT_PATH_B \
    FYT_MINIGBM_MAPPER \
    FYT_PB1_MESA \
    FYT_FM_HAL_DIR \
    FYT_FM_PACKAGES
FYT_RECORDED_OPTIONS := $(FYT_BOOL_OPTIONS) $(FYT_LIST_OPTIONS)

# $(call fyt-check-recorded-option,VAR): candidate/release only; VAR equals fyt-build.mk's record.
fyt-check-recorded-option = $(if $(1),$(strip \
  $(call fyt-require-origin,FYT_BUILD_GATE_$(1),override,fyt-build.mk must record it with override := for a $(FYT_BUILD_KIND) build) \
  $(if $(call fyt-streq,$($(1)),$(FYT_BUILD_GATE_$(1))),,\
    $(error fyt: $(FYT_BUILD_KIND) build: $(1) is '$(strip $($(1)))' but fyt-build.mk records '$(strip $(FYT_BUILD_GATE_$(1)))'))))
fyt-check-recorded-options = $(foreach v,$(FYT_RECORDED_OPTIONS),$(call fyt-check-recorded-option,$(v)))

FYT_CONFIG_LOCAL_MK := $(FYT_DEVICE_PATH)/fyt-config.local.mk
FYT_LOCAL_CONFIG_TOOL := $(FYT_DEVICE_PATH)/tools/fyt-local-config.py
FYT_BUILD_RECORD_VARS := FYT_BUILD_UNIT $(addprefix FYT_BUILD_GATE_,$(FYT_RECORDED_OPTIONS))

include $(FYT_DEVICE_PATH)/fyt-build.mk
$(call fyt-require-origin,FYT_BUILD_KIND,override,set only by fyt-build.mk with override :=)
ifeq ($(filter developer candidate release,$(FYT_BUILD_KIND)),)
$(error fyt: FYT_BUILD_KIND must be developer, candidate or release, got '$(FYT_BUILD_KIND)')
endif

ifeq ($(FYT_BUILD_KIND),developer)
# Developer branch: records belong to candidate/release commits only.
$(foreach v,$(FYT_BUILD_RECORD_VARS),$(call fyt-require-origin,$(v),undefined,only candidate or release commits record it in fyt-build.mk))
ifneq ($(wildcard $(FYT_CONFIG_LOCAL_MK)),)
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-require-file,$(FYT_LOCAL_CONFIG_TOOL),fyt-config.local.mk parser)
# Prints the unit on success, or the reason and no FYT_LOCAL_CONFIG_OK marker on failure.
FYT_LOCAL_CONFIG_RESULT := $(shell python3 $(FYT_LOCAL_CONFIG_TOOL) $(FYT_CONFIG_LOCAL_MK) 2>&1 && echo FYT_LOCAL_CONFIG_OK)
ifneq ($(lastword $(FYT_LOCAL_CONFIG_RESULT)),FYT_LOCAL_CONFIG_OK)
$(error fyt: $(FYT_CONFIG_LOCAL_MK) may set only FYT_UNIT: $(FYT_LOCAL_CONFIG_RESULT))
endif
ifneq ($(words $(FYT_LOCAL_CONFIG_RESULT)),2)
$(error fyt: $(FYT_LOCAL_CONFIG_TOOL) printed '$(FYT_LOCAL_CONFIG_RESULT)'; expected one unit name)
endif
# A plain assignment: a command-line FYT_UNIT still wins, an environment value does not.
FYT_UNIT := $(firstword $(FYT_LOCAL_CONFIG_RESULT))
endif # host evaluators without $(shell) ignore the local file and use -D FYT_UNIT or the default
endif
include $(FYT_DEVICE_PATH)/fyt-config.mk
else
# Candidate/release: nothing outside tracked files may choose the unit or a gate value.
ifneq ($(wildcard $(FYT_CONFIG_LOCAL_MK)),)
$(error fyt: $(FYT_BUILD_KIND) build refuses the git-ignored $(FYT_CONFIG_LOCAL_MK); remove it)
endif
$(call fyt-require-origin,FYT_UNIT,undefined,a $(FYT_BUILD_KIND) build takes its unit only from FYT_BUILD_UNIT in fyt-build.mk)
$(call fyt-require-origin,FYT_BUILD_UNIT,override,fyt-build.mk must record FYT_BUILD_UNIT with override :=)
ifeq ($(strip $(FYT_BUILD_UNIT)),)
$(error fyt: $(FYT_BUILD_KIND) build needs FYT_BUILD_UNIT in fyt-build.mk)
endif
override FYT_UNIT := $(FYT_BUILD_UNIT)
$(call fyt-check-recorded-options)
endif

ifneq ($(words $(FYT_UNIT)),1)
$(error fyt: FYT_UNIT must be exactly one unit name, got '$(FYT_UNIT)')
endif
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
