# Device rootdir and global policy (ums512_1h10)

Integration of [`specs/init-selinux.md`](../../../../../specs/init-selinux.md) (IS) with policy fragments
copied from the owned submodules under `external/`. This file covers `rootdir/**`, `sepolicy/**` and `config.fs`.
Nothing here has been built or booted; AV-5 is the real policy check.

## 1. Files

| File | Installed as | Implements |
|---|---|---|
| `rootdir/etc/fstab.ums512_1h10` | `/vendor/etc/fstab.ums512_1h10` | IS §2; its first five entries equal the ramdisk file byte for byte |
| `rootdir/etc/fstab.ums512_1h10.ramdisk` | `/fstab.ums512_1h10` in the boot ramdisk | boot-image §7.2 first-stage lines only (V-RD-01) |
| `rootdir/etc/init/hw/init.ums512_1h10.rc` | `/vendor/etc/init/hw/init.ums512_1h10.rc` | IS §3.1 `vendor.fyt-deadline`, §3.2 board rows |
| `rootdir/etc/ueventd.ums512_1h10.rc` | `/vendor/etc/ueventd.rc` | IS §4.2 node and sysfs DAC; it is also the `gen-ueventd.py --template` input |
| `rootdir/etc/ueventd.fyt-bt-path-b.rc` | not installed (fyt-vendor-files.mk refuses path B until UE-1) | IS §4.2 `bt_power` rule |
| `config.fs` | `TARGET_FS_CONFIG_GEN` (set by sepolicy.mk) | IS §4.2 OEM AIDs `system_ext_fyt_mfi` (7500), `vendor_fyt_mcu` (2904), `system_ext_fyt_i2c4` (7501) |
| `sepolicy/fyt-variant.mk` | included by fyt-options.mk | validates `FYT_MCU_VARIANT`, `BOARD_BT_PATH_B`; sets `FYT_MCU_PACKAGE` |
| `sepolicy/sepolicy.mk` | included by BoardConfig.mk | IS §4.1 directory aggregation, variant exclusivity, `@GEN` build stop, `TARGET_FS_CONFIG_GEN` |
| `sepolicy/system_ext/public/` | `SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS` | `librehu_app`, `i2c4_device`, `fyt_mfi_i2c_device`, `sysfs_librehu_board` |
| `sepolicy/system_ext/private/` | `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS` | `librehu_app` rules; `seapp_contexts` without an active line |
| `sepolicy/librehu/system_ext/private/` | only with `FYT_WITH_LIBREHU_SERVICE := true` (PIN-1) | the `librehu_app` seapp line |
| `sepolicy/xcertplay/system_ext/private/` | in no build until SE-2 (`sepolicy.mk` and `BoardConfig.mk` refuse it) | `xcertplay_app` type and rules, signer-bound seapp line, `mac_permissions.xml`, `keys.conf` ([`xcertplay/README.md`](xcertplay/README.md)) |
| `sepolicy/vendor/` | `BOARD_VENDOR_SEPOLICY_DIRS` | vendor types, helper domains, AOSP-domain grants, contexts, §4.5 neverallows |
| `sepolicy/vendor-bt-path-b/` | only with `BOARD_BT_PATH_B := true` | `bt_power` write |

The product side is already wired: `fyt-options.mk` sets one Android-tree directory per component submodule and
includes `fyt-variant.mk`; `BoardConfig.mk` includes `sepolicy.mk` and adds only the FM fragment (after RD-1);
`fyt-vendor-files.mk` installs the four rootdir files above; `lineage_ums512_1h10.mk` sets
`FYT_MCU_VARIANT := default` and `BOARD_BT_PATH_B :=`. `fyt.modules.rc` and `m0/m1/m2.list` are
`tools/gen-modules-rc.py` outputs that `tools/stage-kernel.py` writes into
`device/fyt/ums512_1h10-kernel/modules/` (bounds 10 s, 30 s, 30 s); the board `.rc` holds no module load.

