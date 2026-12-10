#!/usr/bin/env bash
# Build LineageOS 17.1 for ums512_1h10 (full OTA zip via mka bacon) on a Linux build host.
# Usage: run from anywhere, e.g. bash tools/build-host/build.sh
#   LINEAGE_TOP   source tree (default ~/android/lineage)
#   FYT_LUNCH     lunch target (default lineage_joying_jy_tq160n4g_1-userdebug)
#   FYT_JOBS      parallel jobs for mka (default 8)
#   FYT_BUILD_LOG log file, appended to (default ~/android/build.log)
#   FYT_INSTALLCLEAN  1 (default): m installclean first, so files the product dropped don't stay in the image
# Output goes only to the log. The build takes hours: run it where a closed session won't kill it
# (tmux, screen, nohup).
set -uo pipefail
[ -f ~/.profile ] && source ~/.profile
TOP=${LINEAGE_TOP:-$HOME/android/lineage}
LOG=${FYT_BUILD_LOG:-$HOME/android/build.log}
JOBS=${FYT_JOBS:-8}
mkdir -p "$(dirname "$LOG")"
cd "$TOP" || { echo "no LineageOS tree at $TOP (set LINEAGE_TOP)" >&2; exit 1; }
{
  echo "== build start $(date) in $TOP"
  set +u  # envsetup.sh and lunch use unset variables
source build/envsetup.sh
  # Lunch target: lineage_<unit>-userdebug (units/<unit>/ in the device repo).
  lunch "${FYT_LUNCH:-lineage_joying_jy_tq160n4g_1-userdebug}"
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
  # userdebug LineageOS builds pass --backup=true (build/make/core/Makefile), which runs backuptool.sh
  # inside FYT recovery before the partitions are rewritten: untested there and useless for us.
  # Same arguments as the build's own call, from the same target-files, signed with the same testkey.
  # Runs even if mka's own OTA step failed (e.g. a releasetools Python 3 error), as long as the
  # target-files zip was finished (re-review 2026-12-08 boot-flash R6). The zip is only written once
  # add_img_to_target_files succeeds; it must be newer than this run's start marker, so a zip left by an
  # earlier build is never used (round 3, R3-3).
  rm -f $P/fyt-lineage-ota.zip  # never leave an older package lying around for the stick
  tf=$(ls -t $P/obj/PACKAGING/target_files_intermediates/*-target_files-*.zip 2>/dev/null | head -1)
  if [ -n "$tf" ] && [ "$tf" -nt $P/.fyt-build-start ]; then
    if [ -d "${tf%.zip}" ]; then
      echo "== fyt ota (no backuptool) from $tf"
      PATH=out/host/linux-x86/bin:$PATH MKBOOTIMG=out/host/linux-x86/bin/mkbootimg \
        build/make/tools/releasetools/ota_from_target_files -v --block \
        --extracted_input_target_files "${tf%.zip}" -p out/host/linux-x86 --backup=false \
        "$tf" $P/fyt-lineage-ota.zip
      echo "== fyt ota rc=$?"
      ls -la $P/fyt-lineage-ota.zip 2>/dev/null
    else
      echo "== fyt ota SKIPPED: no extracted target-files dir for $tf"
    fi
  else
    echo "== fyt ota SKIPPED: no target-files zip from this run"
  fi
} >>"$LOG" 2>&1
