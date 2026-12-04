#!/usr/bin/env bash
# Build a real Windows onedir app and Inno Setup installer on Linux using Wine.
# Official Windows Python 3.12 and Inno Setup 6 are installed silently into a
# dedicated 64-bit Wine prefix. No paid tools.
#
# Usage (from anywhere):
#   ./scripts/build-exe-wine.sh
#
# Environment (optional):
#   WINEPREFIX   default: <repo>/.wine-build
#   WINBUILD_CACHE  default: <repo>/.cache-winbuild
#   STV_VERSION  default: version in pyproject.toml
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

VERSION="${STV_VERSION:-}"
if [[ -z "$VERSION" ]]; then
  VERSION="$(python3 -c "import pathlib,re; t=pathlib.Path('pyproject.toml').read_text();
print(re.search(r'(?m)^version\s*=\s*\"([^\"]+)\"', t).group(1))")"
fi

# Never let a developer's API key reach the Windows build (Wine inherits the environment).
unset AISSTREAM_API_KEY AISSTREAM_KEY STV_AISSTREAM_KEY AISHUB_USERNAME BARENTSWATCH_CLIENT_SECRET 2>/dev/null || true

export WINEPREFIX="${WINEPREFIX:-$REPO_ROOT/.wine-build}"
export WINEARCH=win64
export WINEDLLOVERRIDES="${WINEDLLOVERRIDES:-mscoree=d;mshtml=d;winemenubuilder.exe=d}"
export WINEDEBUG="${WINEDEBUG:--all}"
# Avoid locale/codepage surprises in the Windows prefix.
export LANG="${LANG:-en_US.UTF-8}"

CACHE="${WINBUILD_CACHE:-$REPO_ROOT/.cache-winbuild}"
mkdir -p "$CACHE" "$REPO_ROOT/dist" "$REPO_ROOT/build"

PYTHON_VER="3.12.10"
PYTHON_INSTALLER="python-${PYTHON_VER}-amd64.exe"
PYTHON_URL="https://www.python.org/ftp/python/${PYTHON_VER}/${PYTHON_INSTALLER}"
INNO_VER="6.7.4"
INNO_INSTALLER="innosetup-${INNO_VER}.exe"
INNO_URL="https://github.com/jrsoftware/issrc/releases/download/is-6_7_4/${INNO_INSTALLER}"

PYTHON_WIN='C:\Python312'
PYTHON_UNIX="$WINEPREFIX/drive_c/Python312/python.exe"
ISCC_CANDIDATES=(
  "$WINEPREFIX/drive_c/Program Files (x86)/Inno Setup 6/ISCC.exe"
  "$WINEPREFIX/drive_c/Program Files/Inno Setup 6/ISCC.exe"
  "$WINEPREFIX/drive_c/InnoSetup6/ISCC.exe"
)

die() { echo "error: $*" >&2; exit 1; }

need_cmd() {
  command -v "$1" >/dev/null 2>&1 || die "missing command: $1"
}

need_cmd wine
need_cmd wineboot
need_cmd wineserver
need_cmd curl
need_cmd unzip
need_cmd zip
need_cmd python3
need_cmd file

if ! wine --version >/dev/null 2>&1; then
  die "Wine is installed but wine --version failed"
fi

download() {
  local url="$1" dest="$2"
  if [[ -s "$dest" && $(stat -c%s "$dest") -gt 1000000 ]]; then
    echo "Using cached $(basename "$dest") ($(stat -c%s "$dest") bytes)"
    return 0
  fi
  echo "Downloading $url"
  curl -fL --retry 3 --retry-delay 2 -o "$dest.partial" "$url"
  mv "$dest.partial" "$dest"
}

echo "Störningsverket – Pejl m/26  v$VERSION"
echo "Wine prefix: $WINEPREFIX"
echo "Initializing 64-bit Wine prefix..."
mkdir -p "$WINEPREFIX"
wineboot --init
wineserver -w

download "$PYTHON_URL" "$CACHE/$PYTHON_INSTALLER"
download "$INNO_URL" "$CACHE/$INNO_INSTALLER"

if [[ ! -x "$PYTHON_UNIX" && ! -f "$PYTHON_UNIX" ]]; then
  echo "Installing official Windows Python $PYTHON_VER silently..."
  # The official amd64 installer is a 32-bit stub that writes a 64-bit Python.
  # /quiet is documented at https://docs.python.org/3/using/windows.html
  wine "$CACHE/$PYTHON_INSTALLER" /quiet \
    InstallAllUsers=0 \
    TargetDir="$PYTHON_WIN" \
    PrependPath=0 \
    Shortcuts=0 \
    AssociateFiles=0 \
    Include_doc=0 \
    Include_dev=0 \
    Include_test=0 \
    Include_tcltk=0 \
    Include_launcher=0 \
    InstallLauncherAllUsers=0 \
    Include_pip=1 \
    CompileAll=0 \
    SimpleInstall=1
  wineserver -w
