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

This branch is fail-closed and not yet build- or flash-ready. Product DTS evidence, generated ueventd/genfs/fstab
paths, AGDSP firmware geometry, reverse-camera adapters, LibreHU PIN-1, CarPlay SE-2, Mesa PB-1 and several
hardware gates remain open. Userdebug is the bring-up target. A user/release image remains blocked by the makefile
gates.

## Source layout

- `BoardConfig.mk`, `device.mk`, `lineage_ums512_1h10.mk`: Android product integration.
- `fyt-build.mk`, `fyt-unit.mk`, `fyt-options.mk`, `fyt-helpers.mk`: build kind, unit, gates and their checks.
- `units/<unit>/`: unit identity and hardware parameters.
- `rootdir/`, `sepolicy/`: bounded init, DAC and SELinux integration.
- `fyt-modload`, `fyt-deadline`: integration helpers.
- `patches/`: build-required Android patches and `series.lock` (input/result trees, patch hashes).
- `modules/`, `tools/`, `tests/`: module policy, staging and validators, host tests.
- `manifests/`: developer manifest, the PB-1 experiment and the release workflow.
- `Android.mk`: build-time recheck of the private stock inputs.

## Preparing a LineageOS tree

```bash
repo init -u https://github.com/LineageOS/android.git -b 05181905a9103bc867995b7fe95cac624ce7ec11 --git-lfs
mkdir -p .repo/local_manifests
curl -fL https://raw.githubusercontent.com/open-fyt7862/android_device_fyt_ums512_1h10/lineage-22.2/manifests/local_manifest.xml \
  -o .repo/local_manifests/fyt.xml
repo sync -c -j8
# From the Android source root:
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
# Stage the outputs of one passing `fyt` kernel build (DIST = its dist/fyt, OUT = its out/fyt; source
# contract in tools/stage-kernel.py):
device/fyt/ums512_1h10/tools/stage-kernel.py stage --unit joying-jy-tq160n4g-1 \
  --build-result DIST/build-result.txt --build-provenance DIST/build-provenance.txt \
  --image DIST/Image --image-reloc <mkshim.py output for DIST/Image> --dtb DIST/ums512-fyt6315.dtb \
  --modules-dir OUT/staging/lib/modules/<kernel release> --out device/fyt/ums512_1h10-kernel
# Host tests, from device/fyt/ums512_1h10:
python3 -m unittest discover -s tests -v
```

`tests/test_make_gates.py` also runs the real vendor verifier when it finds the vendor repository: `FYT_VENDOR_REPO`,
else `../vendor` (the parent project's `kernel-5.15/android/repos/` layout), else a sibling checkout.

`-b` names the exact LineageOS manifest commit; `--git-lfs` is required by LineageOS. Then put the unit's
private stock files under `vendor/fyt/ums512_1h10/units/<unit>/proprietary/` (vendor README). `BoardConfig.mk`
verifies the patch result trees (read-only), the kernel stage manifest, that every installed stock file is hashed
by the vendor verifier (`tools/check-stock-files.py`) and the private-input hashes at every configuration, and
fails if any of them is missing or different.

Releases use exact device and vendor commits, written by `tools/release-manifest.py`, and the AV-PIN1
`repo manifest -r` snapshot: see [`manifests/README.md`](manifests/README.md).

The architecture, evidence gates, kernel integration and release records remain in the parent UIS7862 project
under `kernel-5.15/`.
