# FYT compatibility patches for LineageOS 17.1

Patches P0, P0b and P1. With them,
FYT's closed system apps (`com.syu.ms` and the rest of `/oem`, kept unchanged) find what they
expect on a LineageOS 17.1 `system`: the `/oem` link, the `ro.fyt.*` properties, the FYT SELinux
types used by the kept stock vendor policy, and the `syu` binder in `system_server`.

Target: Joying JY-TQ160N4G-1, FYT platform 6315, Unisoc UIS7862 (`ums512_1h10`), stock build 35420.

**Status: built and booted.** The patches went into five full LineageOS 17.1 builds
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
| [`system/sepolicy/0001-fyt-platform-types.patch`](system/sepolicy/0001-fyt-platform-types.patch) | `system/sepolicy` | **P0b.** Adds `fyt/public` and `fyt/private`: the 79 FYT and Unisoc platform types that the kept vendor policy references, plus FYT file, property and service contexts |
| [`frameworks/base/0001-fyt-syu-ipc.patch`](frameworks/base/0001-fyt-syu-ipc.patch) | `frameworks/base` | **P1.** `com.syu.ipc.*` in `framework.jar`, `RemoteCallbackList.updateAll/updateOne`, and `RemoteToolkitBsp` + `MGesture` registered as `syu` by `system_server` |
| [`frameworks/base/0002-fyt-no-permission-review-for-system-apps.patch`](frameworks/base/0002-fyt-no-permission-review-for-system-apps.patch) | `frameworks/base` | **P0d.** No legacy permission-review screen for system apps (FYT's `/oem` apps target old SDKs) |
| [`frameworks/base/0003-fyt-p4-acc-power.patch`](frameworks/base/0003-fyt-p4-acc-power.patch) | `frameworks/base` | **P4.** ACC power handling (`LsecPower`) and a screen timeout that can't overflow |
| [`frameworks/base/0004-fyt-skip-oem-apps.patch`](frameworks/base/0004-fyt-skip-oem-apps.patch) | `frameworks/base` | **P11.** PackageManager skips the `/oem/app` entries named in `ro.fyt.oem.skip_apps`. The device tree lists `Launcher3`, so FYT's copy doesn't hide LineageOS's Trebuchet (same package name) |
| [`device-fallback/`](device-fallback/) | device tree | `BoardConfig.fyt.mk` (lines the device tree needs for P0/P0b, **required in both designs**), and a P0 fallback without the `system/core` patch: `fyt-oem.rc` + `fyt_props.sh` |
| [`apply.sh`](apply.sh) | | Applies the patches in order |

## How to apply

```bash
# after `repo sync` of lineage-17.1
common/patches/apply.sh ~/lineage --check   # dry run, changes nothing
common/patches/apply.sh ~/lineage           # git apply --index into each project (staged, not committed)
```

`apply.sh` skips a patch that is already applied and stops at the first one that does not apply.
To undo a project: `git -C ~/lineage/<project> reset --hard`. Manual equivalent per patch:
`cd ~/lineage/<project> && git apply <patch>` (or `patch -p1 < <patch>`).

Then add [`device-fallback/BoardConfig.fyt.mk`](device-fallback/BoardConfig.fyt.mk) to
`device/fyt/ums512_1h10/BoardConfig.mk` (include it or copy the lines):

- `BOARD_ROOT_EXTRA_FOLDERS += fem elable lsecfs`: the stock first-stage fstab (kept boot ramdisk)
  mounts `by-name/oem` on `/fem` and the logical `elable` on `/elable`, so the mount points must
  exist in the LineageOS root.
- `BOARD_FYT_OEM_LINK := true`: makes `/oem` a symlink to `/dev/oem_link` (P0).
- `BOARD_PLAT_PUBLIC_SEPOLICY_DIR` / `BOARD_PLAT_PRIVATE_SEPOLICY_DIR` += `system/sepolicy/fyt/...` (P0b).

Build **userdebug** (or eng). The unit's DTB passes `androidboot.selinux=permissive`, which only
user builds ignore, and FYT's own policy relies on permissive mode (see P0b).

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
AOSP macros). The difference is 79 types: 15 FYT, 64 Unisoc. The patch declares all of them with the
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
