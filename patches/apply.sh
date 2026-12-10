#!/usr/bin/env bash
# Apply the pin-specific Android patches to a LineageOS 22.2 checkout (patches/apply.py apply).
# The patches are staged, not committed. A second run is a no-op; any drift from the recorded
# input or result trees (patches/series.lock) fails without touching the project.
set -euo pipefail
TOP=${1:-}
[ -n "$TOP" ] && [ -d "$TOP/.repo" ] || { echo "usage: patches/apply.sh <lineage-tree>" >&2; exit 2; }
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)
exec python3 "$HERE/apply.py" apply --top "$TOP"
