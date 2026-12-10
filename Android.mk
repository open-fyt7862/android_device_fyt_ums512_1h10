#
# SPDX-License-Identifier: Apache-2.0
#
# Build-time rechecks, the final SE-2 policy guard and the PB-1 image refusal. BoardConfig.mk already
# ran every check at configuration time; the bytes can change before the copy rules run, so the
# installed files depend on stamps that run the checks again:
#   private stock inputs  check-stock-files.py ... -- <FYT_STOCK_FILES>   (every installed file is hashed)
#                         verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
#   kernel stage          stage-kernel.py verify --stage <stage> --device <device> --unit <unit>, before any
#                         staged module, m0/m1/m2.list, fyt.modules.rc, the kernel, the DTB image or the
#                         depmod files are installed and before vendor.img (fyt-bootimg.mk repeats it
#                         before boot.img)
#   @GEN placeholders     check-inputs.py placeholders over FYT_GEN_SCAN_ROOTS, before any file this
#                         device or its kernel stage installs by path and before any product image
# A failing check (file not covered, missing file, UNSET hash, wrong bytes, a stage that no longer
# matches its manifest, a placeholder) fails the build before installation.
#
# Android.mk files are read after every BoardConfig (Lineage's included), so the SE-2 xcertplay guard
# runs here once more on the final policy directory lists.
#
# PB-1 (fyt-options.mk): with FYT_PB1_MESA := aosp the tree builds no GLES driver. fyt-options.mk allows
# only the goal `nothing` (MAKECMDGOALS at product/board configuration, which soong_ui evaluates with the
# real goals). A build without goals still reaches Ninja as `droid`, and Ninja can be run directly, so
# every product goal and image file below also depends on a refusal marker that always fails.
#
# Kati (Android 15 soong_ui) runs with --gen_all_targets --werror_real_to_phony --top_level_phony
# --werror_phony_looks_real --werror_writable, so every rule here obeys:
#   - a .PHONY target has no '/' in its name;
#   - a real file (a name with '/') never depends on a phony target or on a slash-free name;
#   - a real file target is under out/.
# The refusal marker is therefore a real file under intermediates that is never written, not a phony
# target. tests/test_kati_rules.py checks these rules on GNU make's rule database (and with ckati when
# one is available).
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),ums512_1h10)

# A command-line or environment value would win over the := assignments below and drop a recheck, the
# policy guard or the refusal, so every variable of this file must be unset before it is assigned here.
FYT_ANDROID_MK_VARS := FYT_PRIVATE_INPUTS_STAMP FYT_PRIVATE_INPUT_SOURCES FYT_KERNEL_STAGE_STAMP \
    FYT_KERNEL_STAGE_SOURCES FYT_KERNEL_STAGE_INSTALLED FYT_INPUT_SCAN_STAMP FYT_INPUT_SCAN_SOURCES \
    FYT_DEVICE_COPY_PAIRS FYT_DEVICE_COPY_SOURCES FYT_DEVICE_COPY_INSTALLED FYT_FINAL_POLICY_DIRS \
    FYT_PB1_REFUSED_GOALS FYT_PB1_REFUSED_IMAGES FYT_PB1_MESSAGE FYT_PB1_REFUSE FYT_ANDROID_MK_VARS
$(foreach v,FYT_ANDROID_MK_VARS $(FYT_ANDROID_MK_VARS),$(if $(filter-out undefined file,$(origin $(v))),$(error fyt: $(v) has origin '$(origin $(v))'; only Android.mk may set it)))

# -----------------------------------------------------------------------------
# SE-2: the final policy directory lists (every BoardConfig has run)
# -----------------------------------------------------------------------------
FYT_FINAL_POLICY_DIRS := $(strip $(foreach v,$(FYT_POLICY_DIR_VARS),$($(v))))
ifneq ($(findstring xcertplay,$(FYT_FINAL_POLICY_DIRS) $(call fyt-lc,$(FYT_FINAL_POLICY_DIRS))),)
$(error fyt: xcertplay policy listed before SE-2: $(FYT_FINAL_POLICY_DIRS))
endif
ifeq ($(FYT_HAVE_SHELL),ok)
$(call fyt-run-check,SE-2 xcertplay policy guard on the final lists ($(FYT_XCERTPLAY_CHECK_CMD) <policy dirs>),$(FYT_XCERTPLAY_CHECK_CMD) $(FYT_FINAL_POLICY_DIRS))
endif

