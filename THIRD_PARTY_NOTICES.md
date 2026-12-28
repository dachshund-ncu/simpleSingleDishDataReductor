# SSDDR third-party notices and source availability

The [MIT license](LICENSE), with the existing 2022 Jamnik zagłady copyright
notice, covers SSDDR's original source code. Third-party components and data
retain their own terms. A standalone SSDDR build using the public PyQt6
wheels is a combined application that must be distributed under GPLv3
terms as a whole. MIT is compatible with GPLv3, so SSDDR's original code can
retain its MIT grant and copyright notice. The PyQt commercial option would
require appropriate rights and a different PyQt build. It would leave the
independent GPL obligations of barycorrpy and fitsio in place.
[Riverbank licensing](https://www.riverbankcomputing.com/software),
[GPLv3 and MIT compatibility](https://www.gnu.org/licenses/license-list.html#Expat)

[Automated release preparation](packaging/compliance/README.md) records
the installed payload, source checksums and outstanding reviews. A generated
inventory or an unchanged technical baseline does not grant permission.
The [1.44.1 native checks](packaging/compliance/records/d870ee28f9f00b5c762aeadbc9c74e997f096bae.md)
cover the tagged builds, including Windows runtime differences.

## Where to find the notices

| Distribution | Notice location |
| --- | --- |
| Source archive | Root notice, `LICENSE`, `packaging/licenses/`, and notices beside assets under `src/` |
| Python wheel | The wheel's `.dist-info/licenses/` and notices beside the packaged assets |
| Fedora RPM | `/usr/share/licenses/ssddr/` |
| Ubuntu DEB | `/opt/ssddr/_internal/licenses/`, also linked from `/usr/share/doc/ssddr/licenses` |
| Windows Setup | `_internal\licenses` below the SSDDR installation directory |
| macOS DMG | `SSDDR.app/Contents/Resources/licenses/` |
| Uninstalled Linux onedir bundle | `ssddr/_internal/licenses/` |

Standalone notice directories contain the upstream notice files collected
from the actual build, supplemental notices and `bundle-inventory.json`.
The inventory lists the distribution versions detected in the frozen
analysis, their copied notices, the managed Python build when available, and
the native payload paths before platform installation. The frozen SALSA
distribution also includes its Git source metadata. The runtime smoke test
checks the reported revision against the SSDDR lockfile. An empty notice list
requires review. Wheel notices and the
inventory need to be supplemented by the applicable upstream notices for
code nested in native libraries or supplied by the installer. Artifact
paths and wheel versions should be reconciled against the exact release
inputs in [uv.lock](uv.lock).

## Standalone software

| Component | Terms and scope |
| --- | --- |
| PyQt6 6.11.0 and PyQt6-sip 13.11.1 | GPL-3.0-only bindings and BSD-2-Clause SIP runtime, respectively. Their respective wheel notices are included. |
| PyQt6-Qt6 6.11.0 | The wheel supplies Qt on LGPLv3 terms. The Linux payload contains Qt Core, D-Bus, GUI, Network, OpenGL, OpenGLWidgets, PDF, SVG, SVGWidgets, Test, Wayland and Widgets, along with platform support libraries, image and other plugins, and translations. Bundles with Qt PDF include the referenced PDFium, Chromium and related notices from the exact Qt WebEngine source revision. Use each target inventory to check the remaining Qt attribution pages against the matching source and SBOMs. [Qt licensing](https://doc.qt.io/qt-6.11/licensing.html), [Qt third-party code](https://doc.qt.io/qt-6.11/licenses-used-in-qt.html), [Qt PDF licensing](https://doc.qt.io/qt-6.11/qtpdf-licensing.html) |
| ncu-salsa-rt4 0.5.0 | MIT, copyright 2026 Jamnik zagłady and copyright 2022 Jamnik zagłady for SSDDR-derived scientific code. The pinned package contains the RAW reader and the scientific reduction and supplied-product FITS APIs. The installed package excludes the test observation archives, example FITS files and flags. Review the rights to those assets separately before mirroring the full repository. [Pinned SALSA license](https://github.com/dachshund-ncu/ncu-salsa-rt4/blob/4417ed7c77b80c987002cd9e65f8da6b0fc64d6d/LICENSE) |
| barycorrpy 0.5.0 and fitsio 1.4.2 | GPLv3 and GPL-2.0-or-later respectively, verified in distribution metadata and notices. Use fitsio under GPLv3 for the combination. Barycorrpy includes a PINT-derived module under the referenced PINT license. The fitsio source archive contains CFITSIO 4.6.4 with its own NASA notice. The Linux fitsio wheel also supplies an app-local bzip2 1.0.6 library. [Pinned barycorrpy fork](https://github.com/dachshund-ncu/barycorrpy/tree/3251953265fe65344a8fa3e4e8ee374ce883a955), [PINT license](https://github.com/nanograv/PINT/blob/ea1c3b9f71c06a73d6613d647770b99924f7c9bf/LICENSE.md), [fitsio](https://pypi.org/project/fitsio/1.4.2/), [CFITSIO](https://heasarc.gsfc.nasa.gov/fitsio/) |
| NumPy 2.4.2, SciPy 1.17.0, pandas 3.1.2, Astropy 7.2.0, astroquery 0.4.11 | BSD-3-Clause project licenses, with additional component notices in the wheels. On Linux, NumPy and SciPy ship OpenBLAS/LAPACK and GNU Fortran and quadmath libraries. Observe the GCC Runtime Library Exception for the relevant GCC binaries and the LGPL terms for libquadmath, including its source obligations. Check the different numerical-library payloads and notices on macOS and Windows. [NumPy wheel licensing](https://numpy.org/doc/stable/license.html), [SciPy license](https://github.com/scipy/scipy/blob/v1.17.0/LICENSE.txt) |
| PyQtGraph 0.14.0, ONNX Runtime | MIT, with separate PyQtGraph color map and ONNX Runtime third-party notices. The Intel macOS wheel uses ONNX Runtime 1.23.2. The other locked standalone builds use 1.32.0. The ONNX Runtime grant covers the inference engine. The model weights have separate provenance below. [PyQtGraph license](https://github.com/pyqtgraph/pyqtgraph/blob/pyqtgraph-0.14.0/LICENSE.txt), [ONNX Runtime](https://github.com/microsoft/onnxruntime) |
| Certificate bundle and other MPL code | certifi 2026.1.4 is MPL-2.0. The covered source is available from the [matching certifi source distribution](https://pypi.org/project/certifi/2026.1.4/#files) under the MPL. Apply equivalent source notice and availability to any MPL-covered Qt or other vendored components actually shipped. [MPL §3.2](https://www.mozilla.org/en-US/MPL/2.0/) |
| Other Python distributions | The Linux analysis includes the Astropy IERS data package, PyERFA, jplephem, PyVO, requests, urllib3, idna, charset-normalizer, beautifulsoup4, soupsieve, html5lib, keyring and its platform dependencies, PyYAML, packaging, platformdirs, filelock, python-dateutil, mpmath, six and Werkzeug. Consult the per-target inventory for optional imports and all transitive packages, including the platform-specific keyring stack and any ONNX Runtime Python dependencies it freezes. The Linux analysis does not freeze the installed validators or flatbuffers distributions. The wheel notices are supplemented with the corresponding license for embedded libyaml and cryptography's OpenSSL. The locked flatbuffers and webencodings wheels omit license files. The matching upstream license is included when those packages are frozen. |
| CPython 3.12.13 | The standalone builds ship managed CPython, which carries the PSF and historical Python terms. Preserve the CPython notice and identify components incorporated by the exact python-build-standalone build, such as OpenSSL, SQLite, libffi and compression libraries, from its build metadata and the payload. [CPython license](https://docs.python.org/3.12/license.html), [python-build-standalone](https://github.com/astral-sh/python-build-standalone) |
| PyInstaller 6.21.0 and community hooks | GPL-2.0-or-later build tooling with an explicit bootloader/loader exception for distributing the frozen executable. Runtime hooks are Apache-2.0. The exception applies to PyInstaller's embedded pieces and leaves dependency licenses in force. uv, Hatchling, PyInstaller's build analysis and dependency tools, pytest, pandas type stubs and lint tools are development or packaging inputs. The bootloader and any embedded runtime hooks are the shipped PyInstaller pieces. [PyInstaller license](https://github.com/pyinstaller/pyinstaller/blob/v6.21.0/COPYING.txt), [community hooks license](https://github.com/pyinstaller/pyinstaller-hooks-contrib/blob/v2026.10/LICENSE) |

### Platform runtime

- **Linux** bundles the private wheel libraries. Qt's app-local ICU 73.2
  carries the Unicode notice and its bundled third-party notices. The native
  package resolves system libraries such as glibc, X11/Wayland, GL/EGL,
  fontconfig and the system TLS backend as operating-system packages. The
  separate RPM and DEB dependency lists describe those requirements. Review
  the final ELF payload and the Qt module and plugin licenses for each
  distribution.
- **Windows x86_64** packages Python and wheel DLLs, the Qt Windows platform
  plugin, ONNX Runtime and the app-local Microsoft CRT files
  `msvcp140.dll`, `msvcp140_1.dll`, `msvcp140_2.dll`, `vcruntime140.dll` and
  `vcruntime140_1.dll` checked in the installed application. Confirm each
  DLL's origin, applicable Microsoft redistributable terms and eligibility
  of the distributor. Record the exact Inno Setup 6 compiler engine version and retain its
  required notices in the generated installer and uninstaller.
  [Microsoft redistribution terms](https://learn.microsoft.com/en-us/cpp/windows/redistributing-visual-cpp-files),
  [Inno Setup 6 license](https://github.com/jrsoftware/issrc/blob/is-6_6_1/license.txt)
- **macOS** packages Python, Qt frameworks and plugins including Cocoa, and
  native numerical and ONNX libraries from the selected wheels. Apple system
  frameworks resolve from macOS. Review the arm64 and x86_64 Mach-O payloads
  independently and verify the LGPL replacement procedure with the app
  bundle's ad-hoc signature.

## Models, data and artwork

| Item | Provenance and release status |
| --- | --- |
| Factory scan and final-spectrum ONNX weights | Bundle 0.1.0 from RT32 Spectral Classifier `run_001`. Both files match the original bundle byte for byte and the manifest SHA-256 values. The training repo has an MIT notice. The export includes provenance and dataset IDs but has no explicit weights or dataset grant. Obtain written confirmation from the model rights holder covering both weight files and confirm that the training data and annotation terms permit that distribution. [Factory attribution](src/simpleSingleDishDataReductor/ml/factory/ATTRIBUTION.md) |
| Downloaded model bundles | The configured catalog links to separate ZIP files. The inspected 0.11.0 archive matches the catalog's size and SHA-256, contains the same two ONNX files, and carries no license notice. Confirm explicit terms per ZIP before publishing or mirroring model releases through the official channel. Users' local model imports retain their own terms. |
| Calibration | SSDDR ships `caltabPaths.ini` with M- and X-band table endpoints and band bounds. Table contents are downloaded into a snapshot under persistent application data or imported by the user. The four configured downloads were inspected and carry no attribution or license text. Confirm the table owners' terms for operating the public download channel and for any future bundling or mirror. The current installers carry no calibration table snapshots. |
| Astronomy resources | The bundle includes Astropy/Astropy IERS data and their notices, barycorrpy's `hip2.dat` from the new Hipparcos reduction, and the astroquery Simbad schema JSON. The Hipparcos catalogue requires separate review against the catalogue holder's conditions, including any downstream grant via CDS. Confirm permission to redistribute that file. IERS B accessed by the reader and the JPL DE430 kernel are fetched into the user's Astropy cache and are outside the installer payload. Apply the providers' data terms to any future offline cache redistribution. [Hipparcos I/311](https://vizier.cfa.harvard.edu/viz-bin/VizieR?-source=I/311), [CDS terms](https://cds.unistra.fr/legals/), [IERS in Astropy](https://docs.astropy.org/en/stable/utils/iers.html), [JPL DE430](https://naif.jpl.nasa.gov/pub/naif/generic_kernels/spk/planets/) |
| Observation fixtures | SSDDR checkouts and source distributions contain the RT32 observation archives under `tests/sample_data*`. Standalone builds use selected fixtures at build verification time and omit them from installers. Obtain the data owner's approval for public source-archive distribution and retain any required scientific credits. |
| Font Awesome and Lucide icons | Font Awesome Free 6.7.2 SVG icons are CC BY 4.0, copyright 2025 Fonticons, Inc. SSDDR applies its own colors. Lucide and Feather-derived icons retain their ISC and MIT notices. [Font Awesome Free license](https://fontawesome.com/license/free), [Lucide license](https://lucide.dev/license) |
| NCU logo and screenshots | The unmodified NCU mark matches RT4SV++ revision `d9a81eb`. The retained upstream MIT notice documents the source. Confirm current NCU brand and trademark permission, including in the README screenshots. [NCU branding attribution](src/simpleSingleDishDataReductor/UI/branding/README.md) |

### Logo and visual identity

The SSDDR logo and application icon were designed by
[Oliwia Binkowska-Durjasz](https://www.behance.net/gallery/246442747/Bookfolio-Oliwia-Binkowska-Durjasz).

Copyright © Oliwia Binkowska-Durjasz. All rights reserved.

The artwork is excluded from the MIT license covering SSDDR's original source code.

The maintainer confirmed the artist's ownership of the logo and
`deathstardeleter.svg`, which each native package uses. The original
artwork was created using CorelDRAW. The SVG identifies the Home & Student
edition. Redistribution permission remains pending explicit confirmation.
Check any applicable tool terms separately. The NCU mark has its own
attribution and permissions.

## Corresponding Source for a public release

The release maintainer must approve the distribution of the combined binary
under GPLv3, while retaining the MIT license for SSDDR's original source.
Obtain the outstanding asset, data and platform permissions above or agree
on lawful alternatives before publication. Source archives and Python wheels
also carry assets that require clearance.

For downloads, use GPLv3 §6(d). Put the exact machine-readable corresponding
source alongside the installers, with equally accessible downloads at no
additional charge. If source lives on a separate server, provide clear
directions next to the binaries and maintain equivalent availability while
the binaries are offered. Provide the exact SSDDR revision and build inputs,
including the lockfile, installer definitions and build scripts, materialized
Git LFS inputs as applicable, and matching corresponding source for covered
components such as PyQt6, barycorrpy, fitsio and Qt. Include exact patches,
configuration, interface definitions and build and installation scripts
needed for the shipped versions. Identify matching source for redistributed
GCC and LGPL libraries and MPL-covered portions. Cross-check source against
the build artifacts for each target. Generic repository links and GitHub's
automatic source archive cover only part of this material.
[PyQt6 6.11.0 source distribution](https://pypi.org/project/PyQt6/6.11.0/#files),
[Qt 6.11.0 module sources](https://download.qt.io/official_releases/qt/6.11/6.11.0/submodules/)

For Qt and other LGPL libraries, include the required prominent library
notice and GPL/LGPL texts, allow modification and reverse engineering for
debugging those modifications, and verify that the application runs with
user-replaced, interface-compatible libraries or provide the applicable
relinking materials. Supply installation information if required for a User
Product. For macOS, document any signing steps recipients need to use a
modified library. Keep upstream attribution and change notices for all
components and include the approved combined-license notice with the
published release. [GPLv3 §§1, 5 and 6](https://www.gnu.org/licenses/gpl-3.0.html),
[LGPLv3 §4](https://www.gnu.org/licenses/lgpl-3.0.html),
[Qt open-source obligations](https://www.qt.io/development/open-source-lgpl-obligations)
