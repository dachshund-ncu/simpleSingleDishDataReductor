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

## Calibration, model updates and offline use

SSDDR updates cached calibration tables automatically when a check is due at
startup and daily while the GUI is open. Manage this under
**Advanced → Calibration update settings**. For an offline table import,
use **Advanced → Load caltabs manually…**.

Model update checks run in the background. Downloads and installations
require your confirmation in **Advanced → Model bundles…**, where you can also
install a local bundle, roll back, or restore the factory models.

Offline, SSDDR uses cached calibration tables and the installed or factory
models. The archive reader also needs local astronomy reference data, including
IERS B and the JPL DE430 ephemeris. Manual calibration and uncalibrated
FITS export are available.

## License and attribution

SSDDR was developed at the Nicolaus Copernicus University Institute of Astronomy
and is distributed under the [MIT License](LICENSE). See the
[branding attribution](src/simpleSingleDishDataReductor/UI/branding/README.md),
[Lucide icon license](src/simpleSingleDishDataReductor/UI/icons/lucide/LICENSE)
and [factory model attribution](src/simpleSingleDishDataReductor/ml/factory/ATTRIBUTION.md).
