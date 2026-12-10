#!/usr/bin/env python3
"""Fail-closed scans of the inputs the device makefiles install or hand to the policy build.

  check-inputs.py placeholders ROOT...
      Every ROOT (file or directory) must exist. Each regular file under it except *.md is searched
      for a generated placeholder `@GEN:<GATE>:<key>@` (sepolicy/README.md §5). Symlinks are followed:
      a dangling one is an error, a directory reached twice is scanned once. Prints each file that
      holds one with the first line number. sepolicy/sepolicy.mk (configuration) and Android.mk (before
      installation) run this over FYT_GEN_SCAN_ROOTS of fyt-options.mk: the device repository but its
      tools/, tests/ and other units, the selected unit, the whole kernel stage and every enabled
      component checkout but its tests/.
  check-inputs.py no-xcertplay DIR...
      SE-2 guard (sepolicy/xcertplay/README.md). DIR is every policy directory of the build. Each must
      exist and be a directory (a listed directory that cannot be read proves nothing). None may have
      `xcertplay` in its name or real path, in any letter case; no file in it may resolve (through a
      symlink) to an xcertplay path or name the CarPlay domain, seinfo, signer or package
      (`xcertplay_app`, `librehu_carplay`, `@LIBREHU_CARPLAY`, `org.librehu.carplay`, any case) outside
      a `#` comment.

Exit status: 0 clean, 1 found, 2 usage or read error (a scan that could not read its inputs proves
nothing). Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import os  # noqa: E402
import re  # noqa: E402

PLACEHOLDER_RE = re.compile(rb"@GEN:[A-Z0-9-]+:[^@\n]+@")
XCERTPLAY_RE = re.compile(rb"xcertplay_app|librehu_carplay|@LIBREHU_CARPLAY|org\.librehu\.carplay", re.I)
SKIP_SUFFIXES = (".md",)


class ReadError(Exception):
    pass


def files_under(root):
    """Every regular file under `root`, symlinks followed, each real directory visited once."""
    if not os.path.lexists(root):
        raise ReadError("%s: missing" % root)
    if not os.path.exists(root):
        raise ReadError("%s: dangling symlink" % root)
    if not os.path.isdir(root):
        yield root
        return
    def walk_error(error):
        raise ReadError("%s: %s" % (error.filename, error.strerror))

    seen = set()
    for current, dirs, names in os.walk(root, followlinks=True, onerror=walk_error):
        real = os.path.realpath(current)
        if real in seen:
            # Reached again through a symlink (or a loop): its files were scanned the first time.
            dirs[:] = []
            continue
        seen.add(real)
        dirs.sort()
        for name in sorted(names):
            full = os.path.join(current, name)
            if not os.path.exists(full):
                raise ReadError("%s: dangling symlink" % full)
            if not os.path.isfile(full):
                raise ReadError("%s: not a regular file" % full)
            yield full


def read(path):
    try:
        with open(path, "rb") as source:
            return source.read()
    except OSError as error:
        raise ReadError("%s: %s" % (path, error.strerror))


def cmd_placeholders(roots):
    found = []
    for root in roots:
        for path in files_under(root):
            if path.endswith(SKIP_SUFFIXES):
                continue
            data = read(path)
            match = PLACEHOLDER_RE.search(data)
            if match:
                found.append("%s:%d" % (path, data.count(b"\n", 0, match.start()) + 1))
    for entry in found:
        print(entry)
    return 1 if found else 0


def cmd_no_xcertplay(dirs):
    found = []
    for directory in dirs:
        if "xcertplay" in directory.lower():
            found.append("%s: policy directory named xcertplay" % directory)
            continue
        if not os.path.isdir(directory):
            raise ReadError("%s: listed policy directory is missing or not a directory" % directory)
        real = os.path.realpath(directory)
        if "xcertplay" in real.lower():
            found.append("%s: resolves to %s" % (directory, real))
            continue
        for path in files_under(directory):
            real = os.path.realpath(path)
            if "xcertplay" in real.lower():
                found.append("%s: resolves to %s" % (path, real))
                continue
            for number, line in enumerate(read(path).split(b"\n"), 1):
                if XCERTPLAY_RE.search(line.split(b"#", 1)[0]):
                    found.append("%s:%d: names the SE-2 CarPlay domain, seinfo, signer or package" % (path, number))
                    break
    for entry in found:
        print(entry)
    return 1 if found else 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    commands = {"placeholders": cmd_placeholders, "no-xcertplay": cmd_no_xcertplay}
    if len(argv) < 2 or argv[0] not in commands or any(arg.startswith("-") for arg in argv[1:]):
        print("usage: check-inputs.py {placeholders ROOT...|no-xcertplay DIR...}", file=sys.stderr)
        return 2
    try:
        return commands[argv[0]](argv[1:])
    except ReadError as error:
        print("ERROR:", error)
        return 2


if __name__ == "__main__":
    sys.exit(main())
