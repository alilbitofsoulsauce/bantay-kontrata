# Create an isolated Windows x64 validation runtime, not a global installation.
[CmdletBinding()]
param(
    [ValidateSet("test", "rebuild", "all", "prepare")]
    [string] $Mode = "test",
    # Optionally use an existing Python 3.12 x64 (the script creates a separate venv).
    [string] $Python,
    # Opt out only if these JavaScript behavior tests should be skipped.
    [switch] $SkipJavaScript
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = Split-Path -Parent $PSScriptRoot
$Lock = Join-Path $Root "requirements-validation.lock"
$Scratch = Join-Path ([IO.Path]::GetTempPath()) ("bantay-validation-" + [Guid]::NewGuid().ToString("N"))
$null = New-Item -ItemType Directory -Path $Scratch
$KeepScratch = $false
$SavedPath = $env:PATH

function Invoke-Python {
    param([string] $Executable, [string[]] $Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Python failed with exit code $LASTEXITCODE." }
}

try {
    if (-not $Python) {
        $Version = "3.12.10"
        $Digest = "0EB85C2DFCCCCF1B17352DE4C397F69194035B7D37149EACC16F1147D93DE3B8"
        $Archive = Join-Path $Scratch "python.zip"
        $Runtime = Join-Path $Scratch "cpython"
        Invoke-WebRequest -UseBasicParsing -Uri "https://api.nuget.org/v3-flatcontainer/python/$Version/python.$Version.nupkg" -OutFile $Archive -TimeoutSec 120
        if ((Get-FileHash -Algorithm SHA256 $Archive).Hash -ne $Digest) {
            throw "The Python Software Foundation NuGet archive did not match the pinned digest."
        }
        Add-Type -AssemblyName System.IO.Compression.FileSystem
        [IO.Compression.ZipFile]::ExtractToDirectory($Archive, $Runtime)
        $EnvPython = Join-Path $Runtime "tools\python.exe"
    } else {
        $Venv = Join-Path $Scratch "venv"
        Invoke-Python -Executable $Python -Arguments @("-I", "-m", "venv", $Venv)
        $EnvPython = Join-Path $Venv "Scripts\python.exe"
    }

    Invoke-Python -Executable $EnvPython -Arguments @("-I", "-c", "import struct, sys; sys.exit(0 if sys.version_info[:2] == (3, 12) and struct.calcsize('P') == 8 else 'CPython 3.12 x64 is required')")
    Invoke-Python -Executable $EnvPython -Arguments @("-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "install", "--no-cache-dir", "--no-compile", "--index-url", "https://pypi.org/simple", "--only-binary=:all:", "--require-hashes", "-r", $Lock)
    Invoke-Python -Executable $EnvPython -Arguments @("-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check")
    if ($Mode -eq "prepare") {
        $KeepScratch = $true
        Write-Output "Temporary Python for local testing: $EnvPython"
        Write-Output "Remove the validation directory after testing: $Scratch"
        return
    }
    if ($Mode -in @("test", "all") -and -not $SkipJavaScript) {
        $NodeVersion = "24.23.0"
        $NodeDigest = "1A86B01B32F129527AAF4226C334A8F75A0D318FD021C9F05112F3B8BAC08C25"
        $NodeDirectory = Join-Path $Scratch "node"
        $null = New-Item -ItemType Directory -Path $NodeDirectory
        $NodeExe = Join-Path $NodeDirectory "node.exe"
        Invoke-WebRequest -UseBasicParsing -Uri "https://nodejs.org/dist/v$NodeVersion/win-x64/node.exe" -OutFile $NodeExe -TimeoutSec 120
        if ((Get-FileHash -LiteralPath $NodeExe -Algorithm SHA256).Hash -ne $NodeDigest) {
            throw "The standalone Node.js binary did not match the pinned digest."
        }
        $env:PATH = $NodeDirectory + [IO.Path]::PathSeparator + $SavedPath
    }
    Invoke-Python -Executable $EnvPython -Arguments @((Join-Path $PSScriptRoot "validate_project.py"), $Mode)
} finally {
    $env:PATH = $SavedPath
    if (-not $KeepScratch -and (Test-Path -LiteralPath $Scratch)) {
        Remove-Item -LiteralPath $Scratch -Recurse -Force
    }
}
