#!/system/bin/sh
# Setup after boot. Started by init.fyt.rc as a oneshot service on sys.boot_completed=1.
#
# Every boot (cheap, idempotent):
#  0. Doze off. FYT's prebuilt vendor overlay sets config_dozeComponent to SystemUI's DozeService, so a
#     goToSleep from com.syu.ms at ACC off became "Dozing" instead of asleep, the SoC never suspended and
#     the MCU cut power. Our device overlay can't win over the vendor overlay, so turn the doze service off.
#  0b. Once, when com.android.launcher3 first comes from /product (LineageOS's Trebuchet) on a unit that
#     ran an earlier build with FYT's /oem Launcher3: clear the launcher's data, so Trebuchet starts from
#     its own default layout instead of FYT's launcher database.
#
# Once after a /data wipe (persist.fyt.firstboot_done):
#  1. Make the chosen launcher the home app: org.librehu.launcher if installed, else LineageOS's
#     Trebuchet (com.android.launcher3). Then turn off the shared and per-unit FYT app lists
#     (reversible: pm enable <pkg>), including FYT's car launcher com.android.launcher4.
#  2. Hide the battery icon (hard-wired unit).
#  3. Apply the per-unit bezel margin from ro.fyt.unit.overscan.
LOG="log -t fyt_firstboot"

# pm needs the package manager service; it is up by boot_completed, but be patient once.
i=0
while ! pm path android >/dev/null 2>&1; do
    i=$((i + 1)); [ $i -gt 30 ] && { $LOG "package manager not ready, giving up"; exit 1; }
    sleep 2
done

# 0. Doze off (every boot).
pm disable com.android.systemui/.doze.DozeService >/dev/null 2>&1
settings put secure doze_enabled 0 >/dev/null 2>&1
settings put secure doze_always_on 0 >/dev/null 2>&1

# 0b. Launcher moved from FYT's /oem copy to Trebuchet (once).
if [ "$(getprop persist.fyt.launcher_src)" != "product" ] && pm path com.android.launcher3 2>/dev/null | grep -q '^package:/product/'; then
    if [ "$(getprop persist.fyt.firstboot_done)" = "1" ]; then
        pm clear com.android.launcher3 >/dev/null 2>&1 && $LOG "cleared launcher data left by FYT's Launcher3"
    fi
    setprop persist.fyt.launcher_src product
fi

[ "$(getprop persist.fyt.firstboot_done)" = "1" ] && exit 0

# 1. Home app, then the FYT apps to turn off.
home=com.android.launcher3
pm path org.librehu.launcher >/dev/null 2>&1 && home=org.librehu.launcher
home_ok=0
if pm path "$home" >/dev/null 2>&1 && cmd role add-role-holder android.app.role.HOME "$home" 0 >/dev/null 2>&1; then
    home_ok=1
    $LOG "HOME role -> $home"
else
    $LOG "could not make $home the home app"
fi

for LIST in /system/etc/fyt/apps-disabled-common.txt /system/etc/fyt/apps-disabled-unit.txt; do
    [ -f "$LIST" ] || continue
    grep -v -E '^[[:space:]]*(#|$)' "$LIST" | while read -r pkg; do
        # never leave the unit without a home app
        if [ "$pkg" = "com.android.launcher4" ] && [ "$home_ok" != "1" ]; then
            $LOG "keeping $pkg: no other home app set"
            continue
        fi
        if pm path "$pkg" >/dev/null 2>&1; then
            pm disable-user --user 0 "$pkg" >/dev/null 2>&1 && $LOG "disabled $pkg" || $LOG "could not disable $pkg"
        fi
    done
done

# 2. No battery.
settings put secure icon_blacklist battery >/dev/null 2>&1 && $LOG "battery icon hidden"

# 3. Unit-specific bezel margin. The unit property is required by tools/unit/check-unit.py.
overscan=$(getprop ro.fyt.unit.overscan)
if echo "$overscan" | grep -q -E '^-?[0-9]+,-?[0-9]+,-?[0-9]+,-?[0-9]+$'; then
    wm overscan "$overscan" >/dev/null 2>&1 && $LOG "overscan $overscan"
else
    $LOG "invalid or missing ro.fyt.unit.overscan: $overscan"
fi

setprop persist.fyt.firstboot_done 1
$LOG "done"
exit 0
