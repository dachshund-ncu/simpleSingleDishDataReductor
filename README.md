# SSDDR — Simple Single Dish Data Reductor

SSDDR reduces spectral observations from the Nicolaus Copernicus University
32 m radio telescope in frequency-switch and on-off modes.

- Manage multiple observation archives and resume or revise reductions in one workspace.
- Select a baseband converter (BBC) for each polarization, fit baselines, inspect
  and stack scans, and edit the final spectra.
- Apply flux calibration, inspect LHC, RHC, Stokes I and Stokes V, and export FITS
  products or scan spectra in JSON.
- Run experimental model-assisted reduction from the workspace or command line.

## Install and run

### Fedora 44 x86_64 RPM

From the directory containing the RPM, install it with DNF. Open **Simple Single
Dish Data Reductor** from the Science menu or run `ssddr` in a terminal.

```sh
sudo dnf install ./ssddr-*.fc44.x86_64.rpm
ssddr --headless prepare-astronomy
ssddr --headless --help
```

Run astronomy preparation with internet access as the user who will run SSDDR.
It populates Astropy's user cache with IERS B and the JPL DE430 kernel (about
115 MiB) used by the reader. Astropy also ships IERS and leap-second tables and
may refresh them online. For offline-only use after priming the cache, set
`allow_internet = False` under `[utils.data]` and `auto_download = False` under
`[utils.iers.iers]` in the user's Astropy configuration.

Install a newer RPM with the same DNF command. Run `sudo dnf remove ssddr` to
uninstall. Preferences, astronomy and calibration caches, model bundles, and
FITS products stay in their existing locations.

To build on Fedora 44 x86_64, use uv 0.11.7, Git LFS, `rpm-build`, and
`desktop-file-utils`. The build uses a temporary environment with managed
Python 3.12.13 and the locked packaging group.

```sh
git lfs install
./packaging/linux/build.sh standalone
./packaging/linux/build.sh rpm
```

Artifacts are under `dist/fedora44/standalone/ssddr/` and
`dist/fedora44/rpm/x86_64/`. Use `./packaging/linux/build.sh clean` to remove them.
The RPM carries third-party notices in `/usr/share/licenses/ssddr`.
When redistributing the RPM, also provide the corresponding sources required by
its bundled GPL and LGPL components, including PyQt6, Qt, barycorrpy and fitsio.

To replace the application icon when building from source, replace
`src/simpleSingleDishDataReductor/UI/icons/pl.umk.astro.ssddr.svg` and rebuild.
Qt, the local desktop installer, and the standalone and RPM builds use this
asset.

### Python checkout

From a checkout of the release, use uv 0.11.7 and Git LFS. SSDDR requires
Python 3.11 or newer. The checkout selects Python 3.12 by default.

```sh
git lfs install
export UV_GIT_LFS=true
uv sync --locked
uv run --locked --no-sync ssddr
```

On Linux, you can instead install SSDDR and its application-menu launcher from
the checkout.

```sh
git lfs install
./scripts/ssddr-desktop install
```

Open **Simple Single Dish Data Reductor** from the application menu. Run
`./scripts/ssddr-desktop update` from a newer checkout to upgrade or use
`./scripts/ssddr-desktop uninstall` to remove the launcher and installed tool.

## Reduce an observation

1. Choose **Add observation archives…** and select one or more `.tar.bz2`
   archives. Set the observing mode for each archive and choose **Start reduction**.
2. Check the LHC and RHC BBCs. Inspect scans, fit their baselines, and accept
   scans into the stack. Review and edit the LHC summary, then confirm it and
   repeat for RHC.
3. Choose **Finish reduction** in the RHC summary to publish FITS. Outputs
   default to the directory you launched SSDDR from. Use **Choose FITS
   destination…** to change the path.

Use **Back to workspace** to switch archives. **Resume reduction** restores
in-progress work during the current run. **Review reduction** opens completed
spectra. While the reduction session is retained, **Edit LHC** and **Edit RHC**
let you revise either polarization and publish an updated FITS product.

You can also open an archive directly. Frequency-switch is the default.
Use `--onoff` for on-off observations or `--nocal` to disable automatic
flux calibration by default.

```sh
uv run --locked --no-sync ssddr --onoff observation.tar.bz2
uv run --locked --no-sync ssddr --help
```

Open **Help → Keyboard shortcuts…** in the app or see the
[detailed reduction guide](src/simpleSingleDishDataReductor/UI/help/reduction.html).
The scan view is available in [light](docs/screenshots/light-scan.png) and
[dark](docs/screenshots/dark-scan.png) themes under **Appearance**.

## Automatic reduction

In the workspace, choose **Auto reduce selected** or **Auto reduce all**.
Frequency-switch uses scan and final-spectrum segmentation. On-off uses scan
segmentation and the averaged spectrum. Review the labels, fit masks and model
provenance in the retained reduction views before using the results scientifically.

```sh
uv run --locked --no-sync python -m simpleSingleDishDataReductor.headless auto observation.tar.bz2 --output-dir ./reduced
```

## Calibration, updates and offline use

SSDDR updates cached calibration tables automatically when a check is due at
startup and daily while the GUI is open. Manage this under
**Advanced → Calibration update settings**. For an offline table import,
use **Advanced → Load caltabs manually…**.

The GUI checks for stable SSDDR releases at startup when due and at most
once per day automatically. Use **Help → Check for application updates…** at
any time. The **Updates** button shows installed and available versions for
SSDDR and for segmentation models. The application notice opens the official
GitHub release page in your browser. Install application updates using your
usual installation method.

The segmentation model notice opens **Advanced → Model bundles…**, where
you can confirm a download and installation, install a local bundle, roll
back, or restore the factory models.

Offline, SSDDR uses cached calibration tables and the installed or factory
models. The archive reader also needs local astronomy reference data, including
IERS B and the JPL DE430 ephemeris. Manual calibration and uncalibrated
FITS export are available.

## User directories

On Linux, configuration and recent workspace metadata live in
`~/.config/NCU/ssddr/`. Calibration tables and installed model bundles,
including rollback state, live in `~/.local/share/NCU/ssddr/`. Temporary
downloads use `~/.cache/NCU/ssddr/`. SSDDR respects XDG directory overrides.

SSDDR automatically migrates legacy preferences, recent workspaces,
calibration tables, and model bundles when it first opens each resource. If
the new location already holds a resource, it takes precedence. SSDDR
retains the legacy files for recovery. Observation archives, FITS products,
and Astropy caches stay at their existing paths.

## License and attribution

SSDDR was developed at the Nicolaus Copernicus University Institute of Astronomy
and is distributed under the [MIT License](LICENSE). See the
[branding attribution](src/simpleSingleDishDataReductor/UI/branding/README.md),
[Lucide icon license](src/simpleSingleDishDataReductor/UI/icons/lucide/LICENSE)
and [factory model attribution](src/simpleSingleDishDataReductor/ml/factory/ATTRIBUTION.md).
