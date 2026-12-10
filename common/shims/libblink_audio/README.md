# libblink_audio: Android 10 audio ABI for FYT's `blink`

Blob: `/system/bin/blink` (FYT Bluetooth phone/A2DP stack, also CarPlay/AA call audio; started as
`/oem/bin/blink` by the stock vendor `init.syu.rc` when `sys.fyt.bluetooth_type=1`). 32-bit ARM, built
against Android 10. Review R3 finding A1.

Tags: **[src]** read in source, the ELF or its disassembly; **[inf]** inference.

## What breaks on Android 14

1. Five imports are gone from 14 **[src]**: the Android 10 `AudioTrack` and `AudioRecord` constructors
   (legacy callback + uid/pid), `MediaPlayer::MediaPlayer()`, `AudioRecord::getMinFrameCount(size_t*,
   uint32_t, audio_format_t, uint32_t)` (14 takes `audio_channel_mask_t`), `AudioSystem::setPhoneState(audio_mode_t)`
   (14 adds `uid_t`).
2. blink allocates the objects itself (`operator new(0x338)` before each of the 3 AudioTrack constructor
   calls, `0x230` before the 2 AudioRecord calls, `0x194` before the MediaPlayer call) **[src]**.
3. blink's `sp<AudioTrack>` / `sp<AudioRecord>` call `RefBase::incStrong(obj)` with the object pointer
   itself, i.e. RefBase at offset 0 **[src: blink 0x1519d4, 0x151c0c]**. On 14 RefBase is a *virtual* base of
   both classes (`AudioSystem::AudioDeviceCallback : public virtual RefBase`, `AudioSystem.h:747`; Android 10:
   plain `public RefBase`) **[src]**, so a 14 object has its RefBase at the end. `sp<MediaPlayer>` finds RefBase
   through the vtable (virtual base on both versions) **[src: blink 0x15314c]**.
4. blink reads inline accessors at Android 10 offsets **[src: blink disassembly]**:

   | Object | Field (inline accessor) | Android 10 arm32 offset |
   |---|---|---|
   | AudioTrack | `mFrameCount` (`frameCount()`) | 0x48 |
   | AudioTrack | `mFrameSize` (`frameSize()`) | 0x1bc |
   | AudioTrack | `mStatus` (`initCheck()`) | 0x1c0 |
   | AudioRecord | `mStatus` (`initCheck()`) | 0x48 |
   | AudioRecord | `mFrameCount` (`frameCount()`) | 0x50 |
   | AudioRecord | `mFrameSize` (`frameSize()`) | 0x74 |

   Found by tracking every load through the two `sp<>` slots that hold these objects in all functions that call
   AudioTrack/AudioRecord/MediaPlayer imports (0x1518a0-0x153200). No MediaPlayer field is read.
   The offsets match the Android 10 layout model below.

### Object sizes (`layout_model.cpp`)

Member lists copied in declaration order from the Android 10 headers (`frameworks/av` android-10, system/media
android10-release) and lineage-21.0 headers, each type replaced by one of the same size and alignment
(`sp` = 1 pointer, `wp` = 2, bionic `pthread_mutex_t`/`pthread_cond_t`, libc++ `std::string`/`optional`/`vector`,
packed 272-byte `audio_attributes_t`, 8-aligned `audio_offload_info_t` 48 → 64 bytes, generated
`AttributionSourceState` = 80/152 bytes), compiled with NDK r28 clang for armv7a and aarch64:

| Class | Android 10 arm32 | Android 14 arm32 | Android 10 arm64 | Android 14 arm64 | blink allocates |
|---|---|---|---|---|---|
| AudioTrack | 824 (0x338) | 1000 (0x3e8) | 992 | 1312 | 0x338 |
| AudioRecord | 560 (0x230) | 856 (0x358) | 696 | 1152 | 0x230 |
| MediaPlayer | 140 (0x8c) | 220 (0xdc) | 304 | 456 | 0x194 |

