# libfyt_libbase_shim (review R3 A4)

Builds `/system/lib/libfyt_libbase_shim.so` and `/system/lib64/libfyt_libbase_shim.so` for FYT's
`libls_power_manager_native.so` (shipped as both `lib/` and `lib64/`).

Tags: **[src]** read in source or in the ELF tables, **[inf]** inferred, not seen.

## Symbols

| ABI | Blob imports (Android 10) | Android 14 libbase has | Shim |
|---|---|---|---|
| arm64 | `_ZN7android4base10MappedFile6FromFdEilmi` = `FromFd(int, long, unsigned long, int)` | `_ZN7android4base10MappedFile6FromFdENS0_11borrowed_fdElmi` | exports the old name, calls `MappedFile::FromFd(borrowed_fd(fd), offset, length, prot)` |
| arm32 | `_ZN7android4base10MappedFile6FromFdEixji` = `FromFd(int, long long, unsigned int, int)` | `_ZN7android4base10MappedFile6FromFdENS0_11borrowed_fdExji` | same |

Sources: blob imports from review3 `attrib.json`; 14 exports from `prebuilts/abi-dumps/vndk/34` libbase lsdump
(review R3) and `system/libbase` android-14.0.0_r67 `mapped_file.h` **[src]**. The old names were
re-derived by compiling a declaration with the Android 10 parameter types for `aarch64-linux-android` and
`armv7a-linux-androideabi` and reading `nm` **[src]**.

Android 14 libbase already has an int-fd entry for this function (`abi_compatibility.cpp`), but under
`_ZN10MappedFile6FromFdEilmi` / `_ZN10MappedFile6FromFdEixmi`: no `android::base` namespace, so it does not
match what Android 10 binaries import **[src]**. Every other libbase import of the blob (`ReadFullyAtOffset(int,
...)`, `WriteFully(int, ...)`, `Dirname(std::string const&)`, `StartsWith`/`EndsWith(string_view, string_view)`,
`LogMessage`) is exported by 14 **[src: R3 miss14-vndk.txt]**.

The shim uses the same technique as `abi_compatibility.cpp`: an `extern "C"` function whose name is the
mangled C++ name. A static member function and a free function with the same parameters use the same
calling convention, including the hidden return slot for `std::unique_ptr` (x8 on arm64, r0 on arm32).
`MappedFile` itself has the same layout in 10 and 14 (`base_`, `size_`, `offset_`) **[src: R3]**, and the blob
only gets the object back through the `unique_ptr` and frees it with `~MappedFile()` (exported by 14).

## Injection

`--add-needed libfyt_libbase_shim.so` on both blobs in `blob_fixup()` (`extract-files.sh`). The linker then
loads the shim as part of the blob's dependency tree and finds the old symbol there. Chosen because the
blob is loaded with `System.loadLibrary` inside `system_server`, a zygote child: no LD_PRELOAD or
LD_LIBRARY_PATH reaches it, and a namespace change cannot add a symbol.

The vendor repo ships already-extracted files, so this is **(a)**: re-run `extract-files.sh` and regenerate
the vendor repo. Then append the fixed-up sha1 to the two pins in `units/<unit>/proprietary-files.txt`
(`file|<stock sha1>|<fixed sha1>`): extract_utils then accepts the fixed file, and `postbuild-check.sh`
compares the image against the last pin.

## Who loads the blob

Stock: FYT's `services.jar` (`LsecPowerManagerServiceEx`) **[readme: research firmware/09]**. The blob's
`JNI_OnLoad` names `com/android/server/power/LsecPowerManagerServiceEx` **[src: strings, export]**. Our P4 port
(`patches/frameworks/base/0003-fyt-p4-acc-power.patch`) adds `LsecPower` only and never loads this library
**[src]**. So on LineageOS 21 nothing loads it today; the shim matters only if P4 grows the FYT native part.

## Not verified

- Not built. Checked: `clang++ -std=c++17 -Wall -Werror -fsyntax-only` against the 14 libbase headers
  (host target), and the mangled names as above.
- patchelf 0.9 `--add-needed` on these two blobs (normal LineageOS practice) [inf].

## Gates

- Build: `system/lib{,64}/libfyt_libbase_shim.so` installed; both installed blobs list
  `libfyt_libbase_shim.so` as NEEDED (postbuild-check.sh).
- Runtime: only if a P4 change loads the library: no `cannot locate symbol "_ZN7android4base10MappedFile6FromFd..."`
  in the system_server log.
