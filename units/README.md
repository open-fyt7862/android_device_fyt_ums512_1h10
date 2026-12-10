# units/: one folder per head unit

Everything that differs between FYT 6315 head units lives here. The rest of the device tree is shared. The build
uses the unit named by the lunch target (`lunch lineage_<unit>-ap2a-userdebug`; `common/fyt-unit.mk` strips the
`lineage_` prefix), and that unit's stock binaries in `vendor/fyt/ums512_1h10/units/<unit>/` (vendor repo).

| File | What it holds |
|---|---|
| `BoardConfig.mk` | the `FYT_UNIT_*` variables below |
| `device.mk` | this unit's product files (key layout) and the inherit of its vendor makefile |
| `lineage_<unit>.mk` | the lunch target: shared `common/common.mk`, this unit's `device.mk`, LineageOS config, product identity |
| `proprietary-files.txt` | the shared blob template (`../../common/proprietary-files.txt`) with this unit's sha1 pins |
| `system.prop` | unit props added to `/system/build.prop`: FYT platform values, MCU type, Bluetooth type, `/oem` config values, bezel overscan |
| `goodix-ts.kl` | key layout for this unit's touch-controller side keys |
| `apps-disabled.txt` | packages disabled only for this unit, such as Bluetooth glue selected by its hardware type |

Vendor repo, `units/<unit>/`: `PROVENANCE.json`; `proprietary/` (the blobs); generated makefiles; and `prebuilt/`
(kernel, DTB, `dtbo.img`, `elable.img`, `vendor.img`, `socko.img`, `SHA256SUMS`, `release.txt` naming the GitHub
release that holds the large images).

## BoardConfig.mk variables

All are required; the build stops if one is empty (`common/fyt-unit.mk`), and `tools/unit/check-unit.py` checks them too.

| Variable | Joying value | Used for |
|---|---|---|
| `FYT_UNIT_STOCK_BUILD` | `35420` | the stock build the pins and images come from; `build_sticks.py restore` refuses another one |
| `FYT_UNIT_FIRMWARE`, `FYT_UNIT_FIRMWARE_SHA256` | official package name and hash | where everything came from |
| `FYT_UNIT_PANEL` | `1280x720` | documentation (the panel is set by the stock DTB) |
| `FYT_UNIT_DENSITY`, `FYT_UNIT_AAPT_PREF_CONFIG` | `160`, `mdpi` | `TARGET_SCREEN_DENSITY`, `PRODUCT_AAPT_PREF_CONFIG` (the running density comes from the stock vendor `build.prop`) |
| `FYT_UNIT_SUPER_SIZE`, `FYT_UNIT_ELABLE_SIZE` | `4299161600`, `52436992` | super partition and group size; the size check leaves room for `elable` |
| `FYT_UNIT_BOOT_SIZE`, `_RECOVERY_SIZE`, `_CACHE_SIZE`, `_DTBO_SIZE` | stock partition sizes | `BOARD_*IMAGE_PARTITION_SIZE` |
| `FYT_UNIT_PRODUCT_BRAND`, `_MODEL`, `_MANUFACTURER` | `SPRD`, `ums512_1h10_Natv`, `sprd` | `ro.product.*`, matching the stock unit |

## Adding a unit

Unit names are `brand_model` in lower case letters, digits and underscores (`joying_jy_tq160n4g_1`): the name is
part of the lunch target, and lunch names cannot contain dashes. `PRODUCT_DEVICE` stays `ums512_1h10` for every
unit, because FYT recovery checks it.

See the README section "Porting to another FYT 6315 unit". In short:

```bash
device/fyt/ums512_1h10/tools/unit/new-unit.py "<official firmware>.zip" <brand_model>
# fill in the TODO lines in units/<brand_model>/BoardConfig.mk and system.prop
device/fyt/ums512_1h10/extract-files.sh --unit <brand_model> vendor/fyt/ums512_1h10/units/<brand_model>/prebuilt/system.img
device/fyt/ums512_1h10/tools/unit/check-unit.py <brand_model>
# Before a build or promotion, after fetching the large images:
device/fyt/ums512_1h10/tools/unit/check-unit.py --require-images <brand_model>
lunch lineage_<brand_model>-ap2a-userdebug
```
