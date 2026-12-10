# android_device_fyt_ums512_1h10

LineageOS 22.2 / Android 15 device tree for FYT 6315 head units using the Unisoc UIS7862/UMS512 board
`ums512_1h10` and the project's Linux 5.15 route.

This branch contains only shared FYT 6315 integration and `units/<unit>/` configuration. It does not reuse the
LineageOS 17.1 stock vendor stack. Hardware services are supplied by the separately pinned open-fyt7862 component
repositories (`fytmcud`, reversecam, AGDSP/audio, Bluetooth, radio and kernel drivers).

## Branches

- `lineage-17.1`: stock Linux 4.14 and FYT's Android 10 vendor stack.
- `lineage-22.2`: Linux 5.15 and the source-built Android 15 stack.

## Unit layout

Shared code lives at the repository root. Values that can differ between head units live in `units/<unit>/` and
are selected with `FYT_UNIT`. On this developer branch (`fyt-build.mk`: `FYT_BUILD_KIND := developer`) the unit
comes from the command line, the git-ignored `fyt-config.local.mk` (one `FYT_UNIT := <unit>` line and nothing else;
it is parsed, never included), the environment, or the default in `fyt-config.mk`. Candidate and
release commits fix the unit and every gate value in `fyt-build.mk`; the build then refuses any other source.

The first unit is `joying-jy-tq160n4g-1`. Add another unit by creating its matching device and vendor unit folders,
then running the host validators before building.

## Status

This branch is fail-closed and not yet build- or flash-ready. What stops a build today, in the order it is hit:

- Every configuration, `m nothing` included, needs a kernel stage written by `tools/stage-kernel.py` from a
  passing `fyt` kernel build, the patched Android projects (`patches/`), and the unit's pinned private stock
  inputs (vendor repository).
- Every configuration stops while `@GEN` placeholders remain (S-1 partition numbers, SE-1 `audcp_boot`, BT-A1
  rfkill, BL-1 backlight, FS-2 USB; `sepolicy/README.md` §5). They are filled from hardware gate records only.
  The scan covers this repository (except `tools/`, `tests/` and other units), the selected unit, the whole
  kernel stage and every component checkout the build includes (except its `tests/`); `Android.mk` runs it
  again before any file this device or its kernel stage installs.
