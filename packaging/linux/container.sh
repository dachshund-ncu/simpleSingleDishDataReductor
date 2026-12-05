#!/usr/bin/env bash
# Build and verify in separate rootless containers of the requested release.
set -euo pipefail

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
cd "$root"
target=${1:?Usage: packaging/linux/container.sh ubuntu22.04|ubuntu24.04|ubuntu26.04|fedora44|fedora45}
case "$target" in
    ubuntu22.04|ubuntu24.04|ubuntu26.04) image=docker.io/library/ubuntu:${target#ubuntu} ;;
    fedora44|fedora45) image=registry.fedoraproject.org/fedora:${target#fedora} ;;
    *) echo "Unknown Linux target: $target" >&2; exit 2 ;;
esac
[[ $(uname -m) == x86_64 ]]
[[ $(podman info --format '{{.Host.Security.Rootless}}') == true ]]
filename=$(python3 packaging/release_assets.py name "$target")
version=$(python3 packaging/release_assets.py version)
epoch=$(git log -1 --format=%ct)
mkdir -p "$root/dist/installers"
pending=$root/dist/$target/pending
work=$(mktemp -d "$root/dist/.linux.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

# Snapshot tracked and new source files, including hydrated LFS objects. The
# build cannot see a developer's venv, previous installers or Git credentials.
git ls-files -z --cached --others --exclude-standard |
    tar --null -T - -cf "$work/source.tar"
mkdir -p "$work/tools/linux"
cp packaging/linux/{container-entry,ubuntu-runtime}.sh "$work/tools/linux/"

common=(--rm --security-opt label=disable --env "SSDDR_TARGET=$target"
        --env "SSDDR_INSTALLER=$filename" --env "SSDDR_VERSION=$version"
        --env "SOURCE_DATE_EPOCH=$epoch")
if [[ ${2:-} == --verify-only ]]; then
    cp "$pending/$filename" "$work/$filename"
else
    podman run "${common[@]}" --volume "$work:/out:rw" \
        "$image" bash /out/tools/linux/container-entry.sh build
    mkdir -p "$pending"
    cp "$work/$filename" "$pending/$filename.tmp"
    mv "$pending/$filename.tmp" "$pending/$filename"
fi

cache=()
if [[ -n ${SSDDR_ASTROPY_CACHE:-} ]]; then
    cache=(--volume "$(realpath "$SSDDR_ASTROPY_CACHE/astropy"):/astro-cache/astropy:ro"
           --env SSDDR_ASTROPY_CACHE=/astro-cache)
fi
podman run "${common[@]}" "${cache[@]}" --env "SSDDR_ASTRONOMY=${SSDDR_ASTRONOMY:-if-available}" \
    --volume "$work:/out:ro" \
    "$image" bash /out/tools/linux/container-entry.sh verify
mv "$work/$filename" "$root/dist/installers/$filename"
rm -f -- "$pending/$filename"
