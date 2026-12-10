#!/usr/bin/env python3
"""Check that every stock file the device installs is hashed by the vendor verifier.

  check-stock-files.py --contract FILE --manifest FILE --unit UNIT --stock-build VALUE
                       [--bluetooth-path-a] -- PATH...

PATH are the FYT_STOCK_FILES entries (paths below /vendor, from fyt-stock-files.mk). FILE are the vendor
repository's verifier-contract.json and units/UNIT/private-inputs.json. The check passes only when

  - the contract is exactly the interface this device tree calls (fyt-options.mk):
        verify-files.py --unit <unit> [--bluetooth-path-a] --stock-build <value>
    with manifest schemaVersion 1, the UNSET marker and a requiredWhen table of booleans;
  - the manifest is well formed under that contract and names UNIT and VALUE;
  - every PATH, as vendor/PATH, is a manifest record whose requiredWhen the contract requires on the
    selected Bluetooth path. Such a record is hashed (or refused as UNSET) by verify-files.py, so no
    installed byte escapes verification. PATH must be unique and plain.

BoardConfig.mk runs this at configuration time and Android.mk again before the files are installed.
tools/release-manifest.py uses the same functions on files read by `git show` of the release commits.

Exit status: 0 success, 1 check failure, 2 usage error. Python stdlib only; writes no bytecode.
"""

import sys

sys.dont_write_bytecode = True

import argparse  # noqa: E402
import json  # noqa: E402
import re  # noqa: E402

CONTRACT_KEYS = {"schemaVersion", "verifier", "arguments", "manifest", "manifestSchemaVersion",
                 "privateRoot", "unset", "requiredWhen"}
# The device side of the interface (fyt-options.mk FYT_VENDOR_VERIFY_ARGS, Android.mk).
EXPECTED_CONTRACT = {
    "schemaVersion": 1,
    "verifier": "verify-files.py",
    "arguments": ["--unit", "<unit>", "[--bluetooth-path-a]", "--stock-build", "<value>"],
    "manifest": "units/<unit>/private-inputs.json",
    "manifestSchemaVersion": 1,
    "privateRoot": "units/<unit>/proprietary",
    "unset": "UNSET",
}
PATH_KEYS = ("bluetoothPathA", "bluetoothPathB")
MANIFEST_KEYS = {"schemaVersion", "unit", "stockBuild", "files"}
RECORD_KEYS = {"requiredWhen", "sha256"}
SHA256_RE = re.compile(r"[0-9a-f]{64}")
SEGMENT_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")
UNIT_RE = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
STOCK_LISTS = ("FYT_STOCK_FILES_ALWAYS", "FYT_STOCK_FILES_BLUETOOTH_PATH_A")


class Failure(Exception):
    pass


def _no_duplicates(what):
    def hook(pairs):
        out = {}
        for key, value in pairs:
            if key in out:
                raise Failure("%s: duplicate JSON key %r" % (what, key))
            out[key] = value
        return out
    return hook


def _constant(name):
    raise Failure("non-standard JSON constant %s" % name)


def load_json(text, what):
    try:
        return json.loads(text, object_pairs_hook=_no_duplicates(what), parse_constant=_constant)
    except ValueError as error:
        raise Failure("%s: invalid JSON: %s" % (what, error))


def parse_contract(text, what="verifier-contract.json"):
    """Return {requiredWhen: (required on path A, required on path B)} or raise Failure."""
    contract = load_json(text, what)
    if not isinstance(contract, dict) or set(contract) != CONTRACT_KEYS:
        raise Failure("%s: keys must be exactly %s" % (what, sorted(CONTRACT_KEYS)))
    for key, want in EXPECTED_CONTRACT.items():
        if contract[key] != want or type(contract[key]) is not type(want):
            raise Failure("%s: %s is %r; this device tree calls the verifier as %r"
                          % (what, key, contract[key], want))
    table = contract["requiredWhen"]
    if not isinstance(table, dict) or not table:
        raise Failure("%s: requiredWhen must be a non-empty object" % what)
    out = {}
    for name, paths in table.items():
        if not isinstance(name, str) or not re.fullmatch(r"[a-z][a-z0-9-]*", name):
            raise Failure("%s: bad requiredWhen name %r" % (what, name))
        if not isinstance(paths, dict) or set(paths) != set(PATH_KEYS) or \
                any(type(paths[key]) is not bool for key in PATH_KEYS):
            raise Failure("%s: requiredWhen %s must be exactly {bluetoothPathA, bluetoothPathB} booleans"
                          % (what, name))
        out[name] = (paths["bluetoothPathA"], paths["bluetoothPathB"])
    return out


