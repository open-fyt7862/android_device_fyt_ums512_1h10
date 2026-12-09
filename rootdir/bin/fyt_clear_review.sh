#!/system/bin/sh
# Bring-up workaround (2026-12-09 first boot): Android 10 requires a one-time "review permissions" approval
# before an app that targets Android 5.1 or older may start. FYT's apps in /oem target 4.2-4.4, so
# com.syu.ms (the MCU/CAN service) never starts and FYT's launcher loops with the review screen.
# This clears FLAG_PERMISSION_REVIEW_REQUIRED (1<<6) for every permission of every /oem app, through
# IPackageManager.updatePermissionFlags (transaction 27 on lineage-17.1). Needs the shell uid or system
# (GRANT/REVOKE_RUNTIME_PERMISSIONS). Run by hand over adb; the permanent fix is a framework patch.
for pkg in $(pm list packages -f | grep -E "=(/fem|/oem)/|^package:/fem/|^package:/oem/" | sed 's/.*=//'); do
    for perm in $(dumpsys package "$pkg" | grep REVIEW_REQUIRED | sed 's/^ *//; s/:.*//' | sort -u); do
        service call package 27 s16 "$perm" s16 "$pkg" i32 64 i32 0 i32 0 i32 0 >/dev/null
        echo "cleared $pkg $perm"
    done
done