# -----------------------------------------------------------------------------
# Private stock inputs
# -----------------------------------------------------------------------------
FYT_PRIVATE_INPUTS_STAMP := $(call intermediates-dir-for,PACKAGING,fyt_private_inputs)/verified.stamp
FYT_PRIVATE_INPUT_SOURCES := $(foreach f,$(FYT_STOCK_FILES),$(FYT_STOCK_FILES_DIR)/vendor/$(f))

$(FYT_PRIVATE_INPUTS_STAMP): PRIVATE_COVERAGE := $(FYT_CHECK_STOCK_FILES_CMD)
$(FYT_PRIVATE_INPUTS_STAMP): PRIVATE_VERIFY := $(FYT_VENDOR_VERIFY_CMD)
$(FYT_PRIVATE_INPUTS_STAMP): $(FYT_VENDOR_VERIFY) $(FYT_VENDOR_CONTRACT) $(FYT_CHECK_STOCK_FILES) \
        $(FYT_UNIT_VENDOR_DIR)/private-inputs.json $(FYT_PRIVATE_INPUT_SOURCES)
	$(hide) rm -f $@
	$(hide) $(PRIVATE_COVERAGE)
	$(hide) $(PRIVATE_VERIFY)
	$(hide) mkdir -p $(dir $@) && touch $@

$(foreach f,$(FYT_STOCK_FILES),$(eval $(TARGET_OUT_VENDOR)/$(f): $(FYT_PRIVATE_INPUTS_STAMP)))

# -----------------------------------------------------------------------------
# Kernel stage: every staged file and the device tools that decide it (stage-kernel.py DEVICE_TOOLS)
# -----------------------------------------------------------------------------
FYT_KERNEL_STAGE_STAMP := $(call intermediates-dir-for,PACKAGING,fyt_kernel_stage)/verified.stamp
FYT_KERNEL_STAGE_SOURCES := $(FYT_KERNEL_STAGE_MANIFEST) $(FYT_KERNEL_STAGE)/Image.reloc \
    $(FYT_KERNEL_STAGE)/dtb/$(FYT_UNIT_DTB) $(BOARD_VENDOR_KERNEL_MODULES) \
    $(foreach f,m0.list m1.list m2.list fyt.modules.rc,$(FYT_KERNEL_STAGE)/modules/$(f)) \
    $(addprefix $(FYT_TOOLS_DIR)/,stage-kernel.py gen-modules-rc.py check-modules.py check-bootimg.py \
        mkdtbo-empty.py) \
    $(FYT_DEVICE_PATH)/modules/module-order.yaml
# The staged files as installed: the modules, their load lists, the rc, the depmod files the build
# writes beside them, the kernel and the DTB image.
FYT_KERNEL_STAGE_INSTALLED := \
    $(foreach f,m0.list m1.list m2.list modules.load modules.dep modules.alias modules.softdep \
        $(notdir $(BOARD_VENDOR_KERNEL_MODULES)),$(TARGET_OUT_VENDOR)/lib/modules/$(f)) \
    $(TARGET_OUT_VENDOR)/etc/init/fyt.modules.rc \
    $(PRODUCT_OUT)/kernel $(PRODUCT_OUT)/dtb.img \
    $(PRODUCT_OUT)/vendor.img

$(FYT_KERNEL_STAGE_STAMP): PRIVATE_VERIFY := $(FYT_KERNEL_STAGE_VERIFY_CMD)
$(FYT_KERNEL_STAGE_STAMP): $(FYT_KERNEL_STAGE_SOURCES)
	$(hide) rm -f $@
	$(hide) $(PRIVATE_VERIFY)
	$(hide) mkdir -p $(dir $@) && touch $@

$(foreach f,$(FYT_KERNEL_STAGE_INSTALLED),$(eval $(f): $(FYT_KERNEL_STAGE_STAMP)))

