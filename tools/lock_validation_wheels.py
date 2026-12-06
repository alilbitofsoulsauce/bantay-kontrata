"""Generate a wheel-hashed Python 3.12 x64 validation lock from a clean resolved venv.

First install both floating requirement files in a fresh Python 3.12 x64
environment. Run this script with that interpreter; commit the output only
after the validation workflow passes on both platforms.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import distributions
import json
from pathlib import Path
import struct
import sys
from urllib.parse import quote
from urllib.request import urlopen

from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

LINUX = [
    f"manylinux_2_{release}_x86_64"
    for release in range(5, 40)
] + ["manylinux1_x86_64", "manylinux2010_x86_64", "manylinux2014_x86_64"]


def platform_tags(platforms):
    return set(cpython_tags((3, 12), abis=["cp312"], platforms=platforms)) | set(
        compatible_tags((3, 12), interpreter="cp312", platforms=platforms)
    )


TARGET_TAGS = {
    "Windows x64": platform_tags(["win_amd64"]),
    "Ubuntu x64": platform_tags(LINUX),
}
BOOTSTRAP = {"pip", "setuptools", "wheel"}


def resolve_package(item):
    name, version = item
    url = f"https://pypi.org/pypi/{quote(name, safe='')}/{quote(version, safe='')}/json"
    with urlopen(url, timeout=25) as response:
        metadata = json.load(response)
    hashes = set()
    covered = set()
    for file in metadata["urls"]:
        if file["packagetype"] != "bdist_wheel" or file["yanked"]:
            continue
        _, _, _, tags = parse_wheel_filename(file["filename"])
        targets = {key for key, accepted in TARGET_TAGS.items() if accepted & tags}
        if targets:
            covered.update(targets)
            hashes.add(file["digests"]["sha256"])
    if missing := TARGET_TAGS.keys() - covered:
        raise RuntimeError(f"{name}=={version} lacks wheels for {', '.join(sorted(missing))}.")
    requirement = f"{name}=={version}"
    for digest in sorted(hashes):
        requirement += " " + chr(92) + "\n    --hash=sha256:" + digest
    return requirement


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 12) or struct.calcsize("P") != 8:
        parser.error("Use the project's clean Python 3.12 x64 environment.")
    packages = {}
    for dist in distributions():
        name = canonicalize_name(dist.metadata["Name"])
        if name not in BOOTSTRAP:
            packages[name] = dist.version
    if not {"flask", "numpy", "pandas", "scikit-learn", "shap"} <= packages.keys():
        parser.error("Install both requirements files in this interpreter before generating a lock.")
    with ThreadPoolExecutor(max_workers=6) as executor:
        lines = list(executor.map(resolve_package, sorted(packages.items())))
    header = (
        "# Validation wheels for Python 3.12 x64 on Windows and Ubuntu 24.04.\n"
        "# Generated from the resolved requirements.txt and requirements-app.txt.\n"
        "# Regenerate with tools/lock_validation_wheels.py; do not edit hashes by hand.\n"
    )
    args.output.write_text(header + "\n".join(lines) + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
