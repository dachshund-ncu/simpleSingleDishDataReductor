#!/usr/bin/env bash
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
output=$root/dist/fedora44
standalone=$output/standalone/ssddr

if [[ ${1:-} == clean ]]; then
    rm -rf -- "$output"
    exit
fi

source /etc/os-release
if [[ $ID != fedora || $VERSION_ID != 44 || $(uname -m) != x86_64 ]]; then
    echo "Build this distribution on Fedora 44 x86_64." >&2
    exit 1
fi

export UV_GIT_LFS=true
export SOURCE_DATE_EPOCH="${SOURCE_DATE_EPOCH:-$(git -C "$root" log -1 --format=%ct)}"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd -- "$root"
desktop=scripts/pl.umk.astro.ssddr.desktop.in
icon_resource=simpleSingleDishDataReductor/UI/icons/deathstardeleter.svg

case ${1:-} in
    standalone)
        export UV_PROJECT_ENVIRONMENT="$work/venv"
        export PYINSTALLER_CONFIG_DIR="$work/pyinstaller"
        export PYTHONHASHSEED=0
        uv sync --locked --no-dev --group packaging --managed-python --python 3.12.13
        uv run --locked --no-sync pyinstaller --noconfirm --clean \
            --workpath "$work/build" --distpath "$output/standalone" \
            packaging/pyinstaller/ssddr.spec
        cmp -- "src/$icon_resource" "$standalone/_internal/$icon_resource"
        mkdir -p -- "$work/data"
        cd -- "$work"
        "$standalone/ssddr" --version
        XDG_CONFIG_HOME="$work/config" XDG_DATA_HOME="$work/data" XDG_CACHE_HOME="$work/cache" \
            "$standalone/ssddr" --headless models status
        ;;
    rpm)
        release=${2:-1}
        if [[ ! $release =~ ^[0-9]+(\.[0-9]+)*$ ]]; then
            echo "Use a numeric RPM release, such as 1 or 1.1." >&2
            exit 2
        fi
        if [[ ! -x $standalone/ssddr ]]; then
            echo "Build the standalone distribution first." >&2
            exit 1
        fi
        cmp -- "src/$icon_resource" "$standalone/_internal/$icon_resource"
        version=$(cd -- "$work" && "$standalone/ssddr" --version)
        if [[ ! $version =~ ^[0-9]+(\.[0-9]+)*$ ]]; then
            echo "Cannot determine a numeric RPM version from the standalone application." >&2
            exit 1
        fi
        mkdir -p -- "$work/SOURCES"
        tar -C "$output/standalone" -cf "$work/SOURCES/ssddr.tar" ssddr
        sed 's|@SSDDR_EXEC@|/usr/bin/ssddr|' "$desktop" > "$work/SOURCES/ssddr.desktop"
        cp -- "$standalone/_internal/$icon_resource" "$work/SOURCES/"
        desktop-file-validate "$work/SOURCES/ssddr.desktop"
        # RPM must resolve system libraries, but private SONAMEs are resolved
        # by the frozen executable and are invisible to other applications.
        private_libs=$(find "$standalone/_internal" -type f -name '*.so*' \
            -exec /usr/lib/rpm/elfdeps --provides --soname-only {} + |
            sed 's/(.*//; s/\./[.]/g' | sort -u | paste -sd '|')
        rpmbuild -bb --target x86_64 --define "_topdir $work" \
            --define "_tmppath $work" --define "source_date_epoch_from_changelog 0" \
            --define "_binary_payload w9.zstdio" \
            --define "__requires_exclude ^($private_libs)[(]" \
            --define "ssddr_version $version" --define "ssddr_release $release" packaging/linux/ssddr.spec
        mkdir -p -- "$output/rpm/x86_64"
        mv -- "$work"/RPMS/x86_64/*.rpm "$output/rpm/x86_64/"
        ;;
    *)
        echo "Usage: $0 {standalone|rpm [release]|clean}" >&2
        exit 2
        ;;
esac