fi

# Wait up to ~3 minutes if the installer is still flushing files.
for _ in $(seq 1 36); do
  if [[ -f "$PYTHON_UNIX" ]]; then
    break
  fi
  sleep 5
done
[[ -f "$PYTHON_UNIX" ]] || die "Windows Python was not found at $PYTHON_UNIX after silent install"

echo "Windows Python:"
wine "$PYTHON_UNIX" -c "import sys,platform; print(sys.version); print(platform.machine(), platform.architecture()[0])"

echo "Installing project, dependencies and PyInstaller into Wine Python..."
WIN_REPO="$(winepath -w "$REPO_ROOT")"
wine "$PYTHON_UNIX" -m pip install --upgrade pip
wine "$PYTHON_UNIX" -m pip install -e "$WIN_REPO" "pyinstaller>=6.0"
wineserver -w

echo "Running PyInstaller (Windows onedir, StorningsverketPejl.exe)..."
# Clean previous Windows build artefacts in dist/ so a leftover Linux ELF
# cannot be mistaken for the Windows exe.
rm -rf "$REPO_ROOT/dist/StorningsverketPejl" \
       "$REPO_ROOT/dist/StorningsverketPejl-Setup-"*.exe \
       "$REPO_ROOT/dist/StorningsverketPejl-portable-"*.zip
wine "$PYTHON_UNIX" -m PyInstaller --noconfirm --clean \
  --distpath "$(winepath -w "$REPO_ROOT/dist")" \
  --workpath "$(winepath -w "$REPO_ROOT/build/pyinstaller-windows")" \
  "$(winepath -w "$REPO_ROOT/packaging/storningsverket.spec")"
wineserver -w

EXE="$REPO_ROOT/dist/StorningsverketPejl/StorningsverketPejl.exe"
[[ -f "$EXE" ]] || die "PyInstaller finished but $EXE is missing"
# pip's direct_url.json records the local build folder path; it is not needed at runtime.
find "$REPO_ROOT/dist/StorningsverketPejl" -path '*.dist-info/direct_url.json' -delete
file "$EXE" | grep -qi 'PE32' || die "Built file is not a Windows PE executable: $(file "$EXE")"
echo "Onedir exe: $EXE"
file "$EXE"

# Inno Setup (32-bit compiler; wine32 is required)
ISCC=""
for candidate in "${ISCC_CANDIDATES[@]}"; do
  if [[ -f "$candidate" ]]; then
    ISCC="$candidate"
    break
  fi
done
if [[ -z "$ISCC" ]]; then
  echo "Installing Inno Setup $INNO_VER silently..."
  wine "$CACHE/$INNO_INSTALLER" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- \
    /DIR='C:\InnoSetup6'
  wineserver -w
  for candidate in "${ISCC_CANDIDATES[@]}"; do
    if [[ -f "$candidate" ]]; then
      ISCC="$candidate"
      break
    fi
  done
fi
[[ -n "$ISCC" && -f "$ISCC" ]] || die "ISCC.exe was not found after Inno Setup install"

echo "Compiling installer with $(winepath -w "$ISCC") ..."
wine "$ISCC" /Q "/DMyAppVersion=$VERSION" "$(winepath -w "$REPO_ROOT/packaging/installer.iss")"
wineserver -w

SETUP="$REPO_ROOT/dist/StorningsverketPejl-Setup-$VERSION.exe"
[[ -f "$SETUP" ]] || die "ISCC reported success but $SETUP is missing"
file "$SETUP" | grep -qi 'PE32' || die "Installer is not a Windows PE executable: $(file "$SETUP")"
echo "Installer: $SETUP"
file "$SETUP"

ZIP="$REPO_ROOT/dist/StorningsverketPejl-portable-$VERSION.zip"
echo "Writing portable zip $ZIP ..."
rm -f "$ZIP"
# -X: no extra unix metadata that Windows explorers sometimes dislike
( cd "$REPO_ROOT/dist" && zip -r -X "$(basename "$ZIP")" StorningsverketPejl )
echo "Portable zip: $ZIP ($(stat -c%s "$ZIP") bytes)"

echo
echo "Done."
echo "  exe:    $EXE"
echo "  setup:  $SETUP"
echo "  zip:    $ZIP"
