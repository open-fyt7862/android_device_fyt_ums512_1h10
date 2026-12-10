# libnativecamera_shim

Shim for FYT's `/system/bin/nativecamera` (the "fast Backcar" reverse-camera helper; Android 10 blob,
ELF64, from the vendor repo, unchanged) on Android 14. Without it nativecamera does not link on 14
(review R3 finding A2). Tags: **[src]** read in source or disassembly, **[inf]** inferred.

## How it is loaded

`common/init/init.fyt.rc` defines `service fyt_nativecamera /system/bin/nativecamera` (same settings as the
stock vendor `service nativecamera`) with `setenv LD_PRELOAD /system/lib64/libnativecamera_shim.so`, and
starts it once the camera provider runs. The blob is not modified.

Why not the other ways:

- **`patchelf --replace-needed libgui.so libgui_shim.so` in `blob_fixup()`** (R3's proposal) also works:
  the shim takes libgui's place in the dependency order and comes before it. But the vendor repo ships
  extracted blobs, so it would need a re-extract and a vendor repo update, and a changed pinned hash.
- **`--add-needed`** does not work: the shim is appended after libgui, and the dynamic linker takes the
  first definition, so libgui's `setPosition`/`show`/`setCrop`/`setLayer`, constructor, `initCheck` and
  `dispose` would win **[src: bionic linker, global group then local group in load order]**.
- **LD_PRELOAD on the vendor service** is not possible: an `override` of a /vendor service from /system is
  refused ("overrides another service across the treble boundary",
  `system/core/init/service_parser.cpp:720-724`) **[src]**.

LD_PRELOAD libraries go into the global group, which is searched before every library's own dependencies,
so the shim's definitions win over libgui's for all callers in the process, libgui included
(`bionic/linker/linker.cpp:1792-1797`, `linker_main.cpp:346-353,466-495`) **[src]**. The linker ignores
LD_PRELOAD when `AT_SECURE` is set. The exec changes SELinux domain (init → `nativecamera`, stock vendor
policy); the kernel sets `AT_SECURE` for that only if `noatsecure` is denied, which in permissive mode it
is not **[inf: kernel 4.14 selinux_bprm_secureexec]**. This unit runs permissive (DTB bootargs). Under
enforcing, add `allow init nativecamera:process noatsecure;`.

The shim's constructor removes `LD_PRELOAD` from the environment so that nothing nativecamera starts
inherits it (nativecamera imports no `exec*`/`system`/`popen`, so this is only a precaution) **[src]**.

## Symbols

nativecamera imports 16 names from libgui **[src: attrib.json]**. 15 are defined by the shim; only
`DisplayState::DisplayState()` is left to libgui (present on 14). The first image build showed that
`android::LayerMetadata::LayerMetadata()` and `vtable for android::LayerMetadata` do not exist on 14: the class
moved to `android::gui::LayerMetadata` (`libs/gui/include/gui/LayerMetadata.h`), so its mangled names changed
**[src]**. See "LayerMetadata" below.

| Symbol (as nativecamera imports it) | On 14 | What the shim does |
|---|---|---|
| `SurfaceComposerClient::SurfaceComposerClient()` | present, but the object grew | see "Client object" |
| `SurfaceComposerClient::initCheck() const` | present | client object → real client's `initCheck`; else libgui's |
| `SurfaceComposerClient::dispose()` | present | same pattern |
| `SurfaceComposerClient::createSurface(String8 const&, u32, u32, int, u32 flags, SurfaceControl* parent, LayerMetadata)` | changed | 14 `createSurface(name, w, h, format, int32 flags, parent ? parent->getHandle() : nullptr, metadata, nullptr)` |
| `SurfaceComposerClient::getInternalDisplayToken()` | removed | `getPhysicalDisplayToken(getPhysicalDisplayIds().front())`; SurfaceFlinger lists the default display first (`SurfaceFlinger.cpp:689-703`) **[src]** |
| `SurfaceComposerClient::getDisplayInfo(sp<IBinder> const&, DisplayInfo*)` | removed | fills the Android 10 `DisplayInfo` (below) |
| `LayerMetadata::LayerMetadata()` (`_ZN7android13LayerMetadataC1Ev`) | renamed (`android::gui::`) | placement-constructs a real `android::gui::LayerMetadata` (C2 exported too) |
| `vtable for android::LayerMetadata` (`_ZTVN7android13LayerMetadataE`) | renamed | shim-owned 7-slot data object, filled at load time with a copy of `android::gui::LayerMetadata`'s vtable |
| `SurfaceControl::getSurface() const` | non-const only | calls 14 `getSurface()` |
| `Transaction::setPosition/show/setLayer` | present | Android 10 object → side table (below); else libgui's |
| `Transaction::setCrop(sp<SurfaceControl> const&, Rect const&)` | present | Android 10 object → no-op (below); else libgui's |
| `Transaction::setSize(sp<SurfaceControl> const&, u32, u32)` | inline no-op, not exported | Android 10 object → `SurfaceControl::updateDefaultBufferSize(w, h)` |
| `Transaction::apply(bool)` | now `apply(bool, bool)` | side-table Transaction `apply(sync, false)` |

Plus 4 wrappers of libgui's own `Transaction` constructors (`C1Ev`, `C2Ev`, `C1ERKS1_`, `C2ERKS1_`), see
"vtable". The shim reaches every libgui function whose name it also exports through `dlsym` on libgui's
handle, which searches libgui first and never the executable (`linker.cpp:796-825`) **[src]**; calling those
names directly would land back in the shim.

## Android 10 object layouts in nativecamera's own memory

**Client object.** nativecamera does `operator new(0x48)` and then calls the constructor **[src: nc
disassembly 0x4d2f8-0x4d308]**. 0x48 is the Android 10 size (RefBase, Mutex, status, sp). Android 14 added
`ReleaseCallbackThread mReleaseCallbackThread` (thread, mutex, condition variable, queue) to
`SurfaceComposerClient` (`SurfaceComposerClient.h:830`), so the real 14 constructor would write past the
allocation, and 14 `initCheck` would read `mStatus` beyond it **[src]**. When the constructor is called from
nativecamera's code (return address in the executable), the shim builds its own 24-byte RefBase object in
the block (`QClient`), and `QClient::onFirstRef` creates a real 14 `SurfaceComposerClient` (which connects to
SurfaceFlinger in its own `onFirstRef`, as 10 did). nativecamera only hands the object to `initCheck`,
`createSurface`, `dispose` and `sp<>` (RefBase `incStrong/decStrong`, imported from libutils) **[src]**.
The shim recognises its object by the `QClient` vtable pointer.

**Transaction.** Android 10's `Transaction()` and `~Transaction()` were inline
(`q-native/libs/gui/include/gui/SurfaceComposerClient.h:324-325`) **[src]**. nativecamera builds one on its
stack (sp+0xaf0, inline ctor at 0x4f600, inline dtor 0x50530 at function exit) **[src]**. The shim keeps one
real 14 Transaction per Android 10 object in a table keyed by the object's address. Because the inline
destructor can't be intercepted, the table entry is matched by a generation number the shim stores in the
Android 10 object's `mDesiredPresentTime` (offset 0x90; the inline ctor writes -1 there, nothing else reads
it **[src: 0x4f62c, 0x4f6a4]**). A new object at the same address has -1 again and replaces the old entry,
so the table never holds more than one entry per address used. An object is "Android 10" when its vptr is
nativecamera's own Transaction vtable and the call comes from nativecamera.

