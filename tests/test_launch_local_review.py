import contextlib
import io
from pathlib import Path
import unittest

from tools.launch_local_review import setup


class SchoolLocalLauncherTests(unittest.TestCase):
    def test_defaults_to_local_demo_and_filters_inherited_settings(self):
        command, env = setup([], {"HOST": "0.0.0.0", "BANTAY_REVIEW_MODE": "team",
                                  "bantay_db_path": "keep-out.db", "BANTAY_REVIEW_TOKEN": "test-secret",
                                  "PYTHONPATH": "unexpected", "PATH": "unchanged"})
        self.assertEqual(command[-4:], ["--host", "127.0.0.1", "--port", "8000"])
        self.assertNotIn("--db", command)
        self.assertEqual(env["BANTAY_REVIEW_MODE"], "demo")
        self.assertEqual(env["BANTAY_TRUSTED_PROXY"], "0")
        self.assertNotIn("BANTAY_REVIEW_TOKEN", env)
        self.assertNotIn("bantay_db_path", env)
        self.assertNotIn("PYTHONPATH", env)
        self.assertEqual(env["PATH"], "unchanged")

    def test_explicit_review_file_and_port(self):
        command, env = setup(["--review-db", "example-review.sqlite3", "--port", "8123"], {})
        self.assertEqual(env["BANTAY_REVIEW_MODE"], "local")
        self.assertEqual(command[-4:], ["--port", "8123", "--db",
                                       str(Path("example-review.sqlite3").resolve())])

    def test_occupied_port_refuses_without_false_ready_message(self):
        import socket
        import subprocess
        import sys
        from importlib.util import find_spec

        if find_spec("waitress") is None:
            self.skipTest("Install requirements-app.txt for the launch smoke test")
        with socket.socket() as reserved:
            reserved.bind(("127.0.0.1", 0))
            reserved.listen(1)
            port = reserved.getsockname()[1]
            root = Path(__file__).resolve().parents[1]
            result = subprocess.run(
                [sys.executable, "-B", str(root / "tools/launch_local_review.py"), "--port", str(port)],
                cwd=root, capture_output=True, text=True, timeout=30,
            )
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"Could not listen on port {port}", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertNotIn("Open http://", result.stdout)

    def test_rejects_invalid_port_database_and_release_path(self):
        for argv in (["--port", "0"], ["--review-db", "important.csv"],
                     ["--release-root", "./not-a-known-release-directory"]):
            with self.subTest(argv=argv), contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                setup(argv, {})
