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

2. **Fetch the large stock images** (`vendor.img`) from the vendor repo's release:

   ```bash
   vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh
   ```

3. **Apply the framework patches** (staged with `git apply --index`, undo with `git reset --hard` in each project):

   ```bash
   device/fyt/ums512_1h10/patches/apply.sh "$PWD"
   ```

   See [`patches/README.md`](patches/README.md) for what each patch does.

4. **Optional build settings:** put the variables you want to change into
   `device/fyt/ums512_1h10/fyt-config.local.mk` (git-ignored). Defaults are in [`fyt-config.mk`](fyt-config.mk):

   | Variable | Default | What it does |
   |---|---|---|
   | `FYT_LAUNCHER` | `launcher3` | home app: FYT's plain Launcher3 (install any launcher you like and pick it as home), or `librehu` for the [LibreHU launcher](https://github.com/LibreHU/LibreHU-Launcher-App) (run `prebuilt/fetch-librehu.sh` first). FYT's car launcher is turned off either way |
   | `FYT_REMOVE_LINEAGE_APPS` | `AudioFX Camera2` | LineageOS apps left out of the image (module names). The reverse camera is FYT's own and isn't affected |
   | `FYT_DISABLED_APPS_FILE` | [`fyt-apps-disabled.txt`](fyt-apps-disabled.txt) | FYT apps turned off at first boot (gallery, music, navi shortcut, GPS-uploading weather service, ...). Reversible with `adb shell pm enable <pkg>` |
   | `FYT_RENAME_FYT_SETTINGS` | `true` | FYT's settings app shows as "FYT Settings" next to LineageOS's "Settings" |
   | `FYT_DEV_ACCESS` | `false` | ADB at boot and Wi-Fi ADB on port 5555, for development only |

5. **Build:**

   ```bash
   source build/envsetup.sh
   lunch lineage_ums512_1h10-userdebug
   mka bacon
   ```

   [`tools/build-host/build.sh`](tools/build-host/build.sh) then re-makes the OTA without LineageOS's backuptool
   step, which FYT recovery doesn't need. `tools/build-host/` is the author's Windows + WSL setup; read the
   scripts before reusing them.

## Flashing

FYT recovery installs packages from a USB stick. [`tools/ota/build_sticks.py`](tools/ota/build_sticks.py) turns the
LineageOS OTA into a stick folder. It swaps in FYT's official `update-binary` from the official firmware package,
re-signs the package with your key, and refuses a package that writes anything other than `boot` and `super`.

- **First install:** a stick with `updatecfg.txt`, so recovery wipes `/data`. Stock app data doesn't boot on LineageOS.
- **Updates:** `build_sticks.py lineage --no-wipe` keeps `/data`.
- **Back to stock:** `build_sticks.py restore` builds a stick from the official package. It writes only `boot` and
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
| `BoardConfig.mk`, `device.mk`, `lineage_ums512_1h10.mk` | board and product config; stock kernel, DTB and vendor from the vendor repo |
| `fyt-config.mk` | build options (defaults); override in `fyt-config.local.mk` |
| `init/init.fyt.rc` | FYT init behaviour LineageOS lacks: Wi-Fi seed, first-boot setup, reverse camera start, CarPlay `usb0` routes |
| `rootdir/bin/` | the scripts `init.fyt.rc` runs |
| `overlay/` | framework config for a head unit (no lock screen, no battery warnings, POWER key does nothing while on) |
| `patches/` | patches for `system/core`, `system/sepolicy` and `frameworks/base`, applied by `patches/apply.sh` |
| `proprietary-files.txt`, `extract-files.sh`, `setup-makefiles.sh` | the FYT blobs and how to regenerate the vendor repo |
| `releasetools.py` | OTA hook: writes the stock `vendor` and `elable` into super, like the stock OTA |
| `tools/` | build-host scripts, stick builder, on-unit test scripts |

## Licence

Apache-2.0 (see `LICENSE`). Patches to LineageOS projects keep those projects' licences. The FYT files in the
vendor repo are not covered by this licence.