nativecamera's single use **[src: 0x4d598-0x4da14, 0x4e924]**: construct, `setPosition` (1 or 2),
`setSize` + `setCrop` (only on the portrait/inset branches), `setLayer(INT_MAX)`, `apply(false)`, `show`,
destroy. `show` comes after `apply` and is never applied, same as on stock.

**`setCrop` is a no-op** for Android 10 objects: Android 10 `setCrop` set `eCropChanged`
(`q-native/libs/gui/SurfaceComposerClient.cpp:888-895`) **[src]**, which only BufferStateLayer applied;
nativecamera's layer (flags 0) was a BufferQueue layer, so on stock the crop did nothing **[inf]**. On 14
every layer is buffer-state and would apply it. Forward it instead (`real().setCrop(txnFor(self), sc,
crop)`) if the car shows the picture needs it.

**`setSize`**: on Android 10 a layer resize made its BufferQueue hand out buffers of that size **[inf]**; 14's
equivalent is the SurfaceControl's default buffer size (`SurfaceControl.cpp:167-174`) **[src]**.

**vtable.** nativecamera exports its weak copy of the Android 10 Transaction vtable (and of
`SortedVector<DisplayState>`) **[src: .dynsym]**. The linker searches the executable first, so if libgui
reads its own Transaction vtable through the GOT, Android 14 Transactions built inside libgui (for example by
BLASTBufferQueue when nativecamera queues buffers) get the 32-byte Android 10 vtable: a virtual destructor or
`writeToParcel` call on them would run the wrong code **[inf: Soong passes no -Bsymbolic,
`build/soong/cc/config/global.go`]**. The shim's constructor wrappers put libgui's vtables back (both the
Transaction and its `mDisplayStates` vector) when they find nativecamera's.

