# LineageOS hardware/interfaces patches

Apply in order to `hardware/interfaces` at exactly
`722793b7c3188e0debfa44c30948082a35dbbd0d`.

1. `0001` removes only the `final` qualifier from `ModulePrimary`, whose own header documents vendor
   extension through inheritance. The project service directly constructs `ModulePrimaryFyt` for
   `IModule/default`.
2. `0002` removes the example core service and all combined APEX rc/VINTF prebuilts from
   `com.android.hardware.audio`. It retains the AOSP effect service and effect libraries. The
   project rc starts that retained process and the custom vendor core process.
3. `0003` publishes the Bluetooth-audio provider as frozen V4, the highest version accepted by the
   bp1a release matrices when unfrozen AIDL is disabled.

From the Android source root, validate and stage all pinned patches with:

```sh
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
```

The script checks each input repository's exact HEAD before applying patches. The full Android
prepare step must apply the staged patches and record the resulting repository heads before any
image is built. No patch is applied implicitly from this repository on macOS.
