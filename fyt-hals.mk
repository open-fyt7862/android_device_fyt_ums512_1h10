#
# SPDX-License-Identifier: Apache-2.0
#
# AN-1 HAL set (kernel-5.15/specs/android-vendor.md §2.1). Every module ships its own
# vintf_fragments; the device manifest.xml adds nothing for them (§2.4, init-selinux.md §5).
# Nothing from §2.3 is listed here; BoardConfig.mk rejects a build that picks one up elsewhere.
#
# Project modules are built from their copied `external/` submodules; a missing copy fails product
# configuration before Soong.
#

# -----------------------------------------------------------------------------
# Graphics: drm_hwcomposer HWC3 + minigbm + Mesa Panfrost behind PB-1 (G-1, G-2, G-4, PB-1)
# -----------------------------------------------------------------------------
PRODUCT_PACKAGES += \
    android.hardware.composer.hwc3-service.drm \
    android.hardware.graphics.allocator-service.minigbm

ifeq ($(FYT_MINIGBM_MAPPER),stablec)
PRODUCT_PACKAGES += mapper.minigbm
else
PRODUCT_PACKAGES += android.hardware.graphics.mapper@4.0-impl.minigbm
endif

# Mesa GLES only with the PB-1 experiment (FYT_PB1_MESA := panfrost). Module names as defined by
# android/Android.mk at the freedesktop pin 65315b54f0d5 (GLES only, no Vulkan). The `aosp` fallback,
# lineage-22.2's own external/mesa3d, defines none of them, so nothing is listed there.
FYT_MESA_PACKAGES := \
    libEGL_mesa \
    libGLESv1_CM_mesa \
    libGLESv2_mesa \
    libgallium_dri
ifeq ($(FYT_PB1_MESA),panfrost)
PRODUCT_PACKAGES += $(FYT_MESA_PACKAGES)
PRODUCT_VENDOR_PROPERTIES += \
    ro.hardware.egl=mesa
endif

# -----------------------------------------------------------------------------
# Audio and Bluetooth
# -----------------------------------------------------------------------------
# Audio core is the fail-closed project binary; the patched com.android.hardware.audio APEX keeps
# only the AOSP effect provider and its libraries (agdsp-audio.md §3). SoundDose is a child interface,
# not a separately registered HAL. Bluetooth HCI stays off by default until BT-A1.
PRODUCT_PACKAGES += \
    com.android.hardware.audio \
    android.hardware.audio.service-aidl.fyt \
    android.hardware.bluetooth-service.fyt \
    android.hardware.bluetooth.audio-impl

# -----------------------------------------------------------------------------
# Wi-Fi: AOSP AIDL HAL with the fallback legacy HAL (no vendor libwifi-hal), wpa_supplicant_8
# -----------------------------------------------------------------------------
PRODUCT_PACKAGES += \
    android.hardware.wifi-service \
    wpa_supplicant \
    hostapd

PRODUCT_COPY_FILES += \
    external/wpa_supplicant_8/wpa_supplicant/wpa_supplicant_template.conf:$(TARGET_COPY_OUT_VENDOR)/etc/wifi/wpa_supplicant.conf

# -----------------------------------------------------------------------------
# Security: software KeyMint (+ secureclock, sharedsecret) and Gatekeeper; no TEE (§1 release rules)
# -----------------------------------------------------------------------------
PRODUCT_PACKAGES += \
    android.hardware.security.keymint-service \
    com.android.hardware.gatekeeper.nonsecure

# -----------------------------------------------------------------------------
# Platform HALs. AOSP examples, plus android.hardware.light-service.sprd: the only module used from
# hardware/sprd (sprd-oss-devs 6393a7a3b470). That pin's Soong namespace also holds the unused HIDL
# package vendor.fpsensor.hardware.fpsensorhidlsvc@2.0; its root Android.mk, enabled by the namespace
# below, defines the Android.mk-only static library lib_driver_cmd_sprdwl, which nothing selects
# (BOARD_WPA_SUPPLICANT_PRIVATE_LIB stays unset; BoardConfig.mk Wi-Fi block).
# -----------------------------------------------------------------------------
PRODUCT_PACKAGES += \
    android.hardware.health-service.example \
    android.hardware.power-service.example \
    com.android.hardware.thermal \
    android.hardware.usb-service.example \
    android.hardware.light-service.sprd \
    android.hardware.drm-service.clearkey

PRODUCT_SOONG_NAMESPACES += \
    hardware/sprd

# media.c2: software codecs from the com.android.media.swcodec APEX only; no vendor entry (MS-1, V-2).

# -----------------------------------------------------------------------------
# Feature declarations. Only hardware this build drives: Wi-Fi, Bluetooth (+LE) and USB host.
# Intentionally absent (§2.3): telephony, camera, GPS/location, sensors, vibrator, NFC, IR,
# fingerprint/face, Vulkan, USB accessory/gadget.
# -----------------------------------------------------------------------------
PRODUCT_COPY_FILES += \
    frameworks/native/data/etc/android.hardware.wifi.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.wifi.xml \
    frameworks/native/data/etc/android.hardware.bluetooth.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth.xml \
    frameworks/native/data/etc/android.hardware.bluetooth_le.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.bluetooth_le.xml \
    frameworks/native/data/etc/android.hardware.usb.host.xml:$(TARGET_COPY_OUT_VENDOR)/etc/permissions/android.hardware.usb.host.xml
