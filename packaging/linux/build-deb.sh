#!/usr/bin/env bash
set -euo pipefail

standalone=${1:?}
work=${2:?}
output=${3:?}
target=${4:?}
source /etc/os-release
source packaging/linux/ubuntu-runtime.sh

version=$(python3 packaging/release_assets.py version)
filename=$(python3 packaging/release_assets.py name "$target")
test "$("$standalone/ssddr" --version)" = "$version"
icon=simpleSingleDishDataReductor/UI/icons/deathstardeleter.svg
cmp "src/$icon" "$standalone/_internal/$icon"

stage=$work/deb
install -d "$stage/opt/ssddr" "$stage/usr/bin" "$stage/DEBIAN"
cp -a "$standalone/." "$stage/opt/ssddr/"
ln -s ../../opt/ssddr/ssddr "$stage/usr/bin/ssddr"
desktop=$stage/usr/share/applications/ssddr.desktop
install -d "$(dirname "$desktop")"
sed 's|@SSDDR_EXEC@|/usr/bin/ssddr|' scripts/pl.umk.astro.ssddr.desktop.in > "$desktop"
desktop-file-validate "$desktop"
install -Dm644 "src/$icon" "$stage/usr/share/icons/hicolor/scalable/apps/pl.umk.astro.ssddr.svg"

doc=$stage/usr/share/doc/ssddr
install -d "$doc"
{
    printf '%s\n\n' 'The following MIT license covers the original SSDDR source code.' \
        'The standalone package includes PyQt6, Qt and other third-party components.' \
        'See licenses/THIRD_PARTY_NOTICES.md for their terms and source availability.'
    cat LICENSE
} > "$doc/copyright"
ln -s /opt/ssddr/_internal/licenses "$doc/licenses"
installed_size=$(du -sk "$stage" | cut -f1)
depends=$(printf '%s, ' "${ubuntu_runtime[@]}")
cat > "$stage/DEBIAN/control" <<CONTROL
Package: ssddr
Version: $version-1
Architecture: amd64
Section: science
Priority: optional
Maintainer: Michał Durjasz <md@astro.umk.pl>
Homepage: https://github.com/dachshund-ncu/simpleSingleDishDataReductor
Installed-Size: $installed_size
Depends: ${depends%, }
Description: Reduce single-dish radio telescope observations
 SSDDR processes spectra from the Nicolaus Copernicus University 32 m radio
 telescope. It supports manual and model-assisted reduction and FITS export.
 This package includes the Python runtime and graphical and headless interfaces.
CONTROL

compression=zstd
if [[ $VERSION_ID == 22.04 ]]; then
    compression=gzip
fi
dpkg-deb -Z"$compression" --build --root-owner-group "$stage" "$work/$filename"
mkdir -p "$output"
mv "$work/$filename" "$output/$filename"
