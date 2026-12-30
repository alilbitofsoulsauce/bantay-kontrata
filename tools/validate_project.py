"""Run the test suite or compile a dashboard without touching stored reviews."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]


def validate(mode):
    if sys.version_info[:2] != (3, 12):
        raise SystemExit("Use a Python 3.12 environment with requirements-validation.lock installed.")

    print(f"Validation runtime: {sys.version.split()[0]} ({sys.platform}).", flush=True)

    # Ignore workstation/app environment overrides, including real review DB paths.
    env = {key: value for key, value in os.environ.items()
           if not key.startswith("BANTAY_") and key not in {"PYTHONHOME", "PYTHONPATH"}}
    with TemporaryDirectory(prefix="bantay-validation-") as temp:
        scratch = Path(temp)
        env.update(
            BANTAY_DB_PATH=str(scratch / "reviews.sqlite3"),
            PYTHONDONTWRITEBYTECODE="1",
            PYTHONNOUSERSITE="1",
            MPLBACKEND="Agg",
            MPLCONFIGDIR=str(scratch / "matplotlib"),
            OPENBLAS_NUM_THREADS="1",
            OMP_NUM_THREADS="1",
        )

        def run(*args):
            subprocess.run([sys.executable, *args], check=True, cwd=ROOT, env=env)

        if mode in {"test", "all"}:
            run("-m", "unittest", "discover", "-s", "tests", "-v")
        if mode in {"rebuild", "all"}:
            output = scratch / "snapshot"
            run("publish_dashboard.py", "--data", str(ROOT / "data"), "--output", str(output))
            html = output / "Bantay_Kontrata_Dashboard.html"
            if not html.is_file() or not html.stat().st_size:
                raise SystemExit("The isolated rebuild did not produce a dashboard.")
            validation = json.loads((output / "validation.json").read_text(encoding="utf-8"))
            snapshot = validation.get("snapshot_id")
            if not snapshot:
                raise SystemExit("The validation report did not identify its snapshot.")
            run("tools/verify_xai.py", str(html))
            print(f"Verified scratch rebuild: snapshot={snapshot}, dashboard={html.stat().st_size} bytes.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("test", "rebuild", "all"), nargs="?", default="test")
    args = parser.parse_args()
    try:
        validate(args.mode)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from exc


if __name__ == "__main__":
    main()
