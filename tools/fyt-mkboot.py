#!/usr/bin/env python3
"""Pack an FYT UIS7862 boot.img (Android boot header v2, page 2048) per boot-image.md §2.

Section order: header, kernel, ramdisk, second (empty), recovery_dtbo, DTB, each on a
2048-byte boundary and zero-padded. With --bootargs-profile, /chosen/bootargs of a copy
of the input DTB is set to the exact profile string of boot-image.md §5.2; nothing else
in the DTB changes. The finished image is run through every check of check-bootimg.py
(with --dtb-checks) before anything is written; on any failure nothing is written.

--stock-compat (V-PK-01) instead repacks stock-format sections: the DTB is used
unchanged, no recovery_dtbo is written, and the header cmdline is taken from
--cmdline-file. Repacking the unpacked stock boot.img this way must reproduce it byte
for byte.

Outputs: -o boot.img (exact length) and optionally --part-out boot.part.img (the same
bytes zero-padded to the 36 700 160-byte boot partition). Both are written to temp files
in their own directories and renamed into place only when both are complete,
boot.part.img last. No other file is written. Output is deterministic: it depends only
on the input bytes and arguments. Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import os  # noqa: E402


def _load(name, filename):
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location(name, os.path.join(here, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cb = _load("check_bootimg", "check-bootimg.py")

PROG = "fyt-mkboot"


class PackError(Exception):
    pass


def parse_cmdline_file(data):
    """Header cmdline bytes from a file: one optional trailing newline is dropped."""
    if data.endswith(b"\n"):
        data = data[:-1]
    if len(data) > cb.CMDLINE_MAX:
        raise PackError(f"header cmdline is {len(data)} bytes; at most {cb.CMDLINE_MAX}")
    if any(not 0x20 <= c < 0x7F for c in data):
        raise PackError("header cmdline must be one line of printable ASCII")
    return data


def pack(kernel, ramdisk, dtb, profile, recovery_dtbo, os_version, os_patch_level,
         stock_compat=False, cmdline=b""):
    """Return (boot_img_bytes, report). Raises PackError on any refusal."""
    if stock_compat:
        if profile not in (None, "E5"):
            raise PackError("--stock-compat repacks a stock image; it takes no bootargs profile")
        if recovery_dtbo is not None:
            raise PackError("--stock-compat writes no recovery_dtbo (stock layout)")
        profile = "E5"
    else:
        if profile not in cb.PROFILES:
            raise PackError(f"unknown bootargs profile {profile!r}")
        if cmdline:
            raise PackError("a header cmdline is allowed only with --stock-compat (boot-image.md §2)")
    try:
        osv = cb.encode_os_version(os_version, os_patch_level)
    except ValueError as e:
        raise PackError(str(e))
    if not kernel:
        raise PackError("kernel is empty")
    if not ramdisk:
        raise PackError("ramdisk is empty; ramdisk_size = 0 corrupts U-Boot's DTB bookkeeping (C5)")
    if recovery_dtbo is not None and recovery_dtbo not in cb.ALLOWED_RECOVERY_DTBO:
        raise PackError(
            "recovery_dtbo input is neither the zero-entry table nor the no-op overlay table "
            "of boot-image.md §4 (V-BI-05); build it with mkdtbo-empty.py"
        )
    try:
        if stock_compat:
            cb.fdt_parse(dtb)
            if len(dtb) != cb.fdt_header(dtb)["totalsize"]:
                raise cb.FdtError("DTB file length differs from its FDT totalsize")
            new_dtb = dtb
        else:
            new_dtb = cb.fdt_set_chosen_bootargs(dtb, cb.BOOTARGS[profile])
    except cb.FdtError as e:
        raise PackError(f"DTB: {e}")
    if len(new_dtb) > cb.DTB_MAX:
        raise PackError(f"DTB is {len(new_dtb)} B; limit {cb.DTB_MAX} B (C4)")

    rdtbo = recovery_dtbo or b""
    lay = cb.layout(len(kernel), len(ramdisk), 0, len(rdtbo), len(new_dtb))
    if lay["end"] > cb.BOOT_PARTITION_SIZE:
        raise PackError(
            f"image would be {lay['end']} B, {lay['end'] - cb.BOOT_PARTITION_SIZE} B over the "
            f"{cb.BOOT_PARTITION_SIZE} B boot partition (C1); refusing"
        )
    img, _lay = cb.assemble(kernel, ramdisk, rdtbo, new_dtb, osv, cmdline)
    rep, _h, _s = cb.validate(img, profile, dtb_checks=True, stock_compat=stock_compat)
    if not rep.ok:
        raise PackError("packed image fails validation:\n  " + "\n  ".join(rep.errors))
    return img, rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--kernel", required=True, help="Image.reloc (shim + payload), or the stock Image for E5")
    ap.add_argument("--ramdisk", required=True, help="compressed newc cpio (lz4 legacy for S/A, gzip for E5)")
    ap.add_argument("--dtb", required=True, help="raw FDT; /chosen/bootargs is replaced in the packed copy")
    ap.add_argument("--bootargs-profile", choices=cb.PROFILES, help="required unless --stock-compat")
    ap.add_argument("--recovery-dtbo", help="recovery_dtbo from mkdtbo-empty.py (required for S, A and E5)")
    ap.add_argument("--stock-compat", action="store_true",
                    help="V-PK-01: DTB unchanged, no recovery_dtbo, header cmdline from --cmdline-file")
    ap.add_argument("--cmdline-file", help="header cmdline (--stock-compat only)")
    ap.add_argument("--os-version", required=True, help="A.B.C, e.g. 15.0.0")
    ap.add_argument("--os-patch-level", required=True, help="YYYY-MM, e.g. 2099-12")
    ap.add_argument("-o", "--output", required=True, help="boot.img (exact length)")
    ap.add_argument("--part-out", help="boot.part.img (zero-padded to the boot partition size)")
    args = ap.parse_args(argv)
    if args.stock_compat == (args.bootargs_profile is not None):
        ap.error("give exactly one of --bootargs-profile and --stock-compat")
    if args.cmdline_file and not args.stock_compat:
        ap.error("--cmdline-file is allowed only with --stock-compat")

    part_size = cb.BOOT_PARTITION_SIZE
    inputs = [p for p in (args.kernel, args.ramdisk, args.dtb, args.recovery_dtbo, args.cmdline_file) if p]
    outputs = [args.output] + ([args.part_out] if args.part_out else [])
    try:
        cb.check_output_paths(outputs, inputs)
        kernel = cb.read_regular(args.kernel, "kernel", part_size)
        ramdisk = cb.read_regular(args.ramdisk, "ramdisk", part_size)
        dtb = cb.read_regular(args.dtb, "DTB", part_size)
        rdtbo = cb.read_regular(args.recovery_dtbo, "recovery_dtbo", 4096) if args.recovery_dtbo else None
        cmdline = parse_cmdline_file(cb.read_regular(args.cmdline_file, "cmdline", 4096)) if args.cmdline_file else b""
        img, rep = pack(kernel, ramdisk, dtb, args.bootargs_profile, rdtbo, args.os_version,
                        args.os_patch_level, stock_compat=args.stock_compat, cmdline=cmdline)
        files = [(args.output, img)]
        if args.part_out:
            part = img + bytes(part_size - len(img))
            check = cb.Report()
            cb.check_part(check, img, part)
            if not check.ok:
                raise PackError("; ".join(check.errors))
            files.append((args.part_out, part))  # published last
        written = cb.write_outputs(files, inputs)
    except (PackError, cb.OutputError, ValueError) as e:
        print(f"{PROG}: error: {e}", file=sys.stderr)
        if "after publishing" not in str(e):
            print(f"{PROG}: nothing written", file=sys.stderr)
        return 1

    cb.print_report(rep, PROG)
    for (path, data), (_p, digest) in zip(files, written):
        print(f"{PROG}: wrote {path} {len(data)} B sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
