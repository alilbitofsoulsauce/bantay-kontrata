"""Read a staged PhilGEPS archive and report conflicting recorded tender closing clocks."""

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import stat
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
if __name__ == "__main__":
    sys.dont_write_bytecode = True

from tender_closing_clock_audit import audit_closing_clocks


_MAX_MANIFEST = 8 * 1024 * 1024
_MAX_ARCHIVE = 256 * 1024 * 1024
_MAX_ROW = 2 * 1024 * 1024


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON field")
        result[key] = value
    return result


def _nonfinite(_):
    raise ValueError("Invalid JSON number")


def _parse(raw):
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_constant=_nonfinite)
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value


def _node(path, predicate):
    info = path.lstat()
    if (not predicate(info.st_mode)
            or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
        raise ValueError("Unsupported input path")
    return info


def _identity(info):
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


@contextmanager
def _file(path, limit):
    info = _node(path, stat.S_ISREG)
    if info.st_size > limit:
        raise ValueError("Staged input exceeds read limit")
    token = _identity(info)
    with path.open("rb") as stream:
        if _identity(os.fstat(stream.fileno())) != token:
            raise ValueError("Staged input changed")
        yield stream
        if (_identity(os.fstat(stream.fileno())) != token
                or _identity(_node(path, stat.S_ISREG)) != token):
            raise ValueError("Staged input changed")


def _observations(stream):
    size = 0
    while line := stream.readline(_MAX_ROW + 1):
        size += len(line)
        if len(line) > _MAX_ROW or size > _MAX_ARCHIVE:
            raise ValueError("Staged input exceeds read limit")
        yield _parse(line)


def _legacy(files):
    if not isinstance(files, list) or not files:
        return False
    seen = set()
    for entry in files:
        if not isinstance(entry, dict):
            return False
        release, digest, counts = entry.get("release"), entry.get("source_sha256"), entry.get("count")
        if (not isinstance(release, str) or not re.fullmatch(r"20[0-9]{2}Q[1-4]", release)
                or not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest)
                or entry.get("value_origin", "legacy_csv_projection") != "legacy_csv_projection"
                or not isinstance(counts, dict) or type(counts.get("tagum_line_item_rows")) is not int
                or counts["tagum_line_item_rows"] < 0 or (release, digest) in seen):
            return False
        seen.add((release, digest))
    return True


def report(stage_dir):
    """Inspect exactly the two staging artifacts; never bootstrap from normalized tables."""
    stage = Path(stage_dir)
    if str(stage).startswith(("//", "\\\\")):
        raise ValueError("Supply a local staging directory")
    if ".." in stage.parts or (stage.drive and not stage.root):
        raise ValueError("Supply a local staging directory without parent traversal")
    stage = stage.absolute()
    if str(stage).startswith(("//", "\\\\")):
        raise ValueError("Supply a local staging directory")
    for directory in (*reversed(stage.parents), stage):
        _node(directory, stat.S_ISDIR)
    official = stage / "official"
    _node(official, stat.S_ISDIR)
    with _file(official / "provenance.json", _MAX_MANIFEST) as stream:
        raw = stream.read(_MAX_MANIFEST + 1)
        if len(raw) > _MAX_MANIFEST:
            raise ValueError("Staged input exceeds read limit")
        manifest = _parse(raw)
        if not isinstance(manifest.get("files"), list) or not manifest["files"]:
            raise ValueError("Missing edition list")
        archive = official / "source_observations.jsonl"
        if "evidence_schema_version" not in manifest:
            if not _legacy(manifest.get("files")):
                raise ValueError("Unsupported stage manifest")
            try:
                archive.lstat()
            except FileNotFoundError:
                result = {"schema_version": 1, "status": "unavailable",
                          "reason": "observation_archive_unavailable", "coverage": None, "leads": []}
            else:
                raise ValueError("Unexpected archive without a versioned manifest")
        elif type(manifest["evidence_schema_version"]) is not int or manifest["evidence_schema_version"] != 1:
            raise ValueError("Unsupported evidence schema")
        else:
            with _file(archive, _MAX_ARCHIVE) as lines:
                result = audit_closing_clocks(_observations(lines), manifest["files"])
    return {
        **result,
        "reviewer_check": "Compare the cited raw closing cells and source rows with the signed notice and any bulletins for the same tender.",
        "limitations": "Reported clock differences are leads, not proof of an amendment, an applicable submission deadline, noncompliance or corruption. Import timestamps do not establish publication order. No lead does not establish agreement across unassessed records.",
    }


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, '{"status":"error","error":"invalid_arguments"}\n')


def main(argv=None):
    parser = _Parser(description=__doc__)
    parser.add_argument("--stage-dir", required=True, type=Path,
                        help="Local staging root from refresh_official.py; contains the official subdirectory")
    args = parser.parse_args(argv)
    try:
        result = report(args.stage_dir)
        output = json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2)
    except (KeyError, OSError, TypeError, ValueError, OverflowError, RecursionError):
        print('{"status":"error","error":"invalid_or_incomplete_stage"}', file=sys.stderr)
        return 1
    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
