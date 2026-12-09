#!/bin/bash
#
# Copyright (C) 2016 The CyanogenMod Project
# Copyright (C) 2017-2020 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Writes vendor/fyt/ums512_1h10/units/<unit>/{ums512_1h10-vendor.mk,Android.mk,Android.bp,BoardConfigVendor.mk}
# from units/<unit>/proprietary-files.txt (LineageOS 17.1 extract-utils).
# usage: setup-makefiles.sh [--unit <name>]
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

# Unit: --unit <name>, else the lunch target, else the only unit.
fyt_default_unit() {
    # The lunch target (TARGET_PRODUCT=lineage_<unit>), else the only unit if there is just one.
    if [ -n "${TARGET_PRODUCT:-}" ] && [ -d "${MY_DIR}/units/${TARGET_PRODUCT#lineage_}" ]; then
        echo "${TARGET_PRODUCT#lineage_}"; return
    fi
    local units=("${MY_DIR}"/units/*/BoardConfig.mk)
    [ "${#units[@]}" -eq 1 ] && [ -f "${units[0]}" ] && basename "$(dirname "${units[0]}")"
}
# Point extract_utils at vendor/fyt/ums512_1h10/units/<unit> instead of vendor/fyt/ums512_1h10.
fyt_unit_outdir() {
    export OUTDIR="vendor/${VENDOR}/${DEVICE}/units/${UNIT}"
    mkdir -p "${LINEAGE_ROOT}/${OUTDIR}"
    export PRODUCTMK="${LINEAGE_ROOT}/${OUTDIR}/${DEVICE}-vendor.mk"
    export ANDROIDBP="${LINEAGE_ROOT}/${OUTDIR}/Android.bp"
    export ANDROIDMK="${LINEAGE_ROOT}/${OUTDIR}/Android.mk"
    export BOARDMK="${LINEAGE_ROOT}/${OUTDIR}/BoardConfigVendor.mk"
}
UNIT=$(fyt_default_unit || true)  # empty with several units and no lunch: --unit decides
[ "${1:-}" = "--unit" ] && UNIT="${2}"
LIST="${MY_DIR}/units/${UNIT}/proprietary-files.txt"
[ -f "${LIST}" ] || { echo "no unit ${UNIT} (missing ${LIST})"; exit 1; }

# Initialize the helper
setup_vendor "${DEVICE}" "${VENDOR}" "${LINEAGE_ROOT}"
fyt_unit_outdir

# Warning headers and guards
write_headers

# true = treble-compatible paths (system blobs go to $(TARGET_COPY_OUT_SYSTEM))
write_makefiles "${LIST}" true

# Finish
write_footers

# Edit a generated file in place (plain sed + mv: works with GNU and BSD sed).
fyt_sed_inplace() {
    sed "${1}" "${2}" > "${2}.fyt-tmp" && mv "${2}.fyt-tmp" "${2}"
}

# write_headers names the Soong namespace vendor/<vendor>/<device>; the unit's Android.bp is one level down.
fyt_sed_inplace "s#^    vendor/${VENDOR}/${DEVICE}\$#    ${OUTDIR}#" "${PRODUCTMK}"

# write_headers guards Android.mk with TARGET_DEVICE, which every unit shares (ums512_1h10), so with two units
# both Android.mk files would define the same modules. Guard by the unit's lunch product instead.
FYT_MK_GUARD="ifeq (\$(TARGET_PRODUCT),lineage_${UNIT})"
fyt_sed_inplace "s#^ifeq (\$(TARGET_DEVICE),${DEVICE})\$#${FYT_MK_GUARD}#" "${ANDROIDMK}"
if grep -q 'TARGET_DEVICE' "${ANDROIDMK}" || [ "$(grep -cxF "${FYT_MK_GUARD}" "${ANDROIDMK}")" != 1 ]; then
    echo "setup-makefiles: ${ANDROIDMK} must have exactly one '${FYT_MK_GUARD}' guard and no TARGET_DEVICE guard"
    exit 1
fi
