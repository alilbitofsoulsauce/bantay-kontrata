"""Start Bantay Kontrata on this computer only; default is read-only."""
import argparse
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def setup(argv, inherited=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--review-db", type=Path,
                        help="Explicit SQLite path to enable local, writable single-user review")
    parser.add_argument("--release-root", type=Path,
                        help="Optional verified active release; defaults to bundled dashboard")
    parser.add_argument("--dashboard", type=Path, help="Existing scratch dashboard HTML (demo only)")
    parser.add_argument("--data-dir", type=Path, help="Data directory paired with the scratch dashboard")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("--port must be between 1 and 65535")
    if (args.dashboard is None) != (args.data_dir is None):
        parser.error("--dashboard and --data-dir must be supplied together")
    if args.dashboard is not None:
        if args.release_root is not None:
            parser.error("--dashboard and --data-dir cannot be combined with --release-root")
        if args.review_db is not None:
            parser.error("--dashboard and --data-dir are demo only; do not combine with --review-db")
        dashboard = args.dashboard.expanduser().resolve()
        data_dir = args.data_dir.expanduser().resolve()
        if not dashboard.is_file():
            parser.error("--dashboard must be an existing file")
        if not data_dir.is_dir():
            parser.error("--data-dir must be an existing directory")
    env = {
        k: v for k, v in (os.environ if inherited is None else inherited).items()
        if not k.upper().startswith("BANTAY_") and k.upper() not in {"HOST", "PORT", "PYTHONHOME", "PYTHONPATH"}
    }
    env.update(BANTAY_REVIEW_MODE="local" if args.review_db else "demo",
               BANTAY_TRUSTED_HOSTS="localhost,127.0.0.1", BANTAY_TRUSTED_PROXY="0",
               PYTHONNOUSERSITE="1")
    command = [sys.executable, "-B", str(ROOT / "app.py"), "--host", "127.0.0.1", "--port", str(args.port)]
    if args.review_db:
        db = args.review_db.resolve()
        if db.suffix.lower() not in {".sqlite", ".sqlite3", ".db"}:
            parser.error("--review-db must name a .sqlite, .sqlite3, or .db file")
        if db.is_dir():
            parser.error("--review-db names a directory, not a database file")
        command += ["--db", str(db)]
    if args.release_root:
        release = args.release_root.resolve()
        if not release.is_dir():
            parser.error("--release-root must be an existing directory")
        command += ["--release-root", str(release)]
    if args.dashboard is not None:
        command += ["--dashboard", str(dashboard), "--data-dir", str(data_dir)]
    return command, env


def main(argv=None):
    command, env = setup(argv)
    print("Mode: " + ("read-only demo (no server notes)"
                     if env["BANTAY_REVIEW_MODE"] == "demo" else "local single-user review")
          + ". Press Ctrl+C to stop.", flush=True)
    try:
        return subprocess.run(command, cwd=ROOT, env=env, check=False).returncode
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
