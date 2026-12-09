#!/system/bin/sh
# Bring-up only: after a /data wipe, put the home Wi-Fi network into the shared Wi-Fi store so the unit
# joins it by itself and Wi-Fi ADB (port 5555) is reachable without using the screen. The 2026-12-09 first
# boot could not be used to type a password (the screen kept switching between two home apps).
# The network file is prebuilt/wifi/WifiConfigStore.xml in the device tree (git-ignored, holds the password).
# Runs from init.fyt.rc on post-fs-data, after init.rc created /data/misc/wifi, before system_server starts.
# Does nothing if a store already exists, so networks saved later on the unit are never overwritten.
SRC=/system/etc/fyt/WifiConfigStore.xml
DST=/data/misc/wifi/WifiConfigStore.xml
[ -f "$SRC" ] || exit 0
[ -e "$DST" ] && exit 0
cp "$SRC" "$DST.tmp" || exit 1
chown system:system "$DST.tmp"
chmod 0600 "$DST.tmp"
mv "$DST.tmp" "$DST"
restorecon "$DST"
log -t fyt_wifi_seed "seeded $DST"
exit 0
