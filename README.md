# android_device_fyt_ums512_1h10

LineageOS 17.1 (Android 10) device tree for FYT 6315 head units with a Unisoc **UIS7862** SoC (UMS512 / T618),
board `ums512_1h10`. It runs on the stock FYT kernel (4.14.133) and keeps FYT's car apps, so the MCU link,
steering-wheel keys, radio and reverse camera keep working.

Developed and tested on a **Joying JY-TQ160N4G-1** with stock FYT build **35420** (August 2023). Other FYT 6315
units with the same board may work, but that isn't tested. Community project, not affiliated with Joying, FYT or
Unisoc. Part of [open-fyt7862](https://github.com/open-fyt7862); hardware notes are in
[joying-jy-tq160n4g-1](https://github.com/open-fyt7862/joying-jy-tq160n4g-1).

> **Use at your own risk.** Flashing replaces the system on a unit that is wired into your car. Read
> [Flashing](#flashing) and keep a way back to stock before you start.

## Status (build 4, 2026-12-09)

| Works | Not working yet |
|---|---|
| Boot, FYT car apps (`com.syu.ms`), steering-wheel keys over CAN, rotary knob | Real sleep at ACC off: the MCU cuts power instead (patch P4 is in, still being tested) |
| FM radio, side HOME/BACK keys | Nav key, voice key |
| Reverse camera (starts at boot through FYT's `nativecamera`) | |
| Wired Android Auto, wired CarPlay (onboard MFi chip) | |
| USB sticks and hub, Wi-Fi | |

## Repos

| Path in the LineageOS tree | Repo |
|---|---|
| `device/fyt/ums512_1h10` | this repo |
| `vendor/fyt/ums512_1h10` | [android_vendor_fyt_ums512_1h10](https://github.com/open-fyt7862/android_vendor_fyt_ums512_1h10): FYT blobs, stock kernel, DTB and images |

## Building

You need a LineageOS 17.1 build environment (Linux, about 300 GB free disk, 16 GB+ RAM). See LineageOS's
build guides for the host setup.

1. **Get the source** with this local manifest as `.repo/local_manifests/fyt.xml`
   (also in [`tools/build-host/local_manifest.xml`](tools/build-host/local_manifest.xml)):

   ```xml
   <?xml version="1.0" encoding="UTF-8"?>
   <manifest>
     <remote name="open-fyt7862" fetch="https://github.com/open-fyt7862" />
     <project name="android_device_fyt_ums512_1h10" path="device/fyt/ums512_1h10"
              remote="open-fyt7862" revision="lineage-17.1" />
     <project name="android_vendor_fyt_ums512_1h10" path="vendor/fyt/ums512_1h10"
              remote="open-fyt7862" revision="lineage-17.1" />
     <!-- FMRadio's libfmjni collides with FYT's libfmjni (com.syu.ms and com.syu.radio load it). -->
     <remove-project name="LineageOS/android_packages_apps_FMRadio" />
   </manifest>
   ```

   ```bash
   repo init -u https://github.com/LineageOS/android.git -b lineage-17.1
   repo sync -c -j8
   ```

2. **Fetch the large stock images** (`vendor.img`) for your unit from the vendor repo's release, or extract them from
   your own official firmware package:

   ```bash
   vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh --unit joying_jy_tq160n4g_1
   vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh --unit joying_jy_tq160n4g_1 --from "<official firmware>.zip"
   ```

3. **Apply the framework patches** (staged with `git apply --index`, undo with `git reset --hard` in each project):

   ```bash
   device/fyt/ums512_1h10/common/patches/apply.sh "$PWD"
   ```

   See [`common/patches/README.md`](common/patches/README.md) for what each patch does.

4. **Optional build settings:** put the variables you want to change into
   `device/fyt/ums512_1h10/fyt-config.local.mk` (git-ignored). Defaults are in [`common/fyt-config.mk`](common/fyt-config.mk). The unit is not a setting here: it comes from the lunch target (step 5).

   | Variable | Default | What it does |
   |---|---|---|
   | `FYT_LAUNCHER` | `launcher3` | home app: FYT's plain Launcher3 (install any launcher you like and pick it as home), or `librehu` for the [LibreHU launcher](https://github.com/LibreHU/LibreHU-Launcher-App) (run `prebuilt/fetch-librehu.sh` first). FYT's car launcher is turned off either way |
   | `FYT_REMOVE_LINEAGE_APPS` | `AudioFX Camera2` | LineageOS apps left out of the image (module names). The reverse camera is FYT's own and isn't affected |
   | `FYT_DISABLED_APPS_FILE` | `units/<unit>/apps-disabled.txt` | FYT apps turned off at first boot for this unit, on top of the shared [`common/fyt-apps-disabled.txt`](common/fyt-apps-disabled.txt) (gallery, music, navi shortcut, GPS-uploading weather service, ...). Reversible with `adb shell pm enable <pkg>` |
   | `FYT_RENAME_FYT_SETTINGS` | `true` | FYT's settings app shows as "FYT Settings" next to LineageOS's "Settings" |
   | `FYT_DEV_ACCESS` | `false` | ADB at boot and Wi-Fi ADB on port 5555, for development only |

5. **Build:**

   ```bash
   source build/envsetup.sh
   lunch lineage_joying_jy_tq160n4g_1-userdebug   # lineage_<unit>-userdebug, one per folder in units/
   mka bacon
   ```

   Every unit keeps the device name `ums512_1h10` (FYT recovery only installs packages for it), so the output is
   always in `out/target/product/ums512_1h10/`.

   [`tools/build-host/build.sh`](tools/build-host/build.sh) then re-makes the OTA without LineageOS's backuptool
   step, which FYT recovery doesn't need. `tools/build-host/` is the author's Windows + WSL setup; read the
   scripts before reusing them.

## Flashing

FYT recovery installs packages from a USB stick. [`tools/ota/build_sticks.py`](tools/ota/build_sticks.py) turns the
LineageOS OTA into a stick folder. It swaps in FYT's official `update-binary` from the official firmware package,
re-signs the package with your key, and refuses a package that writes anything other than `boot` and `super`.

- **First install:** a stick with `updatecfg.txt`, so recovery wipes `/data`. Stock app data doesn't boot on LineageOS.
- **Updates:** `build_sticks.py lineage --unit <brand_model> --no-wipe` keeps `/data`.
- **Back to stock:** `build_sticks.py restore --unit <brand_model>` builds a stick from that unit's pinned official package. It writes only `boot` and
  `super`, never the bootloader chain or modems.
- **Getting into recovery:** a stick is read only when the unit boots into recovery. On this unit the side POWER
  key mutes, so there is no power menu. Use `adb shell svc power reboot recovery`, which needs ADB: build with
  `FYT_DEV_ACCESS := true`, or authorise ADB on the screen.

`build_sticks.py` reads `keys/testkey.key.pem` and `keys/testkey.x509.pem` (git-ignored; or pass `--keys <dir>`).

Signing: by default builds use the public AOSP test key, which FYT recovery accepts. That key is public, so
anyone can sign a package your unit will install. Use your own key for anything beyond testing.

## Layout

| Path | What it is |
|---|---|
| `BoardConfig.mk`, `AndroidProducts.mk` | entry points: load the unit picked by the lunch target, then the shared board config; one lunch target per `units/<unit>/lineage_<unit>.mk` |
| `common/` | everything shared by FYT 6315 units (like a LineageOS `-common` tree) |
| `common/BoardConfigCommon.mk`, `common/common.mk` | shared board and product config; stock kernel, DTB and vendor from the vendor repo |
| `common/fyt-config.mk`, `common/fyt-unit.mk` | build options (defaults; override in `fyt-config.local.mk` at the top of this repo) and the unit loader |
| `common/init/init.fyt.rc` | FYT init behaviour LineageOS lacks: Wi-Fi seed, first-boot setup, reverse camera start, CarPlay `usb0` routes |
| `common/rootdir/bin/` | the scripts `init.fyt.rc` runs |
| `common/overlay/` | framework config for a head unit (no lock screen, no battery warnings, POWER key does nothing while on) |
| `common/patches/` | patches for `system/core`, `system/sepolicy` and `frameworks/base`, applied by `common/patches/apply.sh` |
| `common/proprietary-files.txt`, `extract-files.sh`, `setup-makefiles.sh` | the FYT blob template (no pins) and how to regenerate a unit in the vendor repo (`--unit <name>`) |
| `common/releasetools.py` | OTA hook: writes the stock `vendor` and `elable` into super, like the stock OTA |
| `units/<unit>/` | everything specific to one head unit, incl. its lunch file: [`units/README.md`](units/README.md) |
| `prebuilt/` | your own opt-in files (ADB keys, Wi-Fi seed, LibreHU APK); contents git-ignored |
| `tools/` | build-host scripts, stick builder (`--unit`), `tools/unit/new-unit.py` and `check-unit.py`, on-unit test scripts |

## Hardware this tree assumes

The tree is generic for board `ums512_1h10` (FYT 6315). These parts of the hardware vary between units. The table
says, for each one, whether FYT's own software detects it at runtime or this tree hardcodes it.

| Hardware | Joying unit | Detected at runtime by FYT software? | Hardcoded in this tree |
|---|---|---|---|
| Camera decoder | TP2850 (CVBS/AHD) | **Yes.** `nativecamera` (started by `init.fyt.rc`) probes TP2850, TP2854, TP2815, PR2000, TW9992, LT8918 and others, and sets `sys.fyt.*video_ic` and the CVBS frame size. `com.syu.us` picks its picture settings from that prop | Nothing functional. Comments and `tools/unit/reverse-cam-test.sh` describe the TP2850 case |
| Bluetooth | type 1: FYT's own `blink` stack on a separate module, not Android Bluetooth | Read from `/oem/app/config.txt` at boot (patch P0, as stock init does) | `sys.fyt.bluetooth_type=1` in the unit's `system.prop`; Android Bluetooth off by default (`overlay/.../SettingsProvider`, generic); `com.syu.ps`, the glue for type 0 (Android Bluetooth) units, is turned off in this unit's `apps-disabled.txt`. **A type 0 unit leaves it out and needs its own Bluetooth default (untested)** |
| FM tuner | NXP TEF6686 | **Yes.** `sqlwarn` probes the audio and radio chips at boot; the tuner module ships in the unit's `socko.img` | Only that LineageOS's FMRadio app is left out, because its `libfmjni` collides with FYT's (any tuner) |
| MCU | type 1 on `/dev/ttyS2` | **No.** Stock init hardcodes it, and `com.syu.ms` picks its protocol and baud rate from `ro.fyt.mcu_type` | `ro.fyt.mcu_type` in the unit's `system.prop` only (required: the build stops without it). Patch P0 does not hard-code it, unlike stock init |
| Side touch keys | goodix-ts codes 250/251 | No | `units/<unit>/goodix-ts.kl` |
| Bezel margin | 16 px left and right | No | `wm overscan 16,0,16,0` in `rootdir/bin/fyt_firstboot.sh` (should become a unit setting) |
| Amplifier, sound IC, source volumes | values in `/oem/app/fyt.prop` | Read from `/oem` at boot (P0) | Copied into the unit's `system.prop` as a first-boot safety net |

Generic for every `ums512_1h10` unit: the `usb0` CarPlay routes (the interface index is read at runtime),
`LsecPower` (UMS512 USB sysfs path), the `nativecamera` start, the USB gadget config, the doze fix, patches P0 to P4,
`common/releasetools.py` and the stick builder.

## Porting to another FYT 6315 unit

### Is your unit a match?

All of these must hold on the stock unit:

```bash
adb shell getprop ro.board.platform      # ums512
adb shell getprop ro.product.device      # ums512_1h10
adb shell getprop ro.fyt.platform        # 6315
adb shell ls /oem/app | grep com.syu.ms  # FYT's car apps live in /oem
```

The official firmware package for your unit must contain `6315_1.zip` and `lsec6315update` at the top
(`tools/unit/new-unit.py` checks this, and that its metadata says `pre-device=ums512_1h10`).

### What to collect first

1. **The official firmware package for exactly your unit** (from the seller). Everything else is built from it.
2. **A full backup**, made with root as the hardware docs describe
   ([guide-backup](https://github.com/open-fyt7862/joying-jy-tq160n4g-1/blob/main/boot-and-flashing/guide-backup.md)). `fytdata`,
   `lsecdata` and `miscdata` are specific to each unit (serial, activation, calibration) and are not in any
   firmware package.
3. From the running stock unit: `getprop`, `cat /sys/fytver/*`, `/oem/app/config.txt`, `/oem/app/fyt.prop`,
   `wm size`, `wm density`, and `blockdev --getsize64` for `boot`, `recovery`, `cache` and `dtbo` under
   `/dev/block/by-name/`.

### Making the unit

```bash
device/fyt/ums512_1h10/tools/unit/new-unit.py "<official firmware>.zip" <brand_model>
```

It extracts the stock kernel, DTB, `dtbo.img`, `vendor.img`, `elable.img` and `socko.img` with their SHA-256, pins
the shared blob list to your firmware, and drafts the unit's `BoardConfig.mk`, `device.mk` and lunch file `lineage_<brand_model>.mk`. Use lower case, digits and underscores in the name (it becomes the lunch target). Then:

1. Fill in the `TODO` lines in `units/<brand_model>/BoardConfig.mk` (panel, partition sizes) and `system.prop` (your
   unit's `ro.fyt.*`, `sys.fyt.*` and `persist.fyt.*` values). Check `goodix-ts.kl` with `getevent -lt`.
2. `device/fyt/ums512_1h10/extract-files.sh --unit <brand_model> vendor/fyt/ums512_1h10/units/<brand_model>/prebuilt/system.img`
3. `device/fyt/ums512_1h10/tools/unit/check-unit.py <brand_model>`
4. Build with `lunch lineage_<brand_model>-userdebug`. `tools/build-host/postbuild-check.sh` must pass.

Blobs listed in the template but missing from your firmware are commented out in your unit's list and reported.
Look at each one before you build.

### Never flash another unit's kernel or images

- The `socko` kernel modules only load on the exact kernel build they came with (MODVERSIONS), and the DTB
  describes your board's panel, touch and GPIOs. Another unit's kernel or DTB can leave the screen or touch dead.
- FYT recovery is the only way back without special tools, and it only runs if the unit still boots into it. A unit
  that no longer gets past the bootloader needs Unisoc's PAC tool and a matching PAC file.
- This tree only writes `boot` and `super`. It never writes the bootloader chain, `dtbo`, modems or the per-unit
  partitions. Always build with **your own** unit's images.

### Keep a way back to stock

1. Before flashing anything, make a restore stick from your own official package:
   `tools/ota/build_sticks.py restore --unit <brand_model> --pkg "<official firmware>.zip" --out sticks/restore`.
2. Test that stick once on stock (with `--no-wipe` it changes nothing) so you know it is accepted.
3. Keep the backup from "What to collect first" off the unit.

### Adding your unit to this repo

Open a pull request with `units/<brand_model>/` in this repo and the matching `units/<brand_model>/` (without
`vendor.img` and `socko.img`) in the vendor repo, and say which features you tested. The large images go into a
vendor repo release named in `prebuilt/release.txt`.

### Non-FYT UIS7862 units

TEYES, QF and other UIS7862 head units that are not FYT 6315 boards are out of scope: they don't run `com.syu.ms`
or FYT recovery, so most of this tree doesn't apply. Parts that may be reusable there: the UMS512 super partition
handling in `common/BoardConfigCommon.mk` and `common/releasetools.py`; the `usb0` IPv6 routing fix (`common/rootdir/bin/fyt_usb0_route.sh`),
which any wired CarPlay over NCM on stock Android `netd` needs; the doze finding in `fyt_firstboot.sh`; and patch
P0d (no permission review for old system apps).

## Licence

Apache-2.0 (see `LICENSE`). Patches to LineageOS projects keep those projects' licences. The FYT files in the
vendor repo are not covered by this licence.