- With the default `FYT_PB1_MESA := aosp` (no GLES driver) only the pre-product `m nothing` route is allowed.
  `fyt-options.mk` refuses every other goal at configuration (soong_ui evaluates it with the real goals):
  `droid`, every `*image` and `*-nodeps` goal (`snod`, `vnod`, `supernod`, ...), `dist`, OTA, target-files, a
  module or a file path. Plain `m` (Ninja's default `droid`) and a direct `ninja` call fail on a refusal
  marker that `Android.mk` puts before every product goal and image file; `fyt-bootimg.mk`'s recipe refuses
  `boot.img` as well. The rules obey the Kati checks soong_ui enables (`--werror_real_to_phony`,
  `--werror_phony_looks_real`, `--top_level_phony`, `--werror_writable`; `tests/test_kati_rules.py`). Product
  images need PB-1 to pass with `FYT_PB1_MESA := panfrost` (`manifests/README.md`).
- A `user` build is also refused until PIN-1 (LibreHU-service), the reverse-camera capture and display gates
  (RV-IOC1, C-2-heap, C-2, RV-SF1, RV-PM1), FM-WL1 (`FYT_MCU_VARIANT := fmwl1`), MS-4 (`agdsp.conf`) and a
  private release key.
  CarPlay stays out of every build until SE-2. Product DTS evidence and AGDSP firmware geometry remain open.

Userdebug with `FYT_PB1_MESA := panfrost` is the bring-up target once the items above are closed.

## Source layout

- `BoardConfig.mk`, `device.mk`, `lineage_ums512_1h10.mk`: Android product integration.
- `fyt-build.mk`, `fyt-unit.mk`, `fyt-options.mk`, `fyt-helpers.mk`: build kind, unit, gates and their checks.
- `units/<unit>/`: unit identity and hardware parameters.
- `rootdir/`, `sepolicy/`: bounded init, DAC and SELinux integration.
- `fyt-modload`, `fyt-deadline`: integration helpers.
- `patches/`: build-required Android patches and `series.lock` (input/result trees, patch hashes).
- `modules/`, `tools/`, `tests/`: module policy, staging and validators, host tests.
- `manifests/`: developer manifest, the PB-1 experiment and the release workflow.
- `Android.mk`: build-time recheck of the private stock inputs and the kernel stage, and the PB-1 image refusal.

## Preparing a LineageOS tree

```bash
repo init -u https://github.com/LineageOS/android.git -b 05181905a9103bc867995b7fe95cac624ce7ec11 --git-lfs
mkdir -p .repo/local_manifests
curl -fL https://raw.githubusercontent.com/open-fyt7862/android_device_fyt_ums512_1h10/lineage-22.2/manifests/local_manifest.xml \
  -o .repo/local_manifests/fyt.xml
repo sync -c -j8
# From the Android source root:
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
# Stage the outputs of one passing `fyt` kernel build of the parent's kernel workspace W
# (DIST = W/dist/fyt, OUT = W/out/fyt; source contract in tools/stage-kernel.py):
device/fyt/ums512_1h10/tools/stage-kernel.py stage --unit joying-jy-tq160n4g-1 \
  --build-result DIST/build-result.txt --build-provenance DIST/build-provenance.txt \
  --prepare-state W/.k515-prepare-state \
  --image DIST/Image --image-reloc <mkshim.py output for DIST/Image> --dtb DIST/ums512-fyt6315.dtb \
  --modules-dir OUT/staging/lib/modules/<kernel release> --out device/fyt/ums512_1h10-kernel
# Host tests, from device/fyt/ums512_1h10 (-B: no __pycache__, which a candidate build would refuse).
# FYT_CKATI=<ckati> also runs the Kati tests with a real ckati (prebuilts/build-tools/linux-x86/bin/ckati).
python3 -B -m unittest discover -s tests -v
```

`tests/test_make_gates.py` also runs the real vendor verifier when it finds the vendor repository: `FYT_VENDOR_REPO`,
else `../vendor` (the parent project's `kernel-5.15/android/repos/` layout), else a sibling checkout.

Staging arguments, all required and all from the same build: `--build-result` and `--build-provenance` are
DIST's files (provenance `workspace W`, `test-mode 0`, the result's, modules.dep's and the prepare state's
sha256, last line `result PASS`); `--prepare-state` is W's `.k515-prepare-state` (`mode fyt`, the result's
kernel and modules heads, and the `driver-pin`, the fyt-kernel-drivers commit the stage records as
`driver-commit`); the result must carry the parent's PASS lines (`kernel-head`, `modules-head`, `build-status`,
`kernel-release`, `build-identity`, `prebuilts-manifest`, `modules-dep`, one `staged-module` per module,
`all-modules`, `outside-out`, `sources-after-build`, `mandatory ... PASS`) and nothing failing; `--image` and
`--dtb` are DIST's `Image` and the unit's `FYT_UNIT_DTB`; `--modules-dir` is OUT's modules_install directory,
whose `kernel5.15/include/config/kernel.release` must match. `--image-reloc` may come from anywhere but must be
the pinned shim of exactly that Image. `--replace` rebuilds an existing stage.

`-b` names the exact LineageOS manifest commit; `--git-lfs` is required by LineageOS. Then put the unit's
private stock files under `vendor/fyt/ums512_1h10/units/<unit>/proprietary/` (vendor README). `BoardConfig.mk`
verifies the patch result trees (read-only), the kernel stage manifest, that every installed stock file is hashed
by the vendor verifier (`tools/check-stock-files.py`) and the private-input hashes at every configuration, and
fails if any of them is missing or different; `Android.mk` and `fyt-bootimg.mk` repeat the stage and stock checks
before the files are installed or packed. A unit name (`FYT_UNIT` from any source) is 1-63 characters of
`a-z`, `0-9` and `-`, not starting or ending with `-`.

Releases use exact device and vendor commits, written by `tools/release-manifest.py` from the parent's
`references/pins.md`, and the AV-PIN1 `repo manifest -r` snapshot: see [`manifests/README.md`](manifests/README.md).
A candidate or release build configures only in a tree synced from that one release manifest, with every
project it pins (device, vendor, components, patched and other Android projects) clean at its commit, and a
kernel stage built from the kernel, modules and fyt-kernel-drivers commits the manifest records
(`release-manifest.py check-tree`).

The architecture, evidence gates, kernel integration and release records remain in the parent UIS7862 project
under `kernel-5.15/`.
