#!/usr/bin/env bash
# Apply the FYT compatibility patches to a LineageOS 21 source tree.
#
# usage: common/patches/apply.sh <lineage-root> [--check]
#   --check   only test that every patch applies (git apply --check), change nothing
#
# Each patch is a `git apply` patch against one repo project. They are applied
# with `git apply --index` (staged, not committed) so `git -C <project> diff --cached`
# shows exactly what changed and `git -C <project> reset --hard` undoes it.
# Commit them yourself (or `repo` topic branch) once the build is green.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
root=${1:?usage: $0 <lineage-root> [--check]}
mode=${2:-}

# project dir (relative to the LineageOS root)  ->  patch files, in order
declare -a order=(
  "system/core|system/core/0001-fyt-load-oem-props.patch"
  "system/core|system/core/0002-init-fatal-reboot-to-recovery.patch"
  "system/core|system/core/0003-fyt-usb-configfs-as-stock.patch"
  "system/sepolicy|system/sepolicy/0001-fyt-platform-types.patch"
  "frameworks/base|frameworks/base/0001-fyt-syu-ipc.patch"
  "frameworks/base|frameworks/base/0002-fyt-no-permission-review-for-system-apps.patch"
  "frameworks/base|frameworks/base/0003-fyt-p4-acc-power.patch"
  "frameworks/base|frameworks/base/0004-fyt-skip-oem-apps.patch"
  # TrebleDroid BPF tolerance (Apache-2.0, authors kept in each patch header): the stock 4.14 kernel has no
  # BPF JIT, and without 0002 netbpfload exits and init reboots the unit (reboot_on_failure).
  "packages/modules/Connectivity|packages/modules/Connectivity/0001-td-allow-failing-to-load-bpf-programs.patch"
  "packages/modules/Connectivity|packages/modules/Connectivity/0002-td-ignore-bpf-jit-sysctl-on-4.14.patch"
  "packages/modules/Connectivity|packages/modules/Connectivity/0003-td-revert-netd-abort-on-init-fail.patch"
  # TrebleDroid netd 0004: netd itself still exit(1)s when libnetd_updatable init fails; Connectivity 0003
  # only takes the abort out of the library. The two go together.
  "system/netd|system/netd/0001-td-dont-abort-on-cgroup-bpf-setup-fail.patch"
  # P1 puts com.syu.ipc into framework.jar; the boot jar package check (part of droidcore, so mka bacon)
  # rejects packages that aren't on its allow list.
  "build/soong|build/soong/0001-fyt-allow-com-syu-ipc-boot-jar-package.patch"
)

for entry in "${order[@]}"; do
  proj=${entry%%|*}
  patch=$here/${entry##*|}
  dir=$root/$proj
  [ -d "$dir/.git" ] || [ -f "$dir/.git" ] || { echo "not a git project: $dir" >&2; exit 1; }
  # Reverse check first: a patch that only adds lines still passes the forward check after it is applied,
  # and applying it twice duplicates code (2026-12-09 review R1 M1).
  if git -C "$dir" apply --check --reverse "$patch" 2>/dev/null; then
    echo "already applied: $proj <- ${entry##*|}"
  elif git -C "$dir" apply --check "$patch" 2>/dev/null; then
    if [ "$mode" = "--check" ]; then
      echo "ok (would apply): $proj <- ${entry##*|}"
    else
      git -C "$dir" apply --index "$patch"
      echo "applied: $proj <- ${entry##*|}"
    fi
  else
    echo "FAILED: $proj <- ${entry##*|} (run: git -C $dir apply -v --reject $patch)" >&2
    exit 1
  fi
done
