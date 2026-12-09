#!/usr/bin/env python3
"""Validate (and optionally unpack) an FYT UIS7862 boot.img against the 5.15 boot spec.

Implements V-BI-01..09 of kernel-5.15/specs/build-and-validation.md §5 and, with
--dtb-checks, V-BI-12 and V-BI-13 on the embedded DTB (boot-image.md §5.2).
--part checks boot.part.img (V-BI-06), --compare does the byte compare of V-PK-02,
--stock-compat validates a stock-format image (V-PK-01: header cmdline allowed, no
recovery_dtbo, /chosen not checked), --unpack DIR writes the sections into DIR
(created if missing; nothing is overwritten and no symlink is followed).

Exit status: 0 pass (warnings allowed), 1 validation failure, 2 usage or I/O error.
Python stdlib only; writes no bytecode. fyt-mkboot.py and mkdtbo-empty.py import this
file for the same checks and for the atomic output writer.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import hashlib  # noqa: E402
import importlib.util  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import secrets  # noqa: E402
import stat  # noqa: E402
import struct  # noqa: E402
import unicodedata  # noqa: E402

# ---------------------------------------------------------------------------
# Fixed values (boot-image.md §1, §2, §3, §9)

BOOT_MAGIC = b"ANDROID!"
PAGE_SIZE = 2048
HEADER_VERSION = 2
HEADER_SIZE = 1660
BOOT_PARTITION_SIZE = 36_700_160  # C1
KERNEL_ADDR = 0x00008000
RAMDISK_ADDR = 0x05400000
SECOND_ADDR = 0x00F00000
TAGS_ADDR = 0x00000100
DTB_ADDR = 0x01371000
DTB_MAX = 917_504  # C4 headroom
RAMDISK_BUDGET = 4_194_304  # §7, §9
RAMDISK_HARD = 32_505_856  # 0x87400000 - 0x85500000
UBOOT_LOAD = 0x80080000  # C3
DT_COPY = 0x85400000  # C4
SHIM_PAYLOAD_OFFSET = 0x1000
SHIM_TEXT_OFFSET = 0x80000
SHIM_FLAGS = 0xA
ARM64_MAGIC = b"ARM\x64"
FDT_MAGIC = 0xD00DFEED
DT_TABLE_MAGIC = 0xD7B7AB1E
GZIP_MAGIC = b"\x1f\x8b\x08"
LZ4_LEGACY_MAGIC = b"\x02\x21\x4c\x18"
BOOTARGS_MAX = 1024
CMDLINE_MAX = 511  # header cmdline field is 512 bytes, NUL-terminated

PROFILES = ("S", "E5", "A", "A-userdebug")

# ---------------------------------------------------------------------------
# Relocation shim, pinned to the assembled tools/boot/reloc.S (boot-image.md §3.1-§3.2).
# tests/host/test_boot_tools.py assembles reloc.S and asserts it equals these bytes.

SHIM_CODE0 = 0x14000010  # b code (+0x40)
SHIM_PAYLOAD_SIZE_OFFSET = 0x90
SHIM_CODE_WORDS = (
    0x10007E09,  # 0x40 adr  x9, payload
    0x5800026A,  # 0x44 ldr  x10, payload_size
    0xD140052B,  # 0x48 sub  x11, x9, #0x1000
    0xB24053F0,  # 0x4c mov  x16, #0x1fffff
    0x8B10016B,  # 0x50 add  x11, x11, x16
    0x926BA96B,  # 0x54 and  x11, x11, #~0x1fffff
    0xF9400530,  # 0x58 ldr  x16, [x9, #8]
    0x8B10016B,  # 0x5c add  x11, x11, x16
    0x8B0A012C,  # 0x60 add  x12, x9, x10
    0x8B0A016D,  # 0x64 add  x13, x11, x10
    0xA9FF3D8E,  # 0x68 ldp  x14, x15, [x12, #-16]!
    0xA9BF3DAE,  # 0x6c stp  x14, x15, [x13, #-16]!
    0xEB09019F,  # 0x70 cmp  x12, x9
    0x54FFFFA8,  # 0x74 b.hi 0x68
    0xD5033F9F,  # 0x78 dsb  sy
    0xD508751F,  # 0x7c ic   iallu
    0xD5033F9F,  # 0x80 dsb  sy
    0xD5033FDF,  # 0x84 isb
    0xD61F0160,  # 0x88 br   x11
    0xD503201F,  # 0x8c nop (.balign 8)
)
AARCH64_NOP = 0xD503201F


def shim_code_page(payload_size=0):
    """Bytes 0x40..0x1000 of Image.reloc for a payload of `payload_size` bytes."""
    page = struct.pack(f"<{len(SHIM_CODE_WORDS)}I", *SHIM_CODE_WORDS) + struct.pack("<Q", payload_size)
    fill = (SHIM_PAYLOAD_OFFSET - 0x40 - len(page)) // 4
    return page + struct.pack(f"<{fill}I", *([AARCH64_NOP] * fill))


def shim_header(image_size):
    return struct.pack(
        "<IIQQQQQQ4sI", SHIM_CODE0, 0, SHIM_TEXT_OFFSET, image_size, SHIM_FLAGS, 0, 0, 0, ARM64_MAGIC, 0
    )


def build_shim(payload):
    """Image.reloc (variant R) around `payload`: what mkshim.py produces from reloc.S."""
    payload = payload + bytes((-len(payload)) % 16)
    p_size = struct.unpack_from("<Q", payload, 0x10)[0] if len(payload) >= 0x18 else 0
    return shim_header(0x200000 + max(p_size, len(payload))) + shim_code_page(len(payload)) + payload


# ---------------------------------------------------------------------------
# /chosen/bootargs profile strings (boot-image.md §5.2), token lists in order

COMMON_TOKENS = (
    "earlycon ignore_loglevel printk.devkmsg=on panic=10 rdinit=/init kvm-arm.mode=none "
    "swiotlb=1 nokaslr fyt.panic_reason=recovery clk_ignore_unused pd_ignore_unused"
).split()
S_PANIC_TOKENS = (
    "softlockup_panic=1 panic_on_oops=1 sysctl.kernel.hung_task_panic=1 "
    "sysctl.kernel.hung_task_timeout_secs=60"
).split()
A_TOKENS = (
    "androidboot.hardware=ums512_1h10 androidboot.boot_devices=soc/soc:ap-apb/71400000.sdio "
    "androidboot.init_fatal_reboot_target=recovery firmware_class.path=/vendor/firmware,/vendor/etc"
).split()
E5_TOKENS = (
    "earlycon ignore_loglevel printk.devkmsg=on panic=0 rdinit=/init kvm-arm.mode=none swiotlb=1 "
    "nokaslr clk_ignore_unused pd_ignore_unused softlockup_panic=0 panic_on_oops=0 "
    "sysctl.kernel.hung_task_panic=0"
).split()

BOOTARGS = {
    "S": " ".join(COMMON_TOKENS + S_PANIC_TOKENS),
    "A": " ".join(COMMON_TOKENS + A_TOKENS),
    "A-userdebug": " ".join(COMMON_TOKENS + A_TOKENS + ["androidboot.selinux=permissive"]),
    "E5": " ".join(E5_TOKENS),
}

# Section ramdisk compression per profile (§7): S -> variant S5, E5 -> variant S4, A -> lz4.
RAMDISK_FORMAT = {"S": "lz4-legacy", "A": "lz4-legacy", "A-userdebug": "lz4-legacy", "E5": "gzip"}


def _load_mkdtbo():
    here = os.path.dirname(os.path.abspath(__file__))
    spec = importlib.util.spec_from_file_location("mkdtbo_empty", os.path.join(here, "mkdtbo-empty.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_MKDTBO = _load_mkdtbo()
ALLOWED_RECOVERY_DTBO = _MKDTBO.ALLOWED_RECOVERY_DTBO
ZERO_ENTRY_TABLE = _MKDTBO.ZERO_ENTRY_TABLE


def pg(n):
    return (n + PAGE_SIZE - 1) // PAGE_SIZE * PAGE_SIZE


class BootImageError(Exception):
    """Structural error: the file cannot be parsed as a header v2 image."""

    def __init__(self, vid, msg):
        super().__init__(f"{vid}: {msg}")
        self.vid, self.msg = vid, msg


class FdtError(Exception):
    """Malformed flattened device tree."""


class OutputError(Exception):
    """An output path is refused or an output could not be written."""


# ---------------------------------------------------------------------------
# Bounded reads and atomic writes


def read_regular(path, what, limit):
    """Read a regular file of at most `limit` bytes; never blocks on FIFOs or devices."""
    flags = os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        fd = os.open(path, flags)
    except OSError as e:
        raise OutputError(f"cannot read {what} {path}: {e.strerror}")
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OutputError(f"{what} {path} is not a regular file")
        data = f.read(limit + 1)
    if len(data) > limit:
        raise OutputError(f"{what} {path} is larger than {limit} B; refusing")
    return data


def _name_key(path):
    """(parent device, parent inode, normalized casefolded name): equal keys may be one file."""
    absolute = os.path.abspath(path)
    st = os.stat(os.path.dirname(absolute))
    name = unicodedata.normalize("NFC", os.path.basename(absolute)).casefold()
    return (st.st_dev, st.st_ino, name)


def check_output_paths(outputs, inputs=()):
    """Refuse outputs that could alias an input, another output, a symlink or a non-file.

    Checks the name (case- and Unicode-insensitive, same parent directory) and, for
    paths that exist, the inode, so case aliases, symlinks and hard links are caught.
    """
    keys = []
    for out in outputs:
        if not out:
            raise OutputError("an explicit output path is required")
        parent = os.path.dirname(os.path.abspath(out))
        if not os.path.isdir(parent):
            raise OutputError(f"output directory does not exist: {parent}")
        try:
            st = os.lstat(out)
        except FileNotFoundError:
            st = None
        if st is not None:
            if stat.S_ISLNK(st.st_mode):
                raise OutputError(f"refusing to write through a symlink: {out}")
            if not stat.S_ISREG(st.st_mode):
                raise OutputError(f"output path exists and is not a regular file: {out}")
        key = _name_key(out)
        for i in inputs:
            if not i:
                continue
            same = os.path.lexists(i) and _name_key(i) == key
            if not same and st is not None and os.path.exists(i):
                same = os.path.samefile(i, out)
            if same:
                raise OutputError(f"output path {out} is also an input ({i})")
        for prev_out, prev_key in keys:
            same = prev_key == key
            if not same and st is not None and os.path.exists(prev_out):
                same = os.path.samefile(prev_out, out)
            if same:
                raise OutputError(f"outputs {prev_out} and {out} name the same file")
        keys.append((out, key))


def write_outputs(outputs, inputs=()):
    """Write [(path, data), ...] atomically, publishing in list order (last = most critical).

    Each file is written to a new temp file in its own directory (O_EXCL, O_NOFOLLOW),
    fsynced, and renamed into place only after every temp file is complete. On any
    error every temp file is removed. Returns [(path, sha256_hex)].
    """
    check_output_paths([p for p, _ in outputs], inputs)
    temps = []
    published = []
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    try:
        for path, data in outputs:
            d = os.path.dirname(os.path.abspath(path))
            tmp = os.path.join(d, f".{os.path.basename(path)}.tmp-{secrets.token_hex(8)}")
            fd = os.open(tmp, flags, 0o644)
            temps.append(tmp)
            with os.fdopen(fd, "wb") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
        check_output_paths([p for p, _ in outputs], inputs)
        for (path, _data), tmp in zip(outputs, temps):
            os.replace(tmp, path)
            published.append(path)
        for d in {os.path.dirname(os.path.abspath(p)) for p, _ in outputs}:
            try:
                dfd = os.open(d, os.O_RDONLY)
                try:
                    os.fsync(dfd)
                finally:
                    os.close(dfd)
            except OSError:
                pass
    except OSError as e:
        for tmp in temps:
            try:
                os.unlink(tmp)
            except FileNotFoundError:
                pass
            except OSError:
                pass
        where = f" after publishing {', '.join(published)} (do not use them)" if published else "; nothing written"
        raise OutputError(f"writing {getattr(e, 'filename', None) or 'output'} failed: {e.strerror}{where}")
    # Verify what landed: distinct regular files with the exact bytes.
    result = []
    seen = {}
    for path, data in outputs:
        st = os.lstat(path)
        ident = (st.st_dev, st.st_ino)
        if not stat.S_ISREG(st.st_mode) or ident in seen:
            raise OutputError(f"{path} is not a separate regular file after writing (alias of {seen.get(ident)})")
        seen[ident] = path
        digest = hashlib.sha256(read_regular(path, "output", len(data))).hexdigest()
        if digest != hashlib.sha256(data).hexdigest():
            raise OutputError(f"{path} does not hold the written bytes after publishing")
        result.append((path, digest))
    return result


# ---------------------------------------------------------------------------
# Flattened device tree (read, and rewrite of /chosen/bootargs)

FDT_BEGIN_NODE, FDT_END_NODE, FDT_PROP, FDT_NOP, FDT_END = 1, 2, 3, 4, 9


def _align4(n):
    return (n + 3) & ~3


def fdt_header(blob):
    """Parse and bound-check an FDT header. Adds 'rsvmap_end' to the returned dict."""
    if len(blob) < 40:
        raise FdtError(f"DTB is {len(blob)} bytes, shorter than an FDT header")
    fields = struct.unpack_from(">10I", blob, 0)
    names = (
        "magic totalsize off_dt_struct off_dt_strings off_mem_rsvmap version "
        "last_comp_version boot_cpuid_phys size_dt_strings size_dt_struct"
    ).split()
    hdr = dict(zip(names, fields))
    if hdr["magic"] == DT_TABLE_MAGIC:
        raise FdtError("DTB is an Android DT table (d7b7ab1e), not a raw FDT (C4)")
    if hdr["magic"] != FDT_MAGIC:
        raise FdtError(f"DTB magic 0x{hdr['magic']:08x} is not d00dfeed")
    if hdr["version"] < 17 or hdr["last_comp_version"] > 17:
        raise FdtError(f"unsupported FDT version {hdr['version']} (last compatible {hdr['last_comp_version']})")
    total = hdr["totalsize"]
    if total > len(blob):
        raise FdtError(f"FDT totalsize {total} exceeds the {len(blob)} bytes available")
    if hdr["off_mem_rsvmap"] % 8:
        raise FdtError(f"memory reservation map offset {hdr['off_mem_rsvmap']} is not 8-byte aligned")
    if hdr["off_dt_struct"] % 4 or hdr["size_dt_struct"] % 4:
        raise FdtError("struct block offset or size is not 4-byte aligned")
    for off, size, what in (
        (hdr["off_dt_struct"], hdr["size_dt_struct"], "struct block"),
        (hdr["off_dt_strings"], hdr["size_dt_strings"], "strings block"),
    ):
        if off < 40 or off + size > total:
            raise FdtError(f"FDT {what} [{off}, {off + size}) lies outside [40, {total})")
    off = hdr["off_mem_rsvmap"]
    if off < 40:
        raise FdtError("memory reservation map overlaps the header")
    while True:
        if off + 16 > total:
            raise FdtError("FDT memory reservation map is not terminated inside totalsize")
        addr, size = struct.unpack_from(">QQ", blob, off)
        off += 16
        if addr == 0 and size == 0:
            break
    hdr["rsvmap_end"] = off
    regions = sorted(
        (
            (hdr["off_mem_rsvmap"], off, "reservation map"),
            (hdr["off_dt_struct"], hdr["off_dt_struct"] + hdr["size_dt_struct"], "struct block"),
            (hdr["off_dt_strings"], hdr["off_dt_strings"] + hdr["size_dt_strings"], "strings block"),
        )
    )
    for (a0, a1, an), (b0, b1, bn) in zip(regions, regions[1:]):
        if a1 > a0 and b1 > b0 and b0 < a1:
            raise FdtError(f"FDT {an} [{a0}, {a1}) overlaps {bn} [{b0}, {b1})")
    return hdr


def _fdt_string(strings, nameoff):
    if nameoff >= len(strings):
        raise FdtError(f"property name offset {nameoff} outside the strings block")
    end = strings.find(b"\0", nameoff)
    if end < 0:
        raise FdtError("unterminated string in the strings block")
    return strings[nameoff:end].decode("ascii", "replace")


def fdt_tokens(blob):
    """Yield (kind, path, name, value, start, end) for every struct token except NOP.

    Rejects: duplicate property names in one node, duplicate sibling node names, a
    property after a subnode, '/' in a node name, an unnamed non-root node, more than
    one root, and any byte after FDT_END inside the struct block.
    """
    hdr = fdt_header(blob)
    s0 = hdr["off_dt_struct"]
    s1 = s0 + hdr["size_dt_struct"]
    strings = blob[hdr["off_dt_strings"]:hdr["off_dt_strings"] + hdr["size_dt_strings"]]
    off = s0
    stack = []  # [name, prop names, child names, has_child]
    seen_root = False
    while True:
        if off + 4 > s1:
            raise FdtError("FDT struct block ends without FDT_END")
        start = off
        (tok,) = struct.unpack_from(">I", blob, off)
        off += 4
        if tok == FDT_BEGIN_NODE:
            end = blob.find(b"\0", off, s1)
            if end < 0:
                raise FdtError("unterminated node name")
            name = blob[off:end].decode("ascii", "replace")
            off = _align4(end + 1)
            if off > s1:
                raise FdtError("node name padding runs past the struct block")
            if not stack:
                if seen_root:
                    raise FdtError("more than one root node")
                if name:
                    raise FdtError(f"root node has a name {name!r}")
                seen_root = True
            else:
                if not name or "/" in name:
                    raise FdtError(f"invalid node name {name!r}")
                parent = stack[-1]
                if name in parent[2]:
                    raise FdtError(f"duplicate node {name!r} under {'/' + '/'.join(n[0] for n in stack[1:])}")
                parent[2].add(name)
                parent[3] = True
            stack.append([name, set(), set(), False])
            path = "/" + "/".join(n[0] for n in stack[1:])
            yield ("begin", path, name, None, start, off)
        elif tok == FDT_END_NODE:
            if not stack:
                raise FdtError("FDT_END_NODE without an open node")
            path = "/" + "/".join(n[0] for n in stack[1:])
            stack.pop()
            yield ("end", path, None, None, start, off)
        elif tok == FDT_PROP:
            if not stack:
                raise FdtError("property outside any node")
            if off + 8 > s1:
                raise FdtError("truncated property header")
            plen, nameoff = struct.unpack_from(">II", blob, off)
            off += 8
            if off + plen > s1:
                raise FdtError("property value runs past the struct block")
            value = blob[off:off + plen]
            off = _align4(off + plen)
            if off > s1:
                raise FdtError("property padding runs past the struct block")
            path = "/" + "/".join(n[0] for n in stack[1:])
            pname = _fdt_string(strings, nameoff)
            node = stack[-1]
            if node[3]:
                raise FdtError(f"property {pname!r} of {path} follows a subnode")
            if pname in node[1]:
                raise FdtError(f"duplicate property {pname!r} in {path}")
            node[1].add(pname)
            yield ("prop", path, pname, value, start, off)
        elif tok == FDT_NOP:
            continue
        elif tok == FDT_END:
            if stack:
                raise FdtError("FDT_END with unclosed nodes")
            if not seen_root:
                raise FdtError("FDT has no root node")
            if off != s1:
                raise FdtError(f"{s1 - off} bytes after FDT_END inside the struct block")
            return
        else:
            raise FdtError(f"unknown FDT token 0x{tok:08x} at offset {start}")


def fdt_parse(blob):
    """Return {node_path: {prop_name: value}} for a well-formed FDT."""
    nodes = {}
    for kind, path, name, value, _s, _e in fdt_tokens(blob):
        if kind == "begin":
            nodes[path] = {}
        elif kind == "prop":
            nodes[path][name] = value
    return nodes


def fdt_set_chosen_bootargs(blob, bootargs):
    """Return a copy of the FDT with /chosen/bootargs set to `bootargs`.

    Every other token (NOPs included), property, string and reserve entry is kept byte
    for byte (the `fdtput` step of build-and-validation.md §4.4). /chosen must exist (C9).
    """
    hdr = fdt_header(blob)
    total = hdr["totalsize"]
    if len(blob) != total:
        raise FdtError(f"DTB file is {len(blob)} bytes but FDT totalsize is {total}")
    strings = bytearray(blob[hdr["off_dt_strings"]:hdr["off_dt_strings"] + hdr["size_dt_strings"]])
    idx = -1
    pos = 0
    while True:  # an existing "bootargs" string that starts a name (offset 0 or after a NUL)
        pos = strings.find(b"bootargs\0", pos)
        if pos < 0 or pos == 0 or strings[pos - 1] == 0:
            idx = pos
            break
        pos += 1
    if idx < 0:
        idx = len(strings)
        strings += b"bootargs\0"
    value = bootargs.encode("ascii") + b"\0"
    prop = struct.pack(">III", FDT_PROP, len(value), idx) + value
    prop += bytes(_align4(len(prop)) - len(prop))

    out = bytearray()
    s0 = hdr["off_dt_struct"]
    cursor = s0
    have_chosen = False
    replaced = False
    first_child_of_chosen = None
    depth_in_chosen = 0
    for kind, path, name, _value, start, end in fdt_tokens(blob):
        if kind == "begin" and path == "/chosen":
            have_chosen = True
            depth_in_chosen = 1
            continue
        if depth_in_chosen:
            if kind == "begin":
                if depth_in_chosen == 1 and first_child_of_chosen is None:
                    first_child_of_chosen = start
                depth_in_chosen += 1
            elif kind == "end":
                depth_in_chosen -= 1
        if kind == "prop" and path == "/chosen" and name == "bootargs":
            out += blob[cursor:start] + prop
            cursor = end
            replaced = True
        elif kind == "end" and path == "/chosen" and depth_in_chosen == 0 and not replaced:
            # insert before /chosen's first subnode (properties precede subnodes), else before END_NODE
            at = first_child_of_chosen if first_child_of_chosen is not None else start
            out += blob[cursor:at] + prop
            cursor = at
            replaced = True
    if not have_chosen:
        raise FdtError("DTB has no /chosen node; U-Boot requires /chosen/bootargs (C9)")
    out += blob[cursor:s0 + hdr["size_dt_struct"]]
    struct_block = bytes(out)

    rsv = blob[hdr["off_mem_rsvmap"]:hdr["rsvmap_end"]]
    off_rsv = 40
    off_struct = off_rsv + len(rsv)
    off_strings = off_struct + len(struct_block)
    totalsize = off_strings + len(strings)
    new_hdr = struct.pack(
        ">10I",
        FDT_MAGIC,
        totalsize,
        off_struct,
        off_strings,
        off_rsv,
        hdr["version"],
        hdr["last_comp_version"],
        hdr["boot_cpuid_phys"],
        len(strings),
        len(struct_block),
    )
    result = new_hdr + rsv + struct_block + bytes(strings)
    fdt_parse(result)  # self-check
    return result


# ---------------------------------------------------------------------------
# Boot image header v2

HEADER_FMT = "<8s10I16s512s32s1024sIQIIQ"
assert struct.calcsize(HEADER_FMT) == HEADER_SIZE
HEADER_FIELDS = (
    "magic kernel_size kernel_addr ramdisk_size ramdisk_addr second_size second_addr "
    "tags_addr page_size header_version os_version name cmdline id extra_cmdline "
    "recovery_dtbo_size recovery_dtbo_offset header_size dtb_size dtb_addr"
).split()


def encode_os_version(version, patch_level):
    """mkbootimg encoding of os_version (A.B.C) and os_patch_level (YYYY-MM)."""
    try:
        parts = [int(x) for x in version.split(".")]
    except ValueError:
        raise ValueError(f"os version {version!r} is not A.B.C")
    if len(parts) != 3 or any(not 0 <= p < 128 for p in parts):
        raise ValueError(f"os version {version!r} must be A.B.C with each part 0..127")
    try:
        y, m = (int(x) for x in patch_level.split("-"))
    except ValueError:
        raise ValueError(f"os patch level {patch_level!r} is not YYYY-MM")
    if not (2000 <= y < 2128 and 1 <= m <= 12):
        raise ValueError(f"os patch level {patch_level!r} out of range (2000-01..2127-12)")
    a, b, c = parts
    return (((a << 14) | (b << 7) | c) << 11) | (((y - 2000) << 4) | m)


def decode_os_version(v):
    ver, lvl = v >> 11, v & 0x7FF
    return f"{ver >> 14}.{(ver >> 7) & 0x7F}.{ver & 0x7F}", f"{2000 + (lvl >> 4)}-{lvl & 0xF:02d}"


def compute_id(kernel, ramdisk, second, recovery_dtbo, dtb):
    """mkbootimg-style SHA-1 (v2): each section followed by its u32 LE size."""
    sha = hashlib.sha1()
    for part in (kernel, ramdisk, second, recovery_dtbo, dtb):
        sha.update(part)
        sha.update(struct.pack("<I", len(part)))
    return sha.digest() + bytes(12)


def layout(kernel_size, ramdisk_size, second_size, rdtbo_size, dtb_size):
    """AOSP v2 section offsets with 2048-byte pages."""
    k = PAGE_SIZE
    r = k + pg(kernel_size)
    s = r + pg(ramdisk_size)
    o = s + pg(second_size)
    d = o + pg(rdtbo_size)
    end = d + pg(dtb_size)
    return {"kernel": k, "ramdisk": r, "second": s, "recovery_dtbo": o, "dtb": d, "end": end}


def build_header(kernel, ramdisk, recovery_dtbo, dtb, os_version, cmdline=b""):
    if len(cmdline) > CMDLINE_MAX:
        raise ValueError(f"header cmdline is {len(cmdline)} bytes; at most {CMDLINE_MAX}")
    lay = layout(len(kernel), len(ramdisk), 0, len(recovery_dtbo), len(dtb))
    hdr = struct.pack(
        HEADER_FMT,
        BOOT_MAGIC,
        len(kernel),
        KERNEL_ADDR,
        len(ramdisk),
        RAMDISK_ADDR,
        0,
        SECOND_ADDR,
        TAGS_ADDR,
        PAGE_SIZE,
        HEADER_VERSION,
        os_version,
        bytes(16),
        cmdline.ljust(512, b"\0"),
        compute_id(kernel, ramdisk, b"", recovery_dtbo, dtb),
        bytes(1024),
        len(recovery_dtbo),
        lay["recovery_dtbo"] if recovery_dtbo else 0,
        HEADER_SIZE,
        len(dtb),
        DTB_ADDR,
    )
    return hdr, lay


def assemble(kernel, ramdisk, recovery_dtbo, dtb, os_version, cmdline=b""):
    """Return the exact-length boot.img bytes for these sections."""
    header, lay = build_header(kernel, ramdisk, recovery_dtbo, dtb, os_version, cmdline)
    img = bytearray(lay["end"])
    img[0:len(header)] = header
    for name, data in (("kernel", kernel), ("ramdisk", ramdisk), ("recovery_dtbo", recovery_dtbo), ("dtb", dtb)):
        img[lay[name]:lay[name] + len(data)] = data
    return bytes(img), lay


def parse_header(img):
    if len(img) < PAGE_SIZE:
        raise BootImageError("V-BI-01", f"file is {len(img)} bytes, shorter than one 2048-byte header page")
    if img[:8] != BOOT_MAGIC:
        raise BootImageError("V-BI-01", f"magic {img[:8]!r} is not ANDROID!")
    return dict(zip(HEADER_FIELDS, struct.unpack_from(HEADER_FMT, img, 0)))


def split_sections(img, h):
    """Return section bytes using the 2048-page v2 layout; raise if they run past the file."""
    if h["page_size"] != PAGE_SIZE:
        raise BootImageError("V-BI-01", f"page_size {h['page_size']} != 2048; offsets cannot be computed")
    if h["header_version"] != HEADER_VERSION:
        raise BootImageError("V-BI-01", f"header_version {h['header_version']} != 2 (U-Boot accepts v0-v2; spec fixes v2)")
    if h["second_size"] != 0:
        raise BootImageError("V-BI-01", f"second_size {h['second_size']} != 0 (C2: no second stage)")
    lay = layout(h["kernel_size"], h["ramdisk_size"], h["second_size"], h["recovery_dtbo_size"], h["dtb_size"])
    secs = {}
    for name, size in (
        ("kernel", h["kernel_size"]),
        ("ramdisk", h["ramdisk_size"]),
        ("second", h["second_size"]),
        ("recovery_dtbo", h["recovery_dtbo_size"]),
        ("dtb", h["dtb_size"]),
    ):
        off = lay[name]
        if off + size > len(img):
            raise BootImageError(
                "V-BI-02", f"{name} section [{off}, {off + size}) runs past the end of the {len(img)}-byte file"
            )
        secs[name] = img[off:off + size]
    return lay, secs


# ---------------------------------------------------------------------------
# Validation


class Report:
    def __init__(self):
        self.errors = []
        self.warnings = []
        self.info = []

    def err(self, vid, msg):
        self.errors.append(f"{vid}: {msg}")

    def warn(self, vid, msg):
        self.warnings.append(f"{vid}: {msg}")

    def note(self, msg):
        self.info.append(msg)

    @property
    def ok(self):
        return not self.errors


def _u64(b, off):
    return struct.unpack_from("<Q", b, off)[0]


def _check_kernel(rep, kernel, profile):
    """V-BI-04 and V-BI-07."""
    if len(kernel) < 64:
        rep.err("V-BI-04", f"kernel section is {len(kernel)} bytes, shorter than an arm64 Image header")
        return
    is_shim = (
        len(kernel) >= SHIM_PAYLOAD_OFFSET + 64
        and kernel[SHIM_PAYLOAD_OFFSET + 0x38:SHIM_PAYLOAD_OFFSET + 0x3C] == ARM64_MAGIC
    )
    if not is_shim:
        if profile != "E5":
            rep.err("V-BI-04", "kernel section is not the relocation shim (no arm64 Image payload at +0x1000)")
            return
        # E5: the stock 4.14 Image itself, loaded raw at 0x80080000.
        if kernel[0x38:0x3C] != ARM64_MAGIC:
            rep.err("V-BI-04", "kernel section is neither the shim nor an arm64 Image (no ARM\\x64 magic)")
            return
        text_offset, image_size = _u64(kernel, 0x08), _u64(kernel, 0x10)
        if text_offset != SHIM_TEXT_OFFSET:
            rep.err("V-BI-04", f"raw Image text_offset 0x{text_offset:x} != 0x80000; U-Boot enters at 0x80080000 (C3)")
        if image_size == 0:
            rep.err("V-BI-04", "raw Image image_size is 0")
        end = UBOOT_LOAD + max(image_size, len(kernel))
        if end > DT_COPY:
            rep.err("V-BI-07", f"raw Image ends at 0x{end:x}, above the DT copy at 0x{DT_COPY:x}")
        rep.note(f"kernel: raw arm64 Image, text_offset 0x{text_offset:x}, image_size {image_size}")
        return

    # Shim header (boot-image.md §3.1) and pinned code (§3.2)
    if struct.unpack_from("<I", kernel, 0)[0] != SHIM_CODE0:
        rep.err("V-BI-04", "shim code0 is not `b code` (0x14000010)")
    if struct.unpack_from("<I", kernel, 4)[0] != 0:
        rep.err("V-BI-04", "shim code1 is not 0")
    s_text, s_size, s_flags = _u64(kernel, 0x08), _u64(kernel, 0x10), _u64(kernel, 0x18)
    if s_text != SHIM_TEXT_OFFSET:
        rep.err("V-BI-04", f"shim text_offset 0x{s_text:x} != 0x80000")
    if s_flags != SHIM_FLAGS:
        rep.err("V-BI-04", f"shim flags 0x{s_flags:x} != 0xa")
    if kernel[0x20:0x38] != bytes(24) or kernel[0x3C:0x40] != bytes(4):
        rep.err("V-BI-04", "shim reserved header fields are not zero")
    if kernel[0x38:0x3C] != ARM64_MAGIC:
        rep.err("V-BI-04", "shim magic is not ARM\\x64")

    payload = kernel[SHIM_PAYLOAD_OFFSET:]
    p_len = len(payload)
    p_text, p_size = _u64(payload, 0x08), _u64(payload, 0x10)
    if p_len % 16:
        rep.err("V-BI-04", f"payload length {p_len} is not a multiple of 16")
    quad = _u64(kernel, SHIM_PAYLOAD_SIZE_OFFSET)
    if quad != p_len:
        rep.err("V-BI-04", f"payload_size at 0x{SHIM_PAYLOAD_SIZE_OFFSET:x} is {quad}, payload is {p_len} B")
    if kernel[0x40:SHIM_PAYLOAD_OFFSET] != shim_code_page(quad):
        rep.err("V-BI-04", "shim code page 0x40-0x1000 differs from the pinned tools/boot/reloc.S code")
    want_text = SHIM_TEXT_OFFSET if profile == "E5" else 0
    if p_text != want_text:
        rep.err(
            "V-BI-04",
            f"payload text_offset 0x{p_text:x} != 0x{want_text:x} expected for profile {profile}"
            + (" (5.15 Image, C11)" if profile != "E5" else " (stock 4.14 Image, E5s)"),
        )
    if p_size == 0:
        rep.err("V-BI-04", "payload image_size is 0")
    want_size = 0x200000 + max(p_size, p_len)
    if s_size != want_size:
        rep.err("V-BI-04", f"shim image_size {s_size} != 0x200000 + max(P.image_size, P.len) = {want_size}")

    dst = ((UBOOT_LOAD + 0x1FFFFF) & ~0x1FFFFF) + p_text
    if dst <= UBOOT_LOAD + SHIM_PAYLOAD_OFFSET:
        rep.err("V-BI-07", f"dst 0x{dst:x} would overwrite the shim")
    end = dst + max(p_size, p_len)
    if end > DT_COPY:
        rep.err(
            "V-BI-07",
            f"dst 0x{dst:x} + payload size {max(p_size, p_len)} = 0x{end:x} exceeds the DT copy at 0x{DT_COPY:x}",
        )
    rep.note(f"kernel: shim, payload {p_len} B, text_offset 0x{p_text:x}, image_size {p_size}, dst 0x{dst:x}")


def _check_ramdisk(rep, ramdisk, profile):
    """V-BI-09."""
    n = len(ramdisk)
    if n == 0:
        rep.err("V-BI-03", "ramdisk_size is 0 (C5)")
        return
    if n > RAMDISK_HARD:
        rep.err("V-BI-09", f"ramdisk {n} B exceeds the hard limit {RAMDISK_HARD} B (audio-mem at 0x87400000)")
    elif n > RAMDISK_BUDGET:
        msg = f"ramdisk {n} B exceeds the budget {RAMDISK_BUDGET} B"
        if profile in ("A", "A-userdebug"):
            rep.err("V-BI-09", msg + " (hard limit for profile A)")
        else:
            rep.warn("V-BI-09", msg)
    fmt = RAMDISK_FORMAT[profile]
    if fmt == "gzip":
        if ramdisk[:3] != GZIP_MAGIC:
            rep.err("V-BI-09", "profile E5 needs a gzip ramdisk (variant S4; stock 4.14 has no RD_LZ4)")
        elif ramdisk[4:8] != bytes(4):
            rep.warn("V-BI-09", "gzip header carries an mtime (not `gzip -n`); output is not deterministic")
    elif ramdisk[:4] != LZ4_LEGACY_MAGIC:
        rep.err("V-BI-09", f"profile {profile} needs an lz4 legacy-frame ramdisk (magic 02 21 4c 18)")


def check_bootargs(profile, bootargs):
    """V-BI-13 rule checks. Returns a list of error strings (empty when it passes)."""
    errs = []
    want = BOOTARGS[profile]
    toks = bootargs.split(" ")
    if len(bootargs) > BOOTARGS_MAX:
        errs.append(f"bootargs are {len(bootargs)} characters, over {BOOTARGS_MAX} (C12)")
    for t in toks:
        if t.startswith("console="):
            errs.append(f"forbidden token {t!r} (C8)")
        if t.startswith("loglevel="):
            errs.append(f"forbidden token {t!r} (U-Boot rewrites loglevel)")
        if t.startswith("androidboot.dtbo_idx"):
            errs.append(f"forbidden token {t!r}")
    if "earlycon=sprd_serial" in bootargs:
        errs.append("forbidden substring 'earlycon=sprd_serial' (C8)")
    panics = [t for t in toks if t.startswith("panic=")]
    if profile == "E5":
        if panics != ["panic=0"]:
            errs.append(f"E5 panic policy: need exactly 'panic=0', found {panics or 'none'}")
        if any(t.startswith("fyt.panic_reason") for t in toks):
            errs.append("E5 panic policy: 'fyt.panic_reason' must be absent (stock kernel lacks patch 0002)")
        for t in S_PANIC_TOKENS:
            if t in toks:
                errs.append(f"E5 panic policy: profile S panic token {t!r} must be absent")
        if any(t.startswith("sysctl.kernel.hung_task_timeout_secs") for t in toks):
            errs.append("E5 panic policy: 'sysctl.kernel.hung_task_timeout_secs' must be absent")
        for t in ("softlockup_panic=0", "panic_on_oops=0", "sysctl.kernel.hung_task_panic=0"):
            if t not in toks:
                errs.append(f"E5 panic policy: {t!r} is required")
        for t in ("clk_ignore_unused", "pd_ignore_unused", "nokaslr"):
            if t not in toks:
                errs.append(f"E5: {t!r} is required")
    else:
        if panics != ["panic=10"]:
            errs.append(f"profile {profile}: need exactly 'panic=10', found {panics or 'none'}")
        for t in ("fyt.panic_reason=recovery", "nokaslr", "clk_ignore_unused", "pd_ignore_unused"):
            if t not in toks:
                errs.append(f"profile {profile}: {t!r} is required")
        if profile == "S":
            for t in S_PANIC_TOKENS:
                if t not in toks:
                    errs.append(f"profile S: panic token {t!r} is required")
        else:
            if "androidboot.init_fatal_reboot_target=recovery" not in toks:
                errs.append(f"profile {profile}: 'androidboot.init_fatal_reboot_target=recovery' is required")
            for t in S_PANIC_TOKENS:
                if t in toks:
                    errs.append(f"profile {profile}: profile S token {t!r} must be absent")
            if profile == "A" and any(t.startswith("androidboot.selinux=") for t in toks):
                errs.append("profile A (user): 'androidboot.selinux=' must be absent (SS-F26)")
    if bootargs != want:
        diff = next((i for i, (a, b) in enumerate(zip(toks, want.split(" "))) if a != b), None)
        where = f"first difference at token {diff}" if diff is not None else "token count differs"
        errs.append(f"bootargs differ from the profile {profile} string of boot-image.md §5.2 ({where})")
    return errs


def _check_dtb(rep, dtb, h, profile, dtb_checks, stock_compat):
    """V-BI-08, and with dtb_checks V-BI-12/V-BI-13."""
    if h["dtb_size"] == 0 or h["dtb_addr"] == 0:
        rep.err("V-BI-03", "dtb_size and dtb_addr must both be non-zero (C4)")
        return
    try:
        fh = fdt_header(dtb)
    except FdtError as e:
        rep.err("V-BI-08", str(e))
        return
    if fh["totalsize"] != h["dtb_size"]:
        rep.err("V-BI-08", f"FDT totalsize {fh['totalsize']} != header dtb_size {h['dtb_size']}")
    if fh["totalsize"] > DTB_MAX:
        rep.err("V-BI-08", f"FDT totalsize {fh['totalsize']} exceeds {DTB_MAX} (C4)")
    try:
        nodes = fdt_parse(dtb)
    except FdtError as e:
        rep.err("V-BI-08", f"malformed FDT: {e}")
        return
    if not dtb_checks:
        return
    # V-BI-12: kaslr-seed is refused for every profile and mode. __symbols__ is refused
    # for 5.15 DTBs only: E5 uses the stock DTB, which carries it (boot-image.md §10).
    if "kaslr-seed" in nodes.get("/chosen", {}):
        rep.err("V-BI-12", "/chosen/kaslr-seed is present")
    if "/__symbols__" in nodes:
        if profile == "E5":
            rep.note("dtb: /__symbols__ present (stock DTB, allowed for E5)")
        else:
            rep.err("V-BI-12", "/__symbols__ is present (DTB built with -@)")
    if stock_compat:
        rep.note("dtb: /chosen not checked (--stock-compat)")
        return
    chosen = nodes.get("/chosen")
    if chosen is None or "bootargs" not in chosen:
        rep.err("V-BI-13", "/chosen/bootargs is missing (C9)")
        return
    raw = chosen["bootargs"]
    if not raw.endswith(b"\0") or b"\0" in raw[:-1]:
        rep.err("V-BI-13", "/chosen/bootargs is not a single NUL-terminated string")
        return
    try:
        bootargs = raw[:-1].decode("ascii")
    except UnicodeDecodeError:
        rep.err("V-BI-13", "/chosen/bootargs is not ASCII")
        return
    for e in check_bootargs(profile, bootargs):
        rep.err("V-BI-13", e)


def _check_cmdline_field(rep, field):
    """--stock-compat: header cmdline must be one NUL-terminated printable ASCII string."""
    end = field.find(b"\0")
    if end < 0:
        rep.err("V-BI-01", "header cmdline is not NUL-terminated")
        return
    if field[end:].count(0) != len(field) - end:
        rep.err("V-BI-01", "header cmdline has bytes after its terminating NUL")
    if any(not 0x20 <= c < 0x7F for c in field[:end]):
        rep.err("V-BI-01", "header cmdline is not printable ASCII")


def validate(img, profile, dtb_checks=False, stock_compat=False):
    """Run every boot.img check. Returns (Report, header, sections); header/sections may be None.

    stock_compat (V-PK-01, profile E5 only): the header cmdline may be set, the image must
    carry no recovery_dtbo, and /chosen is not compared with a profile string.
    """
    if profile not in PROFILES:
        raise ValueError(f"unknown profile {profile!r}; choose one of {', '.join(PROFILES)}")
    if stock_compat and profile != "E5":
        raise ValueError("stock-compat validation uses the E5 kernel and ramdisk rules (profile E5)")
    rep = Report()
    try:
        h = parse_header(img)
        lay, secs = split_sections(img, h)
    except BootImageError as e:
        rep.err(e.vid, e.msg)
        return rep, None, None

    # V-BI-01
    if h["header_size"] != HEADER_SIZE:
        rep.err("V-BI-01", f"header_size {h['header_size']} != {HEADER_SIZE}")
    if h["name"] != bytes(16) or h["extra_cmdline"] != bytes(1024):
        rep.err("V-BI-01", "header name and extra_cmdline must be empty (boot-image.md §2)")
    if stock_compat:
        _check_cmdline_field(rep, h["cmdline"])
    elif h["cmdline"] != bytes(512):
        rep.err("V-BI-01", "header cmdline must be empty (boot-image.md §2)")
    if img[HEADER_SIZE:PAGE_SIZE] != bytes(PAGE_SIZE - HEADER_SIZE):
        rep.err("V-BI-02", "header page padding is not zero")
    # V-BI-03
    for field, want in (
        ("kernel_addr", KERNEL_ADDR),
        ("ramdisk_addr", RAMDISK_ADDR),
        ("second_addr", SECOND_ADDR),
        ("tags_addr", TAGS_ADDR),
        ("dtb_addr", DTB_ADDR),
    ):
        if h[field] != want:
            rep.err("V-BI-03", f"{field} 0x{h[field]:08x} != stock 0x{want:08x}")
    if h["kernel_size"] == 0:
        rep.err("V-BI-03", "kernel_size is 0")
    # V-BI-02: layout, padding, recovery_dtbo offset, exact length
    rd_size = h["recovery_dtbo_size"]
    if rd_size and h["recovery_dtbo_offset"] != lay["recovery_dtbo"]:
        rep.err(
            "V-BI-02",
            f"recovery_dtbo_offset {h['recovery_dtbo_offset']} != section offset {lay['recovery_dtbo']}",
        )
    if not rd_size and h["recovery_dtbo_offset"] != 0:
        rep.err("V-BI-02", "recovery_dtbo_offset is non-zero while recovery_dtbo_size is 0")
    for name, size in (
        ("kernel", h["kernel_size"]),
        ("ramdisk", h["ramdisk_size"]),
        ("recovery_dtbo", rd_size),
        ("dtb", h["dtb_size"]),
    ):
        start = lay[name] + size
        pad = img[start:lay[name] + pg(size)]
        if pad.count(0) != len(pad):
            rep.err("V-BI-02", f"{name} section padding is not zero")
    if len(img) != lay["end"]:
        rep.err("V-BI-02", f"file length {len(img)} != expected {lay['end']} from the header sizes")
    # V-BI-06
    if len(img) > BOOT_PARTITION_SIZE:
        rep.err("V-BI-06", f"image {len(img)} B exceeds the boot partition {BOOT_PARTITION_SIZE} B (C1)")
    # id
    want_id = compute_id(secs["kernel"], secs["ramdisk"], secs["second"], secs["recovery_dtbo"], secs["dtb"])
    if h["id"] != want_id:
        rep.err("V-BI-02", "header id is not the mkbootimg SHA-1 of the sections")
    # V-BI-04/07
    if h["kernel_size"]:
        _check_kernel(rep, secs["kernel"], profile)
    # V-BI-09
    _check_ramdisk(rep, secs["ramdisk"], profile)
    # V-BI-05
    if stock_compat:
        if rd_size:
            rep.err("V-BI-05", "stock-compat image must carry no recovery_dtbo (stock layout)")
        else:
            rep.note("recovery_dtbo: none (--stock-compat; U-Boot merges the stock dtbo partition)")
    elif rd_size == 0:
        rep.err(
            "V-BI-05",
            "image carries no recovery_dtbo, so U-Boot merges the stock dtbo partition (C6)"
            + ("; gate E5 is defined with the zero-entry table (§10)" if profile == "E5"
               else "; the stock DTBO must never be merged into a 5.15 DTB (C7)"),
        )
    elif profile == "E5" and secs["recovery_dtbo"] != ZERO_ENTRY_TABLE:
        rep.err("V-BI-05", "profile E5 requires exactly the zero-entry recovery_dtbo table (boot-image.md §10)")
    elif secs["recovery_dtbo"] not in ALLOWED_RECOVERY_DTBO:
        rep.err("V-BI-05", "recovery_dtbo is neither the zero-entry table nor the no-op overlay table (§4)")
    elif secs["recovery_dtbo"] != ZERO_ENTRY_TABLE:
        rep.note("recovery_dtbo: one-entry no-op overlay fallback")
    # V-BI-08/12/13
    _check_dtb(rep, secs["dtb"], h, profile, dtb_checks, stock_compat)

    ver, lvl = decode_os_version(h["os_version"])
    rep.note(f"os_version {ver}, patch level {lvl}")
    rep.note(
        "layout: " + ", ".join(f"{k}@{lay[k]}" for k in ("kernel", "ramdisk", "recovery_dtbo", "dtb")) + f", end {lay['end']}"
    )
    return rep, h, secs


def check_part(rep, img, part):
    """V-BI-06 on boot.part.img."""
    if len(part) != BOOT_PARTITION_SIZE:
        rep.err("V-BI-06", f"boot.part.img is {len(part)} B, not {BOOT_PARTITION_SIZE} B")
    if part[:len(img)] != img:
        rep.err("V-BI-06", "boot.part.img does not start with boot.img")
    tail = part[len(img):]
    if tail.count(0) != len(tail):
        rep.err("V-BI-06", "boot.part.img tail after boot.img is not zero")


def unpack(secs, h, directory):
    """Write the sections and a header summary into `directory`.

    The directory may exist (it must be a real directory, not a symlink) or is created.
    No file is overwritten; files are created with O_EXCL | O_NOFOLLOW.
    """
    if os.path.islink(directory):
        raise OutputError(f"refusing to unpack into a symlink: {directory}")
    if os.path.lexists(directory) and not os.path.isdir(directory):
        raise OutputError(f"unpack target exists and is not a directory: {directory}")
    if not os.path.isdir(directory):
        parent = os.path.dirname(os.path.abspath(directory))
        if not os.path.isdir(parent):
            raise OutputError(f"parent of unpack directory does not exist: {parent}")
        os.mkdir(directory, 0o755)
    files = {"kernel": secs["kernel"], "ramdisk": secs["ramdisk"], "dtb": secs["dtb"]}
    if secs["recovery_dtbo"]:
        files["recovery_dtbo"] = secs["recovery_dtbo"]
    summary = {
        k: (v.hex() if k == "id" else v)
        for k, v in h.items()
        if k not in ("magic", "name", "cmdline", "extra_cmdline")
    }
    summary["cmdline"] = h["cmdline"].split(b"\0", 1)[0].decode("ascii", "replace")
    summary["os_version_decoded"], summary["os_patch_level_decoded"] = decode_os_version(h["os_version"])
    summary["sha256"] = {k: hashlib.sha256(v).hexdigest() for k, v in files.items()}
    blobs = dict(files)
    blobs["header.json"] = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    if "cmdline" not in blobs and summary["cmdline"]:
        blobs["cmdline"] = summary["cmdline"].encode()
    for n in blobs:
        if os.path.lexists(os.path.join(directory, n)):
            raise OutputError(f"refusing to overwrite {os.path.join(directory, n)}")
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_CLOEXEC", 0)
    for n, data in blobs.items():
        fd = os.open(os.path.join(directory, n), flags, 0o644)
        with os.fdopen(fd, "wb") as f:
            f.write(data)
    return list(blobs)


def print_report(rep, prog, out=sys.stdout):
    for line in rep.info:
        print(f"{prog}: {line}", file=out)
    for line in rep.warnings:
        print(f"{prog}: WARN {line}", file=out)
    for line in rep.errors:
        print(f"{prog}: FAIL {line}", file=out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("image", help="boot.img to validate")
    ap.add_argument("--profile", choices=PROFILES, help="bootargs profile the image was built for")
    ap.add_argument("--stock-compat", action="store_true",
                    help="stock-format image (V-PK-01): implies profile E5 kernel/ramdisk rules")
    ap.add_argument("--dtb-checks", action="store_true", help="also run V-BI-12 and V-BI-13 on the embedded DTB")
    ap.add_argument("--part", help="boot.part.img to check against the image (V-BI-06)")
    ap.add_argument("--compare", help="another boot.img that must be byte-identical (V-PK-02)")
    ap.add_argument("--unpack", metavar="DIR", help="write the sections into DIR (no file is overwritten)")
    args = ap.parse_args(argv)
    prog = "check-bootimg"
    if args.stock_compat:
        if args.profile not in (None, "E5"):
            ap.error("--stock-compat uses profile E5 rules; do not combine it with another --profile")
        args.profile = "E5"
    elif args.profile is None:
        ap.error("--profile is required unless --stock-compat is given")
    limit = BOOT_PARTITION_SIZE * 2
    try:
        img = read_regular(args.image, "image", limit)
        rep, h, secs = validate(img, args.profile, args.dtb_checks, args.stock_compat)
        if args.part:
            check_part(rep, img, read_regular(args.part, "part image", limit))
        if args.compare:
            other = read_regular(args.compare, "compare image", limit)
            if other != img:
                diff = next((i for i, (a, b) in enumerate(zip(img, other)) if a != b), min(len(img), len(other)))
                rep.err("V-PK-02", f"{args.compare} differs from {args.image} at byte {diff}")
        if args.unpack:
            if secs is None:
                rep.err("unpack", "image could not be parsed; nothing unpacked")
            else:
                names = unpack(secs, h, args.unpack)
                rep.note(f"unpacked {', '.join(names)} into {args.unpack}")
    except (OSError, OutputError, ValueError) as e:
        print(f"{prog}: error: {e}", file=sys.stderr)
        return 2
    print_report(rep, prog)
    mode = "stock-compat" if args.stock_compat else f"profile {args.profile}"
    print(f"{prog}: {'PASS' if rep.ok else 'FAIL'} {args.image} ({mode})")
    return 0 if rep.ok else 1


if __name__ == "__main__":
    sys.exit(main())
