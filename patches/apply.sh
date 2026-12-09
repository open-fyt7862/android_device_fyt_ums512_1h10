#!/usr/bin/env bash
# Apply the pin-specific Android patches to a LineageOS 22.2 checkout. Patches are staged but not committed.
set -euo pipefail
TOP=${1:-}
[ -n "$TOP" ] && [ -d "$TOP/.repo" ] || { echo "usage: patches/apply.sh <lineage-tree>" >&2; exit 2; }
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)

apply_series() {
    local rel=$1 expected=$2 patch_dir=$3 repo="$TOP/$1"
    [ -d "$repo/.git" ] || { echo "missing git project: $repo" >&2; exit 1; }
    [ "$(git -C "$repo" rev-parse HEAD)" = "$expected" ] || {
        echo "$rel: HEAD differs from required input $expected" >&2; exit 1;
    }
    [ -z "$(git -C "$repo" status --porcelain --untracked-files=all)" ] || {
        echo "$rel: project has local changes" >&2; exit 1;
    }
    local patches=("$HERE/$patch_dir"/*.patch)
    [ -e "${patches[0]}" ] || { echo "$rel: no patches in $patch_dir" >&2; exit 1; }
    for patch in "${patches[@]}"; do
        git -C "$repo" apply --check "$patch"
        git -C "$repo" apply --index "$patch"
        echo "applied $rel/$(basename "$patch")"
    done
}

apply_series hardware/interfaces 722793b7c3188e0debfa44c30948082a35dbbd0d hardware/interfaces
apply_series system/core bcb8623207cf6e7a51876a891d8b7ad3d04fd8c2 system/core
apply_series external/minigbm d95af8df99a05bcb8679a54dc3ab8e5cd312b38e external/minigbm

echo "Android patches staged; review and commit each project before building"
