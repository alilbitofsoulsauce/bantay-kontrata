# Isolated validation

Use Python 3.12 x64 and the hash-pinned Windows/Ubuntu wheel lock. The portable
Windows bootstrap uses Python Software Foundation's 3.12.10 NuGet package
(the last upstream Windows binary in the 3.12 series), checks its archive SHA-256,
and never modifies PATH or installs Python globally. This is a local validation
runtime, not a production runtime. Test modes also download and verify standalone
Node.js 24.23.0 for the JavaScript behavior tests. It is on PATH only during
validation; use `-SkipJavaScript` to omit that download (the tests will skip
if Node is otherwise unavailable).

From the repository on Windows:

```powershell
.\tools\validate-windows.ps1 -Mode all
```

If you already have a Python 3.12 x64 executable, pass its full path via
`-Python` to use a fresh temporary venv instead. For debugging, `-Mode prepare`
keeps the temporary runtime and prints its path; remove that directory when done.

With an active clean Python 3.12 virtual environment on Ubuntu 24.04:

```text
python -I -m pip --isolated --disable-pip-version-check install --no-compile --index-url https://pypi.org/simple --only-binary=:all: --require-hashes -r requirements-validation.lock
python -I -m pip --isolated --disable-pip-version-check check
python tools/validate_project.py all
```

`test` runs the unittest suite, while `rebuild` compiles a fresh dashboard
into a scratch directory. The validation runner ignores existing `BANTAY_*`
overrides, uses isolated review storage and never regenerates committed assets
in-place. The GitHub workflow tests both operating systems, runs the JavaScript behavior tests under pinned Node, checks the Rust CLI
and performs the isolated dashboard rebuild separately.

To regenerate the lock, start with a new Python 3.12 x64 environment and install
both floating requirements files. Run
`python tools/lock_validation_wheels.py requirements-validation.lock`.
Treat dependency updates as changes to model behavior: run both CI platforms and
compare score/count regression results before accepting the update.
