#!/system/bin/sh
# Wired CarPlay: let the unit reply on the iAP2/NCM link (usb0).
#
# usb0 only has an IPv6 link-local address. The kernel puts its fe80::/64 route in the per-interface
# table 1000 + ifindex, but LineageOS's netd adds policy rules only for interfaces it manages
# (wlan0, dummy0). Without a rule, every unicast reply on usb0 (TCP 7000 SYN-ACK, unicast mDNS)
# fell through to "unreachable" and CarPlay timed out 20 s after "verification approved".
# Proven by hand on build 4, 2026-12-09.
#
# Run by init (init.fyt.rc) at boot and at every switch to sys.usb.config=carplay. Idempotent.
i=0
while [ ! -e /sys/class/net/usb0/ifindex ] && [ $i -lt 10 ]; do
    sleep 1
    i=$((i + 1))
done
[ -e /sys/class/net/usb0/ifindex ] || { log -t fyt_usb0 "usb0 not present"; exit 0; }
T=$((1000 + $(cat /sys/class/net/usb0/ifindex)))
ip -6 rule del pref 11000 2>/dev/null
ip -6 rule del pref 11001 2>/dev/null
ip -6 rule add oif usb0 lookup $T pref 11000
ip -6 rule add iif usb0 lookup $T pref 11001
log -t fyt_usb0 "usb0 policy rules -> table $T"
