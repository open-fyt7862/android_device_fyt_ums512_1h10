#!/usr/bin/env python3
"""V-MD-01: validate the vendor kernel modules and their load lists.

Implements the V-MD-01 row of kernel-5.15/specs/build-and-validation.md §5 and the rules of
android-vendor.md §3 and tp2850-camera.md §4.1.

Inputs:
  --modules-dir DIR   the staged /vendor/lib/modules content: *.ko (any depth) and modules.dep
  --lists-dir DIR     where m0.list, m1.list, m2.list are (default: --modules-dir)
  --image FILE        the uncompressed arm64 `Image` the modules are for
  --order FILE        modules/module-order.yaml

Rules (V-MD-01):
  sig        no .ko carries `~Module signature appended~` (signing is disabled)
  elf        every .ko is an ELF64 little-endian AArch64 relocatable with a .modinfo section
  vermagic   every module's modinfo `vermagic` starts with the Image's release and occurs in
             the Image as a complete NUL-terminated string (not the tail of a longer one)
  modinfo    modinfo `name`, when present, is the file name; modinfo `depends`, when present,
             equals the module's modules.dep dependencies
  socko      no module path has a `socko`, `odmko` or `lib/modules/4.14` component
  tp2850     no module carries modinfo `tp2850_unverified_mipi` (or the string anywhere)
  dep        modules.dep is well formed, every entry exists and every .ko is in modules.dep
  lists      m0/m1/m2.list resolve with modules.dep, have no duplicates, and every dependency of
             a module is loaded before it
  m0         M0 is exactly `fyt_ioctrl`
  edges      `tp2850` follows `sprd_sensor`, `ums512-gpu-glue` precedes `panfrost`, and every
             module-order.yaml edge holds in the lists
  groups     each list holds exactly its module-order.yaml group: every required module is
             built and loaded, no forbidden (excluded) module is present
  generated  the lists equal tools/gen-modules-rc.py output for the same inputs

Exit status: 0 all rules pass, 1 a rule fails, 2 usage or I/O error.
Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import importlib.util  # noqa: E402
import mmap  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import struct  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
SIG_MARKER = b"~Module signature appended~"
UNVERIFIED = "tp2850_unverified_mipi"
EM_AARCH64 = 183
ET_REL = 1
ARM64_IMAGE_MAGIC = b"ARM\x64"
BAD_COMPONENTS = ("socko", "odmko")


def _load_gen():
    spec = importlib.util.spec_from_file_location("gen_modules_rc", os.path.join(HERE, "gen-modules-rc.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gen = _load_gen()
canon = gen.canon


class Report:
    def __init__(self):
        self.fails = []

    def fail(self, rule, msg):
        self.fails.append((rule, msg))


# ---------------------------------------------------------------------------
# ELF


def read_modinfo(data):
    """Return list of (key, value) from the .modinfo section of an ELF64 LE AArch64 ET_REL file."""
    if len(data) < 64 or data[:4] != b"\x7fELF":
        raise ValueError("not an ELF file")
    if data[4] != 2 or data[5] != 1:
        raise ValueError("not ELF64 little-endian")
    e_type, e_machine = struct.unpack_from("<HH", data, 16)
    if e_machine != EM_AARCH64:
        raise ValueError(f"e_machine {e_machine} is not AArch64")
    if e_type != ET_REL:
        raise ValueError(f"e_type {e_type} is not a relocatable object")
    e_shoff, = struct.unpack_from("<Q", data, 40)
    e_shentsize, e_shnum, e_shstrndx = struct.unpack_from("<HHH", data, 58)
    if e_shentsize != 64 or e_shnum == 0 or e_shstrndx >= e_shnum or e_shoff + e_shnum * 64 > len(data):
        raise ValueError("bad section header table")

    def sh(i):
        return struct.unpack_from("<IIQQQQIIQQ", data, e_shoff + i * 64)

    str_sh = sh(e_shstrndx)
    s_off, s_size = str_sh[4], str_sh[5]
    if s_off + s_size > len(data):
        raise ValueError("bad section name table")
    names = data[s_off:s_off + s_size]
    found = None
    for i in range(e_shnum):
        h = sh(i)
        end = names.find(b"\0", h[0])
        if end >= 0 and names[h[0]:end] == b".modinfo":
            if found is not None:
                raise ValueError("two .modinfo sections")
            found = h
    if found is None:
        raise ValueError("no .modinfo section")
    off, size = found[4], found[5]
    if off + size > len(data):
        raise ValueError(".modinfo outside the file")
    out = []
    for entry in data[off:off + size].split(b"\0"):
        if not entry:
            continue
        k, sep, v = entry.partition(b"=")
        if not sep:
            raise ValueError(f"malformed modinfo entry {entry[:40]!r}")
        out.append((k.decode("ascii", "replace"), v.decode("utf-8", "replace")))
    return out


def has_complete_string(buf, s):
    """True if s + NUL occurs in buf and is not the tail of a longer printable string."""
    nd = s + b"\0"
    i = buf.find(nd)
    while i >= 0:
        if i == 0 or not (0x20 <= buf[i - 1] < 0x7F):
            return True
        i = buf.find(nd, i + 1)
    return False


def image_release(data):
    if len(data) < 64 or data[0x38:0x3C] != ARM64_IMAGE_MAGIC:
        raise ValueError("not an uncompressed arm64 Image (no ARM\\x64 magic at 0x38)")
    rels = set(m.group(1) for m in re.finditer(rb"Linux version (\S+) \(", data))
    if len(rels) != 1:
        raise ValueError(f"expected one 'Linux version' banner release, found {len(rels)}")
    return rels.pop().decode("ascii", "replace")


# ---------------------------------------------------------------------------


def read_list(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    names = []
    for n, line in enumerate(text.splitlines(), 1):
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        if not gen.NAME_RE.match(s):
            raise ValueError(f"{os.path.basename(path)}:{n}: bad module name {s!r}")
        names.append(s)
    return names


def check(modules_dir, lists_dir, image_path, order_path):
    r = Report()
    with open(image_path, "rb") as f:
        if os.fstat(f.fileno()).st_size == 0:
            raise OSError(f"{image_path} is empty")
        image = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
    try:
        return _check(r, image, image_path, modules_dir, lists_dir, order_path)
    finally:
        image.close()


def _check(r, image, image_path, modules_dir, lists_dir, order_path):
    try:
        release = image_release(image)
    except ValueError as e:
        r.fail("vermagic", f"{image_path}: {e}")
        release = None

    try:
        order = gen.load_order(order_path)
    except gen.RuleError as e:
        r.fail("groups", str(e))
        return r
    forbidden = set(order["forbidden"])

    # Modules on disk.
    kos = {}
    modinfo = {}
    for root, dirs, files in os.walk(modules_dir):
        dirs.sort()
        for fn in sorted(files):
            p = os.path.join(root, fn)
            rel = os.path.relpath(p, modules_dir).replace(os.sep, "/")
            comps = rel.split("/")
            if any(c in BAD_COMPONENTS for c in comps) or "lib/modules/4.14" in rel:
                r.fail("socko", f"{rel}: module path from a stock 4.14 location")
            if not fn.endswith(".ko"):
                continue
            kos[rel] = p
    for rel, p in kos.items():
        with open(p, "rb") as f:
            data = f.read()
        name = canon(os.path.basename(rel)[:-3])
        if SIG_MARKER in data:
            r.fail("sig", f"{rel}: carries '{SIG_MARKER.decode()}' (module signing must be off)")
        if UNVERIFIED.encode() in data:
            r.fail("tp2850", f"{rel}: contains '{UNVERIFIED}' (bring-up build, never ship)")
        if name in forbidden:
            r.fail("groups", f"{rel}: forbidden module {name} is present")
        try:
            info = read_modinfo(data)
        except ValueError as e:
            r.fail("elf", f"{rel}: {e}")
            continue
        keys = [k for k, _ in info]
        modinfo[name] = info
        if UNVERIFIED in keys:
            r.fail("tp2850", f"{rel}: modinfo {UNVERIFIED} present")
        vms = [v for k, v in info if k == "vermagic"]
        if len(vms) != 1:
            r.fail("vermagic", f"{rel}: {len(vms)} vermagic entries")
        elif release is not None:
            vm = vms[0]
            if not vm.startswith(release + " "):
                r.fail("vermagic", f"{rel}: vermagic '{vm}' does not match Image release '{release}'")
            elif not has_complete_string(image, vm.encode()):
                r.fail("vermagic", f"{rel}: vermagic '{vm}' is not the Image's vermagic string")

    # modules.dep.
    dep_path = os.path.join(modules_dir, "modules.dep")
    try:
        mods = gen.parse_modules_dep(dep_path)
    except gen.RuleError as e:
        r.fail("dep", str(e))
        return r
    dep_paths = set()
    for c, (rel, _, _) in mods.items():
        dep_paths.add(rel)
        if rel not in kos:
            r.fail("dep", f"modules.dep entry {rel} has no file")
        if any(x in BAD_COMPONENTS for x in rel.split("/")):
            r.fail("socko", f"modules.dep entry {rel} is a stock 4.14 location")
    for rel in sorted(set(kos) - dep_paths):
        r.fail("dep", f"{rel} is not in modules.dep")
    for c, (rel, _, deps) in mods.items():
        info = modinfo.get(c)
        if info is None:
            continue
        names = [v for k, v in info if k == "name"]
        if names and (len(names) != 1 or canon(names[0]) != c):
            r.fail("modinfo", f"{rel}: modinfo name {names} is not the file name {c}")
        dep_vals = [v for k, v in info if k == "depends"]
        if dep_vals:
            got = set(canon(x) for x in ",".join(dep_vals).split(",") if x)
            if len(dep_vals) != 1 or got != set(deps):
                r.fail("modinfo", f"{rel}: modinfo depends {sorted(got)} != modules.dep {sorted(set(deps))}")
    for name in sorted(forbidden & set(mods)):
        r.fail("groups", f"forbidden module {name} is in modules.dep")

    # Lists.
    lists = {}
    for g in gen.GROUPS:
        p = os.path.join(lists_dir, f"{g}.list")
        try:
            lists[g] = read_list(p)
        except (OSError, ValueError) as e:
            r.fail("lists", f"{g}.list: {e}")
            lists[g] = None
    if any(v is None for v in lists.values()):
        return r

    position = {}
    seq = 0
    for g in gen.GROUPS:
        for n in lists[g]:
            c = canon(n)
            if c in position:
                r.fail("lists", f"{n} appears twice in the lists")
                continue
            if c not in mods:
                r.fail("lists", f"{g}.list: {n} does not resolve with modules.dep")
            position[c] = (seq, g)
            seq += 1
    for c, (seq_c, g) in position.items():
        if c not in mods:
            continue
        for d in mods[c][2]:
            if d not in position:
                r.fail("lists", f"{c} ({g}) depends on {d}, which no list loads")
            elif position[d][0] > seq_c:
                r.fail("lists", f"{c} ({g}) loads before its dependency {d} ({position[d][1]})")
    for name in sorted(forbidden & set(position)):
        r.fail("groups", f"forbidden module {name} is in {position[name][1]}.list")

    m0 = [canon(n) for n in lists["m0"]]
    if tuple(m0) != gen.M0_EXACT:
        r.fail("m0", f"m0.list must be exactly {', '.join(gen.M0_EXACT)}; got {', '.join(m0) or '(empty)'}")

    edges = list(gen.REQUIRED_EDGES) + [e for e in order["edges"] if e not in gen.REQUIRED_EDGES]
    for a, b in edges:
        if a not in position or b not in position:
            missing = [x for x in (a, b) if x not in position]
            r.fail("edges", f"edge {a} -> {b}: {', '.join(missing)} not in the lists")
        elif position[a][0] > position[b][0]:
            r.fail("edges", f"edge {a} -> {b} violated: {b} ({position[b][1]}) loads before {a} ({position[a][1]})")

    for g in gen.GROUPS:
        want = set(order["groups"][g])
        have = set(canon(n) for n in lists[g])
        for x in sorted(want - have):
            r.fail("groups", f"{g}: required module {x} is missing" + ("" if x in mods else " (not built)"))
        for x in sorted(have - want):
            r.fail("groups", f"{g}: module {x} does not belong to this group")
    for x in sorted(set(mods) - set(position)):
        r.fail("groups", f"built module {x} is in no list")

    try:
        expected = gen.generate(mods, order)
    except gen.RuleError as e:
        r.fail("generated", f"gen-modules-rc rules fail: {e}")
    else:
        for g in gen.GROUPS:
            if [canon(n) for n in expected[g]] != [canon(n) for n in lists[g]]:
                r.fail("generated", f"{g}.list differs from gen-modules-rc.py output")
    return r


def main(argv=None):
    ap = argparse.ArgumentParser(description="V-MD-01 vendor module validator")
    ap.add_argument("--modules-dir", required=True)
    ap.add_argument("--lists-dir")
    ap.add_argument("--image", required=True)
    ap.add_argument("--order", required=True)
    a = ap.parse_args(argv)
    if not os.path.isdir(a.modules_dir):
        print(f"error: not a directory: {a.modules_dir}", file=sys.stderr)
        return 2
    try:
        r = check(a.modules_dir, a.lists_dir or a.modules_dir, a.image, a.order)
    except OSError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for rule, msg in r.fails:
        print(f"FAIL V-MD-01 [{rule}]: {msg}")
    if r.fails:
        print(f"V-MD-01: {len(r.fails)} failure(s)")
        return 1
    print("V-MD-01: pass")
    return 0


if __name__ == "__main__":
    sys.exit(main())
