import contextlib
import io
from importlib.util import find_spec
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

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

    def test_scratch_dashboard_and_data_are_forwarded_only_to_loopback_demo(self):
        with TemporaryDirectory(prefix="synthetic Bantay scratch ") as folder:
            scratch = Path(folder)
            dashboard = scratch / "synthetic dashboard.html"
            dashboard.write_text("<html><title>Synthetic fixture</title></html>", encoding="utf-8")
            data_dir = scratch / "synthetic source data"
            data_dir.mkdir()
            command, env = setup(
                ["--port", "8123", "--data-dir", str(data_dir), "--dashboard", str(dashboard)],
                {"HOST": "0.0.0.0", "PORT": "1", "PATH": "unchanged",
                 "BANTAY_REVIEW_MODE": "private", "BANTAY_REVIEW_TOKEN": "synthetic-only",
                 "bantay_data_dir": "unrelated-data", "BANTAY_RELEASE_ROOT": "unrelated-release",
                 "BANTAY_DB_PATH": "unrelated.db", "PYTHONHOME": "unrelated-python"},
            )
            self.assertEqual(command[-8:], [
                "--host", "127.0.0.1", "--port", "8123",
                "--dashboard", str(dashboard.resolve()), "--data-dir", str(data_dir.resolve()),
            ])
            self.assertNotIn("--db", command)
            self.assertNotIn("--release-root", command)
            self.assertEqual(env, {
                "PATH": "unchanged", "BANTAY_REVIEW_MODE": "demo",
                "BANTAY_TRUSTED_HOSTS": "localhost,127.0.0.1",
                "BANTAY_TRUSTED_PROXY": "0", "PYTHONNOUSERSITE": "1",
            })

    def test_scratch_paths_require_an_existing_pair_and_do_not_mix_with_other_modes(self):
        with TemporaryDirectory(prefix="synthetic Bantay args ") as folder:
            scratch = Path(folder)
            dashboard = scratch / "fixture.html"
            dashboard.write_text("<html></html>", encoding="utf-8")
            data_dir = scratch / "fixture-data"
            data_dir.mkdir()
            review_db = scratch / "not-created.sqlite3"
            release_root = scratch / "fixture-releases"
            release_root.mkdir()
            pair = ["--dashboard", str(dashboard), "--data-dir", str(data_dir)]
            examples = (
                (pair[:2], "--dashboard and --data-dir must be supplied together"),
                (pair[2:], "--dashboard and --data-dir must be supplied together"),
                (pair + ["--release-root", str(release_root)], "cannot be combined with --release-root"),
                (pair + ["--review-db", str(review_db)], "demo only; do not combine with --review-db"),
                (["--dashboard", str(data_dir), *pair[2:]], "--dashboard must be an existing file"),
                (["--dashboard", str(scratch / "absent.html"), *pair[2:]], "--dashboard must be an existing file"),
                ([*pair[:2], "--data-dir", str(dashboard)], "--data-dir must be an existing directory"),
                ([*pair[:2], "--data-dir", str(scratch / "absent-data")], "--data-dir must be an existing directory"),
            )
            for args, expected in examples:
                with self.subTest(args=args), contextlib.redirect_stderr(io.StringIO()) as error:
                    with self.assertRaises(SystemExit) as raised:
                        setup(args, {})
                    self.assertEqual(raised.exception.code, 2)
                    self.assertIn(expected, error.getvalue())
            self.assertFalse(review_db.exists())

    def test_release_root_forwarding_still_allows_demo_or_explicit_local_review(self):
        with TemporaryDirectory(prefix="synthetic Bantay release args ") as folder:
            root = Path(folder) / "packet"
            root.mkdir()
            db = Path(folder) / "review.sqlite3"
            release = ["--release-root", str(root)]
            command, env = setup(release, {})
            self.assertEqual(command[-2:], ["--release-root", str(root.resolve())])
            self.assertEqual(env["BANTAY_REVIEW_MODE"], "demo")
            command, env = setup(release + ["--review-db", str(db)], {})
            self.assertEqual(command[-4:], ["--db", str(db.resolve()), "--release-root", str(root.resolve())])
            self.assertEqual(env["BANTAY_REVIEW_MODE"], "local")
            for scratch_flag in ("--dashboard", "--data-dir"):
                self.assertNotIn(scratch_flag, command)
            self.assertFalse(db.exists())

    def test_occupied_port_refuses_without_false_ready_message(self):
        import socket
        import subprocess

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



@unittest.skipUnless(find_spec("flask") and find_spec("waitress"), "Install requirements-app.txt for CLI tests")
class DirectArtifactSelectionTests(unittest.TestCase):
    """Exercise app.main's actual argument parsing, but never open a store or port."""

    @contextlib.contextmanager
    def invocation(self, args, env):
        import app

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(sys, "argv", ["app.py", *args]),
            patch.object(app, "create_app") as factory,
            patch("waitress.create_server") as runner,
            contextlib.redirect_stdout(io.StringIO()),
            contextlib.redirect_stderr(io.StringIO()) as error,
        ):
            yield app.main, factory, runner, error

    def test_rejects_scratch_paths_with_explicit_or_inherited_root_before_startup(self):
        scratch = ["--dashboard", "scratch-case.html", "--data-dir", "scratch-inputs"]
        for args in (scratch[:2], scratch[2:], scratch):
            for flags, env in (
                (["--release-root", "private-edition"], {}),
                ([], {"BANTAY_RELEASE_ROOT": " private-edition "}),
            ):
                with self.subTest(args=args, flags=flags), self.invocation(args + flags, env) as call:
                    main, factory, runner, error = call
                    with self.assertRaises(SystemExit) as raised:
                        main()
                    self.assertEqual(raised.exception.code, 2)
                    factory.assert_not_called()
                    runner.assert_not_called()
                    message = error.getvalue().split("error:", 1)[-1]
                    for option in ("--dashboard", "--data-dir", "--release-root", "BANTAY_RELEASE_ROOT"):
                        self.assertIn(option, message)
                    for value in ("scratch-case.html", "scratch-inputs", "private-edition"):
                        self.assertNotIn(value, error.getvalue())

    def test_unambiguous_direct_invocations_reach_factory_and_runner(self):
        dash, data, release = Path("scratch-case.html"), Path("scratch-inputs"), Path("single-edition")
        examples = (
            ([], {}, None, None, None),
            (["--dashboard", str(dash)], {}, dash, None, None),
            (["--data-dir", str(data)], {}, None, data, None),
            (["--dashboard", str(dash), "--data-dir", str(data)], {"BANTAY_RELEASE_ROOT": "  "}, dash, data, None),
            (["--release-root", str(release)], {"BANTAY_RELEASE_ROOT": "other-edition"}, None, None, release),
            ([], {"BANTAY_RELEASE_ROOT": "single-edition", "BANTAY_DASHBOARD_PATH": "from-env.html",
                  "BANTAY_DATA_DIR": "from-env-data"}, None, None, None),
        )
        for args, env, dashboard, data_dir, root in examples:
            with self.subTest(args=args, env=env), self.invocation(args, env) as call:
                main, factory, runner, _ = call
                main()
                factory.assert_called_once()
                options = factory.call_args.kwargs
                self.assertEqual((options["dashboard_path"], options["data_dir"], options["release_root"]),
                                 (dashboard, data_dir, root))
                runner.assert_called_once()
                self.assertIs(runner.call_args.args[0], factory.return_value)
                runner.return_value.run.assert_called_once_with()