Generating the ueventd file once S-1, SE-1, BT-A1 and BL-1 have records (run in the Android tree, in
place; V-IN-03 runs inside the generator):

```sh
tools/gen-ueventd.py --gpt <S-1 sizes.txt> \
    --template rootdir/etc/ueventd.ums512_1h10.rc -o rootdir/etc/ueventd.ums512_1h10.rc \
    --set audcp_boot_path=<SE-1> --set tty515_device_path=<BT-A1> --set backlight_parent_path=<BL-1>
```

The `genfs_contexts` and `fstab` placeholders are filled by hand from the same records (same keys).

## 2. Ownership: declared here, never redeclared

Device policy declares only the types below. Every other FYT type comes from a component and is not
repeated here (checked by the §4 duplicate scan).

| Partition | Declared here |
|---|---|
| system_ext public | `librehu_app`; `i2c4_device`, `fyt_mfi_i2c_device`; `sysfs_librehu_board` |
| system_ext private | `xcertplay_app`, only in the gated `sepolicy/xcertplay/` (SE-2) |
| vendor | `fyt_deadline`, `fyt_deadline_exec`, `vendor_modprobe_exec`; `vendor_fyt_deadline_prop`; `vendor_prodnv_file`, `fyt_socko_file`; `sysfs_fyt_radio`, `sysfs_fyt_bt_power`, `sysfs_fyt_ioctrl`, `sysfs_rfkill_ttybt`, `sysfs_fyt_mmc_force_ro`; `fyt_ext_bt_tty_device`, `fyt_i2c_other_device`, `fyt_vsp_device`; `fyt_wcn_block_device`, `fyt_prodnv_block_device`, `fyt_socko_block_device`, `fyt_perunit_block_device`, `fyt_protected_block_device` |

| Component | Declares (and labels) |
|---|---|
| fytmcud | `hal_fytmcu`, `hal_fytmcu_service`, `fyt_mcu`, `fyt_mcu_exec`, `fytmcu_device`, `vendor_fytmcu_data_file`, `vendor_fytmcu_prop`; `/dev/ttyS2`, IFytMcu service and `vendor.fytmcu.` contexts |
| reversecam | `hal_reversecam`, `hal_reversecam_service`, `reverseview` (public), `reverseview_exec`, `hal_reversecam_default`, `reverse_gpio_device`, `sprd_camera_device`, `sysfs_tp2850`, `sysfs_reverse_dt`, `vendor_reversecam_data_file`, `vendor_reversecam_prop`, `vendor_reversecam_state_prop`; their contexts, the reverse-input and tp2850 genfs lines |
| agdspd | `agdspd`, `agdspd_exec`, `agdsp_block_device`, `sysfs_audcp_boot`, `vendor_agdsp_prop`, `vendor_audio_agdsp_ack_prop`; binary label only (device owns the by-name, genfs and property contexts) |

## 3. Variants (mutually exclusive)

| Switch | Value | Packages | Policy | rc |
|---|---|---|---|---|
| `FYT_MCU_VARIANT` | `default` | `fytmcud` | component `vendor` dirs only | `fytmcud.rc`: no `onrestart` wake_lock write, no `BLOCK_SUSPEND` |
| | `fmwl1` | `fytmcud_fmwl1` (overrides `fytmcud`) | adds `fytmcud/android/sepolicy/fm-wl1` | `fytmcud-fmwl1.rc` |
| `BOARD_BT_PATH_B` | unset | — | — | no `bt_power` rule; driver mode 0444 |
| | `true` | — | adds `vendor-bt-path-b/` | `ueventd.fyt-bt-path-b.rc` |

`fyt-variant.mk` accepts only these values. `sepolicy.mk` stops the build if a variant directory is in
`BOARD_VENDOR_SEPOLICY_DIRS` without its switch, or if any directory is listed twice. The default build
has no FM-WL1 denial: no installed `.rc` writes `/sys/power/wake_lock` (`fytmcud.rc` and the board `.rc`
have no such line), and the default binary is built without the bridge release.

