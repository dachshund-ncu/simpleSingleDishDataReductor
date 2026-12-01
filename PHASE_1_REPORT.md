# Phase 1 numerical correctness report

Phase 1 addresses audit findings C-01 through C-06. The audit baseline is Git
revision `2185bc6`. The current reducer uses the same upstream reader revision,
`401ff26360ce2358d5ebc1b7147a6e92bcafdb09`.

## Findings

| Finding | Status | Current behavior |
|---|---|---|
| C-01 Final baseline axis | Resolved | The existing polynomial basis is fitted and evaluated on the selected BBC's actual velocity samples. The fit checks for sufficient distinct finite samples and numerical rank. |
| C-02 FITS spectral coordinates | Resolved | The selected converters provide spectral metadata. On-off exports use full bandwidth. Frequency-switch exports use half bandwidth and the existing fold. FITS rows run in increasing frequency and decreasing radio LSR velocity. Phase 1.1 permits equal-length spectra on different grids with a warning and requires compatible dimensions and units. |
| C-03 Calibration state | Resolved | Each polarization tracks the applied factor. Replacing a factor or undoing calibration starts from the unscaled working spectrum. Missing calibration and a factor of one are distinct states. |
| C-04 Calibration table coverage | Resolved | Tables are selected by BBC rest frequency. Coverage and coefficients are evaluated independently for LHC and RHC at the observation's fractional MJD. Valid rows are sorted by MJD with their coefficients. The last row in each input file wins for a duplicate epoch. Ambiguous band matches are rejected. |
| C-05 Stack decisions | Resolved | Re-acceptance replaces one contribution. Changing an accepted scan through channel edits or undo returns it for review. Discard removes its contribution, failed fits preserve prior decisions, and an empty stack cannot finish. Automatic selection replaces the current decisions using the original amplitude diagnostic. |
| C-06 Fit and channel ranges | Resolved | Clicked bounds may extend beyond the observed data. The operation includes only covered channel centers and ignores intervals with no channels. Fit-order shortcuts immediately fit the active ranges in both views. Channel removal interpolates between surviving finite anchors and uses the nearest surviving anchor at an edge. |

## Calibration workflow

On open or reload, the GUI checks both selected BBCs and combines coverage
issues into one prompt with an option to update the tables. For a finite MJD
earlier than a matching table, the GUI shows the first coefficient and its
epoch. For an MJD later than the table, it shows the last coefficient and its
epoch. Within the table, it interpolates. Finishing each polarization applies
its coefficient without repeating the coverage prompt. `--nocal` skips
automatic table access, prompts and application. Manual calibration remains
available.

## FITS compatibility and metadata

The binary table retains the two legacy float32 columns (`Pol 1` and `Pol 2`),
row order and shared spectral keywords. `VEL_BEG` and `VEL_END` describe the
first and last FITS rows. The table header also records these fields for each
column, with suffix `1` for LHC and `2` for RHC.

| Keyword | Meaning |
|---|---|
| `BBCn` | One-based converter number |
| `FREQn` | Rest frequency in Hz |
| `FRQ_MINn`, `FRQ_MAXn` | Frequency bounds in MHz |
| `VEL_MINn`, `VEL_MAXn` | Radio LSR velocity bounds in km/s |
| `CALCOEFn` | Applied factor in Jy/K. An uncalibrated spectrum has an undefined FITS value. |
| `TUNITn` | Column unit, K or Jy |

## Phase 1.1 spectral grid compatibility

The matching test retains zero relative tolerance and an absolute tolerance
of `1e-9` km/s for velocity and `1e-9` MHz for frequency, with exact equality
of rest frequencies. Coordinate differences between equal-length spectra
produce a persistent, non-blocking notice in the final view. The notice
identifies both BBCs and reports maximum absolute velocity and frequency
differences when finite. Where the LHC grid has a valid nonzero spacing, it
also reports the velocity difference relative to its median channel spacing.

LHC and RHC traces each use their own velocity grid. Stokes I and V still use
the existing channel-wise arithmetic and display on the LHC reference grid.
The shared legacy FITS coordinate keywords also describe that LHC grid. The
per-polarization metadata and reversed float32 columns describe each actual
spectrum. Boolean `GRIDMATCH` is written explicitly as a FITS `HIERARCH` card
because its name exceeds eight characters. For a mismatch, FITS HISTORY
identifies the LHC reference and records that no alignment or resampling
was performed.

Unequal dimensions prevent channel-wise combination and export to the shared
FITS table. The GUI retains the saved LHC and editable RHC spectra. Mixed
K/Jy units still prevent combination and export. On different grids, the
same channel index can represent different physical frequencies or velocities.
Features and amplitudes in I or V may therefore be affected and require
scientific interpretation.

Tests cover exact matches, differences below tolerance, small detectable
and large velocity shifts, rest and frequency shifts, unchanged channel
amplitudes, mismatched-grid FITS read-back and independent metadata, and
dimension and unit rejection. The offscreen Qt test verifies export with
a warning and inspects the individual and combined plot axes.

## Verification

The original focused comparison recorded 11 failures and 2 passes on the
audit revision, and all 13 passed after the Phase 1 corrections. The current
suite has 52 unit tests and five integration tests. The warm-cache run passed
all 57. With an empty astronomy cache, the Phase 1 run passed 47 unit tests
and reported five missing integration prerequisites. Dependency lock validation and a cached wheel smoke check
passed during Phase 1.

| Archive | Mode | Merged pairs | Output channels |
|---|---|---:|---:|
| `tests/sample_data/g30p398_20160517.tar.bz2` | Frequency switch | 15 | 2048 |
| `tests/sample_data_k/g111p25_20170318.tar.bz2` | On-off | 20 | 4096 |

The numerical comparison loads the original data modules from Git and runs
both versions on the same archives with the same locked reader. It checks
accepted membership, per-scan residuals, stack means, velocity grids,
calibration and undo, and FITS amplitudes and row order for BBC 3 LHC and
BBC 2 RHC. It also checks the expected final-fit difference from evaluating
the polynomial on the selected axis and verifies that the on-off FITS
frequency span is twice the old span. The offscreen Qt test covers the
combined prompt on reload, application of the earliest endpoint coefficient,
fit shortcuts with off-axis bounds, mixed-unit rejection and FITS export.

Membership and discrete metadata use exact comparisons. The comparison with
the old reducer uses `rtol=1e-10` and `atol=1e-12` for float64 amplitudes,
`rtol=1e-8` and `atol=1e-10` for the expected final-fit difference, and
`rtol=0` and `atol=1e-9` for spectral coordinates. FITS amplitude comparisons
use `rtol=6e-8` and `atol=1e-12` to account for float32 rounding.

The warm run reported 30 warnings from the upstream autocorrelation
correction. The numerical comparison establishes compatibility and documents
intended differences. Scientific validation of line parameters and the
effect of those warnings still requires independent reference spectra.

## Reproduction

```bash
uv lock --check --offline --no-cache
uv sync --locked
uv run --locked --no-sync pytest -q tests/unit
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests
uv run --locked --no-sync pytest -q -rs tests/integration -k numerical_comparison
SSDDR_ASTROPY_CACHE="$(mktemp -d)" uv run --locked --no-sync pytest -q -rs tests
```

Tests block network access. The integration suite requires an existing
Astropy cache containing IERS B and the JPL DE430 ephemeris. To use a separate
cache, set `SSDDR_ASTROPY_CACHE` to the directory that contains
`astropy/download/url`. The numerical comparison also requires a Git checkout
that contains `2185bc6`. The Qt case uses an offscreen platform plugin from
the same Qt installation as the runtime.
