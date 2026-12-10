# Copyright (C) 2026 The LineageOS Project
#
# SPDX-License-Identifier: Apache-2.0
#
"""OTA hooks for ums512_1h10 (FYT 6315).

Goal: a full block OTA that, like FYT's stock package, rebuilds super with all four logical
partitions of group_unisoc (product, vendor, system, elable; the stock OTA's dynamic_partitions_op_list)
and writes boot. Nothing else (no bootloader chain, modem, NV, dtbo, socko, recovery, vbmeta).

Why hooks are needed (checked on LineageOS 17.1 and on LineageOS 21, where the non-A/B code moved to
build/make/tools/releasetools/non_ab_ota.py):
  * vendor is BOARD_PREBUILT_VENDORIMAGE, so target-files has IMAGES/vendor.img but no VENDOR/ dir.
    GetBlockDifferences() only diffs partitions that have a VENDOR/-style dir (HasPartition), and
    WriteFullOTAPackage() then passes build_without_vendor=True to DynamicPartitionsDifference,
    which emits only "resize" ops and never writes vendor.
  * elable has no build-system support for a non-A/B super OTA. Android.mk ships it with
    add-radio-file, so it appears as RADIO/elable.img in target-files.
This module:
  1. adds vendor + elable to the info dict's dynamic_partition_list and
     super_group_unisoc_partition_list (BlockDifference picks map_partition() from that list,
     and DynamicPartitionsDifference asserts that every listed partition has a diff);
  2. returns BlockDifferences for both, built from the raw ext4 images (blockimgdiff.FileImage);
  3. forces build_without_vendor=False so the op list is remove_all_groups / add_group /
     add / resize, identical in shape to the stock op list.
Hook entry point: FullOTA_GetBlockDifferences (called from GetBlockDifferences() before the
DynamicPartitionsDifference is created). Incremental OTAs are not supported for this device.
"""

import logging
import os
import shlex

import common

# Android 11+ moved FileImage from blockimgdiff.py to images.py (LineageOS 21: images.FileImage).
try:
  from images import FileImage
except ImportError:  # LineageOS 17.1
  from blockimgdiff import FileImage

logger = logging.getLogger(__name__)

GROUP = "group_unisoc"

# (partition, candidate paths inside the extracted target-files). Sizes come from the selected unit's
# actual images and are bounded by that unit's super/group settings; no reference-unit size belongs here.
PREBUILT_LOGICAL = (
    ("vendor", ("IMAGES/vendor.img",)),
    ("elable", ("RADIO/elable.img", "IMAGES/elable.img")),
)


def _find_image(input_tmp, candidates):
  for rel in candidates:
    path = os.path.join(input_tmp, rel)
    if os.path.exists(path):
      return path
  return None


def _append_unique(info_dict, key, name):
  items = shlex.split(info_dict.get(key, "").strip())
  if name not in items:
    items.append(name)
  info_dict[key] = " ".join(items)


def _force_full_dynamic_layout():
  """Make DynamicPartitionsDifference always re-create groups and partitions."""
  orig = common.DynamicPartitionsDifference
  if getattr(orig, "_fyt_full_layout", False):
    return

  class FytDynamicPartitionsDifference(orig):
    _fyt_full_layout = True

    def __init__(self, *args, **kwargs):
      kwargs["build_without_vendor"] = False
      orig.__init__(self, *args, **kwargs)

  # ota_from_target_files (17.1) and non_ab_ota.py (21) look the class up as
  # common.DynamicPartitionsDifference at call time.
  common.DynamicPartitionsDifference = FytDynamicPartitionsDifference


def FullOTA_Assertions(info):
  # TARGET_OTA_ASSERT_DEVICE already asserts ro.product.device == ums512_1h10 (same check as the
  # stock updater-script, line 1). Print what the package does so the stick log is self-explaining.
  info.script.Print("FYT ums512_1h10: writes super (system, vendor, product, elable) + boot only")


def FullOTA_GetBlockDifferences(info):
  info_dict = info.info_dict
  if info_dict.get("use_dynamic_partitions") != "true":
    raise RuntimeError("ums512_1h10 expects use_dynamic_partitions=true")

  group_key = "super_%s_partition_list" % GROUP
  diffs = []
  for name, candidates in PREBUILT_LOGICAL:
    path = _find_image(info.input_tmp, candidates)
    if path is None:
      raise RuntimeError(
          "%s image missing from target-files (looked for %s); run "
          "vendor/fyt/ums512_1h10/prebuilt/fetch-images.sh --unit <your unit>" % (name, ", ".join(candidates)))
    size = os.path.getsize(path)
    if size % 4096:
      raise RuntimeError("%s is not 4 KiB aligned (%d bytes)" % (path, size))

    # Must happen before BlockDifference(): it decides map_partition() vs a by-name path from
    # dynamic_partition_list.
    _append_unique(info_dict, "dynamic_partition_list", name)
    _append_unique(info_dict, group_key, name)

    logger.info("FYT: adding prebuilt logical partition %s from %s", name, path)
    diffs.append(common.BlockDifference(name, FileImage(path), src=None))

  _force_full_dynamic_layout()
  return diffs


def IncrementalOTA_GetBlockDifferences(info):
  raise RuntimeError("Incremental OTAs are not supported for ums512_1h10; build a full OTA")
