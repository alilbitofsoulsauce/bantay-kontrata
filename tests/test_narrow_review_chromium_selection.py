"""Native review-layout coverage must use the configured, sandboxed browser."""
import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).with_name("test_narrow_review_layout.py")
BROWSER_ENV = ("CHROME_BIN", "ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
PACKAGED = "/usr/bin/google-chrome"
SNAPSHOT = "/usr/bin/chromium"
RUNNER_PATH = {"google-chrome": PACKAGED, "chromium": SNAPSHOT,
               "chromium-browser": "/usr/bin/chromium-browser"}


def browser_env(**changes):
    keys = {key.casefold() for key in BROWSER_ENV}
    env = {k: v for k, v in os.environ.items() if k.casefold() not in keys}
    env.update(changes)
    return patch.dict(os.environ, env, clear=True)


def load_layout_probe():
    # The real probe may determine skip eligibility at import. Make the test of
    # its launch-failure path independent of the machine running these unit tests.
    spec = importlib.util.spec_from_file_location("_isolated_narrow_probe", SOURCE)
    module = importlib.util.module_from_spec(spec)
    with browser_env(), patch.object(shutil, "which", side_effect=RUNNER_PATH.get):
        spec.loader.exec_module(module)
    return module


class ChromiumSelectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.layout = load_layout_probe()

    def platform(self, name):
        # Do not modify the interpreter's os.name (pathlib and shutil rely on it).
        return patch.object(self.layout, "os", SimpleNamespace(
            name=name, environ=os.environ, getenv=os.getenv, access=os.access, X_OK=os.X_OK))

    def select(self, candidates, *, platform=None, **env):
        with browser_env(**env), self.platform(platform or os.name), \
                patch.object(shutil, "which", side_effect=candidates.get):
            return self.layout.chromium()

    def test_runner_packaged_browser_beats_chromium_snapshot(self):
        self.assertEqual(self.select(RUNNER_PATH, platform="posix"), PACKAGED)
        stable = "/usr/bin/google-chrome-stable"
        self.assertEqual(self.select({"google-chrome-stable": stable, "chromium": SNAPSHOT}, platform="posix"), stable)

    def test_explicit_executable_beats_every_path_candidate(self):
        with tempfile.TemporaryDirectory() as td:
            browser = Path(td, "private test browser.exe")
            browser.touch()
            browser.chmod(0o700)
            self.assertEqual(Path(self.select(RUNNER_PATH, CHROME_BIN=str(browser))), browser)

    def test_explicit_invalid_configuration_never_falls_back(self):
        with tempfile.TemporaryDirectory() as td:
            relative = "private-test-browser.exe"
            missing = str(Path(td, "missing-private-browser.exe"))
            for value in ("", relative, missing, td):
                with self.subTest(value=value), self.assertRaisesRegex(RuntimeError, "CHROME_BIN") as err:
                    self.select(RUNNER_PATH, CHROME_BIN=value)
                if value:
                    self.assertNotIn(value, str(err.exception))

    def test_non_executable_override_is_rejected_on_this_platform(self):
        # On Windows a readable .txt is not a native .exe; on Unix lack of X_OK is enough.
        with tempfile.TemporaryDirectory() as td:
            browser = Path(td, "not-a-browser.txt")
            browser.touch()
            browser.chmod(0o600)
            with self.assertRaisesRegex(RuntimeError, "CHROME_BIN"):
                self.select(RUNNER_PATH, CHROME_BIN=str(browser))

    def test_path_fallback_and_no_browser(self):
        for name in ("chromium", "chromium-browser", "chrome"):
            with self.subTest(candidate=name):
                self.assertEqual(self.select({name: "only-path-browser"}, platform="posix"), "only-path-browser")
        self.assertIsNone(self.select({}))

    def test_installed_windows_browser_fallback(self):
        with tempfile.TemporaryDirectory() as td:
            browser = Path(td, "Google/Chrome/Application/chrome.exe")
            browser.parent.mkdir(parents=True)
            browser.touch()
            browser.chmod(0o700)
            for key in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
                with self.subTest(directory=key):
                    self.assertEqual(Path(self.select({}, platform="nt", **{key: td})), browser)

    def test_windows_path_prefers_native_exe_over_batch_shadow(self):
        with tempfile.TemporaryDirectory() as td:
            early, later = Path(td, "first"), Path(td, "second")
            early.mkdir()
            later.mkdir()
            native = later / "chrome.exe"
            for candidate in (early / "chrome.cmd", early / "chrome.bat", native):
                candidate.touch()
                candidate.chmod(0o700)
            with browser_env(PATH=os.pathsep.join(map(str, (early, later))), PATHEXT=".CMD;.BAT;.EXE"), \
                    self.platform("nt"):
                self.assertEqual(Path(self.layout.chromium()), native)
                native.unlink()
                self.assertIsNone(self.layout.chromium())
        # Defend even if a PATH provider returns a mismatched extension.
        self.assertIsNone(self.select({"chrome.exe": "stub.cmd"}, platform="nt"))

    def test_missing_browser_fails_in_actions_and_skips_locally(self):
        for actions, expected in (("true", (1, 0)), ("false", (0, 1)), (None, (0, 1))):
            with self.subTest(actions=actions), browser_env():
                if actions is None:
                    os.environ.pop("GITHUB_ACTIONS", None)
                else:
                    os.environ["GITHUB_ACTIONS"] = actions
                with patch.object(self.layout, "chromium", return_value=None), \
                        patch.object(self.layout.subprocess, "run") as launch:
                    case = self.layout.NarrowReviewLayoutTests(
                        "test_source_identifier_reflows_without_clipping_or_changing_it")
                    result = unittest.TestResult()
                    case.run(result)
                launch.assert_not_called()
                self.assertFalse(result.errors)
                self.assertEqual((len(result.failures), len(result.skipped)), expected)

    def run_probe(self, run):
        case = self.layout.NarrowReviewLayoutTests(
            "test_source_identifier_reflows_without_clipping_or_changing_it")
        result = unittest.TestResult()
        with patch.object(self.layout, "chromium", return_value=PACKAGED), \
                patch.object(self.layout.subprocess, "run", side_effect=run) as launch:
            case.run(result)
        launch.assert_called_once()
        self.assertFalse(result.skipped, "A browser launch problem must not skip layout verification")
        return result, launch.call_args.args[0]

    def test_fatal_launch_preserves_sandbox_and_reports_only_bounded_context(self):
        canary = "synthetic-private-path-183"
        # Chromium's FATAL line can appear before a long trace. Tail-only output
        # loses the cause; dumping all stderr exposes private local paths.
        stderr = "No usable sandbox " + canary + "\n" + ("a" * 30000) + "\nZygoteHostImpl::Init " + canary
        result, argv = self.run_probe(lambda cmd, **kw: subprocess.CompletedProcess(cmd, -6, "", stderr))
        self.assertFalse(result.errors)
        self.assertEqual(len(result.failures), 1)
        msg = result.failures[0][1].split("AssertionError:", 1)[-1]
        self.assertEqual(argv[0], PACKAGED)
        self.assertFalse({"--no-sandbox", "--disable-setuid-sandbox", "--disable-seccomp-filter-sandbox",
                          "--disable-namespace-sandbox", "--no-zygote-sandbox"} & set(argv))
        for term in ("google-chrome", "-6", "No usable sandbox", "ZygoteHostImpl::Init"):
            self.assertIn(term, msg)
        self.assertNotIn(canary, msg)
        self.assertLess(len(msg), 1800)

    def test_startup_error_is_a_failure_not_an_unavailable_browser_skip(self):
        for exc in (FileNotFoundError("synthetic-private-path-538"),
                    subprocess.TimeoutExpired(["synthetic-private-path-538"], 45,
                                              stderr=b"Permission denied: synthetic-private-path-538")):
            with self.subTest(error=type(exc).__name__):
                result, _ = self.run_probe(exc)
                self.assertFalse(result.errors)
                self.assertEqual(len(result.failures), 1)
                msg = result.failures[0][1].split("AssertionError:", 1)[-1]
                self.assertIn("google-chrome", msg)
                self.assertNotIn("synthetic-private-path-538", msg)


if __name__ == "__main__":
    unittest.main()
