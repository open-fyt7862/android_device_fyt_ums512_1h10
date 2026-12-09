# Android source patches

Every patch is required and pin-specific. The Android prepare step must verify the input repository HEAD,
run `git apply --check`, apply the series in lexical order, and record the resulting HEAD before Soong runs.
An absent or unapplied patch is a build failure.

| Repository | Input pin | Purpose |
|---|---|---|
| `hardware/interfaces` | `722793b7c3188e0debfa44c30948082a35dbbd0d` | FYT audio primary subclass and effect-only default audio APEX |
| `system/core` | `bcb8623207cf6e7a51876a891d8b7ad3d04fd8c2` | fatal init errors default to stock recovery, not fastboot |
| `external/minigbm` | `d95af8df99a05bcb8679a54dc3ab8e5cd312b38e` | define and register the Unisoc `sprd` DRM dumb-buffer backend |

The full resolved LineageOS manifest remains gate AV-PIN1. These repository pins are enough to make the
three current patch series deterministic before that full snapshot is recorded.
