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

# true: ADB enabled at boot and Wi-Fi ADB on port 5555 (system-dev.prop). For development only.
FYT_DEV_ACCESS ?= false
