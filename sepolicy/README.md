# sepolicy/ - placeholder

Owned by the SELinux worker (patch P0b). Nothing here yet.

What goes here, and how BoardConfig.mk picks it up:

| Dir | Becomes | Picked up when |
|---|---|---|
| `public/` | `BOARD_PLAT_PUBLIC_SEPOLICY_DIR` (platform public types) | any file exists in it |
| `private/` | `BOARD_PLAT_PRIVATE_SEPOLICY_DIR` (platform private rules, file/property/service contexts) | any file exists in it |

Required content (docs:fyt-software/firmware-inventory.md and §2 port table):

- Public types the kept vendor policy already references through
  `vendor/etc/selinux/plat_pub_versioned.cil`: `sqlwarn`, `sqlactive`, `sqlfmserver`, `lsec_prop`,
  `lsec_service`, `syu_service`, `lsec_device`, `lsec_block_device`, `sysfs_lsec`. If the on-device
  split-policy compile (system plat policy + `mapping/29.0.cil` + vendor cil) cannot resolve them,
  init aborts the boot even though the kernel is permissive.
- Contexts stock had in `/system/etc/selinux/plat_*`: `persist.fyt.` / `persist.lsec.` -> `lsec_prop`,
  service `syu` -> `syu_service`, `sqlfmserver`/`sqlfmservice` -> `lsec_service`,
  `/sys/fytver`, `/sys/lsecinfo` -> `sysfs_lsec`, `/dev/sqlradio` -> `lsec_device`,
  `/lsecfs` -> `oemfs`, `/oem/bin/blink` and `/fem/bin/blink` -> `blink_exec`.
- Domains for the carried system daemons (sqlwarn has `seclabel u:r:sqlwarn:s0` in vendor init.syu.rc).

Patches to `system/sepolicy` itself (if the types must live there rather than in these dirs) go under
the repo's `patches/` tree, not here.