## 4. Offline checks (run from this device directory)

```sh
# Placeholders left in the device's own inputs (must print nothing and exit 0 before any build).
# sepolicy.mk runs the same tool over FYT_GEN_SCAN_ROOTS (this repository but tools/, tests/ and the
# other units, the selected unit, the whole kernel stage and every included component checkout but its
# tests/), follows symlinks, and also stops on exit 2 (a scan that could not read its inputs);
# Android.mk repeats it before any device or kernel-stage file is installed
python3 tools/check-inputs.py placeholders rootdir sepolicy config.fs overlay permissions manifest.xml \
    framework_compatibility_matrix.xml units/<unit>
# Default build: no restart-bridge or force_ro writes, no unbounded waits in the board .rc (V-IN-02 subset)
grep -nE '^\s*(wait_for_prop|wait |exec)|^on property:|^\s*write .*(wake_lock|wake_unlock|force_ro)' rootdir/etc/init/hw/*.rc
```

Host validators (this repository's `tools/`; structural only, AV-5 stays the real gate). Results on
2026-12-09 against the tracked tree, assembled as an Android top (`device/fyt/ums512_1h10` plus the
component projects at their `vendor/librehu/<component>` paths, kernel stage stubbed):

| Check | Default | FM-WL1 |
|---|---|---|
| `check-sepolicy.py` (device + three components, + `vendor-bt-path-b/` separately) | PASS | PASS (with `fm-wl1/`) |
| `check-rc.py` (board `.rc`, `fyt.modules.rc`, component `.rc` files) | PASS | PASS |
| `gen-ueventd.py --check` with the stock GPT | fails only on the 10 `@GEN` placeholders; `--template` with gate values PASSES | — |
| `check-android-device.py all --gpt …` | synthetic assembled product PASS; tracked product remains intentionally blocked by unresolved generated values and hard user-release gates | same |
| `tests/host/test_android_device.py` plus helper/HAL foundation suites | 154 tests OK, 1 skip (tracked finding already fixed) | — |

Duplicate scan (device vs the three components): no type, attribute or property type declared twice;
no repeated `file_contexts`, `property_contexts` or `genfscon` key. Every type the device policy
references and does not declare is an AOSP android15-release type.

## 5. Generated placeholders

Unknown values are written as `@GEN:<gate>:<key>@` and filled from the gate's record; nothing is guessed.
While one remains, `sepolicy.mk` stops every build variant (no override), and V-IN-03 fails. The scan
(`tools/check-inputs.py placeholders`, roots in `FYT_GEN_SCAN_ROOTS` of `fyt-options.mk`) covers every
installed device input (rootdir, sepolicy, config.fs, overlay, permissions, the VINTF files), the selected
`units/<unit>/`, the kernel stage's `modules/` and the `android/` directory of every component in the
build, `.mk` files included and only `*.md` excluded; symlinks are followed and a dangling one fails.

| Key | Files | Filled from |
|---|---|---|
| `S-1:mmcblk0p:{l_agdsp,wcnmodem,gnssmodem,prodnv,socko}` | ueventd | stock GPT dump, by `tools/gen-ueventd.py`; V-IN-03 checks the trailing comment name |
| `S-1:mmcblk0boot{0,1}_force_ro_path` | genfs_contexts | S-1 record of the `/sys/devices` paths |
| `SE-1:audcp_boot_path` | ueventd (with `/sys` prefix), genfs_contexts | A-1 record |
| `BT-A1:tty515_device_path` | ueventd, genfs_contexts | BT-A1 record |
| `BL-1:backlight_parent_path` | ueventd, genfs_contexts | BL-1 record |
| `FS-2:usb_host_sysfs_glob` | fstab | G-1 record (the IS §2 candidate is not used) |

## 6. Deviations from the spec text and owner handoffs

| # | Item | Owner |
|---|---|---|
| D1 | §4.5 `neverallow * {per-unit, protected}:blk_file { open read ioctl }` would fail to compile: AOSP `private/init.te` has `allow init dev_type:blk_file r_file_perms`. Written as `{ domain -init }` | init-selinux.md §4.5 |
| D2 | §4.5 write neverallows on `sysfs_audcp_boot`, `sysfs_rfkill_ttybt`, `sysfs_fyt_bt_power`, `sysfs_fyt_mmc_force_ro` conflict with Android 15 base grants. `-vendor_init` is added to all four and `-ueventd` to force_ro as required by its generic sysfs write grant; the explicit exception table rejects any other domain. `check-rc.py` forbids project `.rc` writes to force_ro and wake-lock sysfs | init-selinux.md §4.5 |
| D3 | `sysfs_reverse_dt:file { open read }` conflicts with Android 15 base grants to init, vendor_init, ueventd, apexd, vold, Bluetooth/Wi-Fi/telephony HAL attributes, tee and wpa_supplicant_macsec. Those exact readers are excluded identically in the global and reversecam component neverallows; the validator rejects any additional exclusion | reversecam owner; init-selinux.md §4.5 |
| D4 | `fyt_socko_file` `map` conflicts with `allow init contextmount_type:notdevfile_class_set r_file_perms`. `map` exempts init; `execute`/`execute_no_trans` stay forbidden for all | init-selinux.md §4.5 |
| H1 | `get_prop` of `vendor_agdsp_prop` and `vendor_fytmcu_prop` for `librehu_app` and `shell` are in vendor policy: those types are vendor-declared, so system_ext policy cannot name them. §4.1 says every `librehu_app`-source rule is system_ext private | init-selinux.md §4.1 |
| H2 | AOSP has no `vendor_modprobe_exec`; it is declared here with `domain_trans(init, …)` | init-selinux.md §3.1 (note) |
| H3 | AOSP `wakelock_use()` already grants `sysfs_wake_lock` rw and `block_suspend`, so `fyt_mcu` can write `/sys/power/wake_lock` in the default build too. The FM-WL1 separation therefore rests on the `.rc` and the binary, not on policy; `fm-wl1/` adds nothing beyond `vendor_init` `block_suspend` (vendor_init already has `sysfs_type` rw). §4.4 "write `sysfs_wake_lock` only after FM-WL1" should say this | init-selinux.md §4.4; librehu-fyt-profile.md §5.6 |
| H4 | The `librehu_app` type/rules stay integration-owned because vendor policy names them. Its exact `isPrivApp=true` seapp line lives in `sepolicy/librehu/system_ext/private` and is assembled only with `FYT_WITH_LIBREHU_SERVICE=true`; the PIN-1 fork's `android/librehu.mk` must not redeclare it | librehu-fyt-profile.md §8 |
| H5 | The `fyt-ioctrl` directory keeps the generic `sysfs` label so `librehu_app` can reach its files without naming a vendor type. Only `radio`, `amp_mute`, `dsp_reset`, `bt_power`, `uevent`, `driver*` and `power` are typed; `modalias`, `of_node`, `subsystem`, `waiting_for_supplier` stay `sysfs` (IS §4.3 says "everything else" is `sysfs_fyt_ioctrl`) | init-selinux.md §4.3 |
| H6 | `prodnv` and `socko` are mounted `ro,noload,nofail`: no dirty-journal replay writes either stock partition, and corruption cannot stall framework startup | init-selinux.md §2 |
| H7 | AOSP labels for `userdata`, `metadata`, `cache`, `misc`, `super` by-name links are added (vold, fs_mgr and lpdump need them); the IS §4.2 table does not list them | init-selinux.md §4.2 |
| H8 | `service vendor.fyt-deadline` is defined in the board `.rc`; the `fyt-deadline` module must ship no `.rc` (a second definition fails init parsing) | device tree `fyt-deadline/` |
| H9 | The CarPlay package is `org.librehu.carplay`, signed with the LibreHU key, so the spec's `seinfo=platform name=<package>` contract would never match, and a name-only line would let any same-named app reach `/dev/i2c-3`. The gated line uses a `librehu_carplay` seinfo that `mac_permissions.xml` binds to the LibreHU signer and that package. The whole `xcertplay_app` policy is out of every build until SE-2 | init-selinux.md §4.4; xcertplay integration |
| H10 | `fyt-modload` and `fyt-deadline` are defined in the device `Android.bp`, labelled here and covered by host contract tests | device-tree helper owner |
| H11 | The fail-closed audio and Bluetooth AIDL shells, init files, VINTF fragments and component policy now exist; real transports remain gated | agdsp-audio.md §5; bluetooth.md §8 |

## 7. Gate map

| Gate | Where it acts here | State |
|---|---|---|
| AV-5 | whole directory; `vendor/fyt_neverallow.te` is the §4.5 list; D1–D4 and the reversecam D3 line must pass `secilc`, `treble_sepolicy_tests`, `sepolicy_tests` | open; not built |
| AN-1 | board `.rc` (`fytmcud` first in `early-init`, deadline, mounts, data dirs); `librehu_app` rule set from AN-1 denials (`system_ext/private/librehu_app.te`) | open |
| AN-2 | `user` enforcing, zero AVC for every §4.4 domain | open |
| V-IN-01 | M0/M1/M2 bounds live in generated `fyt.modules.rc`; deadline starts first in `early-init` | open |
| V-IN-02 | board `.rc` has no `wait_for_prop`, `exec`, unbounded `wait` or `on property:` (§4 grep) | board file clean |
| V-IN-03 | ueventd `mmcblk0p<N>` lines carry `S-1` placeholders and partition-name comments | fails until S-1 |
| S-1 | partition numbers, `force_ro` paths (§5) | placeholders |
| UE-1 | ueventd sysfs rules (`change`/`bind`, `/` in attribute); install location of the path-B file | open; no `.rc` chown fallback |
| SE-1 | `audcp_boot` ueventd and genfs lines | placeholder |
| SE-2 | `sepolicy/xcertplay/` (type, rules, signer-bound seapp line), `FYT_WITH_XCERTPLAY` | refused; not in any build |
| SE-3 | log check only (all gpiochips labelled by the reversecam component) | no file here |
| SE-4 | `config.fs` OEM AID name in the permission XML | open; numeric gid fallback |
| SE-FM1 | `boot_status_prop` read in the fytmcud component | no file here |
| FM-WL1 | `FYT_MCU_VARIANT := fmwl1` (§3) | default build selected |
| FS-2 | USB `voldmanaged` line | placeholder |
| BL-1 | backlight ueventd and genfs lines (`sysfs_leds`) | placeholder |
| BT-A1 | rfkill ueventd and genfs lines | placeholder |
| BT path B entry, BT-PWR-1 | `BOARD_BT_PATH_B`, `vendor-bt-path-b/`, `ueventd.fyt-bt-path-b.rc` | path A selected |
| C-2-heap | `/dev/sprd_camera_heap` ueventd line and label only on branch (a) | not added |
| RV-IOC1 | `allowxperm` for `sprd_camera_device` (reversecam component); outer bound in `fyt_neverallow.te` | bound in place |
| RV-PM1 | `reverseview` PowerManager rules (reversecam component) | no file here |
| G-CAM-2 S3, RV-KMS1 | early-KMS fallback (`hwcomposer-3` override, kmsdeadline oneshot, `fyt_deadline` extra rules) | not built |
| E5, G-MCU-4 | `watchdogd` start in `early-init` | not started |
| RD-1 | `<fm_hal_group>` = `system`; no FM directory, package or VINTF entry; `hal_broadcastradio_server` named only in neverallows | FM excluded |
| PIN-1 | LibreHU-service is not in the build until its fork commit is pinned; `librehu_app` policy is inert until then | open |
| SS-F21 | whole disk, RPMB, `mmcblk0boot*` and `force_ro` labelled protected and neverallowed | in place (force_ro paths from S-1) |
| IR-F20 | `userdata` keeps `fsync_mode=posix` | in place |
