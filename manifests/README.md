# Manifests

| File | Use |
|---|---|
| `local_manifest.xml` | developer manifest: device and vendor follow `lineage-22.2`; every component and patch input is a full commit |
| `experiments/pb1-mesa-panfrost.xml` | PB-1 experiment: freedesktop Mesa at `external/mesa3d-panfrost` |
| release manifest | written per release by `tools/release-manifest.py`; never committed to this branch |

Every tree starts from the same LineageOS manifest commit, `05181905a9103bc867995b7fe95cac624ce7ec11` of
`LineageOS/android` (`lineage-22.2`, recorded in the parent's `references/pins.md`). LineageOS stores large
prebuilts in Git LFS, so `repo init` needs `--git-lfs`; install `git-lfs` and run `git lfs install` once
per user before the first sync.

## Developer tree

```bash
repo init -u https://github.com/LineageOS/android.git -b 05181905a9103bc867995b7fe95cac624ce7ec11 --git-lfs
mkdir -p .repo/local_manifests
curl -fL https://raw.githubusercontent.com/open-fyt7862/android_device_fyt_ums512_1h10/lineage-22.2/manifests/local_manifest.xml \
  -o .repo/local_manifests/fyt.xml
repo sync -c -j8
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
```

The developer build kind is explicit: `fyt-build.mk` says `FYT_BUILD_KIND := developer`, the unit may come
from the command line, the git-ignored `fyt-config.local.mk` (parsed by `tools/fyt-local-config.py`: exactly one
`FYT_UNIT := <unit>` line, never included), the environment or the default in `fyt-config.mk`, and the device
and vendor projects move with their branches. Such a tree is never a release.

## PB-1 Mesa experiment

1. Sync with `local_manifest.xml` alone and keep `FYT_PB1_MESA := aosp`. lineage-22.2's own
   `external/mesa3d` (`platform/external/mesa3d`, AOSP `android-15.0.0_r32`,
   `6104692788411f58d303aa86923a9ff6ecaded22`) stays in place, with the AOSP Soong modules it defines
   (`mesa_*` libraries and headers, gfxstream guest Vulkan, `vulkan.ranchu`). Run the first `m nothing` here.
   This is the only route `aosp` allows: it builds no GLES driver. `fyt-options.mk` allows the goal
   `nothing` and nothing else (every `*image` and `*-nodeps` goal, `droid`, `dist`, OTA, target-files, a
   module or a file path stops at configuration), and `Android.mk` and `fyt-bootimg.mk` fail plain `m`
   (Ninja's default `droid`), a direct `ninja` call and every product image.
2. Add `experiments/pb1-mesa-panfrost.xml` to `.repo/local_manifests/`, `repo sync`, set
   `FYT_PB1_MESA := panfrost`, and build. Mesa `65315b54f0d58875e756846ba6a3fca8816b77b0` lands beside the AOSP
   project; its `android/Android.mk` adds `libEGL_mesa`, `libGLESv1_CM_mesa`, `libGLESv2_mesa` and
   `libgallium_dri`.
3. If the freedesktop pin fails, the recorded fallback is to remove the experiment file and return to
   `FYT_PB1_MESA := aosp`. The fallback revision has no `android/Android.mk`, so it builds no Panfrost GLES:
   G-2 stays open, product images are refused and `user` builds stay refused until a Mesa revision passes
   PB-1.

## Release workflow

1. On the device repository, make a candidate commit: `fyt-build.mk` sets
   `override FYT_BUILD_KIND := candidate` (or `release`), `override FYT_BUILD_UNIT := <unit>` and one
   `override FYT_BUILD_GATE_<switch> := <value>` per entry of `FYT_RECORDED_OPTIONS` in `fyt-unit.mk`.
   The build then refuses `fyt-config.local.mk`, an environment or command-line `FYT_UNIT`, and any gate
   value that differs from the record.
2. Write the release manifest from the developer one:

   ```bash
   device/fyt/ums512_1h10/tools/release-manifest.py generate \
     --device-repo device/fyt/ums512_1h10 --device-commit <40-hex> \
     --vendor-repo vendor/fyt/ums512_1h10 --vendor-commit <40-hex> \
     --kernel-pins <parent>/kernel-5.15/references/pins.md \
     [--experiment manifests/experiments/pb1-mesa-panfrost.xml] \
     -o fyt-release.xml
   ```

   Run the tool of the device commit itself (`git -C device/fyt/ums512_1h10 checkout <device-commit>` first):
   it refuses to run unless its own bytes and `tools/check-stock-files.py` equal that commit's, and records
   both hashes in the header. Every input is read with `git cat-file` from the two commits (replace refs and
   the caller's git environment ignored), never from a working tree: the developer
   manifest (`--developer`, default `manifests/local_manifest.xml`) and each `--experiment` are paths in
   the device commit; `verify-files.py`, `verifier-contract.json` and the unit's `private-inputs.json` come
   from the vendor commit. It refuses a `developer` device commit, a missing commit, a vendor contract
   other than the interface the device calls, a vendor manifest whose unit or `stockBuild` differs from
   the device unit, an installed stock file (`fyt-stock-files.mk`, on the recorded Bluetooth path) that is
   not a vendor record required on that path, any required record still `UNSET`, and a Mesa experiment
   that disagrees with the commit's `FYT_PB1_MESA`. From the parent's pins it requires every component
   project at its `<component>.commit` row and every patched project at its `series.lock` input commit,
   and records the pins file's sha256 and one
   `kernel-stage kernel-head <fyt6315-kernel-head> modules-head <fyt6315-modules-head> driver-commit
   <fyt-kernel-drivers.commit>` line (none may be `UNSET`).
3. In a clean directory, initialise from the same LineageOS commit with `--git-lfs`, install
   `fyt-release.xml` as the only file in `.repo/local_manifests/`, `repo sync -c`, run `patches/apply.sh`.
   Stage the kernel (`tools/stage-kernel.py stage`) from the one `fyt` build of the pinned heads. Every
   candidate or release configuration runs `release-manifest.py check-tree`: the tree must have that one
   manifest; every project it pins (device, vendor, components, `hardware/sprd`, `external/drm_hwcomposer`,
   the Mesa experiment) must be exactly at its commit with nothing modified, staged, untracked or ignored
   (the vendor project's `units/<unit>/proprietary/` private bytes excepted, which `verify-files.py`
   hashes); every patched project must be at its `series.lock` input commit in the `patched` state; the
   running tool must be the device commit's own; and the kernel stage's manifest must name exactly the
   recorded kernel, modules and driver commits. The checks read no system or user git config and fix
   every setting that decides what counts as changed (`core.fileMode`, full stat data, no fsmonitor).
4. Record the AV-PIN1 snapshot with `repo manifest -r -o snapshot.xml` and check it with
   `release-manifest.py check-snapshot --release fyt-release.xml --snapshot snapshot.xml`. The parent
   repository stores `fyt-release.xml` and `snapshot.xml` with the release record. Later rebuilds use the
   snapshot itself, which pins every project.
