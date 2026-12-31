"""Compare explicitly supplied local DPWH containers with one selected sealed release.

This reports byte availability at supplied candidate positions only. It does
not search for a missing original or decode, copy, download or retain candidates.
"""

import hashlib
import os
import stat

from dpwh_chronology_source_verifier import _local_argument, _same_capture
from dpwh_completion_chronology_audit import MAX_SOURCE_BYTES
from dpwh_release_completion_chronology_audit import (
    _local_path, _object, _path_stat, _pinned_bytes, _preflight, _text_sha,
)
from release_bundle import (
    MANIFEST_NAME, MAX_FILE_BYTES, MAX_MANIFEST_BYTES, MODEL_INPUT_NAME, MODEL_INPUT_SCHEMA,
    is_digest, verify_release,
)


MAX_CANDIDATES = 16
_BLOCK = 1024 * 1024
_PROVENANCE = "data/provenance.json"
_PROJECTION = "data/tagum_dpwh.csv"
_ERROR = "DPWH original availability could not be assessed."
LIMITATIONS = (
    "A byte_match means the supplied candidate’s raw container SHA-256 matches the DPWH digest recorded in the selected verified release. Candidates were not decoded; this is not source authentication.",
    "A byte_mismatch is only a byte comparison. A resaved or recompressed copy may differ even when its decoded content is the same.",
    "Unavailable entries could not be checked. Only explicitly supplied candidate positions are counted, not distinct originals; this does not establish whether other copies exist.",
    "This check does not reproduce the curated projection or establish a source-row lead, geographic membership, actual work, payment, delay, compliance or wrongdoing.",
)


def _verified_pin(release_root, release_id):
    root = _local_path(release_root, directory=True)
    edition = _local_path(root / "editions" / release_id, directory=True)
    _preflight(edition)
    manifest = verify_release(edition, release_id)
    sealed = _object(_pinned_bytes(edition / MANIFEST_NAME, release_id, MAX_MANIFEST_BYTES))
    if sealed != manifest:
        raise ValueError(_ERROR)
    files = sealed["files"]
    provenance_sha256 = files[_PROVENANCE]
    provenance_bytes = _pinned_bytes(edition / _PROVENANCE, provenance_sha256, MAX_MANIFEST_BYTES)
    projection_bytes = _pinned_bytes(edition / _PROJECTION, files[_PROJECTION], MAX_FILE_BYTES)
    descriptor = _object(_pinned_bytes(edition / MODEL_INPUT_NAME, files[MODEL_INPUT_NAME],
                                        MAX_MANIFEST_BYTES))
    # The descriptor uses the UTF-8 universal-newline digest, not the raw
    # manifest digest. Check both DPWH-equipped inputs against the SAME pinned
    # bytes. This establishes neither projection validity nor a chronology lead.
    if (descriptor["schema"] != MODEL_INPUT_SCHEMA
            or descriptor["data"]["provenance.json"] != _text_sha(provenance_bytes)
            or descriptor["data"]["tagum_dpwh.csv"] != _text_sha(projection_bytes)):
        raise ValueError(_ERROR)
    dpwh = _object(provenance_bytes)["dpwh"]
    if type(dpwh) is not dict or not is_digest(dpwh.get("sha256")):
        raise ValueError(_ERROR)
    return {
        "release_id": release_id,
        "snapshot_id": sealed["snapshot_id"],
        "provenance_sha256": provenance_sha256,
    }, dpwh["sha256"]


def _same_regular_capture(before, observed):
    return (stat.S_ISREG(observed.st_mode)
            and not (getattr(observed, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
            and _same_capture(before, observed))


def _candidate_status(candidate, expected):
    try:
        path = _local_path(candidate, directory=False)
        before = _path_stat(path, False)
        if not 0 < before.st_size <= MAX_SOURCE_BYTES:
            return "unavailable"
        flags = (os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
                 | getattr(os, "O_BINARY", 0))
        with os.fdopen(os.open(path, flags), "rb", buffering=0) as stream:
            if not _same_regular_capture(before, os.fstat(stream.fileno())):
                return "unavailable"
            remaining = before.st_size
            digest = hashlib.sha256()
            while remaining:
                block = stream.read(min(remaining, _BLOCK))
                if not block or len(block) > remaining:
                    return "unavailable"
                digest.update(block)
                remaining -= len(block)
            # Detect growth with at most one additional, unhashed sentinel byte.
            # Also check the open handle and current local path/ancestors after
            # the read; observed changes are not valid byte comparisons.
            if (stream.read(1) or not _same_regular_capture(before, os.fstat(stream.fileno()))
                    or not _same_regular_capture(before, _path_stat(
                        _local_path(candidate, directory=False), False,
                    ))):
                return "unavailable"
        return "byte_match" if digest.hexdigest() == expected else "byte_mismatch"
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        return "unavailable"


def check_dpwh_original_availability(*, release_root, release_id, candidates):
    """Compare 1–16 explicit candidate files by raw byte digest, in input order.

    A missing/invalid source seal or unsafe lexical argument raises a single
    sanitized ValueError before any candidate data is read. Candidate failures
    on otherwise supported path spellings are individually unavailable.
    """
    try:
        if (not is_digest(release_id) or type(candidates) not in (list, tuple)
                or not 1 <= len(candidates) <= MAX_CANDIDATES):
            raise ValueError(_ERROR)
        root = _local_argument(release_root)
        local_candidates = tuple(_local_argument(candidate) for candidate in candidates)
        release, expected = _verified_pin(root, release_id)
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RuntimeError, OverflowError):
        raise ValueError(_ERROR) from None

    coverage = {
        "candidates": len(local_candidates), "byte_match": 0, "byte_mismatch": 0, "unavailable": 0,
    }
    results = []
    for ordinal, candidate in enumerate(local_candidates, 1):
        status = _candidate_status(candidate, expected)
        coverage[status] += 1
        results.append({"ordinal": ordinal, "status": status})
    return {
        "schema": "dpwh-original-availability/v1",
        "release": release,
        "expected_source_sha256": expected,
        "coverage": coverage,
        "candidates": results,
        "limitations": list(LIMITATIONS),
    }
