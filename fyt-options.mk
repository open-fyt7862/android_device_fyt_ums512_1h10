#
# SPDX-License-Identifier: Apache-2.0
#
# Product options, tree locations and their fail-closed checks for lineage_ums512_1h10
# (kernel-5.15/specs/android-vendor.md, init-selinux.md, build-and-validation.md §4.5).
#
# Included by device.mk (product config) and BoardConfig.mk (board config); the guard makes the
# second include a no-op. Every gate switch must be set with `:=` in lineage_ums512_1h10.mk,
# never from the environment, the command line or fyt-config.local.mk, so a build's options are
# visible in git. The switch list and the candidate/release records are in fyt-unit.mk.
#

$(if $(filter-out undefined file,$(origin FYT_OPTIONS_MK_INCLUDED)),$(error fyt: include guard FYT_OPTIONS_MK_INCLUDED has origin '$(origin FYT_OPTIONS_MK_INCLUDED)'; only fyt-options.mk may set it))
ifndef FYT_OPTIONS_MK_INCLUDED
FYT_OPTIONS_MK_INCLUDED := true

# -----------------------------------------------------------------------------
# Tree locations (projects of manifests/local_manifest.xml, or of a release manifest from
# tools/release-manifest.py). Build tools live in this device repository; every owned userspace
# component is its own project in the Android tree. Nothing is copied in from the parent repository.
# -----------------------------------------------------------------------------
# Checked before the include it names, without helpers (they are not loaded yet).
$(if $(filter-out undefined file environment,$(origin FYT_DEVICE_PATH)),$(error fyt: FYT_DEVICE_PATH has origin '$(origin FYT_DEVICE_PATH)'; only the device makefiles may set it))
FYT_DEVICE_PATH := device/fyt/ums512_1h10
ifneq ($(FYT_DEVICE_PATH),device/fyt/ums512_1h10)
$(error fyt: FYT_DEVICE_PATH is '$(FYT_DEVICE_PATH)', not device/fyt/ums512_1h10)
endif
include $(FYT_DEVICE_PATH)/fyt-unit.mk
FYT_FYTMCUD_DIR := vendor/librehu/fytmcud
FYT_REVERSECAM_DIR := vendor/librehu/reversecam
FYT_AGDSPD_DIR := vendor/librehu/agdspd
FYT_AUDIO_HAL_DIR := vendor/librehu/fyt-audio-hal
FYT_BLUETOOTH_HAL_DIR := vendor/librehu/fyt-bluetooth-hal
FYT_TOOLS_DIR := $(FYT_DEVICE_PATH)/tools
# LibreHU-service fork checkout (PIN-1). manifests/local_manifest.xml adds the project only with its
# fork commit; the fork provides android/librehu.mk.
FYT_LIBREHU_DIR := external/LibreHU-service
FYT_MESA_PANFROST_DIR := external/mesa3d-panfrost
# A command-line value would win over these := assignments and point every include, policy directory
# and check below at another tree, so they are checked before anything uses them.
FYT_LOCATION_VARS := FYT_TOOLS_DIR FYT_FYTMCUD_DIR FYT_REVERSECAM_DIR FYT_AGDSPD_DIR FYT_AUDIO_HAL_DIR \
    FYT_BLUETOOTH_HAL_DIR FYT_LIBREHU_DIR FYT_MESA_PANFROST_DIR
$(foreach v,FYT_LOCATION_VARS $(FYT_LOCATION_VARS),$(call fyt-require-origin,$(v),file,set only by fyt-options.mk))

