#!/usr/bin/env bash
# Build LineageOS 21 (Android 14) for ums512_1h10 (full OTA zip via mka bacon) on a Linux build host.
# Usage: run from anywhere, e.g. bash tools/build-host/build.sh
#   LINEAGE_TOP   LineageOS 21 source tree (default ~/android/lineage21)
#   FYT_LUNCH     lunch target <product>-<release>-<variant> (default lineage_joying_jy_tq160n4g_1-ap2a-userdebug)
#   FYT_JOBS      parallel jobs for mka (default 8)
#   FYT_BUILD_LOG log file, appended to (default ~/android/build.log)
#   FYT_INSTALLCLEAN  1 (default): m installclean first, so files the product dropped don't stay in the image
# Output goes only to the log. The build takes hours: run it where a closed session won't kill it
# (tmux, screen, nohup).
set -uo pipefail
[ -f ~/.profile ] && source ~/.profile
TOP=${LINEAGE_TOP:-$HOME/android/lineage21}
LOG=${FYT_BUILD_LOG:-$HOME/android/build.log}
JOBS=${FYT_JOBS:-8}
mkdir -p "$(dirname "$LOG")"
cd "$TOP" || { echo "no LineageOS tree at $TOP (set LINEAGE_TOP)" >&2; exit 1; }
{
  echo "== build start $(date) in $TOP"
  set +u  # envsetup.sh and lunch use unset variables
source build/envsetup.sh
  # Lunch target: lineage_<unit>-ap2a-userdebug (units/<unit>/ in the device repo; ap2a is LineageOS 21's
  # only release config, vendor/lineage/vars/aosp_target_release).
  # Refuse a tree that isn't LineageOS 21 (a 17.1 tree would lose its OTA below), and a failed lunch.
  grep -q 'lineage-21' .repo/manifests/default.xml 2>/dev/null || \
    { echo "== build end $(date) rc=not-a-lineage-21-tree ($TOP)"; exit 1; }
  lunch "${FYT_LUNCH:-lineage_joying_jy_tq160n4g_1-ap2a-userdebug}" || \
    { echo "== build end $(date) rc=lunch-failed"; echo "== fyt ota SKIPPED: lunch failed"; exit 1; }
  P=out/target/product/ums512_1h10
  # Installed files that the product no longer lists stay in out/ and end up in the image (2026-12-09: an
  # old LibreHU APK after switching FYT_LAUNCHER, earlier DeviceTest and libfmjni). installclean removes
  # them; compiled objects are kept, so it costs a few minutes. FYT_INSTALLCLEAN=0 skips it.
  if [ "${FYT_INSTALLCLEAN:-1}" = "1" ]; then
    m installclean && echo "== installclean done"
  fi
  mkdir -p $P && touch $P/.fyt-build-start  # target-files must be newer than this to be used below
  mka bacon -j"$JOBS"  # lower FYT_JOBS on hosts with little RAM (about 2 GB per job)
  rc=$?
  echo "== build end $(date) rc=$rc"
  ls -la out/target/product/ums512_1h10/*.zip 2>/dev/null

  # Re-make the OTA without LineageOS's backuptool step (review 2026-12-08 boot-flash F4).
  # userdebug LineageOS builds pass --backup=true (build/make/core/Makefile build-ota-package-target),
  # which runs backuptool.sh inside FYT recovery before the partitions are rewritten: untested there and
  # useless for us. Same arguments as the build's own call, from the same target-files, signed with the same
  # testkey. Runs even if mka's own OTA step failed, as long as the target-files were finished.
  # No --backup flag at all: LineageOS 21's ota_from_target_files turns backuptool ON for any
  # --backup=<value>, 'false' included (its option handler sets OPTIONS.backuptool = True).
  # Android 14: `mka bacon` no longer zips target-files; ota_from_target_files reads the extracted
  # directory obj/PACKAGING/target_files_intermediates/<product>-target_files, and the build writes
  # <dir>.zip.list once that directory is complete (core/Makefile BUILT_TARGET_FILES_DIR). The .zip.list must
  # be newer than this run's start marker, so a directory left by an earlier build is never used.
  # ota_from_target_files is a host binary on 14 (out/host/linux-x86/bin), not a script in build/make.
  rm -f $P/fyt-lineage-ota.zip  # never leave an older package lying around for the stick
  tfl=$(ls -t $P/obj/PACKAGING/target_files_intermediates/*-target_files*.zip.list 2>/dev/null | head -1)
  if [ -n "$tfl" ] && [ "$tfl" -nt $P/.fyt-build-start ] && [ -d "${tfl%.zip.list}" ]; then
    tfd=${tfl%.zip.list}
    echo "== fyt ota (no backuptool) from $tfd"
    PATH=out/host/linux-x86/bin:$PATH \
      out/host/linux-x86/bin/ota_from_target_files -v --path out/host/linux-x86 \
      "$tfd" $P/fyt-lineage-ota.zip
    echo "== fyt ota rc=$?"
    ls -la $P/fyt-lineage-ota.zip 2>/dev/null
  else
    echo "== fyt ota SKIPPED: no finished target-files directory from this run"
  fi
} >>"$LOG" 2>&1
