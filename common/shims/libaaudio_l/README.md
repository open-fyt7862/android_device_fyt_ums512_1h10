# libaaudio_l (CarPlay audio, review R3 A3)

Builds `/system/lib64/libaaudio_l.so`. It replaces carlink's own `libaaudio_l.so` (FYT's copy of the
Android 10 AAudio library) for `CarplayService` on Android 14. No FYT blob is modified.

Tags: **[src]** read in source or in the ELF tables, **[inf]** inferred, not seen.

## The chain

`CarplayService` (`/system/bin`, arm64, run by the vendor `cps.sh` from `lsec.carplay.rc`) links:

| Library | From | Notes |
|---|---|---|
| `libcps_7862.so` | carlink lib folder | DT_NEEDED of CarplayService, so the Android 10 chain is always used **[src]** |
| `libcarplay_plugin_r14g.so` | carlink lib folder | DT_NEEDED of libcps_7862 **[src]** |
| `libblinkAEC.so` | carlink lib folder | DT_NEEDED of the plugin; imports libtinyalsa/libcutils/libc/libm only; `__google_potentially_blocking_region_*` are weak **[src]** |
| `libaaudio_l.so` | **this shim** (was carlink's) | DT_NEEDED of the plugin **[src]** |

No library in the chain calls `dlopen` (no `dlopen`/`android_dlopen_ext` import in CarplayService,
libcps_7862, the plugin or libblinkAEC) **[src]**. The Android 12 chain (`libcps_7862A12` →
`libcarplayplugin_r14g` → `libaaudio_cp`) is never loaded.

Every other import of the chain was resolved against Android 14: libbinder/libutils/libcutils/libtinyalsa
(14 VNDK ABI dumps, review3 `chk14.py`), libc/libm/libdl (bionic `*.map.txt`), libopus (in
PRODUCT_PACKAGES), libmdnssd-client (stock copy, pinned), libusb/libcrypto/libaudioclient/libaudiomanager
(present on 14; the chain imports no symbol from libusb, libcrypto, libaudioclient or libaudiomanager,
only NEEDs them) **[src]**. The libc++ imports (`std::__1::basic_string`, `ostream`, `__vector_base_common`,
`__basic_string_common`, `mutex`) were not checked against the 14 libc++ (no export list here) **[inf: libc++
ABI v1 keeps them]**; the post-build resolver run covers it.

## What the plugin imports from libaaudio_l.so

19 functions **[src: dynsym of libcarplay_plugin_r14g.so ∩ exports of carlink libaaudio_l.so]**:

- 17 public NDK AAudio functions, all in Android 14 `libaaudio.map.txt`:
  `AAudio_createStreamBuilder`, `AAudio_convertResultToText`, `AAudioStreamBuilder_{delete,openStream,
  setChannelCount,setDataCallback,setDirection,setFormat,setFramesPerDataCallback,setInputPreset,
  setPerformanceMode,setSampleRate,setSharingMode}`, `AAudioStream_{close,read,requestStart,requestStop}`.
  They resolve in `libaaudio.so`, which this shim NEEDs (the linker searches the whole dependency tree of
  CarplayService). The references are unversioned (no verneed for libaaudio_l in the plugin) **[src]**.
- 2 FYT additions that Android 14 does not have. **So R3's "drop-in symlink to 14 libaaudio.so" would fail
  with "cannot locate symbol".** This shim defines them:

| Symbol | FYT behaviour (from the ELF, described) | Shim |
|---|---|---|
| `AAudioStreamBuilder_setOutputPreset(builder, int32_t)` | Stores the value in the builder. `AudioStreamTrack::open` passes it as the first argument (`audio_stream_type_t`) of `AudioTrack::set`, with a null `audio_attributes_t*`; unset = -1 (default stream) **[src]** | Maps the stream type to the usage that 14's default audio policy gives that stream (`EngineDefaultConfig.h`): 0 voice call → VOICE_COMMUNICATION (+ content SPEECH), 1 system → ASSISTANCE_SONIFICATION, 2 ring → NOTIFICATION_RINGTONE, 3 / -1 → MEDIA, 4 alarm → ALARM, 5 → NOTIFICATION, 8 DTMF → VOICE_COMMUNICATION_SIGNALLING, 10 → ASSISTANCE_ACCESSIBILITY; anything else → MEDIA with a log line. Calls the public `AAudioStreamBuilder_setUsage` |
| `AAudioStream_setVolume(stream, float)` | Tail call to `aaudio::AudioStream::setDuckAndMuteVolume(float)` **[src]** | Calls the same method in 14 `libaaudio_internal.so` (`core/AudioStream.cpp:641`, same mangled name `_ZN6aaudio11AudioStream20setDuckAndMuteVolumeEf`; libaaudio_internal has no version script and default visibility) **[src]** |

The plugin sets the output preset from a field that takes -1, 0, 1 or 4 **[src: stores in
`_AudioStreamSetProperty`/`AudioStreamCreate`]**; which CarPlay stream gets which value is not traced **[inf:
main audio -1, telephony 0, alerts/alt audio 1 or 4]**. It calls `AAudioStream_setVolume` once after open
and from its output data callback; the return value is ignored **[src]**. 14's `setDuckAndMuteVolume`
takes the stream lock; 14 `AudioStreamTrack::close_l` drops that lock around joining the callback, so a
callback that takes it does not deadlock close **[src: AudioStreamTrack.cpp:296-310]**.

## How carlink's copy is kept off the path

`cps.sh` (vendor, unchanged) sets `LD_LIBRARY_PATH=/data/data/com.syu.carlink/lib:...`. The device's
`init.fyt.rc` points that link at `/mnt/fyt_carlink_lib` instead of carlink's `/fem/.../lib/arm64`, and
fills it at `post-fs` with read-only bind mounts of exactly `libcps_7862.so`, `libcarplay_plugin_r14g.so`,
`libblinkAEC.so`. `libaaudio_l.so` is absent there, so the default search path gives this shim.

Why not the simpler "folder of symlinks" (R3's proposal): the 14 system namespace is isolated on a Treble
device (`linkerconfig systemdefault.cc`, `ro.treble.enabled`), and bionic checks the **real path** of every
library it loads (`linker.cpp` `load_library` → `is_accessible`). A file is accessible if it is directly in
an LD_LIBRARY_PATH folder (itself resolved with realpath), in a default path, or under a permitted path
(`/data`, `/oem/app`, ... but not `/fem`) **[src]**. A symlink to `/fem/...` resolves to `/fem/...`: refused.
Stock and 17.1 work only because the whole LD_LIBRARY_PATH folder resolves into `/fem`. A bind mount keeps
the path `/mnt/fyt_carlink_lib/<lib>`.

Why `post-fs` and `/mnt`: `cps.sh` is started by `on property:sys.fyt.carplay=1` (`lsec.carplay.rc`), which
can run before `/data` is mounted if the property is already set then [inf: init queues property triggers
before the fs stages]; it polls once a second and goes ahead as soon as the link exists, and the link
survives on `/data` across boots [src: cps.sh]. `/mnt` is a fresh tmpfs and `post-fs` runs before `/data` is mounted, so the folder is
complete before the link can be seen. Mounts made in init's bootstrap namespace show up in the default
namespace because init makes `/` `MS_SHARED|MS_REC` before splitting them (`mount_namespace.cpp:92`) **[src]**.

## Not verified

- Not built (no LineageOS 21 tree here). Checked: `clang++ -std=c++17 -Wall -Wextra -Werror -fsyntax-only`
  against the 14 `AAudio.h`; exported names and the undefined `setDuckAndMuteVolume` name checked with `nm`.
- That a file bind mount from `/fem` onto tmpfs works in init on this 4.14 kernel (standard `MS_BIND`) [inf].
- That the bind mount keeps `/fem`'s exec permission (bind mounts copy the source mount flags; `/fem` is
  `nosuid,nodev`, not `noexec`) [inf].
- The usage mapping is only as good as 14's audio policy on this vendor: on stock, FYT's own audio policy saw
  the stream type directly. CarPlay call audio, Siri and nav prompts must be checked in the car.
- libc++ symbol presence (see above).

## Gates

- Build: `libaaudio_l.so` in `system/lib64`, NEEDs `libaaudio.so` and `libaaudio_internal.so`, exports the
  two symbols (postbuild-check.sh).
- Build: resolve every undefined symbol of CarplayService, libcps_7862, the plugin and libblinkAEC against
  the built `system/lib64` + this shim (review3 resolver): zero misses.
- Car: `ls -l /mnt/fyt_carlink_lib` shows 3 files of carlink's sizes; `cat /proc/$(pidof CarplayService)/maps
  | grep -E 'aaudio|cps_7862'` shows `/system/lib64/libaaudio_l.so` and `/mnt/fyt_carlink_lib/libcps_7862.so`;
  CarPlay media, call audio (both ways) and nav prompts play; no `libaaudio_l_shim` warning in logcat.
