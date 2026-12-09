#!/system/bin/sh
# One-time setup after a /data wipe (build 3+). Started by init.fyt.rc as a oneshot service on
# sys.boot_completed=1. Runs again on every boot until it has finished once (persist.fyt.firstboot_done).
#  1. Turn off the FYT apps listed in /system/etc/fyt/apps-disabled.txt (reversible: pm enable <pkg>).
#     FYT's launcher4 only when the LibreHU launcher is installed, so the unit always keeps a home app.
#  2. Make the LibreHU launcher the HOME role holder (with launcher4 still enabled both sit at
#     priority 0 and Android would show a chooser: build-3 plan review B5).
#  3. Hide the battery icon (hard-wired unit).
#  4. Screen margin for the bezel (16 px left and right).
LOG="log -t fyt_firstboot"
[ "$(getprop persist.fyt.firstboot_done)" = "1" ] && exit 0

# pm needs the package manager service; it is up by boot_completed, but be patient once.
i=0
while ! pm path android >/dev/null 2>&1; do
    i=$((i + 1)); [ $i -gt 30 ] && { $LOG "package manager not ready, giving up"; exit 1; }
    sleep 2
done

have_librehu=0
pm path org.librehu.launcher >/dev/null 2>&1 && have_librehu=1

LIST=/system/etc/fyt/apps-disabled.txt
if [ -f "$LIST" ]; then
    grep -v -E '^[[:space:]]*(#|$)' "$LIST" | while read -r pkg; do
        if [ "$pkg" = "com.android.launcher4" ] && [ "$have_librehu" != "1" ]; then
            $LOG "keeping $pkg: LibreHU launcher not installed"
            continue
        fi
        if pm path "$pkg" >/dev/null 2>&1; then
            pm disable-user --user 0 "$pkg" >/dev/null 2>&1 && $LOG "disabled $pkg" || $LOG "could not disable $pkg"
        fi
    done
fi

if [ "$have_librehu" = "1" ]; then
    cmd role add-role-holder android.app.role.HOME org.librehu.launcher 0 >/dev/null 2>&1 \
        && $LOG "HOME role -> org.librehu.launcher" || $LOG "could not set the HOME role"
fi

settings put secure icon_blacklist battery >/dev/null 2>&1 && $LOG "battery icon hidden"

# 4. The panel's bezel covers a few pixels left and right: 16 px each side fits exactly (tested on the
#    unit 2026-12-09). Stored by WindowManager in /data/system/display_settings.xml, so it stays.
wm overscan 16,0,16,0 >/dev/null 2>&1 && $LOG "overscan 16,0,16,0"

setprop persist.fyt.firstboot_done 1
$LOG "done"
exit 0