def parse_manifest(text, unit, stock_build, required_when, what="private-inputs.json"):
    manifest = load_json(text, what)
    if not isinstance(manifest, dict) or set(manifest) != MANIFEST_KEYS:
        raise Failure("%s: keys must be exactly %s" % (what, sorted(MANIFEST_KEYS)))
    if type(manifest["schemaVersion"]) is not int or \
            manifest["schemaVersion"] != EXPECTED_CONTRACT["manifestSchemaVersion"]:
        raise Failure("%s: schemaVersion must be %d" % (what, EXPECTED_CONTRACT["manifestSchemaVersion"]))
    if manifest["unit"] != unit:
        raise Failure("%s: unit %r, device selects %r" % (what, manifest["unit"], unit))
    if manifest["stockBuild"] != stock_build:
        raise Failure("%s: stockBuild %r, device unit records FYT_UNIT_STOCK_BUILD %r"
                      % (what, manifest["stockBuild"], stock_build))
    files = manifest["files"]
    if not isinstance(files, dict) or not files:
        raise Failure("%s: files must be a non-empty object" % what)
    for relative, record in files.items():
        if not isinstance(record, dict) or set(record) != RECORD_KEYS:
            raise Failure("%s: %s: record keys must be exactly %s" % (what, relative, sorted(RECORD_KEYS)))
        if record["requiredWhen"] not in required_when:
            raise Failure("%s: %s: requiredWhen %r is not in the verifier contract"
                          % (what, relative, record["requiredWhen"]))
        digest = record["sha256"]
        if not isinstance(digest, str) or not (digest == EXPECTED_CONTRACT["unset"] or SHA256_RE.fullmatch(digest)):
            raise Failure("%s: %s: sha256 must be UNSET or 64 lowercase hex digits" % (what, relative))
    return files


def check_stock_path(path):
    if not isinstance(path, str) or not path or len(path) > 255:
        raise Failure("unsafe stock file path %r" % (path,))
    for segment in path.split("/"):
        if not SEGMENT_RE.fullmatch(segment) or segment in (".", ".."):
            raise Failure("unsafe stock file path %r" % path)
    return path


def required(record, required_when, path_a):
    on_a, on_b = required_when[record["requiredWhen"]]
    return on_a if path_a else on_b


def check_subset(stock_files, files, required_when, path_a):
    """Failures (list of str) for installed stock files the verifier would not hash."""
    failures = []
    seen = set()
    for path in stock_files:
        check_stock_path(path)
        if path in seen:
            failures.append("%s is listed twice" % path)
            continue
        seen.add(path)
        record = files.get("vendor/" + path)
        if record is None:
            failures.append("vendor/%s is installed but not listed in private-inputs.json" % path)
        elif not required(record, required_when, path_a):
            failures.append("vendor/%s is installed but requiredWhen %r is not required on Bluetooth path %s, "
                            "so verify-files.py does not hash it" % (path, record["requiredWhen"], "A" if path_a else "B"))
    return failures


def unpinned(files, required_when, path_a):
    """Required records whose sha256 is still UNSET."""
    return sorted(rel for rel, record in files.items()
                  if required(record, required_when, path_a) and record["sha256"] == EXPECTED_CONTRACT["unset"])


def parse_stock_files_mk(text, what="fyt-stock-files.mk"):
    """{list name: [paths]} from the strict format of fyt-stock-files.mk."""
    lists = {}
    current = None
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip(" ")
        if current is None:
            if not line or line.startswith("#"):
                continue
            match = re.fullmatch(r"(FYT_STOCK_FILES_[A-Z_]+) := \\", line)
            if not match or match.group(1) not in STOCK_LISTS or match.group(1) in lists:
                raise Failure("%s:%d: expected one of %s := \\ once each, got %r" % (what, number, STOCK_LISTS, raw))
            current = match.group(1)
            lists[current] = []
            continue
        match = re.fullmatch(r"    ([A-Za-z0-9._/-]+)( \\)?", line)
        if not match:
            raise Failure("%s:%d: expected '    <path>' or '    <path> \\', got %r" % (what, number, raw))
        lists[current].append(check_stock_path(match.group(1)))
        if not match.group(2):
            current = None
    if current is not None:
        raise Failure("%s: %s continues past the end of the file" % (what, current))
    if set(lists) != set(STOCK_LISTS):
        raise Failure("%s: must define exactly %s" % (what, ", ".join(STOCK_LISTS)))
    return lists


def stock_files_for(lists, path_a):
    return lists["FYT_STOCK_FILES_ALWAYS"] + (lists["FYT_STOCK_FILES_BLUETOOTH_PATH_A"] if path_a else [])


def read_text(path, what):
    try:
        with open(path, encoding="utf-8") as source:
            return source.read(1 << 16)
    except OSError as error:
        raise Failure("%s %s: %s" % (what, path, error.strerror))
    except UnicodeDecodeError:
        raise Failure("%s %s: not UTF-8" % (what, path))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], allow_abbrev=False)
    parser.add_argument("--contract", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--stock-build", required=True)
    parser.add_argument("--bluetooth-path-a", action="store_true")
    parser.add_argument("files", nargs="*")
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if not UNIT_RE.fullmatch(args.unit):
        parser.error("invalid unit %r" % args.unit)
    try:
        if not args.files:
            raise Failure("no stock files given")
        table = parse_contract(read_text(args.contract, "verifier contract"), args.contract)
        files = parse_manifest(read_text(args.manifest, "vendor manifest"), args.unit, args.stock_build, table,
                               args.manifest)
        failures = check_subset(args.files, files, table, args.bluetooth_path_a)
    except Failure as failure:
        failures = [str(failure)]
    for failure in failures:
        print("FAIL:", failure, file=sys.stderr)
    if failures:
        return 1
    print("ok: %d stock file(s) are hashed by the vendor verifier (Bluetooth path %s)"
          % (len(args.files), "A" if args.bluetooth_path_a else "B"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