Confidence: the Android 10 model reproduces blink's AudioTrack and AudioRecord allocation sizes exactly, and the
MediaPlayer layout matches the stock Q `libmedia.so` constructor (virtual bases written at 0x80 and 0x88,
so 0x8c) **[src]**. blink's 0x194 for MediaPlayer is larger than stock Q's object; blink was evidently built with a
different `mediaplayer.h` **[inf]**, which only means it over-allocates. The 14 numbers are **[inf, high
confidence that AudioTrack and AudioRecord grew, by 176 and 296 bytes; exact values medium-high]**: they rest
on my transcription of the 14 member lists. Nothing in the shim depends on the exact 14 sizes except that
MediaPlayer fits, which the build checks with a `static_assert`.

## Design

**Rejected: patching blink's allocation sizes** (`mov.w r0,#0x338` → `#0x400` etc. in a blob_fixup). The
bytes are easy to derive, but it fixes neither (3) nor (4): blink would call `incStrong` on the 14 object's
vptr/first member instead of its RefBase (heap corruption on the first `sp<>` assignment), and would read
`initCheck()`/`frameCount()` from the wrong offsets. It is unsafe whatever the size.

**Chosen: facade objects.**

- The old AudioTrack/AudioRecord constructors (exported under the exact Android 10 mangled names) construct,
  in blink's block, a facade: an Android 14 `RefBase` at offset 0 (vptr + mRefs, same layout as Android 10),
  an `sp<>` to a real Android 14 object on the heap, a magic word, and padding to exactly 0x338 / 0x230 bytes.
  After each call that can change them, the shim copies `initCheck()`, `frameCount()`, `frameSize()` of the
  real object to the Android 10 offsets above.
- Reference counting then works unchanged: blink's `incStrong`/`decStrong` go to the facade's RefBase; the last
  `decStrong` runs the facade's virtual destructor (drops the real object) and frees blink's block.
- The AudioTrack/AudioRecord methods blink calls exist in 14 under the same names, so blink would call them
  on the facade. blob_fixup renames these imports in blink from `_ZN7android…` to `_ZN7fytshim…` (same
  length) and the shim implements the renamed names as forwarders to the real object. No 14 symbol is
  interposed, nothing else in the process is affected, and the shim calls the real 14 methods normally.
- MediaPlayer: the old default constructor placement-constructs a real 14 `MediaPlayer` in blink's block
  (0xdc ≤ 0x194, `static_assert`); blink's other MediaPlayer imports exist in 14 and are used directly.

| Symbol blink imports (demangled, Android 10) | Shim |
|---|---|
| `AudioTrack::AudioTrack(stream, rate, format, mask, frameCount, flags, cbf, user, notif, session, transfer, offload, uid, pid, attrs, doNotReconnect, speed, deviceId)` | facade + `sp<AudioTrack>::make()` + 14's kept legacy `AudioTrack::set(…, legacy_callback_t, user, …, sharedBuffer=null, threadCanCallJava=false, …, uid, pid, …)` (`AudioTrack.h:454-475`; same arguments the Android 10 constructor passed) |
| `AudioRecord::AudioRecord(source, rate, format, mask, String16 opPackageName, frameCount, cbf, user, notif, session, transfer, flags, uid, pid, attrs, deviceId, micDirection, micDimension)` | facade + 14 constructor with `AttributionSourceState{uid, pid, packageName}`; uid/pid -1 are resolved by 14's `AudioRecord::set()` (`AudioRecord.cpp:256-268`). A non-null legacy callback is refused (status INVALID_OPERATION): blink passes none at both sites **[src]** |
| `AudioRecord::getMinFrameCount(size_t*, uint32_t, audio_format_t, uint32_t)` | 14 version with `audio_channel_mask_t` cast |
| `AudioSystem::setPhoneState(audio_mode_t)` | 14 `setPhoneState(mode, getuid())` |
| `MediaPlayer::MediaPlayer()` | `new (this) MediaPlayer(AttributionSourceState())` |
| `AudioTrack::start/stop/write/setVolume(float,float)/stopped/flush` | renamed `fytshim::AudioTrack::…`, forward to the real track |
| `AudioRecord::read/start(sync_event_t, audio_session_t)/stop/stopped` | renamed `fytshim::AudioRecord::…`, forward to the real record |
| `AudioTrack::getMinFrameCount(size_t*, stream, rate)`, all `MediaPlayer` methods | unchanged, exist in 14 |

