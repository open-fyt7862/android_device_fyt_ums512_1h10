#!/bin/bash
#
# SPDX-FileCopyrightText: 2016 The CyanogenMod Project
# SPDX-FileCopyrightText: 2017-2024 The LineageOS Project
# SPDX-License-Identifier: Apache-2.0
#
# Extract the FYT system blobs listed in proprietary-files.txt into vendor/fyt/ums512_1h10.
#
# Source (first argument) can be:
#   - a directory that contains system/ (e.g. a dump of the stock system.img), or
#   - the stock system.img itself (raw ext4, e.g. the stock system.img): the listed files are pulled
#     out with debugfs (e2fsprogs), no root/loop mount needed, or
#   - adb (default; needs root on the unit, NOT recommended - the unit runs Magisk and FYT files
#     may differ from the selected unit's official build; its sha1 pins will flag that).
# Stock system.img is system-as-root: blobs live under /system/... inside the image.
#

set -e

DEVICE=ums512_1h10
VENDOR=fyt

# Load extract_utils and do some sanity checks
MY_DIR="${BASH_SOURCE%/*}"
if [[ ! -d "${MY_DIR}" ]]; then MY_DIR="${PWD}"; fi

ANDROID_ROOT="${MY_DIR}/../../.."

# Keep XML blobs byte-identical (21 otherwise moves leading comments in front of the XML header).
export TARGET_DISABLE_XML_FIXING=true

# LineageOS 21 moved extract_utils.sh from vendor/lineage/build/tools/ to tools/extract-utils/.
HELPER="${ANDROID_ROOT}/tools/extract-utils/extract_utils.sh"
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
    mkdir -p "${ANDROID_ROOT}/${OUTDIR}"
    export PRODUCTMK="${ANDROID_ROOT}/${OUTDIR}/${DEVICE}-vendor.mk"
    export ANDROIDBP="${ANDROID_ROOT}/${OUTDIR}/Android.bp"
    export ANDROIDMK="${ANDROID_ROOT}/${OUTDIR}/Android.mk"
    export BOARDMK="${ANDROID_ROOT}/${OUTDIR}/BoardConfigVendor.mk"
}
UNIT=$(fyt_default_unit || true)  # empty with several units and no lunch: --unit decides

# Default to sanitizing the vendor folder before extraction
CLEAN_VENDOR=true

SECTION=
KANG=

while [ "${#}" -gt 0 ]; do
    case "${1}" in
        -n | --no-cleanup )
                CLEAN_VENDOR=false
                ;;
        -k | --kang )
                KANG="--kang"
                ;;
        -u | --unit )
                UNIT="${2}"; shift
                ;;
        -s | --section )
                SECTION="${2}"; shift
                CLEAN_VENDOR=false
                ;;
        * )
                SRC="${1}"
                ;;
    esac
    shift
done

LIST="${MY_DIR}/units/${UNIT}/proprietary-files.txt"
[ -f "${LIST}" ] || { echo "no unit ${UNIT} (missing ${LIST})"; exit 1; }
echo "Unit ${UNIT}: pins from ${LIST}"

if [ -z "${SRC}" ]; then
    SRC="adb"
fi

# Raw ext4 system.img -> stage only the listed files with debugfs.
if [ -f "${SRC}" ] && [[ "${SRC}" == *.img ]]; then
    if ! command -v debugfs > /dev/null; then
        echo "debugfs (e2fsprogs) is required to read ${SRC}"
        exit 1
    fi
    STAGE_DIR="$(mktemp -d)"
    trap 'rm -rf "${STAGE_DIR}"' EXIT
    echo "Staging blobs from ${SRC} into ${STAGE_DIR}"
    grep -E -v '(^#|^[[:space:]]*$)' "${LIST}" | while read -r line; do
        spec="${line%%|*}"     # drop |sha1 pin
        spec="${spec#-}"       # drop package marker
        spec="${spec%%;*}"     # drop ;PRESIGNED etc.
        src_path="${spec%%:*}" # src[:dst]
        mkdir -p "${STAGE_DIR}/system/$(dirname "${src_path}")"
        debugfs -R "dump -p /system/${src_path} ${STAGE_DIR}/system/${src_path}" "${SRC}" \
            > /dev/null 2>&1 || echo "  missing in image: /system/${src_path}"
    done
    SRC="${STAGE_DIR}"
fi

# One blob is modified, every other file keeps the sha1 pinned in proprietary-files.txt.
# 21 calls blob_fixup for each file and treats return 1 as "no fixup"; blob_fixup_dry calls it with an
# empty $2 and needs return 0 for each file that has a fixup.
#   lib{,64}/libls_power_manager_native.so: NEEDED libfyt_libbase_shim.so (common/shims/libfyt_libbase_shim,
#   review R3 A4: Android 10 MappedFile::FromFd(int, ...) is gone from 14 libbase). The vendor repo
#   ships extracted files, so this takes effect only after extract-files.sh is re-run and the vendor
#   repo is regenerated; then add the fixed-up sha1 as a second pin ("|<stock sha1>|<fixed sha1>").
function blob_fixup() {
    case "${1}" in
        lib/libls_power_manager_native.so | lib64/libls_power_manager_native.so)
            [ "${2}" = "" ] && return 0
            grep -q "libfyt_libbase_shim.so" "${2}" || "${PATCHELF}" --add-needed "libfyt_libbase_shim.so" "${2}"
            ;;
        *)
            return 1
            ;;
    esac

    return 0
}

function blob_fixup_dry() {
    blob_fixup "$1" ""
}

# Initialize the helper
setup_vendor "${DEVICE}" "${VENDOR}" "${ANDROID_ROOT}" false "${CLEAN_VENDOR}"
fyt_unit_outdir

extract "${LIST}" "${SRC}" "${KANG}" --section "${SECTION}"

"${MY_DIR}/setup-makefiles.sh" --unit "${UNIT}"
