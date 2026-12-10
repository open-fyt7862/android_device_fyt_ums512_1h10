# CarPlay policy (gate SE-2)

`system_ext/private/` holds the complete `xcertplay_app` policy for LibreHU-xcertplay-app. It is in no build:
`fyt-options.mk` refuses `FYT_WITH_XCERTPLAY := true`, and `sepolicy.mk` refuses this directory in any
`*_SEPOLICY_DIRS` list. The developer manifest does not sync the app project either.

Facts at the app pin `bad72bf4c8a01c32fd2b26456e8d8e420ecdca2c`:

- `applicationId` is `org.librehu.carplay` (`mobile/build.gradle.kts`, `automotive/build.gradle.kts`).
- The APK is signed with the LibreHU key, not the platform key. `seinfo=platform` would never match, and a
  name-only seapp line would let any app that claims the package name enter `xcertplay_app` and open
  `/dev/i2c-3`.

The seapp line therefore requires `seinfo=librehu_carplay`, which `mac_permissions.xml` assigns only to the
`@LIBREHU_CARPLAY` signer for that package. `keys.conf` maps the tag to
`librehu-carplay.x509.pem` in this directory.

SE-2 closes when all of these are done in one change:

1. Commit the public LibreHU release certificate as `librehu-carplay.x509.pem`.
2. Add the app as a prebuilt or source module and record the G-CP-3 denial log rules here.
3. Add the app project to the manifest at its pin.
4. Replace the refusal in `fyt-options.mk` with the module and policy wiring, and the guard in
   `sepolicy.mk` with `SYSTEM_EXT_PRIVATE_SEPOLICY_DIRS += $(DEVICE_PATH)/sepolicy/xcertplay/system_ext/private`.
