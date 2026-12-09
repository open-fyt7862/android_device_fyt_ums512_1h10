#!/system/bin/sh
#
# FYT P0 fallback: what FYT's patched init does, done from an early-init exec
# instead. Use it only if patches/system/core/0001-fyt-load-oem-props.patch is not
# applied (both together are harmless: every setprop of an ro.* that is already
# set just fails). Builds 1-5 used the init patch; this fallback was never booted.
#
# Installed by the device tree as /system/bin/fyt_props.sh and run by
# fyt-oem.rc (on early-init, as root, before any FYT service or app starts).
#
# Differences from the init patch (and from stock):
#  - Runs after property_load_boot_defaults(), so an ro.* key that a build.prop
#    already set cannot be overridden by /oem/app/*.prop (stock: later file wins).
#    TODO(fyt): open. Diff `getprop` against the stock unit's getprop to
#    confirm no fyt.prop/config.txt key collides with a build.prop key.
#  - Runs as u:r:init:s0 only because the unit boots permissive (an exec without
#    a domain transition is refused when enforcing). TODO(fyt): open. Give it a
#    domain if the build ever goes enforcing.

log() { echo "fyt_props: $*" > /dev/kmsg; }

[ -d /sys/fytver ] || { log "no /sys/fytver, nothing to do"; exit 0; }

# --- /dev/oem_link (stock SecondStageMain) ---------------------------------
if [ ! -e /dev/oem_link ] && [ ! -L /dev/oem_link ]; then
    if [ -r /elable/Ver ]; then
        ln -s /elable /dev/oem_link
        [ -e /sys/lsecinfo/fota_state ] && echo 1 > /sys/lsecinfo/fota_state
    else
        ln -s /fem /dev/oem_link
    fi
fi

rd() { # rd <file>: sysfs value with surrounding whitespace removed
    [ -r "$1" ] || return 1
    v=$(cat "$1" 2>/dev/null) || return 1
    echo $v
}

# --- stock fyt_setprop(): setPlatform, fyt_serialno, lsec_setdebuggable, fyt_setRotation
if v=$(rd /sys/fytver/platform); then
    setprop sys.fyt.platform 6315      # stock: literal "6315"
    setprop ro.fyt.realplatform "$v"
fi
v=$(rd /sys/fytver/appplatform) && setprop ro.fyt.platform "$v"
if v=$(rd /sys/fytver/boardtype); then
    setprop ro.fyt.boardtype "$v"
    case "$v" in *W*) setprop ro.lsec.fixedwifi true ;; esac
fi
if cid=$(rd /sys/bus/mmc/devices/mmc0:0001/cid) && [ ${#cid} -ge 32 ]; then
    cid=$(echo "$cid" | cut -c1-32)
    setprop serialno "$cid"
    setprop ro.serialno "$cid" 2>/dev/null   # fails if set from ro.boot.serialno (as stock)
fi
if v=$(rd /sys/lsecinfo/debuggable); then
    case "$v" in [1-9]) setprop ro.lsec.debuggable 1 ;; esac   # ro.debuggable deliberately not touched
fi
if v=$(rd /sys/fytver/rotation); then
    case "$v" in 90|180|270) setprop ro.sf.hwrotation "$v" ;; *) setprop ro.sf.hwrotation 0 ;; esac
fi
if v=$(rd /sys/lsecinfo/ubootrotation); then
    case "$v" in 90|180|270) setprop ro.sf.swrotation "$v" ;; 360) setprop ro.sf.swrotation 0 ;; esac
fi

# --- /oem prop files (stock property_load_boot_defaults tail) ---------------
# loadprops <file> [ro-only]: key=value lines, '#' comments, no "import".
loadprops() {
    [ -r "$1" ] || return 0
    sed -e 's/\r$//' -e 's/^[[:space:]]*//' -e '/^#/d' -e '/^$/d' "$1" |
    while IFS='=' read -r k v; do
        k=$(echo $k)
        v=$(echo "$v" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
        [ -n "$k" ] || continue
        case "$k" in ctl.*|sys.powerctl|selinux.restorecon_recursive) continue ;; esac
        if [ "$2" = ro-only ]; then case "$k" in ro.*) ;; *) continue ;; esac; fi
        setprop "$k" "$v" || log "could not set $k from $1"
    done
}
loadprops /oem/app/lsecfota.prop ro-only
loadprops /oem/app/fyt.prop
if [ -e /oem/app/config.txt ]; then loadprops /oem/app/config.txt; else loadprops /fem/app/config.txt; fi
loadprops /oem/fota_build.prop
loadprops /oem/app/fyt_build.prop

v=$(rd /sys/fytver/subplatform) && setprop sys.fyt.subplatform "$v"
setprop ro.fyt.mcu_type 1        # stock: hard-coded
setprop ro.lsec.i2s_event 1      # stock: hard-coded

log "done (ro.fyt.platform=$(getprop ro.fyt.platform))"
exit 0
