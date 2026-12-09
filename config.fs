# TARGET_FS_CONFIG_GEN for ums512_1h10 (init-selinux.md §4.2, CC-M12).
#
# OEM AIDs only. The system_ext AIDs are granted to platform apps through permission XMLs; the
# vendor AID is a supplemental group used only by the native MCU daemon.
#
# [G] SE-4: confirm on the pinned Android 15 tree that permission XML resolves OEM AID names; if it
# does not, use the numeric gid in the XML without changing these assignments.
#
# <fm_hal_group> gets its own vendor AID only when RD-1 closes. Until then i2c4 and radio sysfs use
# `system_ext_fyt_i2c4`, which LibreHU-service receives through its signature permission.

[AID_SYSTEM_EXT_FYT_MFI]
value: 7500

[AID_VENDOR_FYT_MCU]
value: 2904

[AID_SYSTEM_EXT_FYT_I2C4]
value: 7501
