# SSDDR — Simple Single Dish Data Reductor

[SSDDR 1.44](docs/release-1.44.md) reduces spectral observations from the Nicolaus Copernicus University
32 m radio telescope in frequency-switch and on-off modes.

- Manage multiple observation archives and resume or revise reductions in one workspace.
- Select a baseband converter (BBC) for each polarization, fit baselines, inspect
  and stack scans, and edit the final spectra.
- Apply flux calibration, inspect LHC, RHC, Stokes I and Stokes V, and export FITS
  products or scan spectra in JSON.
- Run experimental model-assisted reduction from the workspace or command line.

The [user guide](docs/README.md) is available in English and Polish, in academic
and illustrated editions. The documentation README explains how to build the
standalone HTML and PDF guides.

## Install and run

The [GitHub Releases page](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/releases)
hosts published installers. The standalone build targets below include Python,
Qt and the factory models. Download the installer and `SHA256SUMS.txt` from
the same release. Compare the matching entry with `sha256sum FILE` on Linux,
`shasum -a 256 FILE` on macOS or `Get-FileHash FILE -Algorithm SHA256` in
PowerShell. Substitute the downloaded filename for `FILE`.

| Platform | Installer | Installation |
| --- | --- | --- |
| Ubuntu 22.04, 24.04 or 26.04, x86_64 | Matching `*-ubuntu*-amd64.deb` | `sudo apt install ./<installer>.deb` |
| Fedora 44 or 45, x86_64 | Matching `*.fc44.x86_64.rpm` or `*.fc45.x86_64.rpm` | `sudo dnf install ./<installer>.rpm` |
| Windows x86_64 | `*-windows-x86_64-setup.exe` | Run Setup and follow the prompts. |
| macOS 15 or later, Apple Silicon or Intel | `*-macos-arm64.dmg` or `*-macos-x86_64.dmg` | Open the image and drag SSDDR into Applications. |

The macOS builds use an ad-hoc signature and have no Developer ID signature
or notarization. Gatekeeper can block the first launch of a downloaded app.
After verifying the download, use **System Settings → Privacy & Security →
Open Anyway** if macOS offers that option.

Install the newer package or replace the app bundle to upgrade. Use
`sudo apt remove ssddr`, `sudo dnf remove ssddr`,
or move the macOS app to Trash to uninstall. User preferences, calibration
tables, model bundles, astronomy data and FITS products stay in their user
directories.

Run `ssddr` or open **Simple Single Dish Data Reductor** from the Linux
application menu. For command-line use on macOS, use
`/Applications/SSDDR.app/Contents/MacOS/ssddr`.

Before the first offline observation, run the installed executable with
`--headless prepare-astronomy` while online. This caches IERS B and the JPL
DE430 kernel (about 115 MiB) for the current user. After preparing the cache,
offline-only users can set `allow_internet = False` under `[utils.data]` and
`auto_download = False` under `[utils.iers.iers]` in their Astropy configuration.

### Python checkout

Use Git, uv 0.11.7 and Python 3.11 or newer. The checkout selects Python 3.12
by default. The locked SALSA and barycorrpy revisions use ordinary Git.
If you previously exported `UV_GIT_LFS`, remove that setting from your shell
profile and run `unset UV_GIT_LFS` in your current shell.

```sh
uv sync --locked
uv run --locked --no-sync ssddr
```

On Linux, you can instead install SSDDR and its application-menu launcher from
the checkout.

```sh
./scripts/ssddr-desktop install
```

