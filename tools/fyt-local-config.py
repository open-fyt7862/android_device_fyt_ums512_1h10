#!/usr/bin/env python3
"""Read the git-ignored fyt-config.local.mk of a developer build and print its unit.

  fyt-local-config.py FILE

fyt-unit.mk never includes the file; it runs this parser instead, so the file cannot set, override,
include or evaluate anything. FILE must be a regular file of at most 4096 bytes of UTF-8 text whose
lines are blank, full-line `#` comments, or exactly one

  FYT_UNIT := <unit>

with <unit> a unit folder name ([a-z0-9-], as in units/). Any other line, a second assignment, a
line continuation, a `$` or a tab-indented line is refused. On success the unit is printed on stdout.

Exit status: 0 success, 1 refused, 2 usage error. Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import errno  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import stat  # noqa: E402

MAX_BYTES = 4096
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
ASSIGN_RE = re.compile(r"FYT_UNIT[ ]*:=[ ]*(\S+)")
FLAGS = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | getattr(os, "O_CLOEXEC", 0)


class Refused(Exception):
    pass


def read(path):
    try:
        fd = os.open(path, FLAGS)
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.EMLINK):
            raise Refused("must be a regular file, not a symlink")
        raise Refused(error.strerror)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise Refused("must be a regular file")
        data = os.read(fd, MAX_BYTES + 1)
    finally:
        os.close(fd)
    if len(data) > MAX_BYTES:
        raise Refused("larger than %d bytes" % MAX_BYTES)
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Refused("not UTF-8")


def parse(text):
    if "\r" in text or "\0" in text:
        raise Refused("carriage return or NUL byte")
    units = []
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip(" ")
        if not stripped:
            continue
        if line.startswith("\t") or "\t" in line:
            raise Refused("line %d: tab character" % number)
        if stripped.startswith("#"):
            if stripped.endswith("\\"):
                raise Refused("line %d: a comment may not continue onto the next line" % number)
            continue
        if "$" in stripped or "\\" in stripped:
            raise Refused("line %d: `$` and `\\` are not allowed" % number)
        match = ASSIGN_RE.fullmatch(stripped)
        if not match:
            raise Refused("line %d: only `FYT_UNIT := <unit>` is allowed, got %r" % (number, stripped))
        if not UNIT_RE.fullmatch(match.group(1)):
            raise Refused("line %d: invalid unit name %r" % (number, match.group(1)))
        units.append(match.group(1))
    if len(units) != 1:
        raise Refused("needs exactly one `FYT_UNIT := <unit>` line, found %d" % len(units))
    return units[0]


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print("usage: fyt-local-config.py FILE", file=sys.stderr)
        return 2
    try:
        unit = parse(read(argv[0]))
    except Refused as refused:
        print("%s: %s" % (argv[0], refused), file=sys.stderr)
        return 1
    print(unit)
    return 0


if __name__ == "__main__":
    sys.exit(main())