Constructor calls observed in blink **[src]**: AudioTrack 8000 Hz or caller rate, PCM 16, `cbf = NULL`,
`TRANSFER_DEFAULT`, uid/pid -1; AudioRecord 8000 Hz, PCM 16, `AUDIO_CHANNEL_IN_STEREO`, empty package name,
`cbf = NULL`, uid/pid -1. blink runs as root, which 14's recording permission check lets through
(`ServiceUtilities.cpp:143`).

## How it is attached (and why the blob is modified)

`extract-files.sh` `blob_fixup` for `bin/blink`, same-length byte replacements with `sed` only:
`libaudioclient.so` → `libblink_audio.so` in DT_NEEDED (the shim NEEDs libaudioclient), and the 10 method
names above `7android` → `7fytshim`. Each replaced string occurs exactly once in blink, all are in `.dynstr`,
no other dynamic symbol, DT_NEEDED or verneed entry points into them, and all are unversioned **[src]**.
Result sha1 `81596f56c2434c21d769f59cfa5188d9004a27c9` (stock `26f7925d…`), pinned as
`bin/blink|<stock>|<fixed>` in `units/joying_jy_tq160n4g_1/proprietary-files.txt`.

Why not a build-time path that keeps blink untouched: `LD_PRELOAD` would need `setenv` in the blink service,
which lives in the stock vendor `init.syu.rc`, and init starts blink with a SELinux domain transition
(`blink_exec`), so AT_SECURE makes the linker ignore `LD_PRELOAD` anyway. A namespace config cannot add a
library to one executable. Why `sed` for DT_NEEDED instead of `patchelf --add-needed`: both work (the renamed
names do not clash with anything, so load order does not matter), but patchelf's output depends on its version,
so the fixed sha1 could not be pinned in advance; same-length replacements are deterministic.

**The vendor repo still ships the stock blink.** `extract-files.sh` must be re-run (from the stock system.img)
and the regenerated `vendor/fyt/ums512_1h10/units/joying_jy_tq160n4g_1/proprietary/bin/blink` committed in the
vendor repo; until then `postbuild-check.sh` fails "blink is not fixed up". Alternative without re-extracting:
apply the same `sed` to the vendor repo copy and check the sha1 above.

## Verified here

- The fixup on the pinned blink (equivalent Python byte replacement): NEEDED list shows `libblink_audio.so`,
  10 `fytshim` imports, sha1 above.
- `blink_audio_shim.cpp` compiles with NDK r28 clang, armv7a, `-Wall -Wextra -Werror`, against the real
  lineage-21.0 `system/audio.h` and libutils headers and stub `media/*.h` / `AttributionSourceState.h` holding the
  14 declarations it uses (copied from the 14 headers). Its 15 exported names equal the 15 shim symbols the
  fixed blink imports; its imports demangle to the intended 14 APIs (the legacy `AudioTrack::set` name equals
  the one stock Android 10 exports).

## Not verified

- A real build against the 14 headers (`static_assert`s on facade sizes and `sizeof(MediaPlayer)`).
- GNU `sed` producing the same bytes as the Python replacement (check the sha1 after extraction).
- The exact 14 object sizes (model only; see confidence above).
- That blink touches these objects only in the scanned region (other code reaching the same `sp<>` slots).
- Runtime: a call (HFP SCO via AudioTrack/AudioRecord), A2DP, ring tone (MediaPlayer) on the unit.
