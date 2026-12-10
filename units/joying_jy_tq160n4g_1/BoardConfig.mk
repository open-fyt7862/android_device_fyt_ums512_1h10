#
# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
# Unit: Joying JY-TQ160N4G-1 (Toyota Corolla 2017-2019 fit), FYT 6315, stock FYT build 35420.
# Selected by lunch lineage_joying_jy_tq160n4g_1-ap2a-userdebug. See units/README.md for every variable.
# Values come from the official package "Android 10.0 1024X600 1280X720 2023.8.31.zip" and a stock unit.

# Stock FYT build the blob pins and images belong to (post-build-incremental in the official 6315_1.zip).
FYT_UNIT_STOCK_BUILD := 35420
FYT_UNIT_FIRMWARE := Android 10.0 1024X600 1280X720 2023.8.31.zip
FYT_UNIT_FIRMWARE_SHA256 := 8fb79166d47c7f68ab6a7c67b4e569f00628964c1ae1ee796f25b364f64570ed

# Panel and density. The density itself comes from the unit's stock vendor/build.prop (ro.sf.lcd_density);
# these only set what the build optimises for.
FYT_UNIT_PANEL := 1280x720
FYT_UNIT_DENSITY := 160
FYT_UNIT_AAPT_PREF_CONFIG := mdpi

# Partition layout (official 6315_1.zip dynamic_partitions_op_list, stock lpdump and partition sizes).
FYT_UNIT_SUPER_SIZE := 4299161600
FYT_UNIT_ELABLE_SIZE := 52436992
FYT_UNIT_BOOT_SIZE := 36700160
FYT_UNIT_RECOVERY_SIZE := 41943040
FYT_UNIT_CACHE_SIZE := 157286400
FYT_UNIT_DTBO_SIZE := 8388608

# Stock product identity (ro.product.{brand,model,manufacturer} on the stock unit).
FYT_UNIT_PRODUCT_BRAND := SPRD
FYT_UNIT_PRODUCT_MODEL := ums512_1h10_Natv
FYT_UNIT_PRODUCT_MANUFACTURER := sprd
