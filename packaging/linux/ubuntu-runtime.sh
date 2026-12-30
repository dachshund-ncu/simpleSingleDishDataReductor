# System libraries for the onedir bundle. Qt and wheel libraries ship with SSDDR.
ubuntu_runtime=(
    ca-certificates fonts-dejavu-core hicolor-icon-theme xdg-utils
    libc6 libgcc-s1 libstdc++6 zlib1g
    libdbus-1-3 libegl1 libfontconfig1 libgl1 libx11-xcb1
    libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0
    libxcb-render-util0 libxcb-shape0 libxcb-shm0 libxcb-sync1 libxcb-xfixes0
    libxcb-xinerama0 libxcb-xkb1 libxkbcommon-x11-0
    libwayland-client0 libwayland-cursor0 libwayland-egl1
)
# Ubuntu renamed its GLib binary package in the 64-bit time_t transition.
if [[ $VERSION_ID == 22.04 ]]; then
    ubuntu_runtime+=(libglib2.0-0)
else
    ubuntu_runtime+=(libglib2.0-0t64)
fi
