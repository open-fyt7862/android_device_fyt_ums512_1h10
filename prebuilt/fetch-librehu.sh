#!/usr/bin/env bash
# Fetch the LibreHU launcher APK ('main' edition) into prebuilt/librehu/ and check it.
# AGPL-3.0 + attribution terms (https://github.com/LibreHU/LibreHU-Launcher-App); not committed here.
# `latest-main` is a moving tag and the LibreHU signing key changed on 2026-12-01, so both the file
# hash and the signing certificate are pinned. To move to a newer release, check it and update both.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
OUT="$HERE/librehu/LibreHU-Launcher.apk"
URL=https://github.com/LibreHU/LibreHU-Launcher-App/releases/download/latest-main/LibreHU-Launcher-main.apk
SHA256=32658ba80819e6fb3057697bfae2aaaa945baed372f34968fe48e4af03bd995e   # versionCode 106 (ad2a444-main)
CERT_SHA256=a6953f51d21979450cfe38729eb0b71b7642a3a2536f5fa806eed5fd7c42afc4   # CN=LibreHU Apps, O=LibreHU

mkdir -p "$(dirname "$OUT")"
if [ ! -f "$OUT" ] || [ "$(sha256sum "$OUT" 2>/dev/null | cut -d' ' -f1 || shasum -a 256 "$OUT" | cut -d' ' -f1)" != "$SHA256" ]; then
  curl -fsSL -o "$OUT.tmp" "$URL"
  mv "$OUT.tmp" "$OUT"
fi
got=$( (sha256sum "$OUT" 2>/dev/null || shasum -a 256 "$OUT") | cut -d' ' -f1)
[ "$got" = "$SHA256" ] || { echo "LibreHU launcher sha256 mismatch: $got (want $SHA256)" >&2; rm -f "$OUT"; exit 1; }
if command -v apksigner >/dev/null 2>&1; then
  apksigner verify --print-certs "$OUT" | grep -q "SHA-256 digest: $CERT_SHA256" || { echo "LibreHU certificate mismatch" >&2; exit 1; }
fi
echo "ok: $OUT"
