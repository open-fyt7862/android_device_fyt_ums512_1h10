# LineageOS hardware/interfaces patches

Apply in order to `hardware/interfaces` at exactly
`722793b7c3188e0debfa44c30948082a35dbbd0d` (input tree `a8d828c9c5d7eb4ae64d29d1e69bc116d961f486`;
result tree `0dfc8bbb384f67fb9b1bc3be8bea1e5634d8641c`, recorded in `../../series.lock`).

1. `0001` removes only the `final` qualifier from `ModulePrimary`, whose own header documents vendor
   extension through inheritance. The project service directly constructs `ModulePrimaryFyt` for
   `IModule/default`.
2. `0002` removes the example core service and all combined APEX rc/VINTF prebuilts from
   `com.android.hardware.audio`. It retains the AOSP effect service and effect libraries. The
   project rc starts that retained process and the custom vendor core process.
3. `0003` changes `bluetooth/audio/aidl/default/bluetooth_audio.xml` from version 5 to 4, so
   `android.hardware.bluetooth.audio-impl` publishes `IBluetoothAudioProviderFactory/default` as frozen
   V4. bp1a builds with unfrozen AIDL disabled, and its release compatibility matrices accept the
   Bluetooth-audio HAL only up to V4; the unpatched fragment declares V5, which those matrices do not
   list (V-AV-01 `checkvintf` confirms on the built tree). The implementation code is unchanged; only
   the declared version moves.
   Bluetooth-audio stays inert until the Bluetooth HCI path passes BT-A1.

From the Android source root, validate and stage all pinned patches with:

```sh
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
```

The script checks each project's input commit, trees and patch hashes before applying, and is a no-op
when the series is already applied. `BoardConfig.mk` verifies the result trees before any image is
built. No patch is applied implicitly from this repository on macOS.