Open **Simple Single Dish Data Reductor** from the application menu. Run
`./scripts/ssddr-desktop update` from a newer checkout to upgrade or use
`./scripts/ssddr-desktop uninstall` to remove the launcher and installed tool.
Use the locked checkout commands above for a reproducible environment.
For native installer build commands and prerequisites, see
[Standalone packaging](AGENTS.md#standalone-packaging).
SSDDR uses the locked NCU-SALSA dependency to reduce observations and write
FITS for both validated reductions and supplied circular spectra. The application owns the reduction controls, model
decisions, calibration resources, workspace and publication.
[Developer setup and scientific backend integration](docs/salsa-backend-migration.md)

## Reduce an observation

1. Choose **Add observation archives…** and select one or more `.tar.bz2`
   archives. Set the observing mode for each archive and choose **Start reduction**.
2. Check the LHC and RHC BBCs. The defaults are LHC BBC 3 and RHC BBC 4,
   with one-based slots. Inspect scans, fit their baselines, and accept
   scans into the stack. Review and edit the LHC summary, then confirm it and
   repeat for RHC.
3. Choose **Confirm RHC** in the RHC summary to publish FITS. Outputs
   default to the directory you launched SSDDR from. Use **Choose FITS
   destination…** to change the path.

**Accept pair** (K) adds a contribution. **Reject pair** (D) rejects and
advances. **Remove from stack** rejects an accepted pair and stays on it.
Accepted counts stack members. Decided includes rejections. **Next pending**
skips decided pairs. Resume favors pending pairs during scan selection,
preserving active interval selections, summaries and revisions.
**Review stack** opens the summary. Use **Confirm LHC** or **Confirm RHC**
to approve its result.

Use **Back to workspace** to switch archives. **Resume reduction** restores
in-progress work during the current run. **Review reduction** opens completed
spectra. While the reduction session is retained, **Edit LHC** and **Edit RHC**
let you revise either polarization and publish an updated FITS product.
The recent workspace can reopen completed entries whose FITS outputs still
exist. Scan decisions, drafts and review details live in memory during the
current run. **Reset reduction** discards retained work and unlocks entry
settings while retaining the exported FITS file.

FITS uses the LHC reference grid for the shared axes and combines
corresponding channels into Stokes I = (LHC + RHC) / 2 and
V = (RHC − LHC) / 2. Manual reduction warns about
equal-size grid mismatches. Headless reduction requires explicit permission
for those mismatches. Incompatible dimensions or mixed K and Jy prevent a
combined FITS export. Revisions replace a published result only after the
new file is written successfully. The default name includes the observation
MJD rounded to four decimal places with the decimal point removed.

Open an archive directly or add several to a workspace. **Auto** asks SALSA
to select FS or ON/OFF independently for each RAW. **FS · Auto fallback**
marks inconclusive evidence. Use **Advanced → Observing mode** to override
the choice or return to Auto. Changing the geometry restarts the reduction.
See the [workspace guide](docs/content/en/03-workspace.md) for details.
Use `--mode auto|frequency-switch|on-off` (`--onoff` still forces ON/OFF)
or `--nocal` to disable automatic flux calibration by default.

```sh
uv run --locked --no-sync ssddr --onoff observation.tar.bz2
uv run --locked --no-sync ssddr --help
uv run --locked --no-sync python -m simpleSingleDishDataReductor --help
```

Open **Help → Keyboard shortcuts…** in the app or see the
[detailed reduction guide](src/simpleSingleDishDataReductor/UI/help/reduction.html).
The [Cep A scan view](docs/screenshots/dark-scan.png) illustrates the default dark
theme. Switch themes under **Appearance**.

## Automatic reduction

In the workspace, choose **Auto reduce selected** or **Auto reduce all**.
**Needs review** filters warnings, failures and cancellations while **Auto reduce all**
still considers all eligible entries. **All observations** restores the list.
Open **Review issue** or the affected polarization for diagnostic details.
Manual recovery of a failed automatic attempt starts with LHC.
[RT4-118 verification and screenshots](docs/rt4-118.md)

Frequency-switch uses scan and final-spectrum segmentation. On-off uses scan
segmentation and the averaged spectrum. Both factory ONNX models use CPU
ONNX Runtime and NumPy preprocessing. Review the labels, fit masks and model
provenance in the retained reduction views before using the results scientifically.

```sh
uv run --locked --no-sync ssddr --headless auto observation.tar.bz2 --output-dir ./reduced
```

For an explicit scan selection and baseline fit, use headless reduction
with an archive, output path, accepted pair numbers and continuum ranges.
The optional `--factors` supplies manual Jy/K factors. Automatic batches
default to uncalibrated output and offer `--calibration table` and
`--calibration endpoint`. Headless outputs protect existing files by default.

Both commands accept `--max-tsys-k`. Omit it or use zero for SALSA's
transition defaults (70 K for CH₃OH 6668, 300 K otherwise). A positive
value overrides the maximum for both hands. Each raw scan must be finite,
positive, unsubstituted and at or below its limit. An ineligible explicit
selection fails without writing a product. In the GUI, **Tsys limit**
applies to the current polarization and BBC slot. Set it to zero to
restore automatic selection.

In new RAW exports, `TSYS1` and `TSYS2` are the mean original system
temperatures in kelvin for LHC and RHC independently. SALSA counts both
raw scans of each accepted pair once, using that hand’s selected BBC slot.
Discarded pairs contribute nothing. A valid reading accepted under an
explicit limit contributes normally, including in calibrated Jy products.

```sh
uv run --locked --no-sync ssddr --headless observation.tar.bz2 output.fits --accept 1 2 --baseline 100 300
uv run --locked --no-sync python -m simpleSingleDishDataReductor.headless --help
uv run --locked --no-sync ssddr --headless models --help
```

## Calibration, updates and offline use

SSDDR updates cached calibration tables automatically when a check is due at
startup and daily while the GUI is open, with hourly retries after failures.
Manage this under
**Advanced → Calibration update settings**. For an offline table import,
use **Advanced → Load caltabs manually…**.
During manual reduction, SSDDR checks table coverage for the selected BBCs.
It interpolates within coverage and uses the nearest available endpoint for
a finite date outside coverage. You can skip the download, apply a manual
calibration factor, or export uncalibrated spectra.

The GUI checks for stable SSDDR releases at startup when due and at most
once per day automatically. Use **Help → Check for application updates…** at
any time. The **Updates** button shows installed and available versions for
SSDDR and for segmentation models. Click the main button to open the application
release, or the arrow to choose a notice. A model-only notice opens Model bundles.
If the browser cannot start, use **Copy link** to copy the release URL. Install application updates using your
usual installation method.

The segmentation model notice opens **Advanced → Model bundles…**, where
you can confirm a download and installation, install a local bundle, roll
back, or restore the factory models. The configured catalog offers stable
compatible bundles. SSDDR validates the downloaded bundle before activation. Headless model management provides status, local installation,
rollback and factory restoration.

Offline, SSDDR uses cached calibration tables and the installed or factory
models. The archive reader also needs local astronomy reference data, including
IERS B and the JPL DE430 ephemeris. Manual calibration and uncalibrated
FITS export are available.

## User directories

On Linux, configuration and recent workspace metadata live in
`~/.config/NCU/ssddr/`. Calibration tables and installed model bundles,
including rollback state, live in `~/.local/share/NCU/ssddr/`. Temporary
downloads use `~/.cache/NCU/ssddr/`. SSDDR respects XDG directory overrides.
On macOS, configuration and persistent data are under
`~/Library/Application Support/NCU/ssddr/` and cache files are under
`~/Library/Caches/NCU/ssddr/`. On Windows, configuration and persistent
data use `%LOCALAPPDATA%\NCU\ssddr\` and the cache uses its `Cache`
subdirectory.

The GUI, command line, and standalone builds use the same directories. A
fresh installation starts with default preferences, an empty recent workspace
list, and the factory models. Calibration tables use the usual download
process. Observation archives, FITS products, and Astropy caches have their
own paths.

## License and attribution

SSDDR was developed at the Nicolaus Copernicus University Institute of
Astronomy. Its original source code carries the [MIT license](LICENSE).
Standalone distributions using the public PyQt6 wheels require GPLv3
terms for the combined application and carry third-party notices and
source availability obligations. See [Third-party notices and source
availability](THIRD_PARTY_NOTICES.md) for asset provenance, installed
notice locations and outstanding release requirements.

### Logo and visual identity

The SSDDR logo and application icon were designed by
[Oliwia Binkowska-Durjasz](https://www.behance.net/gallery/246442747/Bookfolio-Oliwia-Binkowska-Durjasz).

Copyright © Oliwia Binkowska-Durjasz. All rights reserved.

The artwork is excluded from the MIT license covering SSDDR's original source code.

## Release builds

GitHub Actions runs source verification on Python 3.11 and 3.12. The
**Release installers** workflow accepts a matching version tag or a
manual branch run. It builds and verifies the eight targets independently.
The release maintainer verifies the artifacts and corresponding source
and publishes the GitHub Release manually. See
[Tagged installer builds](AGENTS.md#tagged-installer-builds).


## Publish a new version
```bash
version=$(python3 packaging/release_assets.py version)
git tag -a "v$version" -m "SSDDR $version"
git push origin "refs/tags/v$version"
```

## Noise diagnostics

**Fit residual RMS** and **Stack SNR** in scan review use SALSA's historical
reduction diagnostics. SNR uses the accepted running stack and its established
about-zero edge RMS. Final polarization review shows **Pooled noise σ** from
SALSA in the currently applied amplitude unit. Both stages retain their
existing sample selection and masks. These diagnostics leave scan acceptance,
model inputs, checkpoints and archived FITS samples intact.

SSDDR pins [NCU-SALSA 1.0.0](https://github.com/dachshund-ncu/ncu-salsa-rt4/commit/a5fe46c17f13f18e5b0d0da926eb61cda0c31169).
Remove development source overrides and run `uv sync --locked`.
Start a fresh session after upgrading.

When reopening a product for reduced FITS analysis, SALSA masks 24 samples at
each edge in memory, includes both channel endpoints and estimates noise with
regional 3σ clipping. Keep the original data and software versions for historical
replay. These reader settings leave the reduction stages above and the samples
written to disk unchanged.

### RT4-068 (unreleased)

New RAW reductions use the pinned SALSA writer. The spectral binary table
records `RT4SMTH=HANN1FULL` for one Hanning pass without decimation. This
applies to the full-rate ON/OFF and frequency-switched workflows. The
declaration describes the lag window before the FFT. It does not certify
baseline fits or absolute calibration. Existing products stay unchanged.
The pinned reader also applies PI-confirmed Hanning covariance to native
historical RT4 spectra including AVR conversions in Auto, with separate
provenance `rt4_native_pi_hanning_v1`. No archive rewrite is required.

### Unreleased · RT4-073

Continuum defaults follow the fitted row length and observing mode. The 4096 → 2048 FS defaults are unchanged. The status bar reports effective support and extrapolation. See [manual fitting](docs/content/en/04-manual.md#baseline) and [fixture provenance](docs/salsa-backend-migration.md). SALSA introduced these defaults in 0.7.1.
