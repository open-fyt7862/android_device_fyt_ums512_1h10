#!/usr/bin/env bash
# Build LineageOS 17.1 for ums512_1h10 (full OTA zip via mka bacon). Runs inside lineage-build.
# Start it from a terminal on the PC (SSH sessions kill long WSL jobs):
#   wsl -d lineage-build -u angelo -- /home/angelo/bin/lineage-build
# Log: ~/android/build.log
set -uo pipefail
source ~/.profile
cd ~/android/lineage
{
  echo "== build start $(date)"
  set +u  # envsetup.sh and lunch use unset variables
source build/envsetup.sh
  # Lunch target: lineage_<unit>-userdebug (units/<unit>/ in the device repo).
  lunch "${FYT_LUNCH:-lineage_joying_jy_tq160n4g_1-userdebug}"
  P=out/target/product/ums512_1h10
  mkdir -p $P && touch $P/.fyt-build-start  # target-files must be newer than this to be used below
  mka bacon -j8  # 16 GB WSL limit; raise once .wslconfig allows more RAM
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
} >>~/android/build.log 2>&1
