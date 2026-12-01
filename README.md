[![astropy](http://img.shields.io/badge/powered%20by-AstroPy-orange.svg?style=flat)](http://www.astropy.org/)

# simpleSingleDishDataReductor
Interactive reduction for spectra from the Nicolaus Copernicus University
32 m radio telescope in frequency-switch and on-off modes. The Qt interface
uses PyQtGraph for scan diagnostics, stack previews and final spectra.

### Installation and use

Use Python 3.11 or newer. The development environment selects Python 3.12.
From a checkout, use uv 0.11.7 and Git LFS to install the locked dependencies and run the GUI.

```bash
git lfs install
export UV_GIT_LFS=true
uv sync --locked
uv run --locked --no-sync ssddr
uv run --locked --no-sync python -m simpleSingleDishDataReductor --help
```

Open an observation in the GUI or pass a `.tar.bz2` archive. Frequency-switch
is the default. Use `--onoff` for on-off observations or `--nocal` to skip
automatic flux calibration and table access.

```bash
uv run --locked --no-sync ssddr --onoff observation.tar.bz2
```

You can also install the package with `python -m pip install .` and start it
with `ssddr` or `python -m simpleSingleDishDataReductor`. Pip resolves
dependencies from the package metadata. Use uv with the checked-in lock for a
reproducible environment. Both help commands work without a display or
astronomy reference data.

Reduced FITS and optional JSON outputs are written to the current directory.
The FITS filename uses the source name and observation MJD. A successful export
replaces an existing file of the same name.

### Appearance

The menu bar displays the NCU university mark and **NCU | Institute of
Astronomy**, following the visual conventions used by RT4SV++. Dark mode is
the default. Choose **Appearance → Light** or **Appearance → Dark** at any
point during a reduction. The GUI applies the choice immediately and stores
it as `Appearance/theme` alongside BBC selections in `preferences.ini`.
The plot canvas and idle sidebar buttons are transparent in both themes.
The sidebar highlights the active mode and responds to pointer and keyboard
focus. Find the installed version under **Help → About**.

![Light theme scan view showing spectra, diagnostics and the stack preview](docs/screenshots/light-scan.png)

See the [dark scan view](docs/screenshots/dark-scan.png),
[final-spectrum editor](docs/screenshots/dark-edit.png) and
[calibration dialogs and warnings](docs/screenshots/calibration-and-warnings.png).
The screenshots were captured with Qt offscreen on Linux.

### Calibration and BBC preferences

The GUI checks coverage for both selected BBCs when you open or reload an
observation. It applies the table factor when you finish each polarization.
Within a table's coverage it interpolates. For an observation outside coverage
it shows the nearest endpoint, its MJD and the factor it will apply. Manual
calibration and undo are available in the final-spectrum view, including with
`--nocal`.

Use **Advanced → Download caltabs** to refresh the tables in the background.
Offline reductions can use cached tables. A failed refresh leaves usable tables
and working spectra intact. After a successful refresh, use **Use calibrations**
to explicitly replace an applied factor in the final-spectrum view.

The app remembers each explicitly selected BBC in `preferences.ini` under the
platform's user configuration directory for `ssddr` (usually
`~/.config/ssddr` on Linux). The defaults are LHC BBC 3 and RHC BBC 2.
Calibration is cached in `caltabs/dataset-v1.json` in the same directory.
Usable legacy tables in `caltabs/` are migrated on first use. See the
[Phase 3 report](PHASE_3_REPORT.md) for cache recovery and FITS calibration fields.

Use **Return to scan edit** in a polarization summary to revise scan decisions.
After returning, **Add to stack** and **Discard from stack** stay in the scan
view. Use **Finish LHC** or **Finish RHC** to reopen the summary.
**Return to LHC** is available from RHC scan selection and its summary.
It opens a fresh LHC stack and unlocks the LHC BBC menu. If there are RHC scan decisions or an
open RHC summary, the app asks before discarding that work. The previous
LHC result stays saved until you finish and confirm the revised LHC spectrum.

### Tests

Run the offline unit suite with the locked development dependencies.

```bash
uv sync --locked
uv run --locked --no-sync pytest -q tests/unit
```

Run the bundled observational reductions and the offscreen Qt workflow separately.

```bash
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
```

The observational tests require Astropy's cached IERS B table and the JPL DE430
ephemeris used by the locked reader. If either is missing, pytest reports which
cache entry is required and skips the observational cases. All tests block
network access. An existing reference cache can be selected with
`SSDDR_ASTROPY_CACHE` set to an absolute directory containing
`astropy/download/url`. The Qt case needs the Qt offscreen platform plugin. See
[the Phase 1 report in Git history](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/blob/96dcd1dea045c4eeaeaf8a2923aa2f16d8ed6e94/PHASE_1_REPORT.md) for numerical tolerances and regression evidence.

### Build and CI

```bash
uv lock --check
uvx ruff@0.15.10 check src tests
uv build
```

GitHub Actions runs fast tests, static checks, builds and installed-wheel
checks on Linux with Python 3.11 and 3.12. Run the observational tests locally
with the cached references and the Git history containing `2185bc6`.
See the [Phase 3 report](PHASE_3_REPORT.md) for reproduction commands.