# Kernel artefacts, written only by tools/stage-kernel.py from one passing `fyt` kernel build
# (its build-result.txt; source contract in the tool's docstring). LineageOS "<device>-kernel"
# convention; never synced by repo:
#   Image.reloc                 variant R shim around that build's Image, checked against it with
#                               mkshim --check semantics (boot-image.md §3)
#   dtb/$(FYT_UNIT_DTB)          the selected unit's only product DTB
#   modules/*.ko                every vendor module (android-vendor.md §3), flat
#   modules/{m0,m1,m2}.list     this tree's tools/gen-modules-rc.py output
#   modules/fyt.modules.rc      this tree's tools/gen-modules-rc.py output
#   fyt-kernel-stage.sha256     SHA256 manifest of all of the above, the device tools used, the
#                               build-result.txt, build-provenance.txt, Image and modules.dep hashes, the
#                               build's kernel/modules heads and every source module's hash
# BoardConfig.mk verifies the manifest at configuration time; Android.mk again before any staged module,
# list or rc is installed and before vendor.img; fyt-bootimg.mk again before packing boot.img.
FYT_KERNEL_STAGE := device/fyt/ums512_1h10-kernel
FYT_KERNEL_STAGE_MANIFEST := $(FYT_KERNEL_STAGE)/fyt-kernel-stage.sha256
FYT_STAGE_KERNEL := $(FYT_TOOLS_DIR)/stage-kernel.py
FYT_KERNEL_STAGE_VERIFY_CMD := python3 $(FYT_STAGE_KERNEL) verify --stage $(FYT_KERNEL_STAGE) \
    --device $(FYT_DEVICE_PATH) --unit $(FYT_UNIT)

# Android source patches (patches/series.lock). BoardConfig.mk verifies the recorded result trees.
FYT_PATCH_TOOL := $(FYT_DEVICE_PATH)/patches/apply.py
FYT_PATCH_VERIFY_CMD := python3 $(FYT_PATCH_TOOL) verify --top .

# -----------------------------------------------------------------------------
# Build variant (android-vendor.md §1: userdebug for AN-1, user for AN-2 and release)
# -----------------------------------------------------------------------------
ifeq ($(filter user userdebug,$(TARGET_BUILD_VARIANT)),)
$(error fyt: TARGET_BUILD_VARIANT '$(TARGET_BUILD_VARIANT)' is not supported; use user or userdebug (no eng; boot-image.md §5.2 has no eng bootargs profile))
endif
ifeq ($(FYT_BUILD_KIND),release)
ifneq ($(TARGET_BUILD_VARIANT),user)
$(error fyt: FYT_BUILD_KIND := release builds only TARGET_BUILD_VARIANT=user)
endif
endif

# -----------------------------------------------------------------------------
# Gate switches (all explicit; defaults live in lineage_ums512_1h10.mk; list in fyt-unit.mk)
# -----------------------------------------------------------------------------
$(foreach v,$(FYT_BOOL_OPTIONS),$(call fyt-require-bool,$(v)))
$(foreach v,$(FYT_LIST_OPTIONS),$(call fyt-require-defined,$(v)))

# PB-1 (android-vendor.md §2.1): stable-C mapper 5.0 if the pinned minigbm provides it, else HIDL 4.0.
ifeq ($(filter stablec hidl4,$(FYT_MINIGBM_MAPPER)),)
$(error fyt: FYT_MINIGBM_MAPPER must be stablec or hidl4, got '$(FYT_MINIGBM_MAPPER)')
endif

