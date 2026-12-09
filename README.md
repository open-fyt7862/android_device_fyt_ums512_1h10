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
are selected with `FYT_UNIT`. Candidate and release manifests must name a unit explicitly; the default exists only
for developer convenience.

The first unit is `joying-jy-tq160n4g-1`. Add another unit by creating its matching device and vendor unit folders,
then running the host validators before building.

## Status

This branch is fail-closed and not yet build- or flash-ready. Product DTS evidence, generated ueventd/genfs/fstab
paths, AGDSP firmware geometry, reverse-camera adapters, LibreHU PIN-1 and several hardware gates remain open.
Userdebug is the bring-up target. A user/release image remains blocked by the makefile gates.

## Source layout

- `BoardConfig.mk`, `device.mk`, `lineage_ums512_1h10.mk`: Android product integration.
- `units/<unit>/`: unit identity and hardware parameters.
- `rootdir/`, `sepolicy/`: bounded init, DAC and SELinux integration.
- `fyt-modload`, `fyt-deadline`: integration helpers.
- `patches/`, `modules/`, `tools/`, `tests/`: build-required Android patches, module policy, validators and host tests.
- `manifests/local_manifest.xml`: developer manifest for this branch and the pinned component repositories.

## Preparing a LineageOS tree

```bash
repo init -u https://github.com/LineageOS/android -b lineage-22.2
mkdir -p .repo/local_manifests
curl -fL https://raw.githubusercontent.com/open-fyt7862/android_device_fyt_ums512_1h10/lineage-22.2/manifests/local_manifest.xml \
  -o .repo/local_manifests/fyt.xml
repo sync -c -j8
# After sync, from device/fyt/ums512_1h10:
patches/apply.sh "$PWD/../../.."
python3 -m unittest -v tests/test_device_tree.py
```

The developer manifest follows the device/vendor `lineage-22.2` tips but pins every component and Android patch
input. A release uses the parent's immutable `repo manifest -r` snapshot and exact device/vendor commits.

The architecture, evidence gates, kernel integration and release records remain in the parent UIS7862 project
under `kernel-5.15/`.
