#!/usr/bin/env python3
"""Write the embedded recovery_dtbo of kernel-5.15/specs/boot-image.md §4.

Default output: the 32-byte Android DT table with zero entries (big-endian u32):

    d7b7ab1e 00000020 00000020 00000020 00000000 00000020 00000800 00000000

--noop-entry writes the §4 fallback instead: one entry (id = rev = 0) holding the
compiled `/dts-v1/; /plugin/; / { };` overlay. Use it only if gate E8 or E5 shows
that the zero-entry table is not a no-op.

Python stdlib only; writes no bytecode. Writes exactly one file, the path given with
-o, atomically (temp file in the same directory, then rename) with the output checks
of check-bootimg.py.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import os  # noqa: E402
import struct  # noqa: E402

DT_TABLE_MAGIC = 0xD7B7AB1E
FDT_MAGIC = 0xD00DFEED
PAGE_SIZE = 2048

# §4: the zero-entry table.
ZERO_ENTRY_TABLE = struct.pack(">8I", DT_TABLE_MAGIC, 32, 32, 32, 0, 32, PAGE_SIZE, 0)


def _noop_overlay_fdt():
    """Raw FDT of `/dts-v1/; /plugin/; / { };` as dtc emits it (v17, no strings).

    Layout: 40-byte header, one terminating 16-byte reserve entry, struct block
    BEGIN_NODE "" / END_NODE / END (16 bytes), empty strings block: 72 bytes.
    """
    struct_block = struct.pack(">IIII", 1, 0, 2, 9)
    header = struct.pack(
        ">10I",
        FDT_MAGIC,
        40 + 16 + len(struct_block),  # totalsize
        56,  # off_dt_struct
        56 + len(struct_block),  # off_dt_strings
        40,  # off_mem_rsvmap
        17,  # version
        16,  # last_comp_version
        0,  # boot_cpuid_phys
        0,  # size_dt_strings
        len(struct_block),  # size_dt_struct
    )
    return header + bytes(16) + struct_block


NOOP_OVERLAY_FDT = _noop_overlay_fdt()

# §4 fallback: header (32) + one entry (32) + the overlay.
NOOP_ENTRY_TABLE = (
    struct.pack(">8I", DT_TABLE_MAGIC, 64 + len(NOOP_OVERLAY_FDT), 32, 32, 1, 32, PAGE_SIZE, 0)
    + struct.pack(">8I", len(NOOP_OVERLAY_FDT), 64, 0, 0, 0, 0, 0, 0)
    + NOOP_OVERLAY_FDT
)

# V-BI-05: the only two byte strings any tool accepts as recovery_dtbo.
ALLOWED_RECOVERY_DTBO = (ZERO_ENTRY_TABLE, NOOP_ENTRY_TABLE)


def _load_check_bootimg():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("check_bootimg", os.path.join(here, "check-bootimg.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("-o", "--output", required=True, help="output file (recovery_dtbo image)")
    ap.add_argument(
        "--noop-entry",
        action="store_true",
        help="write the one-entry no-op overlay fallback instead of the zero-entry table",
    )
    args = ap.parse_args(argv)
    cb = _load_check_bootimg()
    data = NOOP_ENTRY_TABLE if args.noop_entry else ZERO_ENTRY_TABLE
    try:
        cb.write_outputs([(args.output, data)])
    except cb.OutputError as e:
        print(f"mkdtbo-empty: error: {e}", file=sys.stderr)
        return 1
    print(f"mkdtbo-empty: wrote {len(data)} bytes to {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
