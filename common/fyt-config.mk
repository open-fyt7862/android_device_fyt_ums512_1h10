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
# Read through common/fyt-unit.mk (board, product and Android.mk), so it may only set FYT_* variables.
# The unit is not set here: it comes from the lunch target (lunch lineage_<unit>-ap2a-userdebug).

# true: ADB enabled at boot and Wi-Fi ADB on port 5555 (system-dev.prop). For development only.
FYT_DEV_ACCESS ?= false

# Home app.
#   trebuchet = LineageOS's launcher (com.android.launcher3), which also provides Recents. FYT's own
#               Launcher3 on /oem has the same package name; patch P11 skips it (ro.fyt.oem.skip_apps in
#               system.prop) so Trebuchet installs. Install any other launcher yourself and pick it as home.
#   librehu   = the LibreHU launcher as a privileged app and the default home app; needs
#               prebuilt/librehu/LibreHU-Launcher.apk (run prebuilt/fetch-librehu.sh). Trebuchet stays
#               installed for Recents.
# Either way FYT's car launcher (com.android.launcher4) is turned off at first boot.
FYT_LAUNCHER ?= trebuchet

# LineageOS apps left out of the image (module names). Aperture is LineageOS 21's camera app; the reverse
# camera is FYT's own (com.syu.us) and is not affected.
FYT_REMOVE_LINEAGE_APPS ?= AudioFX Aperture

# Unit-specific FYT apps turned off at first boot. Shared defaults remain in fyt-apps-disabled.txt;
# each unit adds only its hardware/runtime-specific packages here.
FYT_DISABLED_APPS_FILE ?= $(FYT_UNIT_DIR)/apps-disabled.txt

# true: FYT's settings app shows as "FYT Settings" instead of "Settings" (resource overlay; the app itself
# is not changed). English and other languages without their own translation only.
FYT_RENAME_FYT_SETTINGS ?= true
