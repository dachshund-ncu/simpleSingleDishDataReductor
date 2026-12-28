# SSDDR @VERSION@ standalone distribution

Copyright (c) 2022 Jamnik zagłady. The combined standalone application is
offered under the GNU General Public License version 3. SSDDR’s original
source retains the MIT grant in LICENSE. Third-party components retain
their own terms and notices. No warranty is provided to the extent
permitted by law. See SOURCE_DOWNLOADS.md for source, build and installation
instructions. No additional restriction on modifying or reverse engineering
the application to debug library modifications is imposed.

## License copies and attribution

Extract ssddr-@VERSION@-licenses.tar.gz. Each target directory reproduces
its installed license directory. See SSDDR/LICENSE for the MIT grant,
PyQt6 for GPLv3, PyQt6-Qt6 for LGPLv3 and Qt PDF credits, GCC/LGPL-2.1
where quadmath is shipped and the NumPy and SciPy notices for applicable
GCC exceptions. Also see the Qt directory for upstream attribution catalogs and license texts,
the top-level Inno, LLVM, Mesa, OpenSSL and zlib
texts and the Python build project's component licenses. Some upstream
texts cover optional components. The inventory identifies installed files.

* PyQt6 is GPLv3. Qt is dynamically linked under LGPLv3. The included
  modules derive from Qt Base, SVG, Image Formats, translations, Wayland
  where present and WebEngine for Qt PDF. Retain the accompanying third-party
  credits, including the PDFium and Chromium notices.
* barycorrpy uses GPLv3 with separate PINT credits. fitsio uses
  GPL-2.0-or-later, exercised here under version 3. Its source includes
  CFITSIO with NASA credits and build patches. SALSA is MIT.
* The GCC Runtime Library Exception concerns eligible combinations.
  The runtime libraries themselves have their own terms. See the supplied
  GCC source packages and the LGPL-2.1-or-later libquadmath sources.
  certifi's MPL-2.0 source is in the third-party archive.
* PyInstaller’s bootloader exception applies to its bundled loader.
  Runtime hooks carry Apache-2.0 terms. The Inno Setup copyright and links
  remain with the Windows setup and uninstaller.
* Credit for icons, model provenance and the NCU mark appears under SSDDR.
  No trademark endorsement or separate grant over data is implied.

### Factory models

@MODELS@

@ARTWORK@

## Replacing shared libraries

Use a writable backup of the installation on a compatible system.
Keep the architecture, Qt major version, required plugins, library names,
relative links and ABI compatible. Use a matched set when private Qt APIs
are involved. Preserve your original copy for recovery. Run the application
with `--packaging-smoke-test` and check its GUI and FITS messages.

* Linux — copy /opt/ssddr with `cp -a`. Replace corresponding files under
  _internal/PyQt6/Qt6/lib and plugins. Keep top-level symlinks. Use
  `LD_DEBUG=libs ./ssddr --packaging-smoke-test` to confirm which files load.
  For Fortran and quadmath use the exact installed SONAMEs in numpy.libs
  and scipy.libs and preserve dependencies.
* Windows — close SSDDR. In a copy of the installation replace matching
  Qt DLLs in _internal\PyQt6\Qt6\bin and plugins in the adjacent plugins
  directory. Preserve the Microsoft runtimes. Run ssddr.exe from the copy.
* macOS — copy SSDDR.app off the disk image with `ditto`. Preserve the
  Contents/Frameworks/PyQt6/Qt6 layout, framework versions, links and
  install names. Sign changed inner dylibs, plugins and frameworks first,
  then the enclosing application. From its parent directory, for example,
  after replacing an already compatible QtSvg binary run

      codesign --force --sign - SSDDR.app/Contents/Frameworks/PyQt6/Qt6/lib/QtSvg.framework
      codesign --force --sign - SSDDR.app
      codesign --verify --deep --strict SSDDR.app
      SSDDR.app/Contents/MacOS/ssddr --packaging-smoke-test

  This creates a local ad-hoc signature. It provides no notarization or
  guarantee of Gatekeeper acceptance. Follow local security policy.
