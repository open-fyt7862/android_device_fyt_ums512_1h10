#
# SPDX-License-Identifier: Apache-2.0
#
# Project components (kernel-5.15/specs/android-vendor.md §2.2) and their gated parts. Module
# behaviour, .rc files, VINTF fragments and component policy belong to the components; this file
# only selects modules. Policy directories are added in BoardConfig.mk from the same switches.
#

# -----------------------------------------------------------------------------
# Always built
# -----------------------------------------------------------------------------
# agdspd: AGDSP loader, vendor.agdsp.state (agdsp-audio.md §2). `agdsp.conf` is the AU-V1-checked
# config; on a `user` build the shipped template fails that check until MS-4 fills it.
# Reverse-camera base modules are fail-closed. reversecam-adapters.mk selects only fixed overriding
# variants after their hardware gates close.
# fyt-modload, fyt-deadline: integration helpers in this device tree (init-selinux.md §3.1).
PRODUCT_PACKAGES += \
    agdspd \
    agdsp.conf \
    fyt-modload \
    fyt-deadline

ifneq ($(FYT_GATE_REVERSECAM_CAPTURE),true)
PRODUCT_PACKAGES += vendor.librehu.reversecam-service
endif
ifneq ($(FYT_GATE_REVERSECAM_DISPLAY),true)
PRODUCT_PACKAGES += reverseview
endif
PRODUCT_PACKAGES += $(REVERSECAM_ADAPTER_PACKAGES)

# fytmcud: exactly one variant (FYT_MCU_VARIANT in lineage_ums512_1h10.mk). `fytmcud_fmwl1`
# also carries `overrides: ["fytmcud"]`; BoardConfig.mk still fails if both are listed.
PRODUCT_PACKAGES += $(FYT_FYTMCUD_PACKAGE)

# -----------------------------------------------------------------------------
# Gated: LibreHU-service (PIN-1). Its product makefile adds the app, privapp-permissions and
# seapp_contexts. It must not add a fytmcud module: the variant is selected above.
# -----------------------------------------------------------------------------
ifeq ($(FYT_WITH_LIBREHU_SERVICE),true)
$(call fyt-require-file,$(FYT_LIBREHU_PRODUCT_MK),LibreHU-service product makefile from kernel-5.15/android/librehu/)
$(call fyt-require-file,$(DEVICE_PATH)/permissions/org.librehu.i2c4.xml,LibreHU i2c4 OEM-group permission)
PRODUCT_COPY_FILES += \
    $(DEVICE_PATH)/permissions/org.librehu.i2c4.xml:$(TARGET_COPY_OUT_SYSTEM_EXT)/etc/permissions/org.librehu.i2c4.xml
include $(FYT_LIBREHU_PRODUCT_MK)
endif

# -----------------------------------------------------------------------------
# Gated: FM radio (RD-1). The HAL package ships its .rc, VINTF fragment and feature XML.
# -----------------------------------------------------------------------------
ifeq ($(FYT_WITH_FM_RADIO),true)
PRODUCT_PACKAGES += $(FYT_FM_PACKAGES)
endif
