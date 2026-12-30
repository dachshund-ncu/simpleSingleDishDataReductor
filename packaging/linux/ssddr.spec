# The payload contains upstream binaries and is already built. Preserve its
# ELF layout and bytecode, while keeping RPM's ELF dependency generators active.
%global __os_install_post %{nil}
%global debug_package %{nil}
%global __provides_exclude_from ^/opt/ssddr/

Name:           ssddr
Version:        %{ssddr_version}
Release:        %{ssddr_release}%{?dist}
Summary:        Reduce single-dish radio telescope observations
License:        GPL-3.0-only AND LGPL-3.0-only AND GPL-2.0-or-later AND (GPL-3.0-or-later WITH GCC-exception-3.1) AND LGPL-2.1-or-later AND MIT AND ISC AND BSD-2-Clause AND BSD-3-Clause AND 0BSD AND PSF-2.0 AND Python-2.0.1 AND Apache-2.0 AND MPL-2.0 AND Zlib AND BSL-1.0 AND CC-BY-4.0 AND CC0-1.0 AND CFITSIO AND bzip2-1.0.6 AND Unicode-DFS-2016 AND FTL AND IJG AND Libpng-2.0
URL:            https://github.com/dachshund-ncu/simpleSingleDishDataReductor
Packager:       Michał Durjasz <md@astro.umk.pl>
Source0:        ssddr.tar
Source1:        ssddr.desktop
Source2:        deathstardeleter.svg
ExclusiveArch:  x86_64
# Used by TLS, Qt's X11 keyboard support and graphics plugins loaded at runtime.
Requires:       ca-certificates
Requires:       xdg-utils
Requires:       xkeyboard-config
Requires:       libglvnd-glx%{?_isa}
Requires:       libglvnd-egl%{?_isa}
Requires:       libxkbcommon-x11%{?_isa}
Requires:       dejavu-sans-fonts

%description
Simple Single Dish Data Reductor processes spectral observations from the
Nicolaus Copernicus University 32 m radio telescope. It supports manual
and model-assisted reduction and FITS export. This package includes
the Python runtime and the graphical and headless SSDDR interfaces.

%prep
%setup -q -n ssddr

%install
install -d %{buildroot}/opt/ssddr %{buildroot}%{_bindir}
cp -a ssddr _internal %{buildroot}/opt/ssddr/
ln -s ../../opt/ssddr/ssddr %{buildroot}%{_bindir}/ssddr
install -Dm644 %{SOURCE1} %{buildroot}%{_datadir}/applications/ssddr.desktop
install -Dm644 %{SOURCE2} %{buildroot}%{_datadir}/icons/hicolor/scalable/apps/pl.umk.astro.ssddr.svg
install -d %{buildroot}%{_licensedir}/%{name}
mv %{buildroot}/opt/ssddr/_internal/licenses/* %{buildroot}%{_licensedir}/%{name}/
rmdir %{buildroot}/opt/ssddr/_internal/licenses

%files
/opt/ssddr
%{_bindir}/ssddr
%{_datadir}/applications/ssddr.desktop
%{_datadir}/icons/hicolor/scalable/apps/pl.umk.astro.ssddr.svg
%license %{_licensedir}/%{name}
