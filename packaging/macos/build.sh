#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
arch=${1:-$(uname -m)}
[[ $arch == arm64 || $arch == x86_64 ]]
[[ $(uname -s) == Darwin && $(uname -m) == "$arch" ]]
work=$(mktemp -d)
mount=$work/mount
mounted=0
cleanup() {
    if [[ $mounted == 1 ]]; then
        hdiutil detach "$mount" || hdiutil detach -force "$mount" || return 1
    fi
    rm -rf -- "$work"
}
trap cleanup EXIT

export UV_GIT_LFS=true
export UV_PROJECT_ENVIRONMENT="$work/venv"
export PYINSTALLER_CONFIG_DIR="$work/pyinstaller"
export SSDDR_ICON_DIR="$work/icons"
export SSDDR_TARGET_ARCH="$arch"
export PYTHONHASHSEED=0
export SOURCE_DATE_EPOCH="$(git log -1 --format=%ct)"
export PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR=1
uv sync --locked --no-dev --group packaging --managed-python --python 3.12.13
python=$work/venv/bin/python
[[ $("$python" -c 'import platform; print(platform.machine())') == "$arch" ]]
version=$("$python" packaging/release_assets.py version)
filename=$("$python" packaging/release_assets.py name "macos-$arch")
"$python" packaging/native_icon.py "$work/icons"
"$python" -m PyInstaller --noconfirm --clean --workpath "$work/build" \
    --distpath "$work/dist" packaging/pyinstaller/ssddr.spec

mkdir -p "$work/stage" "$mount"
ditto "$work/dist/SSDDR.app" "$work/stage/SSDDR.app"
ln -s /Applications "$work/stage/Applications"
hdiutil create -quiet -volname SSDDR -format UDZO -srcfolder "$work/stage" "$work/$filename"
hdiutil verify "$work/$filename"
hdiutil attach -quiet -nobrowse -readonly -mountpoint "$mount" "$work/$filename"
mounted=1
test "$(readlink "$mount/Applications")" = /Applications
app=$mount/SSDDR.app
exe=$app/Contents/MacOS/ssddr
codesign --verify --deep --strict "$app"
test "$(lipo -archs "$exe")" = "$arch"
for filename_pattern in 'libqcocoa.dylib' 'onnxruntime_pybind11_state*.so'; do
    binary=$(find "$app/Contents/Frameworks" -type f -name "$filename_pattern" -print -quit)
    test -n "$binary"
    lipo "$binary" -verify_arch "$arch"
    otool -L "$binary"
done
test -s "$app/Contents/Resources/documentation/README.md"
test -s "$app/Contents/Resources/licenses/SSDDR/LICENSE"
"$python" - "$app" "$version" <<'PY'
from pathlib import Path
import plistlib
import sys

app = Path(sys.argv[1])
with (app / "Contents/Info.plist").open("rb") as stream:
    info = plistlib.load(stream)
for key, expected in {
    "CFBundleIdentifier": "pl.umk.astro.ssddr",
    "CFBundleShortVersionString": sys.argv[2],
    "CFBundleVersion": sys.argv[2],
    "CFBundleIconFile": "ssddr.icns",
    "CFBundlePackageType": "APPL",
}.items():
    if info.get(key) != expected:
        raise SystemExit(f"Unexpected {key}: {info.get(key)!r}")
if (app / "Contents/Resources" / info["CFBundleIconFile"]).read_bytes()[:4] != b"icns":
    raise SystemExit("Missing native application icon")
PY
"$python" packaging/verify_frozen.py "$exe" --astronomy "${SSDDR_ASTRONOMY:-if-available}" \
    --licenses "$app/Contents/Resources/licenses"
"$python" packaging/compliance/collect.py "$mount" "macos-$arch" dist/evidence "$work/$filename"
hdiutil detach "$mount"
mounted=0
mkdir -p dist/installers
mv "$work/$filename" "dist/installers/$filename"