# PB-1 Mesa experiment (android-vendor.md §2.1; manifests/README.md):
#   aosp      lineage-22.2's own external/mesa3d (AOSP android-15.0.0_r32,
#             6104692788411f58d303aa86923a9ff6ecaded22). It keeps every AOSP Soong module the tree
#             expects (mesa_*, gfxstream guest Vulkan) but has no android/Android.mk, so it builds no
#             Panfrost GLES: no Mesa package or BOARD_MESA3D_* value is set. This is the PB-1 fallback
#             and the state of the first `m nothing`.
#   panfrost  manifests/experiments/pb1-mesa-panfrost.xml adds freedesktop Mesa 65315b54f0d5 at
#             $(FYT_MESA_PANFROST_DIR), beside the untouched AOSP project. Its android/Android.mk builds
#             the Panfrost GLES modules with BOARD_MESA3D_USES_MESON_BUILD.
# With `aosp` the tree is only for the pre-product `m nothing` route: below, every goal but `nothing`
# is refused at configuration; Android.mk makes every product goal (the -nodeps image goals included)
# and image file fail at Ninja time, and fyt-bootimg.mk's recipe refuses boot.img, until PB-1 selects
# `panfrost`, so no image without a GLES driver can be produced.
ifeq ($(filter aosp panfrost,$(FYT_PB1_MESA)),)
$(error fyt: FYT_PB1_MESA must be aosp or panfrost, got '$(FYT_PB1_MESA)')
endif
ifeq ($(FYT_PB1_MESA),panfrost)
$(call fyt-require-file,$(FYT_MESA_PANFROST_DIR)/android/Android.mk,PB-1 experiment manifest manifests/experiments/pb1-mesa-panfrost.xml)
endif
# Allowed goals with `aosp`: exactly the documented pre-product check, `m nothing`. soong_ui evaluates
# this file (product and board configuration) with MAKECMDGOALS set to the real goals before Soong,
# Kati or Ninja run, so `m droid`, `m vendorimage`, `m vnod`, `m systemimage-nodeps`, a module, a file
# path and every other goal stop here. Kati's own pass sees only parse-time goals and
# get_build_var/lunch see none, so an empty list is allowed here; with no goal (`m`, `m dist`) Ninja
# builds `droid`, which Android.mk makes fail, as it does every product goal and image file.
$(foreach v,FYT_PB1_ALLOWED_GOALS FYT_PB1_REFUSED_MAKE_GOALS,$(call fyt-require-origin,$(v),undefined,set only by fyt-options.mk))
FYT_PB1_ALLOWED_GOALS := nothing
FYT_PB1_REFUSED_MAKE_GOALS := $(strip $(filter-out $(FYT_PB1_ALLOWED_GOALS),$(MAKECMDGOALS)))
ifneq ($(FYT_PB1_MESA),panfrost)
ifneq ($(FYT_PB1_REFUSED_MAKE_GOALS),)
$(error fyt: FYT_PB1_MESA := $(FYT_PB1_MESA) builds no GLES driver; only the pre-product `m nothing` route is allowed until PB-1 selects panfrost (manifests/README.md); refused goal(s): $(FYT_PB1_REFUSED_MAKE_GOALS))
endif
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
ifneq ($(FYT_PB1_MESA),panfrost)
$(error fyt: user build blocked until PB-1 selects FYT_PB1_MESA := panfrost (no GLES driver otherwise))
endif
endif

# CarPlay (LibreHU-xcertplay-app, package org.librehu.carplay, signed with the LibreHU key, not the
# platform key). Gate SE-2 records the release signer and the G-CP-3 rule set; until then neither the
# app project, its package nor its policy (sepolicy/xcertplay/) is part of any build.
ifeq ($(FYT_WITH_XCERTPLAY),true)
$(error fyt: FYT_WITH_XCERTPLAY := true is blocked until SE-2 records the org.librehu.carplay release signer (sepolicy/xcertplay/README.md))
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
# Its include guard and outputs must not exist before the include (an environment or command-line
# REVERSECAM_ADAPTERS_MK_INCLUDED would skip the whole file, and a preset REVERSECAM_ADAPTER_PACKAGES
# or module name would stand in for the component's), and afterwards every output must come from a
# makefile and the package list must be exactly the variants of the true gates.
FYT_REVERSECAM_GATE_VARS := REVERSECAM_GATE_CAPTURE REVERSECAM_GATE_DISPLAY REVERSECAM_GATE_EARLY_KMS
FYT_REVERSECAM_OUTPUT_VARS := REVERSECAM_CAPTURE_ADAPTER_MODULE REVERSECAM_DISPLAY_ADAPTER_MODULE \
    REVERSECAM_ADAPTER_PACKAGES
