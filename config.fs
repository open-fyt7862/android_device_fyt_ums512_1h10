# File modes on the system image (TARGET_FS_CONFIG_GEN, BoardConfig.mk).
# The home Wi-Fi seed holds the network password: readable by root (init's seed script) only.
[system/etc/fyt/WifiConfigStore.xml]
mode: 0600
user: AID_ROOT
group: AID_ROOT
caps: 0
