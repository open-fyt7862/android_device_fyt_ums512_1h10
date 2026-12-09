#
# SPDX-License-Identifier: Apache-2.0
#
# Files installed by path: module load lists, board init files and the stock files carried
# byte-identical. Each source is checked here so a missing input fails at product config time
# instead of producing an image without it.
#

# -----------------------------------------------------------------------------
# Kernel module groups (android-vendor.md §3; init-selinux.md §3.2). The .ko files themselves are
# BOARD_VENDOR_KERNEL_MODULES (BoardConfig.mk). fyt-modload reads /vendor/lib/modules/<list>.
# -----------------------------------------------------------------------------
FYT_MODULE_LISTS := m0.list m1.list m2.list
$(foreach f,$(FYT_MODULE_LISTS) fyt.modules.rc,\
  $(call fyt-require-file,$(FYT_KERNEL_STAGE)/modules/$(f),gen-modules-rc.py output))

PRODUCT_COPY_FILES += \
    $(foreach f,$(FYT_MODULE_LISTS),$(FYT_KERNEL_STAGE)/modules/$(f):$(TARGET_COPY_OUT_VENDOR)/lib/modules/$(f)) \
    $(FYT_KERNEL_STAGE)/modules/fyt.modules.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/fyt.modules.rc

# -----------------------------------------------------------------------------
# Board init files (rootdir/, owned by the init-selinux integration; sepolicy/README.md §1)
#   init/hw/init.ums512_1h10.rc  board .rc (init-selinux.md §3.2)
#   ueventd.ums512_1h10.rc       node and sysfs ownership (init-selinux.md §4.2); Android 15 with
#                                first API 29 reads only /vendor/etc/ueventd.rc from vendor
#   fstab.ums512_1h10            second-stage fstab (init-selinux.md §2)
#   fstab.ums512_1h10.ramdisk    the five first-stage lines only (boot-image.md §7.2, V-RD-01),
#                                installed as /fstab.ums512_1h10 in the boot ramdisk
# -----------------------------------------------------------------------------
FYT_ROOTDIR := $(DEVICE_PATH)/rootdir/etc
$(foreach f,init/hw/init.ums512_1h10.rc ueventd.ums512_1h10.rc fstab.ums512_1h10 fstab.ums512_1h10.ramdisk,\
  $(call fyt-require-file,$(FYT_ROOTDIR)/$(f),board init file))

# Bluetooth path B adds ueventd.fyt-bt-path-b.rc, whose install location UE-1 has not fixed yet.
ifeq ($(BOARD_BT_PATH_B),true)
$(error fyt: BOARD_BT_PATH_B := true has no install location for rootdir/etc/ueventd.fyt-bt-path-b.rc until UE-1)
endif

PRODUCT_COPY_FILES += \
    $(FYT_ROOTDIR)/init/hw/init.ums512_1h10.rc:$(TARGET_COPY_OUT_VENDOR)/etc/init/hw/init.ums512_1h10.rc \
    $(FYT_ROOTDIR)/ueventd.ums512_1h10.rc:$(TARGET_COPY_OUT_VENDOR)/etc/ueventd.rc \
    $(FYT_ROOTDIR)/fstab.ums512_1h10:$(TARGET_COPY_OUT_VENDOR)/etc/fstab.ums512_1h10 \
    $(FYT_ROOTDIR)/fstab.ums512_1h10.ramdisk:$(TARGET_COPY_OUT_RAMDISK)/fstab.ums512_1h10

# -----------------------------------------------------------------------------
# Stock files, byte-identical (android-vendor.md §4; hashes checked by V-AV-04). Nothing else from
# the stock vendor image. Partition firmware (wcnmodem, gnssmodem, l_agdsp) is read in place.
# -----------------------------------------------------------------------------
FYT_STOCK_FILES := \
    etc/wifi_board_config.ini \
    etc/wifi_board_config_aa.ini \
    etc/bluetooth/bt_configure_pskey.ini \
    etc/bluetooth/bt_configure_pskey_aa.ini \
    etc/bluetooth/bt_configure_rf.ini \
    etc/bluetooth/bt_configure_rf_aa.ini
$(foreach f,$(FYT_STOCK_FILES),\
  $(call fyt-require-file,$(FYT_STOCK_FILES_DIR)/vendor/$(f),stock file extracted from work/kernel-5.15/stock-files/))

PRODUCT_COPY_FILES += \
    $(foreach f,$(FYT_STOCK_FILES),$(FYT_STOCK_FILES_DIR)/vendor/$(f):$(TARGET_COPY_OUT_VENDOR)/$(f))
