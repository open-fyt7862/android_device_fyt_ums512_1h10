# Android source patches

Every patch is required and pin-specific. `series.lock` records, for each patched project, the only input
commit and its tree, the sha256 of every patch file in application order, and the tree the whole series
produces. An absent, partly applied or different patch is a build failure.

| Repository | Input pin | Patches | Purpose |
|---|---|---|---|
| `hardware/interfaces` | `722793b7c3188e0debfa44c30948082a35dbbd0d` | `0001`, `0002` | FYT audio primary subclass and effect-only default audio APEX |
| `hardware/interfaces` | same | `0003` | Bluetooth-audio provider published as frozen AIDL V4 (`bluetooth_audio.xml`), the highest version the bp1a release matrices accept while unfrozen AIDL is disabled ([`hardware/interfaces/README.md`](hardware/interfaces/README.md)) |
| `system/core` | `bcb8623207cf6e7a51876a891d8b7ad3d04fd8c2` | `0001` | fatal init errors default to stock recovery, not fastboot |
| `external/minigbm` | `d95af8df99a05bcb8679a54dc3ab8e5cd312b38e` | `0001` | define and register the Unisoc `sprd` DRM dumb-buffer backend |

Recorded trees (`series.lock`; computed on 2026-12-09 from the pinned commits with `git apply` and
`git write-tree`):

| Repository | Input tree | Result tree |
|---|---|---|
| `hardware/interfaces` | `a8d828c9c5d7eb4ae64d29d1e69bc116d961f486` | `0dfc8bbb384f67fb9b1bc3be8bea1e5634d8641c` |
| `system/core` | `9aa91f9e28e67933a8a4fbf96c70c03575f66d1b` | `feb6037dea144464db4fbef1123fa99fd723adc0` |
| `external/minigbm` | `ed6d08b82f41a593a5dc8db55a73300f7f114551` | `62287e0cc773504bffc19a380bf6d8fd39979d57` |

## Applying

From the Android source root, after `repo sync`:

```sh
device/fyt/ums512_1h10/patches/apply.sh "$PWD"
```

`apply.sh` runs `apply.py apply`. For each project it first decides the state from the index tree, the
working tree and `HEAD`, and refuses any project that is neither clean at its input commit nor already at
its result tree. It then applies the series in the order `series.lock` lists with
`git apply --index --whitespace=nowarn` and checks the result tree. A second run prints `already applied`
and changes nothing. Committing the staged series is allowed: a commit whose parent is the input commit and
whose tree is the result tree counts as applied.

`BoardConfig.mk` runs `apply.py verify --top .` at every configuration, so `m` fails while any project is
unpatched or has drifted. `verify` and the state check of `apply` are read-only: the index tree is computed in a
temporary index with a temporary object directory (the project's objects as an alternate), git environment
variables such as `GIT_INDEX_FILE`, `GIT_DIR`, `GIT_REPLACE_REF_BASE` or `GIT_CONFIG_PARAMETERS` from the
caller are ignored, git runs with `--no-replace-objects` (a `refs/replace/` entry cannot fake the patch
commit), the system and user git config and attributes are not read, the settings that decide what counts as
changed are fixed on git's command line (`core.fileMode=true`, `core.checkStat=default`, `core.trustctime=true`,
`core.ignoreStat=false`, no fsmonitor or untracked cache, no line-ending rewriting, submodules never ignored),
and skip-worktree or assume-unchanged entries count as drift because they hide working-tree edits from
`git diff`. Every file outside the index counts as drift, ignored ones included: `.gitignore`,
`.git/info/exclude` or a `core.excludesFile` cannot hide an added source file, an ignored build directory or
a nested repository. A candidate or release build also requires each patched project to be pinned at its
input commit by the release manifest (`release-manifest.py check-tree`).

Changing a patch or a pin: update the patch files and the manifest pin, sync, reset the projects to the new
input commits, then run `apply.py record --top "$PWD"` and commit the new `series.lock`. `record` uses a
temporary index and object directory and does not modify the projects.

The full resolved LineageOS manifest remains gate AV-PIN1 (`manifests/README.md`). These repository pins
are enough to make the patch series deterministic before that full snapshot is recorded.
