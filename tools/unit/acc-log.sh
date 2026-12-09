#!/system/bin/sh
# acc-log.sh - persistent ACC test logger (runs detached; survives the adb session ending).
# Writes /data/local/tmp/accprobe/{alive,kmsg,logcat}.log. fsync after each alive line so the last
# line before a power cut is on disk. Start: nohup sh acc-log.sh >/dev/null 2>&1 &   Stop: kill the pids in run.pids.
D=/data/local/tmp/accprobe
mkdir -p $D
cat /proc/kmsg >> $D/kmsg.log 2>/dev/null &
echo $! > $D/run.pids
logcat -b main,system,events -v time -f $D/logcat.log -r 8192 -n 3 &
echo $! >> $D/run.pids
echo $$ >> $D/run.pids
while true; do
    echo "$(date +%s) up=$(cut -d' ' -f1 /proc/uptime) acc=$(cat /sys/fytver/acc_on 2>/dev/null) sleep=$(getprop sys.fyt.sleep) sleeping=$(getprop sys.fyt.sleeping) susp_ok=$(sed -n 's/^success: //p' /sys/kernel/debug/suspend_stats 2>/dev/null) hub=$(ls /sys/bus/usb/devices | grep -c '^1-1$') wake=$(dumpsys power | sed -n 's/^ *mWakefulness=//p')" >> $D/alive.log
    sync
    sleep 5
done