## LayerMetadata

How nativecamera uses it **[src: disassembly, decoded APS2 `.rela.dyn`]**:

- **One construction**, at 0x4d4c4: `LayerMetadata()` (imported C1, PLT) on a stack temporary at sp+0xbb0.
  The next stack object starts at sp+0xbe0, so the slot is 48 bytes.
- **Passed to `createSurface` as Itanium by-value**: nativecamera passes the temporary's address in x7 (8th
  argument; x8 holds the `sp<SurfaceControl>` result slot). No copy is made. After the call it destroys the
  temporary itself (0x4d518 → 0x4f500), as the ABI says the caller does.
- **The destructor is inline (0x4f500)**: it loads the vtable address from the GOT (0xdf5d0, a
  `R_AARCH64_GLOB_DAT` relocation; no `R_AARCH64_COPY` relocation exists in the binary: 816 ABS64 + 16
  GLOB_DAT in `.rela.dyn`, 231 JUMP_SLOT in `.rela.plt`), stores `vtable+16` into the object, destroys the
  map at +8 inline (libc++ `__hash_table` dtor: frees the node list starting at +0x10 of the map), and calls
  the empty, inline `Parcelable` destructor. **No virtual call is made through the vtable, and no slot is
  read.**
- The only other caller of that destructor (0x77688) is inside the inline destructors of Android 10
  `Transaction`'s `mComposerStates` map (layer_state_t). The shim never adds anything to an Android 10
  Transaction's own maps, so it does not run with entries **[inf]**.

Layouts: Android 10 is vptr + `std::unordered_map<uint32_t, std::vector<uint8_t>> mMap`
(`q-native/libs/gui/include/gui/LayerMetadata.h:27-28`); Android 14 `android::gui::LayerMetadata` has exactly
the same members (`LayerMetadata.h:37-38`) **[src]**. Both use libc++ `std::__1` (the same ABI), so both are 48
bytes, 8-aligned, map at +8 (map is 40 bytes). The shim `static_assert`s size 48, alignment 8 and map size 40.

vtables: Android 10 `Parcelable` has `~Parcelable`, `writeToParcel`, `readFromParcel` (6 vtable entries for
LayerMetadata, counting offset-to-top and typeinfo); Android 14 `Parcelable` adds `getStability()` at the end
(`binder/Parcelable.h:68`), so 7 entries, with the destructor slots unchanged at 2-3 **[src]**.

What the shim does:

