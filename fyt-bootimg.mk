#
# SPDX-License-Identifier: Apache-2.0
#
# BOARD_CUSTOM_BOOTIMG_MK: build boot.img with the project packer (kernel-5.15/specs/android-vendor.md §1,
# boot-image.md §2). Included by build/make/core/Makefile in place of the AOSP mkbootimg rule.
#
# Inputs: $(INSTALLED_KERNEL_TARGET) (Image.reloc), $(INSTALLED_RAMDISK_TARGET) (lz4 legacy),
# $(BOARD_PREBUILT_DTBIMAGE_DIR)/$(FYT_UNIT_DTB) and the 32-byte recovery_dtbo from
# mkdtbo-empty.py. Outputs: $(INSTALLED_BOOTIMAGE_TARGET) and boot.part.img (padded to the
# partition), then check-bootimg.py with the same profile. V-PK-02 compares this boot.img with the
# standalone packer's output for the same inputs.
#

FYT_BOOTIMG_PY := python3
FYT_MKBOOT := $(FYT_TOOLS_DIR)/fyt-mkboot.py
FYT_MKDTBO_EMPTY := $(FYT_TOOLS_DIR)/mkdtbo-empty.py
FYT_CHECK_BOOTIMG := $(FYT_TOOLS_DIR)/check-bootimg.py
FYT_BOOTIMG_TOOLS := $(FYT_MKBOOT) $(FYT_MKDTBO_EMPTY) $(FYT_CHECK_BOOTIMG)
$(foreach t,$(FYT_BOOTIMG_TOOLS),$(call fyt-require-file,$(t),boot packer tool))

# Bootargs profile (boot-image.md §5.2): A for user, A-userdebug for userdebug. eng is refused.
ifeq ($(TARGET_BUILD_VARIANT),user)
FYT_BOOTARGS_PROFILE := A
else ifeq ($(TARGET_BUILD_VARIANT),userdebug)
FYT_BOOTARGS_PROFILE := A-userdebug
else
$(error fyt-bootimg: no bootargs profile for variant '$(TARGET_BUILD_VARIANT)')
endif

# --os-version is A.B.C (PLATFORM_VERSION_LAST_STABLE padded with .0 as mkbootimg does);
# --os-patch-level is PLATFORM_SECURITY_PATCH trimmed to YYYY-MM.
fyt-osv-words := $(subst ., ,$(PLATFORM_VERSION_LAST_STABLE))
FYT_OS_VERSION := $(word 1,$(fyt-osv-words)).$(or $(word 2,$(fyt-osv-words)),0).$(or $(word 3,$(fyt-osv-words)),0)
fyt-spl-words := $(subst -, ,$(PLATFORM_SECURITY_PATCH))
FYT_OS_PATCH_LEVEL := $(word 1,$(fyt-spl-words))-$(word 2,$(fyt-spl-words))
ifeq ($(filter 1 2 3,$(words $(fyt-osv-words))),)
$(error fyt-bootimg: PLATFORM_VERSION_LAST_STABLE '$(PLATFORM_VERSION_LAST_STABLE)' is not A[.B[.C]])
endif
ifneq ($(words $(fyt-spl-words)),3)
$(error fyt-bootimg: PLATFORM_SECURITY_PATCH '$(PLATFORM_SECURITY_PATCH)' is not YYYY-MM-DD)
endif

FYT_BOOTIMG_DTB := $(BOARD_PREBUILT_DTBIMAGE_DIR)/$(FYT_UNIT_DTB)
FYT_BOOTIMG_INTERMEDIATES := $(call intermediates-dir-for,PACKAGING,fyt_bootimg)
FYT_BOOTIMG_RDTBO := $(FYT_BOOTIMG_INTERMEDIATES)/rdtbo.img
FYT_BOOT_PART_IMAGE := $(PRODUCT_OUT)/boot.part.img

# Zero-entry recovery_dtbo (boot-image.md §4).
$(FYT_BOOTIMG_RDTBO): $(FYT_MKDTBO_EMPTY) $(FYT_CHECK_BOOTIMG)
	$(hide) mkdir -p $(dir $@)
	$(hide) $(FYT_BOOTIMG_PY) $(FYT_MKDTBO_EMPTY) -o $@

# The packer runs every check-bootimg.py rule before writing; the explicit check afterwards adds the
# embedded-DTB rules (V-BI-12, V-BI-13) and the partition image rule (V-BI-06).
# The kernel stage is verified again here: its bytes may have changed after configuration.
# PB-1: no boot image while FYT_PB1_MESA := aosp (no GLES driver; Android.mk refuses every other image).
$(INSTALLED_BOOTIMAGE_TARGET): PRIVATE_PB1_MESA := $(FYT_PB1_MESA)
$(INSTALLED_BOOTIMAGE_TARGET): PRIVATE_PROFILE := $(FYT_BOOTARGS_PROFILE)
$(INSTALLED_BOOTIMAGE_TARGET): PRIVATE_PART := $(FYT_BOOT_PART_IMAGE)
$(INSTALLED_BOOTIMAGE_TARGET): PRIVATE_STAGE_VERIFY := $(FYT_KERNEL_STAGE_VERIFY_CMD)
$(INSTALLED_BOOTIMAGE_TARGET): $(INSTALLED_KERNEL_TARGET) $(INSTALLED_RAMDISK_TARGET) \
        $(FYT_BOOTIMG_DTB) $(FYT_BOOTIMG_RDTBO) $(FYT_BOOTIMG_TOOLS) \
        $(FYT_STAGE_KERNEL) $(FYT_KERNEL_STAGE_MANIFEST)
	$(call pretty,"Target boot image (fyt-mkboot, profile $(PRIVATE_PROFILE)): $@")
	$(hide) if [ "$(PRIVATE_PB1_MESA)" != panfrost ]; then \
	    echo "fyt-bootimg: FYT_PB1_MESA := $(PRIVATE_PB1_MESA) builds no GLES driver; no boot image before PB-1" >&2; \
	    exit 1; fi
	$(hide) $(PRIVATE_STAGE_VERIFY)
	$(hide) mkdir -p $(dir $@) $(dir $(PRIVATE_PART))
	$(hide) $(FYT_BOOTIMG_PY) $(FYT_MKBOOT) \
	    --kernel $(INSTALLED_KERNEL_TARGET) \
	    --ramdisk $(INSTALLED_RAMDISK_TARGET) \
	    --dtb $(FYT_BOOTIMG_DTB) \
	    --bootargs-profile $(PRIVATE_PROFILE) \
	    --recovery-dtbo $(FYT_BOOTIMG_RDTBO) \
	    --os-version $(FYT_OS_VERSION) \
	    --os-patch-level $(FYT_OS_PATCH_LEVEL) \
	    -o $@ \
	    --part-out $(PRIVATE_PART)
	$(hide) $(FYT_BOOTIMG_PY) $(FYT_CHECK_BOOTIMG) $@ \
	    --profile $(PRIVATE_PROFILE) --dtb-checks --part $(PRIVATE_PART)

# boot.part.img is written by the boot.img rule above; this edge makes `m bootimage` deliver it.
$(FYT_BOOT_PART_IMAGE): $(INSTALLED_BOOTIMAGE_TARGET)
	$(hide) test -f $@

.PHONY: fyt-bootimage
fyt-bootimage: $(INSTALLED_BOOTIMAGE_TARGET) $(FYT_BOOT_PART_IMAGE)
bootimage: $(FYT_BOOT_PART_IMAGE)
