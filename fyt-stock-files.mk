#
# SPDX-License-Identifier: Apache-2.0
#
# Stock files installed byte-identical into /vendor (android-vendor.md §4), as paths below
# /vendor. Included by fyt-options.mk, which builds FYT_STOCK_FILES from these two lists (the
# Bluetooth files only on path A).
#
# tools/check-stock-files.py checks at every configuration that each installed file is listed in the
# vendor unit's private-inputs.json with a requiredWhen that the vendor verifier-contract.json requires
# on the selected path, so verify-files.py hashes every byte that is installed.
# tools/release-manifest.py reads this file by `git show` of the release device commit.
#
# Strict format (both readers refuse anything else): the two assignments below, `:=`, one path per
# continuation line, paths of [A-Za-z0-9._/-] only.
#

FYT_STOCK_FILES_ALWAYS := \
    etc/wifi_board_config.ini \
    etc/wifi_board_config_aa.ini

FYT_STOCK_FILES_BLUETOOTH_PATH_A := \
    etc/bluetooth/bt_configure_pskey.ini \
    etc/bluetooth/bt_configure_pskey_aa.ini \
    etc/bluetooth/bt_configure_rf.ini \
    etc/bluetooth/bt_configure_rf_aa.ini
