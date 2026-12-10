#
# SPDX-License-Identifier: Apache-2.0
#
# Build-time rechecks and the PB-1 image refusal. BoardConfig.mk already ran every check at
# configuration time; the bytes can change before the copy rules run, so the installed files depend on
# stamps that run the checks again:
#   private stock inputs  check-stock-files.py ... -- <FYT_STOCK_FILES>   (every installed file is hashed)
#                         verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
#   kernel stage          stage-kernel.py verify --stage <stage> --device <device> --unit <unit>, before any
#                         staged module, m0/m1/m2.list or fyt.modules.rc is installed and before vendor.img
#                         (fyt-bootimg.mk repeats it before boot.img)
# A failing check (file not covered, missing file, UNSET hash, wrong bytes, a stage that no longer
# matches its manifest) fails the build before installation.
#
# PB-1 (fyt-options.mk): with FYT_PB1_MESA := aosp the tree builds no GLES driver. It is kept only for
# the pre-product `m nothing` route, so every product image and image goal fails here.
#

LOCAL_PATH := $(call my-dir)

ifeq ($(TARGET_DEVICE),ums512_1h10)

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
FYT_KERNEL_STAGE_INSTALLED := \
    $(foreach f,m0.list m1.list m2.list $(notdir $(BOARD_VENDOR_KERNEL_MODULES)),$(TARGET_OUT_VENDOR)/lib/modules/$(f)) \
    $(TARGET_OUT_VENDOR)/etc/init/fyt.modules.rc \
    $(PRODUCT_OUT)/vendor.img

$(FYT_KERNEL_STAGE_STAMP): PRIVATE_VERIFY := $(FYT_KERNEL_STAGE_VERIFY_CMD)
$(FYT_KERNEL_STAGE_STAMP): $(FYT_KERNEL_STAGE_SOURCES)
	$(hide) rm -f $@
	$(hide) $(PRIVATE_VERIFY)
	$(hide) mkdir -p $(dir $@) && touch $@

$(foreach f,$(FYT_KERNEL_STAGE_INSTALLED),$(eval $(f): $(FYT_KERNEL_STAGE_STAMP)))

# A command-line value would win over these := assignments and drop a recheck or the refusal below.
FYT_ANDROID_MK_VARS := FYT_PRIVATE_INPUTS_STAMP FYT_PRIVATE_INPUT_SOURCES FYT_KERNEL_STAGE_STAMP \
    FYT_KERNEL_STAGE_SOURCES FYT_KERNEL_STAGE_INSTALLED FYT_PB1_REFUSED_GOALS FYT_PB1_REFUSED_IMAGES \
    FYT_PB1_MESSAGE FYT_PB1_REFUSE FYT_ANDROID_MK_VARS
$(foreach v,FYT_ANDROID_MK_VARS $(FYT_ANDROID_MK_VARS),$(if $(filter command line environment override,$(origin $(v))),$(error fyt: $(v) has origin '$(origin $(v))'; only Android.mk may set it)))

# -----------------------------------------------------------------------------
# PB-1: no product image without the Panfrost GLES driver
# -----------------------------------------------------------------------------
ifneq ($(FYT_PB1_MESA),panfrost)
FYT_PB1_REFUSED_GOALS := droid droidcore droidcore-unbundled dist_files bootimage systemimage \
    systemextimage vendorimage productimage superimage otapackage target-files-package updatepackage \
    fyt-bootimage
FYT_PB1_REFUSED_IMAGES := $(addprefix $(PRODUCT_OUT)/,boot.img boot.part.img system.img system_ext.img \
    vendor.img product.img super.img)
FYT_PB1_MESSAGE := fyt: FYT_PB1_MESA := $(FYT_PB1_MESA) builds no GLES driver; only the pre-product \
    `m nothing` route is allowed until PB-1 selects panfrost (manifests/README.md)
ifneq ($(filter $(FYT_PB1_REFUSED_GOALS) $(FYT_PB1_REFUSED_IMAGES),$(MAKECMDGOALS)),)
$(error $(FYT_PB1_MESSAGE); refused goal(s): $(filter $(FYT_PB1_REFUSED_GOALS) $(FYT_PB1_REFUSED_IMAGES),$(MAKECMDGOALS)))
endif
FYT_PB1_REFUSE := $(call intermediates-dir-for,PACKAGING,fyt_pb1_refuse)/refused
.PHONY: $(FYT_PB1_REFUSE)
$(FYT_PB1_REFUSE): PRIVATE_MESSAGE := $(FYT_PB1_MESSAGE)
$(FYT_PB1_REFUSE):
	@echo '$(PRIVATE_MESSAGE)' >&2
	@false
$(FYT_PB1_REFUSED_GOALS) $(FYT_PB1_REFUSED_IMAGES): $(FYT_PB1_REFUSE)
endif

endif
