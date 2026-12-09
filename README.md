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
- `external/` projects are supplied by the pinned LineageOS manifest and copied into the tree by the parent
  integration tooling.

The architecture, evidence gates and build procedure are maintained in the parent UIS7862 project under
`kernel-5.15/`.
