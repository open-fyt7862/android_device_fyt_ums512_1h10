#
# SPDX-License-Identifier: Apache-2.0
#
# Build kind of this device commit. Tracked, set with `override`, and never read from
# fyt-config.local.mk, the environment or the command line (fyt-unit.mk enforces it).
#
#   developer  branch tip. FYT_UNIT comes from, in order: the command line, the git-ignored
#              fyt-config.local.mk, the environment, the default in fyt-config.mk. The local file is
#              parsed, never included (tools/fyt-local-config.py): exactly one `FYT_UNIT := <unit>`
#              line, and any other content stops the build.
#   candidate  a release-candidate commit. FYT_BUILD_UNIT names the unit and one
#              FYT_BUILD_GATE_<switch> line per entry of FYT_RECORDED_OPTIONS (fyt-unit.mk) records the
#              value lineage_ums512_1h10.mk must have. fyt-config.local.mk must not exist and FYT_UNIT
#              must not be set anywhere else.
#   release    as candidate, and TARGET_BUILD_VARIANT must be user.
#
# tools/release-manifest.py refuses a release manifest whose device commit is still `developer`.
# A candidate commit replaces the block below with, for example:
#
#   override FYT_BUILD_KIND := candidate
#   override FYT_BUILD_UNIT := joying-jy-tq160n4g-1
#   override FYT_BUILD_GATE_FYT_WITH_FM_RADIO := false
#   ... (every FYT_RECORDED_OPTIONS entry; list values verbatim, an empty value as `:=` with nothing)
#

override FYT_BUILD_KIND := developer
