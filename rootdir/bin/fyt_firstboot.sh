#!/system/bin/sh
# Setup after boot. Started by init.fyt.rc as a oneshot service on sys.boot_completed=1.
#
# Every boot (cheap, idempotent):
#  0. Doze off. FYT's prebuilt vendor overlay sets config_dozeComponent to SystemUI's DozeService, so a
#     goToSleep from com.syu.ms at ACC off became "Dozing" instead of asleep, the SoC never suspended and
#     the MCU cut power. Our device overlay can't win over the vendor overlay, so turn the doze service off.
#
# Once after a /data wipe (persist.fyt.firstboot_done):
#  1. Make the chosen launcher the home app: org.librehu.launcher if installed, else FYT's
#     com.android.launcher3. Then turn off the FYT apps in /system/etc/fyt/apps-disabled.txt
#     (reversible: pm enable <pkg>), including FYT's car launcher com.android.launcher4.
#  2. Hide the battery icon (hard-wired unit).
#  3. Screen margin for the bezel (16 px left and right).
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

LIST=/system/etc/fyt/apps-disabled.txt
if [ -f "$LIST" ]; then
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
fi

# 2. No battery.
settings put secure icon_blacklist battery >/dev/null 2>&1 && $LOG "battery icon hidden"

# 3. The panel's bezel covers a few pixels left and right: 16 px each side fits exactly (tested on the
#    unit 2026-12-09). Stored by WindowManager in /data/system/display_settings.xml, so it stays.
wm overscan 16,0,16,0 >/dev/null 2>&1 && $LOG "overscan 16,0,16,0"

setprop persist.fyt.firstboot_done 1
$LOG "done"
exit 0
