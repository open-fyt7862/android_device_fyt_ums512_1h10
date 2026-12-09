#!/usr/bin/env bash
# V-AV-01..07 driver (android-vendor.md §6; build-and-validation.md §5).
#
# Two clearly separate parts:
#   1. host-structural (always run, needs no Android build): check-android-device.py vintf on the
#      source tree, i.e. the device manifest, the project fragments, the device compatibility
#      matrices and the Android 15/16 FCM selection (V-AV-02 inventory, V-AV-05 consistency).
#   2. build gates (run only with --out, using tools built from the pinned tree:
#      `m checkvintf lpdump`):
#        V-AV-01/05  checkvintf --check-compat on the product out directory
#        V-AV-02     inventory of the built vendor/etc/vintf (via --vintf-dir)
#        V-AV-07     lpdump of the built super.img
#      Without --out each gate is reported as NOT RUN. NOT RUN is never a pass: --require-gates
#      turns it into exit 3 (use it in P6 exit runs).
#
# Usage:
#   check-vintf.sh --tree ROOT [--platform-version 15|16] [--meta-version M] [--with-fm]
#                  [--out PRODUCT_OUT] [--checkvintf BIN] [--lpdump BIN] [--require-gates]
#
# Exit: 0 pass (structural, plus every gate that ran), 1 failure, 2 usage, 3 gates not run with
# --require-gates. The checkvintf flags (--check-compat, --dirmap) are those of system/libvintf
# check_vintf.cpp; confirm them on the pinned tree before relying on a gate result.
set -euo pipefail

here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
tree="" out="" platform=15 meta="" fm=0 require=0
checkvintf="checkvintf" lpdump="lpdump"

usage() { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --tree) tree=${2:?}; shift 2 ;;
    --out) out=${2:?}; shift 2 ;;
    --platform-version) platform=${2:?}; shift 2 ;;
    --meta-version) meta=${2:?}; shift 2 ;;
    --with-fm) fm=1; shift ;;
    --checkvintf) checkvintf=${2:?}; shift 2 ;;
    --lpdump) lpdump=${2:?}; shift 2 ;;
    --require-gates) require=1; shift ;;
    -h|--help) usage ;;
    *) echo "check-vintf.sh: unknown argument $1" >&2; usage ;;
  esac
done
[ -n "$tree" ] || usage
case "$platform" in 15|16) ;; *) echo "check-vintf.sh: --platform-version 15|16" >&2; exit 2 ;; esac

py_args=(vintf --tree "$tree" --platform-version "$platform")
[ -n "$meta" ] && py_args+=(--meta-version "$meta")
[ "$fm" = 1 ] && py_args+=(--with-fm)
if [ -n "$out" ] && [ -d "$out/vendor/etc/vintf" ]; then
  py_args+=(--vintf-dir "$out/vendor/etc/vintf")
fi

status=0
echo "== host-structural: check-android-device.py ${py_args[*]}"
PYTHONDONTWRITEBYTECODE=1 python3 "$here/check-android-device.py" "${py_args[@]}" || status=1

not_run=()
if [ -z "$out" ]; then
  not_run=("V-AV-01/V-AV-05 checkvintf --check-compat" "V-AV-02 built-manifest inventory" "V-AV-07 lpdump super.img")
else
  echo "== gate V-AV-01/V-AV-05: $checkvintf --check-compat"
  if command -v "$checkvintf" >/dev/null 2>&1; then
    if "$checkvintf" --check-compat \
        --dirmap "/system:$out/system" --dirmap "/vendor:$out/vendor" \
        --dirmap "/system_ext:$out/system_ext" --dirmap "/product:$out/product"; then
      echo "V-AV-01/V-AV-05: PASS"
    else
      echo "V-AV-01/V-AV-05: FAIL"; status=1
    fi
  else
    not_run+=("V-AV-01/V-AV-05 ($checkvintf not found; m checkvintf)")
  fi
  [ -d "$out/vendor/etc/vintf" ] || not_run+=("V-AV-02 built-manifest inventory (no $out/vendor/etc/vintf)")
  echo "== gate V-AV-07: $lpdump $out/super.img"
  if [ -f "$out/super.img" ] && command -v "$lpdump" >/dev/null 2>&1; then
    tmp=$(mktemp)
    trap 'rm -f "$tmp"' EXIT
    if "$lpdump" "$out/super.img" > "$tmp" && \
        PYTHONDONTWRITEBYTECODE=1 python3 "$here/check-android-device.py" lpdump "$tmp"; then
      echo "V-AV-07: PASS"
    else
      echo "V-AV-07: FAIL"; status=1
    fi
  else
    not_run+=("V-AV-07 (no $out/super.img or $lpdump)")
  fi
fi

for g in "${not_run[@]+"${not_run[@]}"}"; do
  echo "GATE NOT RUN: $g"
done
if [ "$status" -ne 0 ]; then
  echo "check-vintf: FAIL"
  exit 1
fi
if [ "${#not_run[@]}" -gt 0 ]; then
  echo "check-vintf: structural PASS; ${#not_run[@]} build gate(s) NOT RUN (not a pass)"
  [ "$require" = 1 ] && exit 3
  exit 0
fi
echo "check-vintf: structural PASS and every build gate PASS"
