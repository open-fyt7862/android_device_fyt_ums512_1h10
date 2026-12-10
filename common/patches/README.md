# FYT compatibility patches for LineageOS 21 (Android 14)

Patches P0, P0b, P0c, P0d, P1, P4, P11 and the USB configfs patch, ported from LineageOS 17.1 to
LineageOS 21 (`lineage-21.0`). With them, FYT's closed system apps (`com.syu.ms` and the rest of
`/oem`, kept unchanged) find what they expect on a LineageOS 21 `system`: the `/oem` link, the `ro.fyt.*` properties, the FYT SELinux
types used by the kept stock vendor policy, and the `syu` binder in `system_server`.

Target: Joying JY-TQ160N4G-1, FYT platform 6315, Unisoc UIS7862 (`ums512_1h10`), stock build 35420.

**Status on this branch (LineageOS 21): ported, not built yet.** Every patch applies with
`git apply` to the pinned `lineage-21.0` commits (see [LineageOS 21 port](#lineageos-21-port)).
Nothing has been compiled or booted. The text below the port section describes the patches as
they were designed and tested on 17.1; where Android 14 differs, the port section wins.

**17.1 status (history): built and booted.** The patches went into five full LineageOS 17.1 builds
(2026-12-08 to 2026-12-09). Builds 1 to 4 booted on the reference unit (Joying JY-TQ160N4G-1,
stock build 35420). Build 4 runs on the unit now: `com.syu.ms` and the `/oem` apps run, the
reverse camera works, wired CarPlay works and ADB works. CarPlay in build 4 needed manual `usb0`
policy routes; build 5 adds them with the device tree's `rootdir` script `fyt_usb0_route.sh`.
SELinux is permissive in every build; nothing has been run enforcing.

The builds use the `system/core` patch (P0). The `device-fallback/` path (`fyt-oem.rc` +
`fyt_props.sh`) has not been built or booted.

Open items, each marked `TODO(fyt): open` in the code:

- P0: which FYT binary reads `serialno` (maybe `sqlactive`, for activation).
- P0b: the denials FYT needs in enforcing mode. Nobody has collected them yet.
- P0b: `sqlfmserver` needs `binder_use()`/`binder_call()` rules before enforcing mode.
- P0b: which block node `lsec_block_device` labels. Stock has no context entry for it.
- P1: no check yet for hidden-API warnings on `com/syu/ipc` from `/oem` apps that are not
  platform-signed.
- Fallback: whether the `/fem` on `/oem` bind mount is visible to zygote and apps.
- Fallback: a `getprop` diff against the stock unit, to confirm no `/oem` prop key collides
  with a `build.prop` key.
- Fallback: `fyt_props.sh` has no SELinux domain of its own.

Other `TODO(fyt)` notes from before the first build were answered by the boot (the `/oem` props
are set and the FYT apps run). They are now plain `Note:` comments.

## Contents

| Patch | Applies to | What it does |
|---|---|---|
| [`system/core/0001-fyt-load-oem-props.patch`](system/core/0001-fyt-load-oem-props.patch) | `system/core` | **P0.** FYT's second-stage `init` additions: `/dev/oem_link`, `/oem` symlink in the root image, the `/oem` prop files and the sysfs-derived `ro.fyt.*` props |
| [`system/core/0002-init-fatal-reboot-to-recovery.patch`](system/core/0002-init-fatal-reboot-to-recovery.patch) | `system/core` | **P0c.** A fatal `init` error reboots to recovery instead of `bootloader` (fastboot mode on this U-Boot, which never reads the USB stick). |
| [`system/core/0003-fyt-usb-configfs-as-stock.patch`](system/core/0003-fyt-usb-configfs-as-stock.patch) | `system/core` | USB gadget setup as on stock: the `adb` configuration doesn't bind the gadget itself |
| [`system/sepolicy/0001-fyt-platform-types.patch`](system/sepolicy/0001-fyt-platform-types.patch) | `system/sepolicy` | **P0b.** Adds `fyt/public` and `fyt/private`: the 76 FYT and Unisoc platform types that the kept vendor policy references, their 29.0 mapping (21), plus FYT file, property and service contexts |
| [`frameworks/base/0001-fyt-syu-ipc.patch`](frameworks/base/0001-fyt-syu-ipc.patch) | `frameworks/base` | **P1.** `com.syu.ipc.*` in `framework.jar`, `RemoteCallbackList.updateAll/updateOne`, and `RemoteToolkitBsp` + `MGesture` registered as `syu` by `system_server` |
| [`frameworks/base/0002-fyt-no-permission-review-for-system-apps.patch`](frameworks/base/0002-fyt-no-permission-review-for-system-apps.patch) | `frameworks/base` | **P0d.** No legacy permission-review screen for system apps (FYT's `/oem` apps target old SDKs) |
| [`frameworks/base/0003-fyt-p4-acc-power.patch`](frameworks/base/0003-fyt-p4-acc-power.patch) | `frameworks/base` | **P4.** ACC power handling (`LsecPower`) and a screen timeout that can't overflow |
| [`frameworks/base/0004-fyt-skip-oem-apps.patch`](frameworks/base/0004-fyt-skip-oem-apps.patch) | `frameworks/base` | **P11.** PackageManager skips the `/oem/app` entries named in `ro.fyt.oem.skip_apps`. The device tree lists `Launcher3`, so FYT's copy doesn't hide LineageOS's Trebuchet (same package name) |
| [`packages/modules/Connectivity/0001-0003`](packages/modules/Connectivity/) | `packages/modules/Connectivity` | **BPF tolerance, from TrebleDroid** (authors in the patch headers, Apache-2.0; taken from GammaOSNext's copy, `lineage_patches_unified/patches_treble_td/platform_packages_modules_Connectivity`: our 0001, 0002, 0003 are its 0001, 0005, 0006). 0002 is required: the stock 4.14 kernel has no BPF JIT, so `netbpfload` can't write `/proc/sys/net/core/bpf_jit_enable`, exits, and init reboots the unit (`reboot_on_failure`). 0001 makes a failed cgroup BPF attach in netd non-fatal; 0003 (with `system/netd/0001`) keeps netd running when its BPF init fails. Not covered: a BPF program that fails the 4.14 verifier still makes `netbpfload` return 2, and init then reboots the unit. Check `logcat -b all | grep -i bpf` on the first boot |
| [`system/netd/0001`](system/netd/) | `system/netd` | **From TrebleDroid** (`system_netd` patch 0004). netd no longer exits when `libnetd_updatable` init fails (cgroup BPF setup on a 4.14 kernel). Goes with Connectivity 0003 |
| [`build/soong/0001`](build/soong/) | `build/soong` | Adds `com.syu.ipc` to the boot jar package allow list. P1 puts that package into `framework.jar`, and the check runs in every `mka bacon` |
| [`device-fallback/`](device-fallback/) | device tree | `BoardConfig.fyt.mk` (lines the device tree needs for P0/P0b, **required in both designs**), and a P0 fallback without the `system/core` patch: `fyt-oem.rc` + `fyt_props.sh` |
| [`apply.sh`](apply.sh) | | Applies the patches in order |

## How to apply

```bash
# after `repo sync` of lineage-21.0
common/patches/apply.sh ~/lineage --check   # dry run, changes nothing
common/patches/apply.sh ~/lineage           # git apply --index into each project (staged, not committed)
```

`apply.sh` skips a patch that is already applied and stops at the first one that does not apply.
To undo a project: `git -C ~/lineage/<project> reset --hard`. Manual equivalent per patch:
`cd ~/lineage/<project> && git apply <patch>` (or `patch -p1 < <patch>`).

This device tree already includes the board lines P0 and P0b need: `common/BoardConfigCommon.mk` includes
[`common/BoardConfig.fyt.mk`](../BoardConfig.fyt.mk). Don't also include
[`device-fallback/BoardConfig.fyt.mk`](device-fallback/BoardConfig.fyt.mk): it is a copy for other device
trees, and including both compiles the FYT policy twice. Its lines are:

- `BOARD_ROOT_EXTRA_FOLDERS += fem elable lsecfs`: the stock first-stage fstab (kept boot ramdisk)
  mounts `by-name/oem` on `/fem` and the logical `elable` on `/elable`, so the mount points must
  exist in the LineageOS root.
- `BOARD_FYT_OEM_LINK := true`: makes `/oem` a symlink to `/dev/oem_link` (P0).
- `SYSTEM_EXT_PUBLIC_SEPOLICY_DIRS` / `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS` += `system/sepolicy/fyt/...` (P0b).
  On 17.1 these were `BOARD_PLAT_*_SEPOLICY_DIR`, which Android 14 rejects.

Build **userdebug** (or eng). The unit's DTB passes `androidboot.selinux=permissive`, which only
user builds ignore, and FYT's own policy relies on permissive mode (see P0b).

## LineageOS 21 port

Ported 2026-12-09 against these commits (pinned in `manifests/local_manifest.xml`):

| Project | `lineage-21.0` commit |
|---|---|
| `system/core` | `ec299bf6da55702b7b9675d60a0faf2815f0dc6d` |
| `system/sepolicy` | `83bf38d56eac5d44b59bad9b497521274734ee34` |
| `frameworks/base` | `d4d76baa424bd1c634ac6f3a537d4b1c0b03ae15` |
| `packages/modules/Connectivity` | `965d387f90f22d20c3cba4dc90fd900f2e1b7ed0` |
| `system/netd` | `dbc81b7c46cc59f761c0ac5e390f3fc71dfa7b40` |
| `build/soong` | `7e2be266cfde19c5e0cbc8e4ed016d5572abd4fb` |

Check: each patch passes `git apply --check` on a clean clone of that commit, and `apply.sh`
applies all thirteen in order on the build PC's synced tree. Not compiled yet.

| Patch | 21 status | What changed |
|---|---|---|
| `system/core/0001` (P0) | rewritten | Android 14 calls `PropertyLoadBootDefaults()` from `PropertyInit()`, after the property area exists. `FytEarlyInit()` moved there (static, so `init.cpp` and `property_service.h` are no longer touched). `property_set()` became `InitPropertySet()`. `load_properties_from_file()` returns a `Result` now; a missing `/oem` file is logged at INFO. `rootdir/Android.mk`: also adds the `/oem` link to `ALL_ROOTDIR_SYMLINKS`. |
| `system/core/0002` (P0c) | rewritten (context only) | Same one-line default change. The target can now also come from bootconfig. |
| `system/core/0003` (USB configfs) | applies unchanged | |
| `system/sepolicy/0001` (P0b) | rewritten | Same 76 types (15 FYT, 61 Unisoc; the 17.1 text said 79, the files always had 76). The device adds the dirs with `SYSTEM_EXT_{PUBLIC,PRIVATE}_SEPOLICY_DIRS`. New `fyt/private/compat/29.0/29.0.cil` maps each `<type>_29_0` to the type. The 7 property types use `system_public_prop()`. |
| `frameworks/base/0001` (P1) | rewritten (small) | `android.compat.annotation.UnsupportedAppUsage` (the `android.annotation` copy is gone). `SystemServer` uses `t.traceBegin()`; same position, before `ShortcutService`. |
| `frameworks/base/0002` (P0d) | rewritten | The check is now `PermissionManagerServiceImpl.isPermissionsReviewRequiredInternal()`. The system flag comes from `PackageStateInternal.isSystem()`. |
| `frameworks/base/0003` (P4) | rewritten | Wakefulness is per `PowerGroup` in 14. Sleep and wake hooks are in `updateGlobalWakefulnessLocked()` (ASLEEP and AWAKE cases). The partial wake lock filter is in `updateWakeLockSummaryLocked()`. "Never dim" is in `PowerGroup.getDesiredScreenPolicyLocked()` through `LsecPower.neverDim()`. The ACC receiver is registered with `RECEIVER_EXPORTED`. |
| `frameworks/base/0004` (P11) | rewritten | The scan loop moved to `InstallPackageHelper.installPackagesFromDir()`. Same property and logic. |
| `device-fallback/` | updated | `BoardConfig.fyt.mk` uses `SYSTEM_EXT_*_SEPOLICY_DIRS`. `fyt-oem.rc` and `fyt_props.sh` are unchanged. Init only warns about the missing domain for `fyt_props.sh` while permissive (`init/service.cpp`). |

No patch was dropped, and no new patch was needed (see (a) below).

### Device tree changes the port needs (outside `common/patches/`)

- Android 14 rejects `BOARD_PLAT_PUBLIC_SEPOLICY_DIR` and `BOARD_PLAT_PRIVATE_SEPOLICY_DIR`.
  `build/make/core/config.mk` declares them with `KATI_obsolete_var`. `common/BoardConfig.fyt.mk`
  and `common/BoardConfigCommon.mk` still use them; rename them to `SYSTEM_EXT_*_SEPOLICY_DIRS`.
- Optional, for the old `/oem` apps: `debug.wm.disable_deprecated_target_sdk_dialog=1` and
  `debug.wm.disable_deprecated_abi_dialog=1` (see (a) and (e)).

### Android 14 questions

**(a) Does the minimum installable targetSdk block FYT's `/oem` apps at boot?** No [src]. The
only check is in `InstallPackageHelper.preparePackageLI()`
(`services/core/java/com/android/server/pm/InstallPackageHelper.java`): it throws
`INSTALL_FAILED_DEPRECATED_SDK_VERSION` when `!bypassLowTargetSdkBlock &&
parsedPackage.getTargetSdkVersion() < MIN_INSTALLABLE_TARGET_SDK`.
`MIN_INSTALLABLE_TARGET_SDK` is `Flags.minTargetSdk24() ? N (24) : M (23)`
(`PackageManagerService.java`). `preparePackageLI()` runs only for real installs (sessions,
`adb install`, updates). The boot scan runs `InitAppsHelper.scanSystemDirs()`, then
`installPackagesFromDir()`, then `addForInitLI()`, and that path has no targetSdk check. So
`com.syu.ms` (targetSdk 17) is scanned as a system app. Limits:
- An update of an `/oem` app installed into `/data` with targetSdk < 23 (or 24) is refused,
  unless the installer passes `--bypass-low-target-sdk-block`. If FYT's own updater installs old
  APKs, it will fail.
- `AppWarnings.showDeprecatedTargetDialogIfNeeded()` (`services/core/java/com/android/server/wm/AppWarnings.java`)
  shows a warning dialog when an activity starts with targetSdk < `ro.build.version.min_supported_target_sdk`.
  That is 28 in LineageOS 21 (`build/make/core/version_util.mk`). It does not block anything,
  and `debug.wm.disable_deprecated_target_sdk_dialog=1` turns it off.

**(b) Are `/oem` apps still scanned as system apps?** Yes [src]. `PackagePartitions.SYSTEM_PARTITIONS`
(`core/java/android/content/pm/PackagePartitions.java`) contains `Environment.getOemDirectory()`
(`/oem`) as `PARTITION_OEM` (no priv-app folder, overlays allowed). `InitAppsHelper.scanSystemDirs()`
scans `/oem/app` with `mSystemScanFlags | SCAN_AS_OEM`, and `mSystemScanFlags` includes
`SCAN_AS_SYSTEM`. The order is system, vendor, odm, oem, product, system_ext, so `/oem` is still
scanned before `/product` and `/system_ext`. P11 is still needed.

**(c) Where does P11 go?** [src] The per-file loop of 17.1's `PackageManagerService.scanDirLI()` is now
`InstallPackageHelper.installPackagesFromDir()`. P11 reads `ro.fyt.oem.skip_apps` there when
`scanFlags` has `SCAN_AS_OEM` and skips the listed names before `parallelPackageParser.submit()`.

**(d) Does sepolicy 21 still support the Android 10 (29.0) vendor?** Yes [src]. `prebuilts/api/29.0/`
and `private/compat/29.0/{29.0.cil,29.0.compat.cil,29.0.ignore.cil}` are present, and
`compat/Android.bp` builds `plat_29.0.cil` and `system_ext_29.0.cil`. `PLATFORM_SEPOLICY_COMPAT_VERSIONS`
in `build/make/core/config.mk` is 29.0 to 34.0. Init loads `/system/etc/selinux/mapping/29.0.cil`
and, if present, `/system_ext/etc/selinux/mapping/29.0.cil` (`system/core/init/selinux.cpp`).
How the FYT types reach the mapping in 14:
- `se_build_files` (`build/soong/build_files.go`) collects `compat/29.0/29.0.cil` from every
  `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS` entry into `system_ext_29.0.cil`. `tests/combine_maps.py`
  keeps those lines when it chains 29.0 to 30.0 and up.
- The file also declares each `<type>_29_0`. The host `sepolicy_compat_test` compiles the mapping
  against `prebuilts/api/29.0` (which has no FYT types). Both host and init run `secilc -m`
  (multiple declarations; `build/soong/policy.go`, `init/selinux.cpp`), so the second declaration
  in the vendor's `plat_pub_versioned.cil` is allowed [src for the flags, inf for the result].
- As on 17.1, the stock vendor's precompiled policy will not match, so init compiles the policy
  on the unit [inf].

**(e) Hidden API and background starts for apps sharing `android.uid.system` or `android.uid.systemui`.** [src unless marked]
- Hidden API: `ApplicationInfo.isAllowedToUseHiddenApis()` (`core/java/android/content/pm/ApplicationInfo.java`)
  returns true for `isSignedWithPlatformKey()`. Every app in `android.uid.system` or `android.uid.systemui`
  must be signed with the platform key, so `com.syu.ms` and the systemui-uid apps are exempt.
  Other `/oem` system apps (for example `com.syu.steer`) are exempt only with
  `usesNonSdkApi`. Without it they still reach `com.syu.ipc`, because every member is
  `@UnsupportedAppUsage` (no `maxTargetSdk`), which is allowed with a log warning.
- Background activity starts: `BackgroundActivityStartController` allows `callingAppId == SYSTEM_UID`,
  so `com.syu.ms` is not limited. Apps in `android.uid.systemui` share that UID's permissions, and
  SystemUI requests `START_ACTIVITIES_FROM_BACKGROUND` (`packages/SystemUI/AndroidManifest.xml`).
  Whether the privileged grant reaches the shared UID when the FYT package is on `/oem` (no
  priv-app) is [inf], not checked.
- Android 12 to 14 limits on foreground service starts, exported flags and implicit broadcasts
  apply only to apps with targetSdk >= 31 or 34, so they don't affect the targetSdk 17 to 19 apps.
  `system_server` is affected: `ActivityManagerService.registerReceiverWithFeature()` throws for
  the system UID when a receiver for a non-protected broadcast has no exported flag. P4 now passes
  `RECEIVER_EXPORTED`. P1 registers no receiver.
- 32-bit: `com.syu.ms` is 32-bit only. `AppWarnings.showDeprecatedAbiDialogIfNeeded()` shows a
  dialog on 64-bit devices (`debug.wm.disable_deprecated_abi_dialog=1` turns it off). The build
  still needs the 32-bit zygote (`zygote64_32`) [inf].

### Open risks (21)

- **Not compiled.** The likeliest build breaks: Java API drift in the classes the patches call
  (checked by reading, not by `javac`), errorprone `@GuardedBy` checks in `PowerManagerService`,
  and sepolicy `sepolicy_tests` or neverallow rules on the FYT domains with no allow rules.
- **Boot jar package check.** `build/soong/java/boot_jars.go` adds `check-boot-jars` to `droidcore`,
  and `build/soong/scripts/check_boot_jars/package_allowed_list.txt` has no `com\.syu\.ipc`.
  `framework.jar` now holds `com.syu.ipc.*`, so `m droid` likely fails. The fix is one line in
  `build/soong`, a fourth patched project that `apply.sh` does not cover yet. It is unknown
  whether 17.1 ran the equivalent check (the build PC logs were not read).
- **Signing.** `com.syu.ms` keeps `android.uid.system` only if the build's platform key equals the
  key FYT signed `/oem` with. This held on 17.1 [inf: test-keys]. A build with its own release
  keys would break the `/oem` system-uid apps.
- **P4 is the least certain port.** In 14, `wakeup()` runs when the global state becomes AWAKE, and
  `sleep()` when it becomes ASLEEP, including from DOZING. With one display this matches 17.1
  [inf]. The "never dim" hook reads a static in `LsecPower` without the PMS lock, as a volatile.
- **SELinux mapping.** If secilc refuses the duplicate `typeattribute` lines, drop them from
  `fyt/private/compat/29.0/29.0.cil` and set `BOARD_SYSTEM_EXT_PREBUILT_DIR` to a copy of
  `fyt/public` under `prebuilts/api/29.0/public`.
- **`/oem` updates.** Updated `/oem` apps installed into `/data` with targetSdk < 23 or 24 are refused (see (a)).

## P0: init (`system/core`)

### What stock FYT `init` does

Read from the stock `/system/bin/init` (extracted from `the stock system.img`). Its
`.gnu_debugdata` section still carries the function names, so each behaviour below maps to a
named stock function. I compared the disassembly with the live values in
`the stock unit's getprop` and `sys/fytver.txt`.

| Stock function (call site) | Behaviour | Live value |
|---|---|---|
| `SecondStageMain` (after SELinux setup) | `symlink("/elable", "/dev/oem_link")` if `access("/elable/Ver", R_OK)==0` (then `lsec_setfota()`: writes `1` to `/sys/lsecinfo/fota_state`), else `symlink("/fem", "/dev/oem_link")`. `/oem` in the root is a symlink to `/dev/oem_link` | `/elable` has only `for_build_err`, so `/oem -> /dev/oem_link -> /fem` |
| `setPlatform()` (from `fyt_setprop()`, just before `property_load_boot_defaults`) | `/sys/fytver/platform` → `ro.fyt.realplatform`, and `sys.fyt.platform` = literal `"6315"`; `/sys/fytver/appplatform` → `ro.fyt.platform`; `/sys/fytver/boardtype` → `ro.fyt.boardtype`; a `W` in boardtype → `ro.lsec.fixedwifi=true` | `6315`, `6315`, `6315`, `F` (so no fixedwifi) |
| `fyt_serialno()` | first 32 bytes of `/sys/bus/mmc/devices/mmc0:0001/cid` → `serialno` and `ro.serialno` (the latter fails if already set from `ro.boot.serialno`) | both set |
| `lsec_setdebuggable()` | `/sys/lsecinfo/debuggable` in 1..9 → `ro.lsec.debuggable=1` **and `ro.debuggable=1`** | `0`, so neither |
| `fyt_setRotation()` | `/sys/fytver/rotation` ∈ {90,180,270} → `ro.sf.hwrotation=<value>`, else `0`; `/sys/lsecinfo/ubootrotation` ∈ {90,180,270} → `ro.sf.swrotation=<value>`, `360` → `0`, else unset | `0`; `999`, so unset |
| `property_load_boot_defaults()` | after all AOSP files, into the same map: `/oem/app/lsecfota.prop` (filter `ro.*`), `/oem/app/fyt.prop`, `/oem/app/config.txt` (or `/fem/app/config.txt` if that is missing), `/oem/fota_build.prop`, `/oem/app/fyt_build.prop`. Also `/system/app/app2system.prop` before everything | `fyt.prop` and `config.txt` exist; the other files do not |
| `setsubPlatform()` + two immediates (same function, before the map is applied) | `/sys/fytver/subplatform` → `sys.fyt.subplatform`; `ro.lsec.i2s_event=1` is hard-coded. Stock also hard-codes `ro.fyt.mcu_type=1`; here it comes from the unit's `system.prop` (units/<unit>/), because it differs between units | `1`, `1`, `1` |
| `do_mount` | runs `e2fsck` before mounting `by-name/lsecfs` on `/lsecfs` | not ported (optional) |
| `lsec_backlight_off()` (reboot.cpp) | writes `/sys/fytver/bl_en` at shutdown | not ported (belongs with P4, ACC/power) |
| `HandlePropertySet` | logs the caller's cmdline when `ro.lsec.cust.info` is set | logging only, not ported |

The remaining `ro.lsec.*` props are not from `init`: `ro.lsec.platform` comes from
`vendor/build.prop`, `ro.lsec.homepage_base` from `vendor/default.prop`, and
`ro.lsec.app.version` / `ro.lsec.cust.info` from `sqlwarn` (strings in the binary).

### Design chosen: patch `property_service.cpp` + `init.cpp`

The patch adds `FytEarlyInit()` (link + `setPlatform` + serial + debuggable + rotation), called in
`SecondStageMain` immediately before `property_load_boot_defaults()`, and
`FytLoadOemProperties()` at the end of the file list inside `property_load_boot_defaults()`. This
gives the stock ordering exactly:

1. The sysfs-derived `ro.*` values are set before any prop file is applied, so they win.
2. The `/oem` files go into the same `std::map` as `build.prop`, after it. A later file
   overrides an earlier one, `ro.*` included, as on stock.
3. `ro.lsec.i2s_event` is set directly before the map is applied. `ro.fyt.mcu_type` comes from the unit's `system.prop` through the same map.
4. All of this happens before `StartPropertyService()` and before any rc action runs, so
   `com.syu.ms` (an app, started long after `boot_completed`'s precursors) always sees the
   values. It reads `ro.fyt.platform` to pick the MCU port (`/dev/ttyS2`) and
   `ro.fyt.mcu_type` for the baud rate (docs:fyt-software/car-stack-runtime.md).

Property permissions: the values are set by `init` itself (`InitPropertySet`, context
`u:r:init:s0`). AOSP 10 allows `init` to set every `property_type`
(`public/init.te: allow init property_type:property_service set`), and `/oem/...` files are
loaded with the init context (only `/vendor` and `/odm` use `vendor_init`). `ro.fyt.*` and
`ro.lsec.*` fall under `default_prop`, `sys.fyt.*` under `system_prop`, `persist.fyt.*`/
`persist.lsec.*` under `lsec_prop` (P0b). Everything is a no-op when `/sys/fytver` is absent.

Deliberate differences from stock (all commented in the code):

- `ro.debuggable=1` from `/sys/lsecinfo/debuggable` is **not** ported, so firmware cannot make
  the build debuggable. `ro.lsec.debuggable` is still set.
- Sysfs values are trimmed of whitespace (stock uses raw `read()` bytes; live values contain none).
- `app2system.prop` is not loaded (absent on the unit).

Why not LineageOS's `TARGET_INIT_VENDOR_LIB` (`vendor_load_properties()`)? It runs *after* the
prop map has been applied, so the sysfs `ro.*` values would lose against any prop file and the
`/oem` files could not override `build.prop` values without `__system_property_update` hacks.
The in-tree patch is the same size and keeps the stock order.

### Fallback without the `system/core` patch

[`device-fallback/fyt-oem.rc`](device-fallback/fyt-oem.rc) and
[`device-fallback/fyt_props.sh`](device-fallback/fyt_props.sh), carried by the device tree. On
`early-init` it bind-mounts `/fem` on `/oem` and runs the script as root. The script creates
`/dev/oem_link`, sets the same props from sysfs and parses the same `/oem` files with `setprop`.
`early-init` runs before every service class and every app, so the ordering for `com.syu.ms` holds.
Limits: it runs after `property_load_boot_defaults()`, so an `ro.*` key that a `build.prop` already
set cannot be overridden by `/oem` files. On this unit no `fyt.prop`/`config.txt` key is in any
build.prop (checked against the dumped build.prop files). The fallback has not been booted, so this
is not verified on the unit. Also, it relies on
permissive mode, because it runs without its own SELinux domain. Don't set `BOARD_FYT_OEM_LINK`
when you use only the fallback.

## P0b: SELinux (`system/sepolicy`)

### Method

`vendor_sepolicy.cil` (kept) uses the platform types as versioned attributes `<type>_29_0`. The
stock `system/etc/selinux/mapping/29.0.cil` maps 1057 of them. I compared that list with the types
declared in LineageOS 17.1 `public/` (identical to `prebuilts/api/29.0/public/`; `pdx_*` come from
AOSP macros). The 17.1 notes counted 79 types (15 FYT, 64 Unisoc); the patch files declare 76
(15 FYT, 61 Unisoc), and the difference was not rechecked. The patch declares them with the
**same attribute sets as the stock `plat_sepolicy.cil`**.

### FYT types (`fyt/public/fyt.te`)

| Type | Attributes | Evidence |
|---|---|---|
| `syu_service` | `app_api_service service_manager_type system_server_service` | `plat_service_contexts:250` `syu`; registered by `system_server` |
| `lsec_service` | `service_manager_type` | `plat_service_contexts:251-252` `sqlfmserver`, `sqlfmservice` |
| `lsec_prop` | `property_type` | `plat_property_contexts:224-225` `persist.fyt.`, `persist.lsec.` |
| `sysfs_lsec` | `fs_type sysfs_type` | `vendor_file_contexts:126,170,172` `/sys/fytver`, `/sys/icn6202`, `/sys/lsecinfo`; `vendor_sepolicy.cil:6397` |
| `lsec_device` | `dev_type` | `plat_file_contexts:314` `/dev/sqlradio` |
| `lsec_block_device` | `dev_type` | declared in stock plat policy and in vendor `plat_pub_versioned.cil`; no context entry found |
| `i2c_device` | `dev_type` | `plat_file_contexts:78` `/dev/i2c-[0-9]+` (MFi chip on i2c-3). AOSP 10 dropped it from public |
| `sqlwarn`, `sqlwarn_exec` | `coredomain domain mlstrustedsubject`; `exec_type file_type system_file_type` | `plat_file_contexts:386`; vendor `init.syu.rc` `seclabel u:r:sqlwarn:s0` |
| `sqlactive`, `sqlactive_exec` | `coredomain domain netdomain`; exec | `plat_file_contexts:417` |
| `sqlfmserver`, `sqlfmserver_exec` | `coredomain domain mlstrustedsubject`; exec | `plat_file_contexts:449` |
| `nativecamera`, `nativecamera_exec` | `coredomain domain`; exec | `plat_file_contexts:368` |

### Unisoc types (`fyt/public/unisoc.te`, declarations only)

`addon_service apr_data_file aprd aprd_exec cmd_services cmd_services_exec cndaemon_socket
connectionEx_service dataLogDaemon dataLogDaemon_exec dsd_socket embmsd embmsd_exec ext_data
ext_data_exec fsmgr fsmgr_exec hprof_file ims_bridged ims_bridged_exec led_service log_service
log_service_exec minidumpd minidumpd_exec modemlog_connmgr_service modemlog_connmgr_service_exec
net_eth0_prop net_share_prop netbox netbox_exec networkadapter_service performance_fw_service
performancemanager performancemanager_exec performancemanager_service power_ex_service
powerguru_service proc_minidump_gesture qemu_cmdline qemu_prop radio_noril_prop security_service
slogmodem slogmodem_exec sprd_networkcontrol sprd_networkcontrol_exec srmi_proxyd
srmi_proxyd_exec srmi_service ssense_service unisoc_ai_service usbethernet_service vce_service
ylog ylog_exec ylog_file ylog_prop zebu zebu_exec zebu_file`

No contexts are added for these, because LineageOS does not ship the Unisoc `/system` daemons.

### Private part

`fyt/private`: `init_daemon_domain()` for the four FYT daemons we carry (`sqlwarn`, `sqlactive`,
`sqlfmserver`, `nativecamera`), `add_service(system_server, syu_service)`,
`add_service(sqlfmserver, lsec_service)`, and the FYT lines of stock `plat_file_contexts`,
`plat_property_contexts` and `plat_service_contexts`. Stock FYT has almost no allow rules for its
types: only declarations, init transitions and `dontaudit`s. It relies on permissive mode.

### What the evidence says about "does it compile without P0b"

`docs:fyt-software/car-stack-runtime.md` expected on-device policy compilation to fail. The stock files show it
probably would **not** fail. The vendor `plat_pub_versioned.cil` declares every `<type>_29_0` it
uses, init compiles with multiple declarations allowed, and unmapped attributes are just empty
(inference; not tested). Without P0b, though, every vendor rule on those attributes silently
becomes a no-op, and the labels the vendor side uses (`u:r:sqlwarn:s0` in `init.syu.rc`,
`sysfs_lsec` in `vendor_file_contexts`) are invalid. The services then fail to start, and sysfs
nodes keep the generic label. So P0b is still required.

## P1: `syu` binder (`frameworks/base`)

- `core/java/com/syu/ipc/`: `IRemoteToolkit`, `IRemoteModule`, `IModuleCallback` are hand-written
  binder stubs, not `.aidl`. The generated layout must match stock byte for byte, and `.aidl` would
  also need `Android.bp` edits (the framework lists AIDL files one by one). Wire ABI, checked
  against stock `framework.jar` **and** the copies bundled in `com.syu.ms` (`x/b.java`, `x/c.java`,
  `x/d.java`):

  | Descriptor | Codes |
  |---|---|
  | `com.syu.ipc.IRemoteToolkit` | 1 `getRemoteModule(int)`, 2 `ismapapplication(int)`, 3 `procName(int)`, 4 `sendToSyuServiceAudioInformation(int,int[],float[],String[])`, 5 `notify(int,String)` |
  | `com.syu.ipc.IRemoteModule` | 1 `cmd`, 2 `get` → `ModuleObject` (presence int + `int[] float[] String[]`), 3 `register(cb,int,int)`, 4 `unregister(cb,int)` |
  | `com.syu.ipc.IModuleCallback` | 1 `update(int,int[],float[],String[])` |

  `com.syu.ms` sends `cmd`/`register`/`unregister` and `update` one-way; the stubs accept both forms.
  `ModuleObject`, `ModuleCallbackList`, `DataSyu`, `FinalBsp`, `RemoteModuleBsp` match the stock
  classes, including public fields and the misspelled `DataSyu.vechile`. `com.syu.carlink` also
  bundles copies of these classes and references `updateAll`/`updateOne`. Because the boot
  classpath wins, the framework copies must be a superset, so `RemoteCallbackList` gets FYT's
  `updateAll()`/`updateOne()` (`@hide`).
- Hidden API: all members that apps call are `@UnsupportedAppUsage` (greylist). Platform-signed apps
  (`com.syu.ms`, the systemui-uid apps) are exempt anyway; this covers `/oem` apps that are not
  platform-signed (`com.syu.steer` has no shared UID). Open: nobody has run
  `adb logcat | grep -i "hidden.*com/syu/ipc"` on the unit yet.
- `services/core/java/com/android/server/RemoteToolkitBsp.java`, `MGesture.java`: same behaviour as
  stock (handler thread `lsec` at `THREAD_PRIORITY_URGENT_DISPLAY`, codes 5/7/9 to clients,
  `/proc/<pid>/cmdline` lookups, navigation package list, `sys.fyt.volume` poller only with
  `ro.lsec.haveslipkey`). Small hardening against crashes: null and bounds checks where stock
  would throw in `system_server`.
- `SystemServer.startOtherServices()`: `ServiceManager.addService("syu", new RemoteToolkitBsp(context, wm))`
  at the stock position (after the background job schedules, before `ShortcutService`), wrapped in
  `try/catch` + `reportWtf`.
- Not added: `Context.SYU_SERVICE`. It is a compile-time constant, inlined into the apps, so no
  runtime caller needs it.

## Verify on the unit

Run these over `adb` on a LineageOS boot. Expected values come from the stock unit.

```bash
# P0: link and props
adb shell 'ls -l /oem /dev/oem_link; ls /oem/app | head -3'      # /oem -> /dev/oem_link -> /fem
adb shell 'dmesg | grep -E "FYT:|fyt_props:"'                     # init log lines, no "cannot read"
adb shell 'getprop | grep -E "ro\.fyt\.|sys\.fyt\.(platform|subplatform|bluetooth_type)|ro\.lsec\.(i2s_event|fixedwifi|debuggable)|ro\.sf\.(hw|sw)rotation|ro\.build\.fyt"'
adb shell 'getprop serialno | wc -c'                              # 33 (32 chars + newline); don't paste the value
```

| Prop | Expected |
|---|---|
| `ro.fyt.platform` / `ro.fyt.realplatform` / `sys.fyt.platform` | `6315` / `6315` / `6315` |
| `ro.fyt.boardtype` / `ro.fyt.mcu_type` / `sys.fyt.subplatform` | `F` / `1` / `1` |
| `ro.lsec.i2s_event` / `ro.sf.hwrotation` | `1` / `0` |
| `ro.sf.swrotation`, `ro.lsec.fixedwifi`, `ro.lsec.debuggable` | unset |
| from `/oem/app/fyt.prop` and `config.txt` | `ro.build.fytmanufacturer=43`, `ro.fyt.uiid=6`, `ro.fyt.launcher=com.android.launcher4`, `sys.fyt.bluetooth_type=1` |

The full stock list of `ro.fyt.*` keys is in `getprop.txt:582-607`. Diff it with
`diff <(grep -E '^\[(ro|sys)\.fyt\.' getprop.txt | sort) <(adb shell getprop | grep -E '^\[(ro|sys)\.fyt\.' | sort)`.
Expect differences only in runtime-set `sys.fyt.*` keys (`bt_version`, `carplay`, `cpstate`, ...).

```bash
# P0b: policy loaded, types mapped, labels valid
adb shell 'grep -cE "\((syu_service|lsec_prop|sysfs_lsec|sqlwarn|i2c_device)_29_0 " /system/etc/selinux/mapping/29.0.cil'  # 5
adb shell 'su -c "ls -Z /sys/fytver/platform /system/bin/sqlwarn /dev/i2c-3"'   # sysfs_lsec, sqlwarn_exec, i2c_device
adb shell 'ps -AZ | grep -E "sqlactive|sqlfmserver"'               # u:r:sqlactive:s0, u:r:sqlfmserver:s0
adb shell 'dmesg | grep -iE "selinux|secilc" | grep -iE "fail|error"' # nothing
adb logcat -b all -d | grep -E "avc:.*(syu_service|lsec_|sqlwarn)" | head   # permissive, informational

# P1: syu binder
adb shell service list | grep -w syu                 # syu: [com.syu.ipc.IRemoteToolkit]
adb shell service call syu 3 i32 1                   # procName(1) -> parcel containing "/system/bin/init"
adb logcat -b all -d | grep -E "SYU Service|fyt_service|syu_service"   # "SYU Service", then register lines once com.syu.ms runs
```

## Risks

- **New LineageOS changes can break the build.** The patches build against the pinned
  `lineage-17.1` inputs. Likely breaks after a re-sync: a LineageOS-only type colliding with one
  of the 79 declared types (`qemu_prop`, `i2c_device`, `hprof_file`); a Q neverallow or
  `sepolicy_tests` check on domains with no rules.
- **`/oem` as a symlink** (`BOARD_FYT_OEM_LINK`): works in builds 1 to 4, and the `/oem` apps run.
  If something trips on it later, the fallback's bind mount is an untested alternative.
- **Security:** like stock, `syu` is an `app_api_service`: any app can call
  `sendToSyuServiceAudioInformation()` and push "button" events (code 2) into `com.syu.ms`, which
  then injects real key events. Kept for compatibility; restrict it once P3 shows who must call it.
- **Permissive mode is required.** FYT's own policy has no allow rules for its types. Going
  enforcing needs the denial list from docs:fyt-software/car-stack-runtime.md
- `MGesture.onPointerEvent()` is the least-tested part. If touch reports look odd,
  compare them with the syu touch reports from a stock unit.
- `serialno` is derived from the eMMC CID, as on stock, and may feed FYT activation (`sqlactive`).
  If activation fails, compare `getprop serialno` with the stock unit (privately; do not commit it).
