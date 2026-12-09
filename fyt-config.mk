#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Build options for ums512_1h10. These are the defaults; to change one, create fyt-config.local.mk next
# to this file (git-ignored) and set the variable there with := (it is read first, so ?= below keeps it).
#
# Example fyt-config.local.mk:
#   FYT_DEV_ACCESS := true
#   FYT_LAUNCHER := librehu
#   FYT_REMOVE_LINEAGE_APPS := AudioFX
#
# Read by BoardConfig.mk, device.mk and Android.mk (each includes it), so it may only set FYT_* variables.

# Which head unit to build for: a folder under units/ (unit.mk, pinned blobs, props) with its stock binaries in
# vendor/fyt/ums512_1h10/units/<unit>/. See README.md "Porting to another FYT 6315 unit".
FYT_UNIT ?= joying-jy-tq160n4g-1

# true: ADB enabled at boot and Wi-Fi ADB on port 5555 (system-dev.prop). For development only.
FYT_DEV_ACCESS ?= false

# Home app.
#   launcher3 = the plain Launcher3 that FYT ships as com.android.launcher3 (it also provides Recents).
#               LineageOS's Trebuchet has the same package name and can't install next to it. Install any
#               other launcher yourself and pick it as home.
#   librehu   = the LibreHU launcher as a privileged app and the default home app; needs
#               prebuilt/librehu/LibreHU-Launcher.apk (run prebuilt/fetch-librehu.sh).
# Either way FYT's car launcher (com.android.launcher4) is turned off at first boot.
FYT_LAUNCHER ?= launcher3

# LineageOS apps left out of the image (module names). Camera2 is LineageOS's camera app; the reverse
# camera is FYT's own (com.syu.us) and is not affected.
FYT_REMOVE_LINEAGE_APPS ?= AudioFX Camera2

# FYT apps turned off at first boot (one package per line; reversible with "adb shell pm enable <pkg>").
# FYT's apps live on FYT's own partition, which this build never rewrites, so they are disabled, not removed.
FYT_DISABLED_APPS_FILE ?= device/fyt/ums512_1h10/fyt-apps-disabled.txt

# true: FYT's settings app shows as "FYT Settings" instead of "Settings" (resource overlay; the app itself
# is not changed). English and other languages without their own translation only.
FYT_RENAME_FYT_SETTINGS ?= true