FYT_REVERSECAM_PRESET_VARS := REVERSECAM_ADAPTERS_MK_INCLUDED REVERSECAM_ADAPTER_MODULES_DEFINED \
    $(FYT_REVERSECAM_OUTPUT_VARS)
$(foreach v,FYT_REVERSECAM_GATE_VARS FYT_REVERSECAM_OUTPUT_VARS FYT_REVERSECAM_PRESET_VARS,\
  $(call fyt-require-origin,$(v),file,set only by fyt-options.mk))
$(foreach v,$(FYT_REVERSECAM_PRESET_VARS),$(call fyt-require-origin,$(v),undefined,set only by the reversecam component's reversecam-adapters.mk))
REVERSECAM_GATE_CAPTURE := $(FYT_GATE_REVERSECAM_CAPTURE)
REVERSECAM_GATE_DISPLAY := $(FYT_GATE_REVERSECAM_DISPLAY)
REVERSECAM_GATE_EARLY_KMS := $(FYT_GATE_REVERSECAM_EARLY_KMS)
FYT_REVERSECAM_GATES_SET := $(call fyt-options-snapshot,$(FYT_REVERSECAM_GATE_VARS))
$(foreach v,$(FYT_REVERSECAM_GATE_VARS),$(call fyt-require-origin,$(v),file,set only by fyt-options.mk from the FYT_GATE_REVERSECAM_* switches))
FYT_REVERSECAM_ADAPTERS_MK := $(FYT_REVERSECAM_DIR)/android/reversecam-adapters.mk
$(call fyt-require-origin,FYT_REVERSECAM_ADAPTERS_MK,file,set only by fyt-options.mk; it names the file included next)
$(call fyt-require-file,$(FYT_REVERSECAM_ADAPTERS_MK),reverse-camera adapter contract)
include $(FYT_REVERSECAM_ADAPTERS_MK)
$(foreach v,$(FYT_REVERSECAM_GATE_VARS) $(FYT_REVERSECAM_OUTPUT_VARS),$(call fyt-require-origin,$(v),file,after reversecam-adapters.mk it must still come from a makefile))
ifneq ($(call fyt-options-snapshot,$(FYT_REVERSECAM_GATE_VARS)),$(FYT_REVERSECAM_GATES_SET))
$(error fyt: reversecam-adapters.mk changed the REVERSECAM_GATE_* inputs)
endif
FYT_REVERSECAM_EXPECTED_PACKAGES := $(strip \
    $(if $(filter true,$(FYT_GATE_REVERSECAM_CAPTURE)),$(REVERSECAM_CAPTURE_ADAPTER_MODULE)) \
    $(if $(filter true,$(FYT_GATE_REVERSECAM_DISPLAY)),$(REVERSECAM_DISPLAY_ADAPTER_MODULE)))
ifneq ($(sort $(REVERSECAM_ADAPTER_PACKAGES)),$(sort $(FYT_REVERSECAM_EXPECTED_PACKAGES)))
$(error fyt: REVERSECAM_ADAPTER_PACKAGES '$(strip $(REVERSECAM_ADAPTER_PACKAGES))' is not the variant list of the true reverse-camera gates '$(FYT_REVERSECAM_EXPECTED_PACKAGES)')
endif

# LibreHU-service (PIN-1, build-and-validation.md §3): not in the build until the fork commit is
# pinned. Its product makefile is the fork's own android/librehu.mk.
FYT_LIBREHU_APP_MODULE := LibreHuService
FYT_LIBREHU_PRODUCT_MK := $(FYT_LIBREHU_DIR)/android/librehu.mk

# -----------------------------------------------------------------------------
# Private stock inputs (vendor/fyt/ums512_1h10, android-vendor.md §4). The Marlin3 Bluetooth files
# are needed only on Bluetooth path A. The vendor verifier is called with exactly
#   verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
# (the form its verifier-contract.json records) by BoardConfig.mk (configuration time) and Android.mk
# (before the files are installed).
# -----------------------------------------------------------------------------
# The file lists are in fyt-stock-files.mk. tools/check-stock-files.py (BoardConfig.mk and Android.mk)
# refuses an installed file that the vendor manifest does not list as required on this path.
$(call fyt-require-file,$(FYT_DEVICE_PATH)/fyt-stock-files.mk,stock file lists)
include $(FYT_DEVICE_PATH)/fyt-stock-files.mk
FYT_STOCK_FILES := $(FYT_STOCK_FILES_ALWAYS) $(if $(filter true,$(BOARD_BT_PATH_B)),,$(FYT_STOCK_FILES_BLUETOOTH_PATH_A))
FYT_VENDOR_DIR := vendor/fyt/ums512_1h10
FYT_VENDOR_VERIFY := $(FYT_VENDOR_DIR)/verify-files.py
FYT_VENDOR_CONTRACT := $(FYT_VENDOR_DIR)/verifier-contract.json
FYT_VENDOR_VERIFY_ARGS := --unit $(FYT_UNIT) $(if $(filter true,$(BOARD_BT_PATH_B)),,--bluetooth-path-a) \
    --stock-build $(FYT_UNIT_STOCK_BUILD)
FYT_VENDOR_VERIFY_CMD := python3 $(FYT_VENDOR_VERIFY) $(FYT_VENDOR_VERIFY_ARGS)
FYT_CHECK_STOCK_FILES := $(FYT_TOOLS_DIR)/check-stock-files.py
FYT_CHECK_STOCK_FILES_CMD := python3 $(FYT_CHECK_STOCK_FILES) --contract $(FYT_VENDOR_CONTRACT) \
    --manifest $(FYT_UNIT_VENDOR_DIR)/private-inputs.json --unit $(FYT_UNIT) \
    --stock-build $(FYT_UNIT_STOCK_BUILD) $(if $(filter true,$(BOARD_BT_PATH_B)),,--bluetooth-path-a) \
    -- $(FYT_STOCK_FILES)

# -----------------------------------------------------------------------------
# Input scans (tools/check-inputs.py). sepolicy/sepolicy.mk runs the @GEN placeholder scan over the
# roots below at configuration time and Android.mk runs it again before any file this device or its
# kernel stage installs; BoardConfig.mk and Android.mk (after every BoardConfig) run the SE-2 xcertplay
# guard over the policy directory lists.
# -----------------------------------------------------------------------------
FYT_CHECK_INPUTS := $(FYT_TOOLS_DIR)/check-inputs.py
# Device: every top-level entry of this repository (installed files, policy, makefiles, sources of the
# device helpers, patches and manifests) except the host tools and tests, which quote the placeholder
# syntax, and the units/ directory, of which only the selected unit is scanned.
FYT_GEN_SCAN_DEVICE_EXCLUDED := $(addprefix $(FYT_DEVICE_PATH)/,tests tools units fyt-config.local.mk)
# Components: the whole checkout (sources, Android.bp, installed config, android/) except tests/;
# android/ is named explicitly, so a missing component fails the scan instead of being skipped.
FYT_GEN_SCAN_COMPONENT_DIRS := $(FYT_FYTMCUD_DIR) $(FYT_REVERSECAM_DIR) $(FYT_AGDSPD_DIR) \
    $(FYT_AUDIO_HAL_DIR) $(FYT_BLUETOOTH_HAL_DIR) \
    $(if $(filter true,$(FYT_WITH_LIBREHU_SERVICE)),$(FYT_LIBREHU_DIR)) \
    $(if $(filter true,$(FYT_WITH_FM_RADIO)),$(FYT_FM_HAL_DIR))
FYT_GEN_SCAN_ROOTS := \
    $(filter-out $(FYT_GEN_SCAN_DEVICE_EXCLUDED),$(wildcard $(FYT_DEVICE_PATH)/*)) \
    $(FYT_DEVICE_PATH)/units/$(FYT_UNIT) \
    $(FYT_KERNEL_STAGE) \
    $(foreach d,$(FYT_GEN_SCAN_COMPONENT_DIRS),$(d)/android \
        $(filter-out $(d)/android $(d)/tests,$(wildcard $(d)/*)))
FYT_GEN_SCAN_CMD := python3 $(FYT_CHECK_INPUTS) placeholders $(FYT_GEN_SCAN_ROOTS)
FYT_XCERTPLAY_CHECK_CMD := python3 $(FYT_CHECK_INPUTS) no-xcertplay

# Candidate/release only (run below, after the origin checks): every project the tree's single release
# manifest pins (device, vendor, components, patched and other Android projects, the PB-1 experiment)
# is a clean checkout of its commit (patched projects at their recorded result tree), and the kernel
# stage carries the kernel, modules and fyt-kernel-drivers commits the manifest records
# (tools/release-manifest.py check-tree).
FYT_RELEASE_MANIFEST_TOOL := $(FYT_TOOLS_DIR)/release-manifest.py
FYT_SOURCE_COMMITS_CMD := python3 $(FYT_RELEASE_MANIFEST_TOOL) check-tree --top . --unit $(FYT_UNIT)
# Every location and command above decides what is verified. A command-line or `override` value would
# replace it (a plain := does not win over the command line), so each must come from these files.
FYT_FILE_ORIGIN_VARS := FYT_DEVICE_PATH FYT_TOOLS_DIR FYT_KERNEL_STAGE FYT_KERNEL_STAGE_MANIFEST \
    FYT_STAGE_KERNEL FYT_KERNEL_STAGE_VERIFY_CMD FYT_PATCH_TOOL FYT_PATCH_VERIFY_CMD \
    FYT_STOCK_FILES_ALWAYS FYT_STOCK_FILES_BLUETOOTH_PATH_A FYT_STOCK_FILES FYT_VENDOR_DIR \
    FYT_VENDOR_VERIFY FYT_VENDOR_CONTRACT FYT_VENDOR_VERIFY_ARGS FYT_VENDOR_VERIFY_CMD \
    FYT_CHECK_STOCK_FILES FYT_CHECK_STOCK_FILES_CMD FYT_UNIT_VENDOR_DIR FYT_STOCK_FILES_DIR \
    FYT_LIBREHU_PRODUCT_MK FYT_LIBREHU_APP_MODULE FYT_FM_HAL_PACKAGE \
    FYT_REVERSECAM_ADAPTERS_MK FYT_REVERSECAM_GATE_VARS FYT_REVERSECAM_OUTPUT_VARS FYT_REVERSECAM_PRESET_VARS \
    FYT_REVERSECAM_GATES_SET FYT_REVERSECAM_EXPECTED_PACKAGES FYT_FYTMCUD_PACKAGE FYT_FYTMCUD_OTHER_PACKAGE \
    FYT_CHECK_INPUTS FYT_GEN_SCAN_DEVICE_EXCLUDED FYT_GEN_SCAN_COMPONENT_DIRS FYT_GEN_SCAN_ROOTS \
    FYT_GEN_SCAN_CMD FYT_XCERTPLAY_CHECK_CMD FYT_PB1_ALLOWED_GOALS FYT_PB1_REFUSED_MAKE_GOALS \
    FYT_RELEASE_MANIFEST_TOOL FYT_SOURCE_COMMITS_CMD
$(call fyt-require-origin,FYT_FILE_ORIGIN_VARS,file,the list of checked variables itself)
$(foreach v,$(FYT_FILE_ORIGIN_VARS),$(call fyt-require-origin,$(v),file,set only by the device makefiles))

ifneq ($(FYT_BUILD_KIND),developer)
$(call fyt-require-file,$(FYT_RELEASE_MANIFEST_TOOL),release manifest tool)
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,$(FYT_BUILD_KIND) source commits ($(FYT_SOURCE_COMMITS_CMD)),$(FYT_SOURCE_COMMITS_CMD))
endif
endif

endif # FYT_OPTIONS_MK_INCLUDED
