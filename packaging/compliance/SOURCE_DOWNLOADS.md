# SSDDR @VERSION@ source and installation

Revision `@REVISION@`. Download the following files from the same
[GitHub release](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases)
as the installer. Archives are shared across platforms. A draft may
withhold the resources archive while permissions are pending. A public
release needs all applicable inputs.

* ssddr-@VERSION@-application-sources.tar.gz contains SSDDR code, lock,
  build configuration, CI, packaging and the pinned barycorrpy fork.
* ssddr-@VERSION@-models.tar.gz restores the two factory ONNX weights.
* ssddr-@VERSION@-resources.tar.gz restores the application icon, university
  mark and Hipparcos file at their build paths. Extract both archives
  alongside the application sources before building.
* ssddr-@VERSION@-third-party-sources.tar.gz contains the SALSA package,
  PyQt6, certifi, fitsio including CFITSIO, Qt modules and supplemental
  upstream inputs. See standalone.tar.gz for managed Python build scripts.
* ssddr-@VERSION@-runtime-sources.tar.gz contains GCC sources, spec files,
  patches and a macOS build recipe. See the inventory for applicability.
* Consult ssddr-@VERSION@-source-manifest.json for checksums, upstream URLs
  and revisions, ssddr-@VERSION@-licenses.tar.gz for credits and
  DISTRIBUTION_NOTICES.md for license terms and library replacement.

In an empty directory check `sha256sum -c SOURCE-SHA256SUMS.txt` and
`sha256sum -c SHA256SUMS.txt` for the installers. On macOS use
`shasum -a 256 -c`. On Windows compare each value with
`Get-FileHash FILE -Algorithm SHA256`. Extract each source tarball into
the same directory using `tar -xzf FILE`. Preserve executable bits.

## Rebuild

Install Git, Git LFS, uv 0.11.7 and the target tools in AGENTS.md.
Use a POSIX shell for initialization, including Git Bash on Windows.

```sh
cd ssddr-@VERSION@
git init
git lfs install --local
git add -f .
GIT_COMMITTER_DATE=@@EPOCH@ git -c user.name=Builder -c user.email=builder@example.invalid commit -m 'Local source snapshot'
export UV_GIT_LFS=true
uv sync --locked --no-dev --group packaging --managed-python --python 3.12.13
uv run --locked --no-sync ssddr --version
uv build --wheel
```

The build uses network access to fetch locked wheels and Git revisions.
The local commit supplies timestamps and tracked paths. Its ID differs from
the upstream revision. The archives omit development fixtures and screenshots.
Use the smoke-test skip setting below when building without test observations.
Unset SSDDR_ASTROPY_CACHE. Model inference and supplied FITS tests still run.

* Linux x86_64 with rootless Podman — run
  `SSDDR_ASTRONOMY=skip bash packaging/linux/container.sh ubuntu24.04`.
  Other targets are ubuntu22.04, ubuntu26.04, fedora44 and fedora45.
* macOS 15+ with Xcode tools — run
  `SSDDR_ASTRONOMY=skip bash packaging/macos/build.sh arm64` or use x86_64
  on Intel hardware.
* Native Windows x86_64 with PowerShell 7 and Inno Setup 6 — run
  `pwsh -File packaging/windows/build.ps1 -Astronomy skip` on a disposable
  account without SSDDR installed.

Install from dist/installers with `sudo apt install ./FILE.deb` or
`sudo dnf install ./FILE.rpm`, run Windows Setup, or copy SSDDR.app
from the matching macOS disk image. Start a fresh session.

## Dependency sources

The lock records immutable Git revisions and available wheel digests.
Use the extracted SALSA and barycorrpy directories for editing their
Python packages. Build with `uv build --wheel` inside each directory.
For modifications use a separate development environment and install
the edited wheel after synchronization. PyQt6 uses the supplied SIP project
and a matching qmake. Extract the Qt module archives together and follow
[Qt source build instructions](https://doc.qt.io/qt-6/build-sources.html).
Build Qt Base first and build the additional modules against that prefix.
For Qt PDF see the WebEngine module and its bundled Chromium tree.
Use the RPM spec and patches with `rpmbuild --rebuild FILE.src.rpm` in
the matching CentOS 7 or AlmaLinux 8 build environment. See gcc.rb for
the macOS configure options and gcc-13.4.0.diff for the Homebrew patch.
These are upstream inputs. Platform toolchains and vendor wheel builds
can differ. This is not a claim of byte-identical reproduction.
