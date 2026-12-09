#!/usr/bin/env bash
# One wired-CarPlay attempt, captured at the network level.
# Read-only on the unit apart from files in /data/local/tmp. Needs Wi-Fi ADB and `adb root`.
#
# usage: tools/unit/carplay-capture.sh <unit host:port> <out-dir> [seconds, default 45]
#   1. run it with the iPhone UNPLUGGED; it arms the capture and prints "PLUG IN NOW"
#   2. plug the iPhone in; leave it until the script finishes (one ~24 s CarPlay cycle fits in 45 s)
set -uo pipefail
U=${1:?unit host:port}; OUT=${2:?out dir}; SECS=${3:-45}
mkdir -p "$OUT"
a() { timeout 30 adb -s "$U" shell "$@" 2>&1; }

timeout 15 adb connect "$U" >/dev/null 2>&1
timeout 15 adb -s "$U" root >/dev/null 2>&1; sleep 3; timeout 15 adb connect "$U" >/dev/null 2>&1
a id | tee "$OUT/id.txt"
a 'command -v tcpdump || ls -l /system/bin/tcpdump /system/xbin/tcpdump' | tee "$OUT/tcpdump-path.txt"
a 'logcat -c'

# tcpdump on any interface (usb0 doesn't exist until the role swap); mDNS + AirPlay/CarPlay ports only.
a "rm -f /data/local/tmp/cp.pcap; (timeout $((SECS + 5)) tcpdump -i any -n -s 256 -w /data/local/tmp/cp.pcap \
   'udp port 5353 or tcp port 7000 or tcp port 5000 or tcp port 7100 or icmp6' >/data/local/tmp/cp-tcpdump.log 2>&1 &)"
echo "PLUG IN NOW (capturing for ${SECS}s)"

# While it runs: snapshot the network state once usb0 is up.
for i in $(seq 1 "$SECS"); do
  if a 'ip link show usb0' | grep -q 'state UP'; then
    sleep 2
    a 'ip -6 addr show usb0; ip -6 route show table all | grep -E "usb0|fe80"; ip -6 rule; ip rule' > "$OUT/net-usb0.txt"
    a 'ip6tables -S; iptables -S' > "$OUT/firewall.txt"
    a 'cat /proc/net/udp6 /proc/net/udp | grep -iE ":14E9 "; cat /proc/net/tcp6 /proc/net/tcp | grep -iE ":1B58 "' > "$OUT/sockets-5353-7000.txt"
    a 'ps -A -o USER,PID,PPID,NAME | grep -E "mdns|lmdnsd|ilink|Carplay|carlink"' > "$OUT/procs.txt"
    a 'getprop | grep -E "sys.usb|sys.lsec|carplay|mdns"' > "$OUT/props.txt"
    echo "usb0 up after ${i}s: network state saved"
    break
  fi
  sleep 1
done
sleep $(( SECS > i ? SECS - i : 1 ))
sleep 6
timeout 60 adb -s "$U" pull /data/local/tmp/cp.pcap "$OUT/cp.pcap" >/dev/null 2>&1 && echo "pcap saved: $OUT/cp.pcap"
a 'cat /data/local/tmp/cp-tcpdump.log' > "$OUT/tcpdump.log"
timeout 60 adb -s "$U" logcat -b all -d > "$OUT/logcat.txt" 2>&1
timeout 60 adb -s "$U" shell dmesg > "$OUT/dmesg.txt" 2>&1
echo "cycle markers:"; grep -aE "IdentificationAccapted|cp_timeout|Registering Bonjour|SendResponses" "$OUT/logcat.txt" | cut -c1-160
echo "read the pcap with: tcpdump -n -r $OUT/cp.pcap"
