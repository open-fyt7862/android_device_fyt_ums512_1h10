# Build-variant selection. Included by fyt-options.mk (product and board config) and by sepolicy.mk.
# The switches are set with := in lineage_ums512_1h10.mk. Safe to include more than once. Every variant is mutually exclusive by construction:
# one variable chooses one package set and one policy set, and any other value stops the build.
#
#   FYT_MCU_VARIANT  default  module `fytmcud` (fytmcud.rc): no restart bridge, no onrestart wake_lock
#                             write, no BLOCK_SUSPEND, no bridge release in the binary. Bench-only
#                             (librehu-fyt-profile.md §5.6). Produces no FM-WL1 denial.
#                    fmwl1    module `fytmcud_fmwl1` (fytmcud-fmwl1.rc, overrides `fytmcud`) plus the
#                             component's sepolicy/fm-wl1/. Only after gate FM-WL1 passes on the pinned
#                             Android 15 tree, with CONFIG_PM_WAKELOCKS=y.
#   BOARD_BT_PATH_B  (unset)  Bluetooth path A. true: path B, only after the bluetooth.md §6 entry rule.

# No default: an unset switch fails below instead of silently selecting a variant.

ifeq ($(FYT_MCU_VARIANT),default)
  FYT_MCU_PACKAGE := fytmcud
else ifeq ($(FYT_MCU_VARIANT),fmwl1)
  FYT_MCU_PACKAGE := fytmcud_fmwl1
else
  $(error FYT_MCU_VARIANT must be `default` or `fmwl1`, not `$(FYT_MCU_VARIANT)`)
endif

ifneq ($(filter-out true,$(BOARD_BT_PATH_B)),)
  $(error BOARD_BT_PATH_B must be unset or `true`, not `$(BOARD_BT_PATH_B)`)
endif