- `LayerMetadata()` (C1 and C2) placement-constructs a real `android::gui::LayerMetadata` in the 48 bytes. So
  the object the createSurface shim receives is a genuine 14 object (its vptr is libgui's), and
  `createSurface` copies it into 14's `createSurface` with the real copy constructor. No conversion needed.
- `_ZTVN7android13LayerMetadataE` is a writable 56-byte (7-slot) `STT_OBJECT` owned by the shim. An ELF
  constructor in the shim, which runs after libgui's and before any nativecamera code, copies libgui's
  `_ZTVN7android3gui13LayerMetadataE` into it (`dlsym`; if that is not exported, it takes the vtable from a
  freshly built object's vptr). Because there is no COPY relocation, the executable does not fix the size; and
  since nothing calls through it, its contents only matter for hygiene: an object carrying it is still a valid
  14 LayerMetadata.
- The inline Android 10 destructor then runs against a 14 object: it overwrites the vptr (harmless) and frees
  the map with nativecamera's own libc++ code, which matches the 14 layout (same libc++ ABI, map empty
  anyway: nativecamera never sets metadata).

## `getDisplayInfo` values

nativecamera reads only `w` and `h` for its layout (0x4d438-0x4d444, branches at 0x4d5c8-0x4d99c) and logs
`xdpi, ydpi, fps, density` ("w=%d,h=%d,xdpi=%f,...") **[src]**. The shim fills all of Android 10's fields:

| Android 10 field | From (Android 14) |
|---|---|
| `w`, `h` | `getActiveDisplayMode().resolution` (already swapped for a 90/270 install orientation, `SurfaceFlinger.cpp:1093-1097` **[src]**; Android 10 swapped the same way for its primary-display orientation **[inf]**) |
| `xdpi`, `ydpi`, `fps` | mode `xDpi`, `yDpi`, `peakRefreshRate` |
| `appVsyncOffset`, `presentationDeadline` | mode fields of the same name |
| `orientation` | `getDisplayState().orientation` (0..3, same numbering as Android 10's `eOrientation*`) |
| `viewportW`, `viewportH` | `getDisplayState().layerStackSpaceRect` |
| `density`, `secure` | `getStaticDisplayInfo(id)` (density already /160 on both) |

On this unit (1280x720 landscape panel, `FYT_UNIT_PANEL`, no install rotation): `w=1280, h=720`. With
`w >= h` nativecamera takes the full-screen branch: `setPosition(-offset)`, `setLayer`, `apply`, no
`setSize`/`setCrop` **[src: 0x4d7dc-0x4d7ec, 0x4d99c]**. If SurfaceFlinger reported the panel as portrait,
nativecamera would take a different layout branch.

## Checked here (no Android 14 tree)

- `clang++ -std=c++17 -Wall -Wextra -Werror` compiles the file against the real lineage-21.0 libutils
  headers and hand-written stand-ins for the gui/ui headers (the real ones need AIDL-generated headers).
  The stand-ins copy only the 14 declarations the shim uses.
- The 20 exported names, read back from the object with `nm`, are nativecamera's 15 libgui imports the shim
  owns plus 4 Transaction constructors and the LayerMetadata C2 constructor (the regex in `postbuild-check.sh`
  matches all 20 on that object). Each demangles to the parameter list of the shim function behind it.
- The 14 header for `android::gui::LayerMetadata` was not used directly (stand-in with the same members and
  Parcelable virtuals); the `static_assert`s run again against the real header in the tree build.
- Android 10 offsets (`DisplayInfo`, Transaction cookie slot, client allocation size) against
  nativecamera's own inline code.

## Not verified

- Building against the real 14 headers (gate: the next `m`; the LayerMetadata `static_assert`s must hold).
- Re-run the symbol resolver on the new image: 0 unresolved symbols for `/system/bin/nativecamera`.
- That 14 libgui really binds its Transaction vtable through the GOT (the shim is safe either way).
- Kernel 4.14 not setting `AT_SECURE` for the domain change in permissive mode (gate: logcat shows
  "libgui shim active").
- That FYT software never starts the vendor `nativecamera` service itself: that one would run without the
  shim and fail to link (gate: `getprop init.svc.nativecamera` stays empty or `stopped` with no linker
  error in logcat).
- Everything in the car: the reverse picture, the `sys.fyt.*video_ic` / `sys.fyt.cvbs.*` props it sets,
  and that it still exits after about 1 s.
- Other weak symbols nativecamera exports (libc++ regex internals, `VendorTagDescriptor` vtable,
  `SortedVector<String8>` etc.) also take precedence over the 14 libraries' copies in this process. Those
  types did not change layout in a way that matters here **[inf]**.
