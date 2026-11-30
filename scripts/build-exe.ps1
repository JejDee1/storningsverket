# Build the Windows onedir app and, if Inno Setup 6 is installed, the
# per-user installer. Run from anywhere:
#   .\scripts\build-exe.ps1
#
# Prerequisites: Python 3.11+ on PATH (the "py" launcher is also accepted).
# Optional: Inno Setup 6 (https://jrsoftware.org/isdl.php) for the Setup .exe.

#Requires -Version 5.1
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot

function Get-ProjectVersion {
    $toml = Get-Content -Raw -Path (Join-Path $RepoRoot "pyproject.toml")
    if ($toml -match '(?m)^version\s*=\s*"([^"]+)"') {
        return $Matches[1]
    }
    throw "Could not read version from pyproject.toml"
}

function Resolve-Python {
    $candidates = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($arg in @("-3.13", "-3.12", "-3.11", "-3")) {
            try {
                $exe = & py $arg -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $exe) {
                    $candidates += $exe.Trim()
                    break
                }
            } catch {
                # try the next launcher argument
            }
        }
    }
    foreach ($name in @("python", "python3")) {
        $cmd = Get-Command $name -ErrorAction SilentlyContinue
        if ($cmd) {
            $candidates += $cmd.Source
        }
    }
    foreach ($exe in $candidates) {
        try {
            $verText = & $exe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $verText) { continue }
            $parts = $verText.Trim().Split(".")
            $major = [int]$parts[0]
            $minor = [int]$parts[1]
            if ($major -gt 3 -or ($major -eq 3 -and $minor -ge 11)) {
                return $exe
            }
            Write-Warning "Found Python $verText at $exe — 3.11+ is required, skipping."
        } catch {
            continue
        }
    }
    throw "Python 3.11+ was not found. Install it from https://www.python.org/downloads/ and tick 'Add python.exe to PATH'."
}

function Find-ISCC {
    $paths = @(
        "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
        "${env:LocalAppData}\Programs\Inno Setup 6\ISCC.exe",
        "${env:ProgramFiles}\Inno Setup 6\ISCC.exe"
    )
    foreach ($p in $paths) {
        if ($p -and (Test-Path $p)) { return $p }
    }
    $cmd = Get-Command ISCC.exe -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    return $null
}

$Version = Get-ProjectVersion
$Python = Resolve-Python
Write-Host "Störningsverket – Pejl m/26  v$Version"
Write-Host "Python: $Python"

$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
if (-not (Test-Path $VenvPython)) {
    # Linux / verification environments use bin/python.
    $VenvPythonUnix = Join-Path $VenvDir "bin\python"
    if (Test-Path $VenvPythonUnix) {
        $VenvPython = $VenvPythonUnix
    }
}

if (-not (Test-Path $VenvPython)) {
    Write-Host "Creating virtual environment at $VenvDir"
    & $Python -m venv $VenvDir
    if ($LASTEXITCODE -ne 0) { throw "python -m venv failed" }
    if (-not (Test-Path (Join-Path $VenvDir "Scripts\python.exe"))) {
        $VenvPython = Join-Path $VenvDir "bin\python"
    } else {
        $VenvPython = Join-Path $VenvDir "Scripts\python.exe"
    }
}

Write-Host "Installing package, dependencies and PyInstaller..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed" }
& $VenvPython -m pip install -e .
if ($LASTEXITCODE -ne 0) { throw "pip install -e . failed" }
& $VenvPython -m pip install "pyinstaller>=6.0"
if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }

$Spec = Join-Path $RepoRoot "packaging\storningsverket.spec"
$DistDir = Join-Path $RepoRoot "dist"
$BuildDir = Join-Path $RepoRoot "build"
Write-Host "Running PyInstaller (onedir, StorningsverketPejl)..."
& $VenvPython -m PyInstaller --noconfirm --clean --distpath $DistDir --workpath (Join-Path $BuildDir "pyinstaller") $Spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$AppDir = Join-Path $DistDir "StorningsverketPejl"
$ExeWin = Join-Path $AppDir "StorningsverketPejl.exe"
$ExeUnix = Join-Path $AppDir "StorningsverketPejl"
if (Test-Path $ExeWin) {
    Write-Host "Onedir app: $ExeWin"
} elseif (Test-Path $ExeUnix) {
    Write-Host "Onedir app (non-Windows build): $ExeUnix"
} else {
    throw "PyInstaller finished but $AppDir does not contain StorningsverketPejl(.exe)"
}

$Iscc = Find-ISCC
if (-not $Iscc) {
    Write-Warning "Inno Setup 6 was not found. The onedir app is ready, but the Setup installer was not built."
    Write-Warning "Install Inno Setup 6 from https://jrsoftware.org/isdl.php and re-run this script."
    Write-Host "Done."
    exit 0
}

$Iss = Join-Path $RepoRoot "packaging\installer.iss"
$SetupName = "StorningsverketPejl-Setup-$Version.exe"
Write-Host "Compiling installer with $Iscc ..."
& $Iscc /Q /DMyAppVersion=$Version $Iss
if ($LASTEXITCODE -ne 0) { throw "Inno Setup (ISCC) failed" }

$SetupPath = Join-Path $DistDir $SetupName
if (-not (Test-Path $SetupPath)) {
    throw "ISCC reported success but $SetupPath is missing"
}
Write-Host "Installer: $SetupPath"
Write-Host "Done."
