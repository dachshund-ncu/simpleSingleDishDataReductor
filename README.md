[![Astropy](https://img.shields.io/badge/powered%20by-Astropy-orange.svg?style=flat)](https://www.astropy.org/)

# simpleSingleDishDataReductor

Interactive software for reducing single-dish radio astronomical observations obtained with the Nicolaus Copernicus University 32 m radio telescope.

The application supports frequency-switch and on-off observing modes and provides a Qt-based graphical interface with PyQtGraph-powered spectral visualization, scan diagnostics and interactive data reduction tools.

## Features

- An observation workspace for starting, suspending, resuming and revising independent reductions.
- Frequency-switch and on-off data reduction.
- Independent LHC and RHC BBC selection.
- Interactive scan inspection and selection.
- Threshold-based automatic scan selection.
- Polynomial baseline fitting.
- Channel removal and interpolation.
- Interactive spectrum stacking and final-spectrum editing.
- Automatic and manual flux calibration.
- LHC, RHC, Stokes I and Stokes V visualization.
- FITS and JSON export.
- Persistent application preferences.
- Light and dark themes.
- In-app keyboard shortcut reference.

## Installation

Python 3.11 or newer is required. The development environment uses Python 3.12.

### Linux application menu

From a checkout of the version you want to install, run the following commands
as your regular user. Install uv and Git LFS first.

```bash
git lfs install
./scripts/ssddr-desktop install
```

Open **Simple Single Dish Data Reductor** from the KDE or GNOME application
menu, or use the installed `ssddr` command with the usual CLI options.
The launcher appears in KDE Plasma's Science category, labeled **Science & Math** in the default menu.
The installer uses `uv tool install` and places the menu entry and existing
application icon under `$XDG_DATA_HOME` (defaults to `~/.local/share`).
The entry launches the executable in the directory reported by
`uv tool dir --bin`, so it works without the checkout or a shell PATH setup.

To upgrade, check out the newer code and run:

```bash
./scripts/ssddr-desktop update
```

Both install and update can be rerun and rebuild the tool from the current
checkout, even when the version number is unchanged. Close and reopen SSDDR
to use the updated installation.

To uninstall the tool, menu entry and icon, run:

```bash
./scripts/ssddr-desktop uninstall
```

Use the same XDG and uv directory settings for all three commands. Upgrades
and uninstallation preserve preferences, cached calibration tables and
exported files.

### Development and other installations

For a reproducible installation, use uv 0.11.7 and Git LFS with the checked-in dependency lockfile.

```bash
git lfs install
export UV_GIT_LFS=true
uv sync --locked
```

Launch the application:

```bash
uv run --locked --no-sync ssddr
```

Alternatively, install the package using pip:

```bash
python -m pip install .
```

Both installations include CPU ONNX Runtime and the factory models. Automatic
reduction uses the installed or factory models offline. Raw archive processing still uses the
reader's existing astronomy reference data, so offline reductions need those
files available in the local cache.

The installed application can be launched with:

```bash
ssddr
```

or:

```bash
python -m simpleSingleDishDataReductor
```

## Usage

Use **Add observation archives…** to select one or more `.tar.bz2` files, or pass them on the command line.

```bash
ssddr observation1.tar.bz2 observation2.tar.bz2
ssddr --nocal *.tar.bz2
```

A single archive passed on the command line opens directly in the reduction view. Archives added from the GUI wait for **Start reduction**. Multiple archives open in the workspace, where you can set each archive's observing mode before selecting **Start reduction**. Archive processing starts when you enter the observation. Each archive has its own reduction and BBC selections. Selecting the same archive again keeps its existing entry.

Use **Back to workspace** or **Ctrl+Shift+W** to switch observations. **Resume reduction** returns to the previous stage with your scan decisions, spectrum edits, pending plot selections and plot ranges. Additional archives can be added at any time.

Select **Review reduction** to open the saved combined spectra. Choose **Edit LHC** or **Edit RHC** to reopen that polarization with its saved scans, fit settings, stack, final-spectrum edits and calibration. Opening and inspecting a reduction keeps its completed status. Changing the data or reduction settings moves it to **In progress**.

Use **Finish LHC** or **Finish RHC** to open the corresponding summary, then **Finish revision** to publish the revised FITS. If both polarizations were changed, confirm both summaries. The other polarization's saved result is used when it has no changes. Changing the accepted stack rebuilds that polarization's final spectrum from the new mean.

The combined view shows the applied calibration, warnings and exported FITS location. The workspace marks completed reductions with warnings separately and lists each warning beside the archive.

Right-click an archive for actions to start, resume, review, reset or remove it. **Reset reduction** is available for started and completed archives. It discards the retained reduction and drafts after confirmation, keeps the observing mode and calibration setting, and returns the archive to **Not started**. Published FITS and JSON files remain on disk and appear as historical exports. Select **Start reduction** to load the archive again.

Suspended sessions and scan review records live in memory while the application is open. Closing the workspace discards them after confirmation if reductions are unfinished. Published files remain on disk.

Frequency-switch is the default observing mode:

```bash
ssddr observation.tar.bz2
```

For on-off observations:

```bash
ssddr --onoff observation.tar.bz2
```

To disable automatic flux calibration and calibration table access:

```bash
ssddr --nocal observation.tar.bz2
```

Display available command-line options:

```bash
ssddr --help
```

Both CLI help entry points work without a graphical display or cached astronomy reference data.

## Graphical interface

The application follows the visual conventions of the NCU Institute of Astronomy software ecosystem, shared with RT4SV++.

Both light and dark themes are available. Dark mode is enabled by default.

![Light theme scan view showing spectra, diagnostics and the stack preview](docs/screenshots/light-scan.png)

![Dark theme scan view](docs/screenshots/dark-scan.png)

Switch between themes using the **Appearance** menu. Changes are applied immediately without interrupting the active reduction session. The selected theme is automatically remembered.

Additional views

- [Observation workspace](docs/screenshots/workspace-list-dark.png)
- [Final-spectrum editor](docs/screenshots/dark-edit.png)
- [Calibration dialogs and warnings](docs/screenshots/calibration-and-warnings.png)
- [Observation properties](docs/screenshots/phase41-dark-observation-properties.png)

Open **Help → Keyboard shortcuts…** for shortcuts grouped by view. Open **Help → About** for application information.

## Reduction workflow

The interactive reduction workflow includes:

1. Opening an observation archive.
2. Selecting the appropriate BBC for each polarization.
3. Inspecting individual scans and their diagnostics.
4. Fitting baselines and selecting scans for stacking.
5. Editing the stacked spectrum.
6. Applying flux calibration when required.
7. Finishing RHC to publish the FITS file immediately.
8. Reviewing the final spectra and retained scan results.

Every polynomial baseline fit excludes 1% of the channels at each end by default. SSDDR
rounds the fraction down to whole channels and excludes at least one channel per side.
The fit uses the remaining finite continuum samples and is evaluated across the full
spectrum. This can change fitted residuals and downstream results compared with earlier
versions. Baseline subtraction, segmentation inputs and FITS exports use full spectra
on their original axes.

Change the percentage for subsequent fits in the active GUI session under
**Advanced → Baseline edge exclusion…**, or set it in the automatic reduction dialog.
For headless reduction, use `--edge-fraction` (for example, `--edge-fraction 0.025` for
2.5% per side). The automatic on-off workflow fits scan baselines and uses the averaged
spectrum for calibration and export.

Use **Return to scan edit** from a polarization summary to revise scan decisions. After returning, **Add to stack** and **Discard from stack** continue working in the scan view.

Use **Finish LHC** or **Finish RHC** to reopen the corresponding polarization summary.

During RHC reduction, **Return to LHC** allows the operator to revise the preceding polarization. The application requests confirmation before discarding existing RHC work. The previous completed LHC result remains available until the revised spectrum is confirmed.

## Automatic reduction and model bundles

Select observations in the workspace and choose **Automatic reduction**. The
headless interface runs the same workflow.

```sh
python -m simpleSingleDishDataReductor.headless auto observation.tar.bz2 --output-dir ./reduced
```

Frequency-switch reductions use the scan and final models. On-off reductions
use scan segmentation and the existing averaged spectrum. Automation is
experimental. Review the labels, effective fit masks and model provenance in
the retained scan and final-spectrum views before scientific use.

When the main window opens, SSDDR checks the official model release catalog
in the background. An available update appears in the status bar and opens
**Advanced → Model bundles…**, where you can see the active version and source,
the latest compatible release, and its publication date and description.
[Official model release catalog](https://box.pionier.net.pl/f/10a385382ba5414a980d/?dl=1)

Use **Check for updates** to check on demand. **Download and install…** asks
for confirmation before downloading, validating, and activating the model pair.
You can also install a local folder or ZIP, roll back to the previous bundle,
or restore the packaged factory models. Offline, SSDDR uses the installed
bundle or the factory bundle. The headless commands manage the same installation.

```sh
python -m simpleSingleDishDataReductor.headless models status
python -m simpleSingleDishDataReductor.headless models install /path/to/bundle.zip
python -m simpleSingleDishDataReductor.headless models rollback
python -m simpleSingleDishDataReductor.headless models restore-factory
```

The remote catalog and its release entries use schema 1. SSDDR compares
semantic bundle versions independently of the application version and offers
stable releases with inference compatibility 1 and both supported model filenames.
Each release record includes UTC creation and publication timestamps, a training
Git revision or null, two model SHA-256 hashes, and an HTTPS ZIP URL with its
declared size and SHA-256. The installed remote version comes from `model_bundle_version` in the
catalog, with the original manifest checksum retained in model provenance.

Place `manifest.json`, `scan_annotator.onnx` and `final_scan_annotator.onnx` at
the top level of a bundle directory or ZIP. The models must be self-contained.
New manifests declare
`schema_version: 1`, `inference_compatibility_version: 1` and
`preprocessing.version: 1` for each model, as shown in the factory manifest.
The original training export is accepted when it matches the version 1 contract.
SSDDR validates the files and runs both models with CPU ONNX Runtime before
committing a replacement. SSDDR reads only supported bundle files from the ZIP
and uses its built-in preprocessing.

SSDDR stores the active override and one previous selection in
`models/bundles-v1.zip` under the platformdirs `ssddr` user data directory.
Each batch keeps the models it started with. Completed reviews keep the
recorded model versions and checksums for their lifetime in memory.

## Flux calibration

The application supports automatic calibration using downloaded calibration tables and manual calibration in the final-spectrum editor.

When an observation is opened or reloaded, calibration coverage is checked for both selected BBCs.

Calibration coefficients are determined as follows:

- Within the available temporal coverage, coefficients are interpolated between calibration epochs.
- Outside the available coverage, the application displays a warning and identifies the nearest available calibration epoch and coefficient.
- Manual coefficients can be applied independently for each polarization.

SSDDR checks the calibration server at startup when the last successful check is at least 24 hours old, or when no usable cache exists. While SSDDR is open, it checks daily and retries failed checks after one hour. **Advanced → Calibration update settings** shows the last successful remote check and table update in UTC and lets you turn scheduled checks off. This preference is independent of per-observation automatic calibration and `--nocal`. Scheduled updates apply to newly opened observations. Existing sessions retain their calibration snapshots.

Use **Advanced → Download caltabs** to refresh calibration tables in the background. Downloads and local imports are available from the workspace, including when it is empty, and from all reduction views.

For an offline update, choose **Advanced → Load caltabs manually…** from the workspace or a reduction. Select a directory containing `CALTAB_M` and/or `CALTAB_X` subdirectories, or select one of those band directories directly. Every supplied band must contain both `CALTAB_L1` and `CALTAB_R1` in the existing table format. Each data row starts with MJD minus 50000 and the Jy/K coefficient. Review each table’s MJD coverage before confirming. The import replaces the supplied bands and retains other valid cached bands.

Downloaded and imported tables remain available for offline reduction. Failed updates preserve the existing cache and working spectra.

After refreshing the tables, use **Use calibrations** to explicitly replace an applied calibration coefficient in the final-spectrum editor.

In the workspace, **Disable automatic calibration** sets the default for unstarted archives. The checkbox starts checked with `--nocal` and unchecked otherwise. Use the **Auto calibration** checkbox in a row to override the default for that archive, or **Use workspace calibration default** to restore inheritance. New archives inherit the current default. Started reductions keep their original setting, and workspace calibration choices apply for the current run.

When automatic calibration is disabled, the reducer skips table loading, coverage prompts and automatic factor application. Manual calibration, calibration undo and uncalibrated FITS export remain available.

## Application preferences

Application preferences and cached calibration data are stored in the platform-specific user configuration directory.

On Linux, the default location is:

```text
~/.config/ssddr/
├── preferences.ini
└── caltabs/
    └── dataset-v1.json
```

The application remembers:

- Selected LHC BBC.
- Selected RHC BBC.
- Application theme.
- Main window position, size and maximized state.

The default BBC selections are:

| Polarization | Default BBC |
|---|---|
| LHC | 3 |
| RHC | 2 |

Calibration tables are stored as a validated dataset in `caltabs/dataset-v1.json`. Existing usable legacy calibration tables are migrated automatically.

## Data export

Finishing the initial RHC summary publishes that observation's FITS file immediately. Finishing the last revised polarization publishes the revised product to the previously selected destination by default. If validation or publication fails, the observation stays in progress and the previous FITS remains available. Correct the issue, choose a different FITS destination if needed, or retry from the summary.

The default location is the directory where the application was launched. Manual and automatic reduction, including CLI batches, default to `<source_name>_<MJD_without_decimal_separator>.fits`. The observation MJD is rounded to four decimal places for the filename, including trailing zeros. For example, source `cepa` at MJD 60112.2 produces `cepa_601122000.fits`. **Choose FITS destination…** lets you select another filename or directory. The application protects paths already published for other workspace observations. A revision may replace its own FITS file. For an existing file without a workspace owner, the application asks you to choose a different destination, explicitly replace the file, or cancel. The same collision policy applies to JSON exports.

FITS products include polarization-specific spectral metadata, BBC identifiers, physical units, applied calibration coefficients and calibration provenance.

When polarization grids differ but their array dimensions and physical units remain compatible, the application displays a warning. Combined polarization products use the LHC reference grid without automatic alignment or resampling.

## Development

Initialize the development environment:

```bash
git lfs install
export UV_GIT_LFS=true
uv sync --locked
```

### Unit tests

Run the offline unit test suite:

```bash
uv run --locked --no-sync pytest -q tests/unit
```

### Integration tests

Run observational reduction tests and Qt workflow tests:

```bash
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
```

The observational tests require cached astronomy reference data:

- Astropy IERS B tables.
- JPL DE430 ephemeris.

All tests block network access. Missing astronomy reference data results in the corresponding observational tests being skipped with an explanatory message.

An existing Astropy reference cache can be selected using:

```bash
export SSDDR_ASTROPY_CACHE=/absolute/path/to/cache
```

The selected directory must contain `astropy/download/url`.

The Qt integration tests require the Qt offscreen platform plugin. Legacy numerical regression tests additionally require the corresponding repository history.

### Static analysis and build

```bash
uv lock --check
uvx ruff@0.15.10 check src tests
uv build
```

GitHub Actions verifies the application on Linux with Python 3.11 and 3.12, including unit tests, static analysis, package builds and installed-wheel resource checks.

## License

This project is distributed under the MIT License.

## Affiliation

**Nicolaus Copernicus University — Institute of Astronomy**

Developed for the reduction of radio astronomical observations obtained with the NCU 32 m radio telescope.
