#!/bin/bash
#
# Copyright (C) 2016 The CyanogenMod Project
# Copyright (C) 2017-2020 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Writes vendor/fyt/ums512_1h10/{ums512_1h10-vendor.mk,Android.mk,Android.bp,BoardConfigVendor.mk}
# from proprietary-files.txt (LineageOS 17.1 extract-utils).
#

set -e

DEVICE=ums512_1h10
VENDOR=fyt

INITIAL_COPYRIGHT_YEAR=2026

# Load extract_utils and do some sanity checks
MY_DIR="${BASH_SOURCE%/*}"
if [[ ! -d "${MY_DIR}" ]]; then MY_DIR="${PWD}"; fi

LINEAGE_ROOT="${MY_DIR}"/../../..

HELPER="${LINEAGE_ROOT}/vendor/lineage/build/tools/extract_utils.sh"
if [ ! -f "${HELPER}" ]; then
    echo "Unable to find helper script at ${HELPER}"
    exit 1
fi
source "${HELPER}"

# Initialize the helper
setup_vendor "${DEVICE}" "${VENDOR}" "${LINEAGE_ROOT}"

# Warning headers and guards
write_headers

# true = treble-compatible paths (system blobs go to $(TARGET_COPY_OUT_SYSTEM))
write_makefiles "${MY_DIR}/proprietary-files.txt" true

# Finish
write_footers