# -----------------------------------------------------------------------------
# @GEN placeholders: the configuration-time scan again, before this device's files are installed
# -----------------------------------------------------------------------------
# Every PRODUCT_COPY_FILES pair whose source is in the device tree or the kernel stage.
FYT_DEVICE_COPY_PAIRS := $(filter $(FYT_DEVICE_PATH)/% $(FYT_KERNEL_STAGE)/%,$(PRODUCT_COPY_FILES))
FYT_DEVICE_COPY_SOURCES := $(foreach p,$(FYT_DEVICE_COPY_PAIRS),$(word 1,$(subst :, ,$(p))))
FYT_DEVICE_COPY_INSTALLED := $(foreach p,$(FYT_DEVICE_COPY_PAIRS),$(PRODUCT_OUT)/$(word 2,$(subst :, ,$(p))))
FYT_INPUT_SCAN_STAMP := $(call intermediates-dir-for,PACKAGING,fyt_input_scan)/clean.stamp
FYT_INPUT_SCAN_SOURCES := $(FYT_CHECK_INPUTS) $(FYT_DEVICE_COPY_SOURCES) $(FYT_KERNEL_STAGE_SOURCES)

$(FYT_INPUT_SCAN_STAMP): PRIVATE_SCAN := $(FYT_GEN_SCAN_CMD)
$(FYT_INPUT_SCAN_STAMP): $(FYT_INPUT_SCAN_SOURCES)
	$(hide) rm -f $@
	$(hide) $(PRIVATE_SCAN) || { echo "fyt: unresolved @GEN placeholders or an unreadable input (sepolicy/README.md §5)" >&2; exit 1; }
	$(hide) mkdir -p $(dir $@) && touch $@

$(foreach f,$(sort $(FYT_DEVICE_COPY_INSTALLED) $(FYT_KERNEL_STAGE_INSTALLED)),$(eval $(f): $(FYT_INPUT_SCAN_STAMP)))

# -----------------------------------------------------------------------------
# PB-1: no product image without the Panfrost GLES driver
# -----------------------------------------------------------------------------
ifneq ($(FYT_PB1_MESA),panfrost)
# Phony goals (no '/') that build, pack or ship a product image, the -nodeps image goals included.
# core/Makefile and main.mk declare them .PHONY as well; declaring them here keeps every name phony
# even where the build defines no rule for it (Kati refuses a slash-free real file outside out/).
FYT_PB1_REFUSED_GOALS := droid droidcore droidcore-unbundled droid_targets dist_files checkbuild \
    bootimage bootimage-nodeps ramdisk ramdisk-nodeps rdnod \
    systemimage systemimage-nodeps snod systemextimage systemextimage-nodeps senod \
    vendorimage vendorimage-nodeps vnod productimage productimage-nodeps pnod \
    odmimage odmimage-nodeps onod vendor_dlkmimage vendor_dlkmimage-nodeps vdnod \
    odm_dlkmimage odm_dlkmimage-nodeps odnod system_dlkmimage system_dlkmimage-nodeps sdnod \
    userdataimage userdataimage-nodeps cacheimage cacheimage-nodeps vbmetaimage vbmetaimage-nodeps \
    superimage superimage-nodeps supernod superimage_empty superimage_dist \
    target-files-package otapackage otardppackage partialotapackage updatepackage bacon \
    fyt-bootimage
# The image files themselves, for a direct `ninja <file>`.
FYT_PB1_REFUSED_IMAGES := $(addprefix $(PRODUCT_OUT)/,boot.img boot.part.img kernel dtb.img ramdisk.img \
    system.img system_ext.img vendor.img product.img odm.img super.img super_empty.img userdata.img \
    cache.img vbmeta.img)
FYT_PB1_MESSAGE := fyt: FYT_PB1_MESA := $(FYT_PB1_MESA) builds no GLES driver; only the pre-product \
    `m nothing` route is allowed until PB-1 selects panfrost (manifests/README.md)
# A real file that is never written: everything that depends on it fails, every time.
FYT_PB1_REFUSE := $(call intermediates-dir-for,PACKAGING,fyt_pb1_refuse)/refused
$(FYT_PB1_REFUSE): PRIVATE_MESSAGE := $(FYT_PB1_MESSAGE)
$(FYT_PB1_REFUSE):
	@echo '$(PRIVATE_MESSAGE)' >&2
	@false
.PHONY: $(FYT_PB1_REFUSED_GOALS)
$(FYT_PB1_REFUSED_GOALS) $(FYT_PB1_REFUSED_IMAGES): $(FYT_PB1_REFUSE)
endif

endif
