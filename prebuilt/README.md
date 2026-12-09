# prebuilt/: optional personal files

The stock FYT kernel, DTB and images live in the vendor repo (`vendor/fyt/ums512_1h10/prebuilt/`). This folder is
only for opt-in files that are built in when present. All of them are git-ignored.

| File | Effect when present | How to make it |
|---|---|---|
| `adb_keys` | ADB accepts these public keys without tapping "Allow" (userdebug builds) | copy your `~/.android/adbkey.pub` here, one key per line |
| `wifi/WifiConfigStore.xml` | after a `/data` wipe the unit joins your Wi-Fi by itself (`rootdir/bin/fyt_wifi_seed.sh`) | copy `/data/misc/wifi/WifiConfigStore.xml` from a unit that already knows the network. It holds the password, installed 0600 root (`config.fs`) |
| `librehu/LibreHU-Launcher.apk` | the [LibreHU launcher](https://github.com/LibreHU/LibreHU-Launcher-App) is installed and set as the home app | `prebuilt/fetch-librehu.sh` (hash and signing certificate pinned) |
