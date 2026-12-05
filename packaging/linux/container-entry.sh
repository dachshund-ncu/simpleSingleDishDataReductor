#!/usr/bin/env bash
set -euo pipefail

source /etc/os-release
test "$ID$VERSION_ID" = "$SSDDR_TARGET"
test "$(uname -m)" = x86_64
export DEBIAN_FRONTEND=noninteractive

if [[ $1 == build ]]; then
    if [[ $ID == ubuntu ]]; then
        source /out/tools/linux/ubuntu-runtime.sh
        apt-get update
        apt-get install -y --no-install-recommends "${ubuntu_runtime[@]}" \
            curl git git-lfs gcc binutils libc6-dev \
            desktop-file-utils passwd
    else
        dnf install -y curl-minimal git git-lfs python3 gcc binutils glibc-devel \
            rpm-build desktop-file-utils shadow-utils tar \
            libglvnd-glx libglvnd-egl libxkbcommon-x11 xcb-util-cursor \
            xcb-util-image xcb-util-keysyms xcb-util-renderutil xcb-util-wm \
            libX11-xcb libwayland-client libwayland-cursor dejavu-sans-fonts xkeyboard-config \
            fontconfig freetype dbus-libs glib2
    fi
    # Ubuntu 22.04 has Python 3.10 as its system Python. Use the same managed
    # CPython for package metadata and freezing on every Linux release.
    curl --fail --silent --show-error --location https://astral.sh/uv/0.11.7/install.sh |
        env UV_UNMANAGED_INSTALL=/usr/local/bin sh
    useradd --create-home builder
    install -d -o builder /home/builder/source
    tar --no-same-owner -xf /out/source.tar -C /home/builder/source
    chown -R builder /home/builder/source
    cd /home/builder/source
    runuser -u builder -- git lfs install --skip-repo
    runuser -u builder -- uv python install 3.12.13
    runuser -u builder -- bash -ec '
        export PATH="$(dirname "$(uv python find --managed-python 3.12.13)"):$PATH"
        packaging/linux/build.sh standalone
        case "$SSDDR_INSTALLER" in
            *.deb) packaging/linux/build.sh deb ;;
            *.rpm) packaging/linux/build.sh rpm ;;
        esac
    '
    find "dist/$SSDDR_TARGET" -name "$SSDDR_INSTALLER" -type f -exec cp '{}' /out/ \;
    test -s "/out/$SSDDR_INSTALLER"
else
    package=/out/$SSDDR_INSTALLER
    if [[ $ID == ubuntu ]]; then
        test "$(dpkg-deb -f "$package" Package)" = ssddr
        test "$(dpkg-deb -f "$package" Version)" = "$SSDDR_VERSION-1"
        test "$(dpkg-deb -f "$package" Architecture)" = amd64
        dpkg-deb --info "$package"
        apt-get update
        apt-get install -y --no-install-recommends "$package" curl python3 xvfb xauth desktop-file-utils passwd
    else
        test "$(rpm -qp --qf '%{NAME} %{VERSION}-%{RELEASE} %{ARCH}' "$package")" = \
            "ssddr $SSDDR_VERSION-1.fc$VERSION_ID x86_64"
        rpm -qip "$package"
        rpm -qpR "$package"
        dnf install -y "$package" python3 xorg-x11-server-Xvfb xorg-x11-xauth desktop-file-utils shadow-utils diffutils
    fi
    # Package dependency installation above precedes the smoke test. Ubuntu
    # 22.04's Python 3.10 needs the verifier's managed Python 3.12.
    if [[ $ID == ubuntu && $VERSION_ID == 22.04 ]]; then
        curl --fail --silent --show-error --location https://astral.sh/uv/0.11.7/install.sh |
            env UV_UNMANAGED_INSTALL=/usr/local/bin sh
    fi
    useradd --create-home verifier
    install -d -o verifier /home/verifier/source
    tar --no-same-owner -xf /out/source.tar -C /home/verifier/source
    chown -R verifier /home/verifier/source
    cd /home/verifier/source
    desktop=/usr/share/applications/ssddr.desktop
    desktop-file-validate "$desktop"
    grep -Fx 'Exec=/usr/bin/ssddr' "$desktop"
    grep -Fx 'Categories=Science;Astronomy;' "$desktop"
    grep -Fx 'Icon=pl.umk.astro.ssddr' "$desktop"
    cmp src/simpleSingleDishDataReductor/UI/icons/deathstardeleter.svg \
        /usr/share/icons/hicolor/scalable/apps/pl.umk.astro.ssddr.svg
    if [[ $ID == ubuntu ]]; then
        # Ubuntu's minimal image can discard documentation at install time.
        tail -n "$(wc -l < LICENSE)" /usr/share/doc/ssddr/copyright | cmp LICENSE -
        licenses=/opt/ssddr/_internal/licenses
        dpkg-deb --fsys-tarfile "$package" |
            tar -tvf - ./usr/share/doc/ssddr/licenses | grep -F -- " ./usr/share/doc/ssddr/licenses -> $licenses"
        dpkg-deb --fsys-tarfile "$package" |
            tar -xOf - ".$licenses/SSDDR/LICENSE" | cmp LICENSE -
    else
        licenses=/usr/share/licenses/ssddr
        cmp LICENSE "$licenses/SSDDR/LICENSE"
    fi
    for path in /opt/ssddr/_internal/documentation/README.md \
        /opt/ssddr/_internal/PyQt6/Qt6/plugins/platforms/libqxcb.so; do
        if [[ ! -s $path ]]; then
            echo "Missing installed resource: $path" >&2
            exit 1
        fi
    done
    if [[ -n ${SSDDR_ASTROPY_CACHE:-} ]]; then
        mkdir -p /home/verifier/astro-cache
        cp -a "$SSDDR_ASTROPY_CACHE/astropy" /home/verifier/astro-cache/
        chown -R verifier /home/verifier/astro-cache
        export SSDDR_ASTROPY_CACHE=/home/verifier/astro-cache
    fi
    runner=(python3)
    if [[ $ID == ubuntu && $VERSION_ID == 22.04 ]]; then
        runuser -u verifier -- uv python install 3.12.13
        runner=("$(runuser -u verifier -- uv python find --managed-python 3.12.13)")
    fi
    runuser -u verifier -- xvfb-run -a "${runner[@]}" packaging/verify_frozen.py /usr/bin/ssddr \
        --qt-platform xcb --astronomy "$SSDDR_ASTRONOMY" --licenses "$licenses"
fi
