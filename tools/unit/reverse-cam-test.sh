#!/usr/bin/env bash
# Reverse-camera test for LineageOS build 3 (no flash, nothing written to /system or /vendor).
# Tests whether starting FYT's `nativecamera` (stock starts it early in boot; LineageOS never does)
# fixes the DCAM2 "frame error" that keeps the reverse picture black.
#
# usage: tools/unit/reverse-cam-test.sh <unit host:port> <out-dir> <step>
#   steps, in order (car NOT in reverse unless the step says so):
#     pre      root, raise the log buffer, stop chatty dropping camera logs, record sysfs state
#     reverse  run WHILE IN REVERSE: wait 12 s, then capture        (baseline, expect black)
#     ncam     out of reverse: `start $SVC`, wait up to 20 s for it to exit, capture
#     reverse  in reverse again: capture                            (the test)
#     post     restore the log prune list
# Each step has its own time limit; nothing waits on the unit for more than 30 s.
set -uo pipefail
# init service that runs nativecamera: fyt_nativecamera on LineageOS 21 (libgui shim preloaded, init.fyt.rc),
# nativecamera (the stock vendor service) on 17.1. Override with SVC=...
SVC=${SVC:-fyt_nativecamera}
U=${1:?unit host:port}; OUT=${2:?out dir}; STEP=${3:?step}
mkdir -p "$OUT"
a() { timeout 30 adb -s "$U" shell "$@" 2>&1; }
n=$(ls "$OUT" 2>/dev/null | grep -c '^[0-9][0-9]-' || true); n=$(printf %02d $((n + 1)))
D="$OUT/$n-$STEP"; mkdir -p "$D"

sysfs() {
  a 'for f in fyt_car_reverse video_signal video_ntsc_pal fyt_video_err back_video_ic back0_video_ic \
             front_video_ic ori_display_resolution backcar_mirror; do
       printf "%s=" $f; cat /sys/lsecdcamctl/$f 2>&1 | head -c 200; echo; done
     getprop | grep -E "cvbs|car.reverse|init.svc.nativecamera|init.svc.fyt_nativecamera|init.svc.vendor.camera"' > "$1/sysfs-props.txt"
}

capture() {
  sysfs "$D"
  a 'screencap -p /data/local/tmp/rc.png' >/dev/null && timeout 30 adb -s "$U" pull /data/local/tmp/rc.png "$D/screen.png" >/dev/null 2>&1
  timeout 30 adb -s "$U" shell dmesg > "$D/dmesg.txt" 2>&1
  timeout 60 adb -s "$U" logcat -b all -d > "$D/logcat.txt" 2>&1
  a 'dumpsys media.camera' > "$D/camera.txt"
  a 'dumpsys SurfaceFlinger --list' > "$D/sf-layers.txt"
  echo "frame errors in dmesg: $(grep -c 'dcam_error_handler' "$D/dmesg.txt")"
  echo "stream-on count:       $(grep -c 'dcam_cfg_path_size : cfg full path done' "$D/dmesg.txt")"
}

timeout 15 adb connect "$U" >/dev/null 2>&1
case "$STEP" in
  pre)
    timeout 15 adb -s "$U" root >/dev/null 2>&1; sleep 3; timeout 15 adb connect "$U" >/dev/null 2>&1
    a id
    a 'logcat -p' > "$OUT/prune-list-before.txt"
    pids=$(a 'echo $(pidof android.hardware.camera.provider@2.4-service) $(pidof cameraserver) $(pidof com.syu.us) $(pidof com.syu.ms)')
    list=""; for p in $pids; do list="$list /$p"; done
    echo "keeping all log lines from pids:$list"
    a "logcat -G 8M; logcat -P '$list'"
    sysfs "$D"; cat "$D/sysfs-props.txt"
    ;;
  reverse)
    echo "waiting 12 s for the reverse screen to try a few times..."; sleep 12
    capture
    ;;
  ncam)
    a 'logcat -c'
    # 17.1: the service is defined (disabled, oneshot) in the stock /vendor/etc/init/hw/init.syu.rc.
    # 21: fyt_nativecamera in /system/etc/init/init.fyt.rc (same binary, LD_PRELOAD of the libgui shim).
    a "start $SVC"; sleep 1
    s=$(a "getprop init.svc.$SVC" | tr -d '\r')
    if [ -z "$s" ]; then
      echo "init did not know the service: running the binary directly (20 s limit)"
      if [ "$SVC" = fyt_nativecamera ]; then
        a 'LD_PRELOAD=/system/lib64/libnativecamera_shim.so timeout 20 /system/bin/nativecamera; echo "exit=$?"'
      else
        a 'timeout 20 /system/bin/nativecamera; echo "exit=$?"'
      fi
    else
      for i in $(seq 1 20); do
        s=$(a "getprop init.svc.$SVC" | tr -d '\r'); [ "$s" = stopped ] && break; sleep 1
      done
      echo "$SVC state after ${i}s: $s"
      [ "$s" = stopped ] || { echo "still running: stopping it"; a "stop $SVC"; }
    fi
    capture
    ;;
  post)
    a "logcat -P '$(tr -d '\r' < "$OUT/prune-list-before.txt" 2>/dev/null)'"; a 'logcat -p'
    ;;
  *) echo "unknown step $STEP"; exit 2 ;;
esac
echo "saved: $D"
