# SALSA backend integration in SSDDR

**RT4-073 clarification.** The PI confirms FS acquisition for `g111p25_20170318`. All 4096-channel ON/OFF runs of this fixture below are computational stress tests. The original measurements and reference plans remain unchanged.

## RT4-063–065 · SALSA v0.5.0

The application uses the [released backend](https://github.com/dachshund-ncu/ncu-salsa-rt4/releases/tag/v0.5.0)
for scan reduction, calibration and FITS serialization. Its strict writer still
checks the historical `SALSA_FITS` minimum width. The 24-channel mask belongs
to the reduced reader. No SSDDR reduction call relies on the old interior-only
integration or the default reduced FITS noise estimator.

For the frequency-switch and ON/OFF fixtures, manual, automatic and model-driven
runs produced 12 byte-identical FITS files with v0.4.4 and v0.5.0. Reopening them
preserved the velocity grids and times and recovered channels 25 and N−24 in
both hands. See the [upgrade instructions](../README.md#noise-diagnostics).

## RT4-015 · Conditional tuning extension

Manual and batch reductions already supply the selected pair order for
each hand to SALSA. Since RT4-015 the shared strict
writer appends RT4TUNE v1 after the spectrum. Its records include both
scans of each accepted pair, with the original and effective LO in Hz.
The integration test compares the independent hand selections with the
actual scan values. The earlier 0.4.2 pin produced two HDUs.
Use a fresh session when changing the library.

## Released integration

SALSA supplies the scientific operations for ordinary SSDDR reductions and
exports of externally supplied circular spectra. The
[S.6F.2 integration and acceptance record](#s6f2-final-integration-and-acceptance)
describes the current ownership boundary and verification against the locked
SALSA 0.2.1 revision. Earlier sections retain the integration history and
scientific evidence.

## S.6E.1 scope and dependency

SSDDR `salsa-backend-migration` starts at the frozen independent reference
`421f70b80b619b5427fa7eeb2994cce332c99934`. At intake that SHA was also `main`
and `origin/main`, and both checkouts were clean. The accepted SALSA S.6D
revision is `9bcfc370b1d8a32a7430aea3436a55be73dcc3ea`, version `0.2.0`.
It is the SALSA checkout's `main` and its `origin/main` tracking ref, and
the commit is available on GitHub. SSDDR pins it in the package metadata,
the uv source with Git LFS enabled, and `uv.lock`. The lock keeps the same
other dependency versions, including the barycorrpy fork at
`3251953265fe65344a8fa3e4e8ee374ce883a955`. The Linux desktop installer uses
the package metadata. CI and native installers use the lock. A future
published SALSA version can replace the Git pin in both places once its
scientific API and packaging are verified. [Accepted SALSA commit](https://github.com/dachshund-ncu/ncu-salsa-rt4/commit/9bcfc370b1d8a32a7430aea3436a55be73dcc3ea)

S.6E.1 added the adapter and verified it alongside the then-legacy GUI, CLI
and programmatic workflows. SALSA's working Stokes convention is
`ssddr_working_stokes_v2`, with I = (R + L) / 2 and V = (R − L) / 2. Use the
product's V directly when migrating the combined view. The independent
SSDDR fixtures keep their original values. Calibration remains optional,
including at 22 GHz. ASCII AVR ingestion and the deferred barycentric
stability investigation remain outside this integration.

### Development installations

Use the checkout's Python 3.11 or newer, uv 0.11.7 and Git LFS. From SSDDR:

```sh
git lfs install
export UV_GIT_LFS=true
uv lock --check
uv sync --locked
uv run --locked --no-sync python -c 'from importlib.metadata import distribution; from ncu_salsa_rt4 import programmatic; print(programmatic.__file__); print(distribution("ncu-salsa-rt4").read_text("direct_url.json"))'
```

Check that the imported module is under the environment's installed package
directory and that `vcs_info.commit_id` is the pinned SHA. SALSA had version
`0.2.0` before S.6D, so the version alone cannot distinguish the two builds.

For paired development, use a disposable SSDDR environment and point the
editable install at the intended SALSA checkout. This example assumes sibling
checkouts. Record the SALSA revision and working-tree status when reporting
results from the editable environment.

```sh
export UV_PROJECT_ENVIRONMENT="$(mktemp -d)/venv"
salsa_checkout=../ncu-salsa-rt4
git -C "$salsa_checkout" rev-parse HEAD
git -C "$salsa_checkout" status --short
uv sync --locked
uv pip install --python "$UV_PROJECT_ENVIRONMENT/bin/python" --no-deps --editable "$salsa_checkout"
uv run --locked --no-sync python -c 'from importlib.metadata import distribution; from ncu_salsa_rt4 import programmatic; print(programmatic.__file__); print(distribution("ncu-salsa-rt4").read_text("direct_url.json"))'
```

The editable import should resolve to that checkout and report
`dir_info.editable: true`. Use `uv run --locked --no-sync` to keep the
override during testing. Use `uv sync --locked --reinstall-package ncu-salsa-rt4`
to restore the pin in that environment, or switch back to the clean locked
environment for builds. Both the editable install and its absolute paths
are environment-local.

## Adapter and ownership

| SSDDR input | Scientific handoff |
| --- | --- |
| Loaded `dataContainter.obs` from `observation.load_observation` | `prepare_raw_observation` calls public `programmatic.prepare_observation` on the existing `ScanSet`, with its existing observing mode, pair order and RAW provenance. Use the resulting `PreparedObservation` for the whole reduction. Its per-BBC grids and `observation_diagnostics` are available through the public API. |
| Selection, scan index and fit settings | Selected and saved BBC slots are one-based. Hardware `bbcnr` is metadata. A zero-based SSDDR merged-scan index selects `prepared.pair(index)`, with two raw members in archive order. Convert one-based CLI pair numbers at the existing CLI boundary. `scan_decision` transfers one-based inclusive continuum and RFI bounds, polynomial degree and edge fraction. |
| `ScanProposal` and stack membership | `polarization_plan` translates one decision per archive pair. `accepted` comes from proposal flags. A supplied stack order must contain exactly those pairs, once each, and is preserved. Rejected decisions can retain RFI settings for review without producing contributions. Labels, model identities, rejection reasons and unreviewed status stay in SSDDR. |
| `FinalProposal` | `final_decision` transfers zero-based inclusive RFI ranges and zero-based half-open continuum ranges. SALSA applies RFI before the optional fit on the selected BBC's working velocity grid. |
| Calibration choice | `table_calibration_decision` parses a complete version-1 cache snapshot through SALSA and requires an explicit endpoint choice. Reuse that decision for both polarizations when they share the resource and endpoint policy. `calibration_decision` uses an explicit Jy/K manual factor or explicit uncalibrated state. A factor of one remains applied calibration. Missing resources or out-of-coverage results remain explicit for SSDDR to handle. |
| Intermediates and product | Call `reduce_scan`, `stack_scans`, `finish_stack` and `calibrate_final` for staged work, or `reduce_observation` with a `ReductionPlan` for complete decisions. Read fit masks, original and interpolated rows, contributions, ordered stack means and unscaled final rows from the public results. Use the product's circular rows, individual grids, provenance and Stokes directly. SSDDR supplies mismatch permission and maintains naming and publication. |

The prepared view borrows the `ScanSet.mergedScans[*].pols` storage through
read-only views. The view and original-row traces keep those buffers alive
after the `ScanSet` reference is released. Keep the underlying buffers stable
for their entire lifetime. In migrated paths, keep edits outside those buffers.
If an editor needs a writable row, copy just
`prepared.pair(index).row(bbc)` or `scan.interpolated` at the editing boundary.
The adapter allocates no full-observation copy. It snapshots decisions through
SALSA's value objects. SALSA owns metadata and grids, the computed
interpolation and fit arrays, contributions, stack means, unscaled final rows
and products. A no-edit preview can still share the original row. Reuse the
contributions of unchanged accepted pairs, the stack for changes limited to
final edits, and the unscaled final row for recalibration. Request full traces
for verification or review that needs them. In interactive state, retain the
current results and actual undo checkpoints within the existing session.

## Session compatibility and API needs

`WorkspaceRecord` persists archive identity and user options, observing mode,
BBC selection, calibration default and override, and FITS destination, path,
ownership and file identity. It can restore a completed entry from a verified
existing file. Reduction decisions, array results, retained drafts and view
state live in memory. Preserve the existing recent-workspace schema and use
the retained session to recover interactive state.

`ReductionSelection` records selected slots. `PolarizationReview` records the
saved slot, `ADDED`/`DISCARDED`/`NOT_PROCEEDED` decisions, ordered accepted
pair indices, accepted baseline settings, scan RFI edit steps and edited rows,
stack mean, final settings and edit steps, original final input, unscaled row
and fit trace. Original proposals, overrides, rejection reasons and model
labels retain their review roles. The app also keeps the applied factor and
provenance, independent of available factors, and `PolarizationDraft` holds
separate mutable revision state. Carry these decisions into the explicit
SALSA inputs as their stages migrate. Keep scientific result objects in
memory and preserve existing no-refit/no-recalibration resume behavior.

Two boundaries matter for the final handoff:

- One scan decision describes one interpolation mask on an original pair row.
  Sequential manual edits can change the result of subsequent interpolation.
  The public `reduction` kernels can process an explicitly supplied working
  row, but `programmatic.reduce_scan` only creates a `ScanContribution` from
  the prepared original and a single mask. For the typed incremental stack
  path to admit sequential edits, a public composition API needs to accept an
  independently edited row for the specified observation occurrence, BBC
  and pair, validate its shape and create the corresponding checked
  contribution. S.6E.2 uses the public row kernels for both original and
  edited inputs and passes their residual arrays to the existing stack.
  For final edits, preserve operation order and undo checkpoints. The public
  final kernels can process a supplied working row, and `UnscaledSpectrum`
  and `ProductPolarization` can carry the result.
- Newly applied table calibration can retain SALSA's `Calibration` and its
  original validated band. A legacy saved factor with table metadata and
  normalized samples alone lacks the original source text. SALSA's public
  table provenance currently requires a `CalibrationBand`, which is
  constructed from complete source tables. If legacy review conversion must
  support that state without the original snapshot, a public API needs to
  admit an already applied factor with its saved method, identity, checksum,
  generation, epoch/coverage and polarization/BBC coordinates without
  re-evaluating the factor. The adapter currently rejects conversion of that
  saved state. The first scan-fit call-site switch can use the existing API.

## Production call-site sequence

| Stage | Call sites and verification gate |
| --- | --- |
| S.6E.2 — Interactive scans | `dataContainter.__init__` prepares the loaded RAW once. `scan_fit` and `apply_scan_proposal` use the public SALSA row kernels. The UI plots the returned mask and baseline, uses unfolded RMS and displays the running stack's peak SNR. Ordered acceptance, rejection and sequential edits retain application ownership. See the [S.6E.2 record](#s6e2-interactive-scan-reduction). |
| S.6E.3 — Final spectrum, calibration and FITS | The app uses SALSA row kernels, calibration bands, `ReducedProduct` and the exclusive writer inside SSDDR's publication transaction. See the [S.6E.3 record](#s6e3-final-spectrum-calibration-and-fits) for v2 Stokes, saved products, and legacy compatibility inputs. |
| S.6E.4 — Automatic and programmatic | Translate complete plans from `data/programmatic.prepare_reduction`, `Workspace._reduce_candidate` and `headless.manual_main` and validate against `reduce_observation`. In `DecisionProvider.propose_scans` / `propose_final`, `data/batch.run_batch`, `headless.automatic_main` and `doAutoReduction`, use staged results because final segmentation needs the computed stack. Keep inference, labels, rejected/fallback decisions, cancellation and progress with SSDDR. Verify proposal-to-effective decision parity, review projection, batch/CLI output and publication order. |
| S.6E.5 — Session and packaging | Check `_polarization_review`, `open_revision`, `publish_revisions`, `UI/workspace_state.py` and `WorkspaceRecord.restore` for untouched peer results, independent drafts, no-refit resume, stable output identities and retry after failed publication. Verify source install, wheel and the native PyInstaller targets with the locked dependency. Keep the application and SALSA releases independent. |
| S.6F — Final regression and duplicate removal | Run the application and scientific reference suites against the SALSA-backed production paths. Retire duplicated code in `data/numerics.py`, reduction methods, legacy FITS construction and calibration arithmetic only after all callers and regression gates have migrated. Preserve the independent historical SSDDR checkout and fixtures. |

## S.6E.1 verification

Linux x86-64, CPython 3.12.16, NumPy 2.4.2, Astropy 7.2.0, PyQt6/Qt 6.11.0
and ONNX Runtime 1.32.0. Tests used local IERS B and DE430 resources and
the existing `2185bc6` legacy comparison revision. Both the original and
candidate reader pins were verified from their installed VCS metadata.

| Suite | Result |
| --- | --- |
| SSDDR before the change | 382 passed, one PowerShell-dependent skip, 162 warnings with the unit suite and each offscreen integration file in separate processes. The combined baseline invocation intermittently segfaulted in Qt icon refresh. The split runs exercised all tests, including both themes. |
| SSDDR with the S.6D pin | 395 passed, one PowerShell-dependent skip, 168 warnings with the same split. The 13 adapter cases include a real replay of the frozen on-off plan and checks of ordered membership, index boundaries, grid selection, calibration and array ownership. The six additional warnings came from the extra archive processing in that test. |
| SALSA APIs and input handling with the pinned install | 149 passed, two expected failures, six warnings, zero skips or unexpected failures. The xfails cover existing RAW pair-semantic admission and concurrent writes to the same legacy SALSA JSON destination. SALSA fixtures and its documented example ran from a separate tree against SSDDR's installed backend. |
| SALSA full observation replay | All 1,631 applicable historical arrays and 10,304 corrected-V samples matched. All five circular FITS payloads matched. Three files differed by one byte each in the documented `DOPP_VSU` card. Two FITS files were byte-identical. The replay consumed the accepted independent SSDDR captures. |

The test warnings were the established divide-by-zero and invalid-value
diagnostics in optimized RAW ACF processing. A fresh `uv 0.11.7` locked install
fetched the portable GitHub pin and passed `uv lock --check` and `uv pip check`
with no dependency conflicts. The editable install resolved to a separate
SALSA checkout at the same commit and passed the focused adapter unit tests.
Ruff 0.15.10 passed. The sdist and wheel built, and the wheel smoke check passed
outside the checkout. It exercised CLI help, the adapter import, the locked
SALSA VCS metadata, both themes, icons, branding, calibration configuration
and factory model inference.

At `QT_SCALE_FACTOR=1.25` under the offscreen Qt plugin, the baseline and
candidate each passed eight appearance cases and failed the same two
window-geometry restoration checks with identical rectangle differences.
Native desktop and installer verification is scheduled for S.6E.5.

## S.6E.2 interactive scan reduction

The before revision was SSDDR `32b000b7e5f78c6b22f5a4db82fef1447580d279`
on `salsa-backend-migration`, descended from independent reference
`421f70b80b619b5427fa7eeb2994cce332c99934`. Both repositories were clean
at intake. The package declaration and lock still select SALSA
`9bcfc370b1d8a32a7430aea3436a55be73dcc3ea`. The existing `.venv` pointed to
an older SALSA commit. A disposable locked installation verified the actual
module path and installed VCS commit with uv 0.11.7. `uv pip check` found no
dependency conflicts. The immediate S.6E.1 suite reproduced 395 passes,
one PowerShell-dependent skip and 168 known RAW warnings.

### Production handoff and lifetime

`ObservationEntry.initialize` keeps lazy loading and publishes the session
only after its construction succeeds. The constructor validates the
loaded `ScanSet`, protects its pair arrays and prepares once. It uses
SALSA's per-BBC grids and observation diagnostics. The existing
`freqTab` and `velTab` matrices project those axes for application callers.
The reader still controls archive order and RAW science. A failed initialization
or replacement follows the existing workspace error path.

The SSDDR-owned `ScanSet` stores a single original sample buffer per pair.
The owner is marked read-only and `pols` and `backupPols` expose read-only
buffer views. Both the prepared view and the app borrow this storage.
`scan_samples(bbc, pair)` takes a one-based slot and a zero-based archive
pair and returns the effective row. Explicit edits allocate just the row
that changes. The session freezes that row before retaining it. Subsequent
edits use the preceding edited row and replace it. Undo drops the row
replacement. Reviews and drafts can reuse these read-only rows and have
independent mappings, including when both polarizations use one BBC.
JSON export retains the effective rows. The ML provider reads the same
effective rows through `scan_samples`.

`fitChebyForScan` remains the tuple projection of `scan_fit`. It returns
the full channel axis and baseline with the contribution already folded
for frequency-switch or unfolded for on-off. The adapter's `fit_scan_row`
passes SSDDR's baseline settings to `reduction.fit_scan_residual` and
preserves the application's fit-support exception. `apply_scan_proposal`
and `remove_channels` use the public channel mask and interpolation kernels.
`__plotScanNo` and `__fitAndPlot` use the returned mask, full baseline and
residual. `calculateFitRMS` uses the full unfolded residual, and
`calculateSNR` uses the existing peak-to-edge-RMS estimator on the running
stack. Raw Tsys, elapsed time, zenith and amplitude plots use the prepared
observation diagnostics. The fit applies the configured edge fraction,
rounded down with one channel minimum per edge. GUI intervals still select
the one-based channel centers they cover.

The session keeps one computed scan fit keyed by BBC slot, pair ordinal,
observing mode, degree, continuum bounds and edge fraction. A sample change
evicts a matching fit. Clearing scan state or restoring BBC edits clears
that entry. After acceptance or rejection, the GUI updates the running stack
display, while a scan fit with the same inputs can be reused. Workspace
resume and polarization review restore their retained presentation snapshots.
Membership changes clear the affected final edits through the existing
invalidation path. Acceptance retains the read-only SALSA contribution's
samples and the existing ordered application membership and baseline records.

### S.6E.3 handoff

- `stack_mean`, `_require_stack_mean`, `calculateSpectrumFromStack` and
  the legacy `setLHCTab` / `setRHCTab` entry points still consume the ordered
  sample arrays. Route them through SALSA's public `stack_mean` with the
  validated BBC channel count. A typed `stack_scans` path needs a public
  way to admit an edited-row contribution with its pair and BBC identity.
- `apply_final_proposal`, `fitChebyToFinalSpec`, `_evaluate_final_baseline`,
  `removeChansOnFinalSpectrum`, `cancelChangesFinal` and `alternateRMSCalc`
  still use the legacy final kernels or state. Preserve sequential edits,
  undo and the unscaled checkpoint when moving final baseline and diagnostics.
- Move `findCalCoefficients`, `prepare_table_calibration`, `calibrate` and
  `uncalibrate` with the saved calibration. Keep the original table snapshot
  or address the legacy provenance boundary described above. Then route
  `getFinalPols` and the combined view through `ReducedProduct.stokes` and
  consume working V = (R − L) / 2 once. The existing production V remains
  the historical R − L through S.6E.2.
- Move scientific FITS construction in `_write_fits` and `exports.write_fits`
  to the SALSA HDU builder. SSDDR retains staging, overwrite rules, product
  ownership and failure/retry behavior. `data/numerics.py` retains the
  legacy final operations and independent scan comparison helpers. The
  legacy `_frequency_grid` / `__generateVelTab` helpers support callers that
  explicitly recompute the compatibility grids from modified metadata.

### Verification

The locked Linux x86-64 environment used CPython 3.12.16, NumPy 2.4.2,
Astropy 7.2.0, PyQt6/Qt 6.11.0 and ONNX Runtime 1.32.0. The suite ran
offline with the local IERS B and DE430 cache and Git revision `2185bc6`.
At normal offscreen scaling the unit and integration files passed in
separate processes. S.6E.2 passed 397 tests with the same PowerShell skip
and 168 established RAW ACF warnings. The new GUI test instruments the
production SALSA calls and checks redraw reuse, baseline bounds and degree,
folding, RMS and SNR inputs, acceptance, rejection, sequential removal and
undo, BBC changes and lazy preparation. A session-isolation test verifies
that two sessions can borrow the same RAW rows and keep independent edits
and contributions. Existing tests cover suspended sessions, independent
drafts, both themes, automatic models, programmatic and CLI reduction,
and FITS publication. With the actual factory models, the baseline and
candidate produced identical model input and label hashes for both
polarizations of the frequency-switch and on-off test archives. Accepted
membership, statuses, stack means and unscaled final rows also matched.
At 125% offscreen scaling both revisions reproduced the two known
window-geometry assertions (eight passed). Desktop and native installer
verification remain S.6E.5 work.

Ruff 0.15.10, lock validation, source and wheel builds, and installed-wheel
checks passed. The installed wheel was exercised outside the checkout with
CLI help, both themes, icons, branding, calibration configuration and factory
model inference. An installed-wheel smoke test also loaded a real archive
offline, prepared it once, fitted and accepted a 2,048-channel contribution.

The installed SALSA API and fixture suites passed 149 tests with the two
established RAW pair-semantic and concurrent JSON writer xfails, and six
RAW ACF warnings. Frozen fixture integrity passed. The SSDDR scan replay
matched 1,342 arrays bit for bit in each numerical dispatch across three
frequency-switch cases and one on-off case. The replay verifies grids,
original and interpolated rows, fit membership, coefficients and evaluated
baselines, residuals, fit RMS, ordered stack contributions and peak SNR
against independent SSDDR captures. Re-run it with the installed backend
and the existing complete S.6D reference captures:

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
uv run --locked --no-sync python scripts/verify_salsa_scan_reference.py \
  --salsa-source ../ncu-salsa-rt4 \
  --replay ../ncu-salsa-rt4/build/s6d/reference-native \
  --de430 "$DE430_FILE"
OPENBLAS_CORETYPE=Haswell NPY_DISABLE_CPU_FEATURES=X86_V4,AVX512_ICL \
  uv run --locked --no-sync python scripts/verify_salsa_scan_reference.py \
  --salsa-source ../ncu-salsa-rt4 \
  --replay ../ncu-salsa-rt4/build/s6d/reference-replay \
  --de430 "$DE430_FILE"
```

### Interactive measurements

Measured on Linux with an Intel Core i5-11400F and the versions above.
Frequency-switch used the 15-pair `g30p398_20160517.tar.bz2` archive. On-off
used the 20-pair `g111p25_20170318.tar.bz2` archive. Both have 4,096 input
channels per BBC. Each revision ran with warm local astronomy caches and
single-threaded BLAS. The core measurement used BBC 3, degree 4, and
continuum ranges 10–824, 1224–2872 and 3272–4086. Refit alternated the first
upper bound between 823 and 824. The degree test alternated 4 and 5, and the
edit removed channels 800–833. Acceptance followed a preview, with reset
and warm-up outside the timer. `perf_counter_ns` medians used 100 core
iterations, 60 Qt iterations and three whole-session loads. Peak traced
Python and NumPy allocations came from separate `tracemalloc` runs (20
iterations, one for whole-session load). Post-RAW setup received already
loaded pairs and isolates validation, diagnostics, grids and preparation.
The offscreen timings include Qt plot updates and event processing at 100%
scaling. The initial multi-window baseline benchmark hit a segfault. The
reported runs used one process per revision, archive and measurement group.

| Operation | Frequency-switch ms, baseline → S.6E.2 | On-off ms, baseline → S.6E.2 | Frequency-switch peak KiB, baseline → S.6E.2 | On-off peak KiB, baseline → S.6E.2 |
| --- | ---: | ---: | ---: | ---: |
| Warm archive load through session setup | 501.43 → 397.00 | 593.35 → 550.63 | 8,307 → 8,054 | 11,097 → 10,719 |
| Setup after RAW | 0.742 → 1.013 | 0.929 → 1.366 | 264 → 303 | 391 → 571 |
| Scan navigation, fit and RMS | 0.777 → 0.733 | 0.705 → 0.726 | 394 → 394 | 394 → 394 |
| Refit with changed continuum | 0.720 → 0.728 | 0.690 → 0.715 | 394 → 394 | 394 → 394 |
| Change polynomial degree | 0.789 → 0.752 | 0.710 → 0.716 | 419 → 419 | 419 → 419 |
| Remove channels | 0.036 → 0.055 | 0.036 → 0.054 | 133 → 133 | 133 → 133 |
| Accept after preview | 0.369 → 0.011 | 0.331 → 0.011 | 394 → 4 | 394 → 6 |
| Reject an accepted scan | 0.0027 → 0.0014 | 0.0027 → 0.0014 | 0.19 → 0.19 | 0.19 → 0.19 |
| Repeat preview science | 0.747 → 0.368 | 0.689 → 0.353 | 394 → 0.35 | 394 → 0.35 |
| Offscreen scan navigation and paint | 48.06 → 46.02 | 44.26 → 45.16 | 1,431 → 1,431 | 1,463 → 1,431 |
| Repeat offscreen redraw and paint | 21.29 → 21.39 | 20.73 → 19.90 | 1,431 → 1,314 | 1,462 → 1,330 |

The whole-session trace retained 7.99 → 6.28 MiB in frequency-switch and
10.71 → 8.53 MiB in on-off. The app drops the eager copy of every pair while
keeping one fit trace and, after an edit, its 32 KiB effective row. A new
numerical fit has roughly the same peak scratch allocation. The raw-load
medians include reader timing variability. The isolated setup is about
0.27–0.44 ms longer and the measured offscreen redraws are dominated by
plotting and painting.

## S.6E.3 final spectrum, calibration and FITS

SSDDR started from clean `salsa-backend-migration` commit
`fd06179c7b198f031069d32463733fe5bdde7a4d` and the frozen independent
reference remains `421f70b80b619b5427fa7eeb2994cce332c99934`. The clean SALSA
checkout and SSDDR's package declaration, lock and installed VCS metadata
all identified `9bcfc370b1d8a32a7430aea3436a55be73dcc3ea`. The disposable
locked environment imported the installed SALSA module and reproduced the
S.6E.2 baseline of 397 passes, one PowerShell-dependent skip and 168 known
RAW warnings. No dependency changes were needed.

### Scientific and application boundaries

- `stack_mean` passes the existing accepted arrays in acceptance order to
  SALSA's `reduction.stack_mean`. Membership travels with the session.
  The cached mean is valid for those same immutable row objects in that
  order and for the selected channel count. A change to membership or an
  accepted contribution invalidates the cache and final working state.
  A final fit, edit or calibration works on the retained stack or edited
  row without preparing RAW or fitting scans.
- `apply_final_proposal` calls SALSA `finalize_spectrum`. Manual final
  removal and physical bounds use the public interpolation and velocity
  range kernels. `fitChebyToFinalSpec` uses SALSA `fit_baseline` on the
  selected BBC's velocity grid and retains the actual mask and evaluated
  polynomial. A refit replaces the previous baseline from its saved input.
  If the user removed channels after that fit, their ranges are replayed
  in order onto the pre-baseline input before the replacement fit. Undo
  returns to the original stack. The summary keeps SALSA's historical
  working edge RMS and peak SNR, with the established short-row behavior.
- The calibration cache still owns HTTP, local imports, version-1 disk
  snapshots, metadata and refresh. Each loaded `caltab` wraps one SALSA
  `CalibrationBand`, which parses and keeps immutable LHC/RHC curves.
  Lookup uses the supplied epoch and actual selected rest frequency. The
  application owns missing or ambiguous band messages and the explicit
  `use_nearest` decision. `CalibrationProvenance` projects fields and
  samples for the UI and retains the original SALSA decision for export.
  Dates, coverage, checksums, generation, and local or remote source
  records retain their existing roles. The model-assisted final proposal
  uses the same lookup and keeps its existing policy.
- Final working calibration uses `UnscaledSpectrum` and SALSA
  `apply_calibration`. Recalibration changes the factor on the same
  unscaled input. Calibration results and their captured sources are kept
  with each review and draft, so a refresh only changes availability. A
  restored draft reuses its result where available. A rebuilt same-BBC
  stack can retain its applied factor. The existing BBC-change path clears
  that calibration. The compatibility setter `finalFitRes` still accepts
  a newly supplied scaled row. Normal calibration undo uses the retained
  unscaled input. Factor one is applied calibration. An absent table,
  including at 22 GHz, permits an intentionally uncalibrated K product.
- `_product_row`, `_science_product` and `getFinalPols` retain per-pol
  SALSA `ProductPolarization` objects and one `ReducedProduct` for the
  confirmed pair. `I = (L + R) / 2` retains SALSA's split-halves evaluation
  order. `V = (R − L) / 2` is consumed directly in the combined plot and
  result API. V and an RMS derived from V have half the historical working
  amplitude. Neither scan nor final ML inputs consume combined Stokes.
  Individual axes remain native. Index-wise combination uses LHC as the
  shared reference, with existing manual warnings and explicit permission
  in the automatic and explicit-plan paths. SSDDR checks dimensions,
  finite rows and compatible K/Jy states before combination or export.
- `_write_fits` publishes the SALSA product with the installed SSDDR
  release. `exports.publish_reduced_fits` gives the exclusive SALSA writer
  a new filename under the existing same-filesystem staging directory.
  SALSA owns header types, Float32 circular payloads, reversal and HDUs.
  SSDDR owns the final name, reservation, overwrite policy, cancellation
  checkpoint, atomic link or replace, and ownership transfer. Drafts
  retain their unscaled and calibrated rows, and successful publication
  adopts only the revised polarizations. Failed stages preserve the
  confirmed product, prior file and its owner. The verification test
  instruments the live scan-to-summary, calibration and writer calls and
  exercises a failed replacement followed by retry.

Working rows and accepted contributions borrow immutable SALSA storage
where available. A prepared pair still owns the original RAW buffer and
working scan edits remain session-local. The final session keeps the mean,
unscaled edit checkpoints, current calibrated result and confirmed row
references. Drafts share immutable scientific results and replace their
own application state on edit. Combined Stokes are retained for the
confirmed pair and rebuilt only with changed rows. FITS HDUs and output
conversion arrays are operation-local. The FITS reader independently masks
the outer 25 channels and derives its display data from reversed Float32
circular samples. Its rules are separate from the working-row diagnostics.

### Compatibility cases requiring a later decision

During S.6E.3 the legacy writer remained reachable for application inputs the
then-pinned writer could not faithfully express. These include short legacy rows of 50
channels or fewer, diagnostic grids supplied directly with non-increasing
axes, callers that supplied only previously scaled arrays without a
prepared observation, and legacy calibration provenance lacking a
matching original SALSA snapshot. The route is selected before writing.
Scientific or filesystem errors from the SALSA writer propagate through
the normal retry path. For earlier synthetic and injected data, SSDDR
continues to use the SALSA Stokes kernel after its existing compatibility
checks. All five frozen products, including the 64-channel mismatched-grid
case, exercise the SALSA writer.

A future SALSA API or compatibility decision would need to define any
supported short-row writer profile and admission of already applied
legacy table factors with their original declared fields. Typed scan-to-stack
composition needs to admit an independently edited row's contribution with
its observation, BBC and pair identity. S.6E.3 uses the public array stack
kernel and preserves these identities in the application instead of
manufacturing SALSA private storage. Legacy numerical helpers remain for
historical comparisons. No SALSA source change is required for the
ordinary archive workflow.

### Controlled verification

[The production replay](../scripts/verify_salsa_final_reference.py) uses
the existing independent S.6D captures. It publishes through SSDDR
`Workspace.reduce`, watches the installed SALSA serializer and rejects
use of the legacy writer. It covers frequency-switch endpoint and in-range
table calibration, on-off manual calibration, frozen factory-automatic
decisions and the uncalibrated synthetic mismatched-grid case. In matched
native and reference-compatible dispatch, ordered contributions, means,
final effective fit masks, coefficients, baselines, unscaled rows,
calibrated circular rows, coordinates and diagnostics matched bit for bit.
I matched the historical I, and working V matched the separately authorized
half-difference. Native SALSA readback matched all circular and derived
Stokes samples, velocity grids, RMS, edge masks and metadata after the
explicit card exceptions.

All five FITS payloads and remaining typed cards matched exactly in each
dispatch. The primary `VERSION` card records installed SSDDR 1.31, while
the captured files record 1.30. The accepted `DOPP_VSU` last digit differed
in three native products (`fs-endpoint`, `onoff-manual`, `fs-automatic`)
and also in `fs-interpolated` under reference-compatible dispatch. The
largest difference was 3.56 × 10⁻¹⁵ km/s. The script checks the producer
release and permits at most two representable Float64 steps on that Doppler
card. It compares every other byte.
The separately run SALSA S.6C tests retain byte equivalence for identical
writer inputs. The SALSA regression suite passed 149 tests, with two
established RAW pair-semantic and concurrent JSON writer xfails and six
RAW ACF warnings.

SSDDR passed 398 tests at normal offscreen scaling, one more than the
baseline, with one PowerShell-dependent skip and 168 established RAW ACF
warnings. Tests ran offline across unit and separate integration processes.
The before/after factory model input and label hashes, accepted membership,
stack means and final unscaled rows matched for real frequency-switch and
on-off inputs. At 125% offscreen scaling both revisions reproduced the two
known window-geometry assertions (eight passed). The English and Polish
academic and illustrated HTML/PDF guides were rebuilt, their internal links
checked and the affected PDF pages inspected. The build reported the
existing optional `updates-available.png` placeholder.

Locked dependency checks, Ruff, source-distribution and wheel builds
passed. The wheel was installed outside the checkout and passed both CLI
help entry points, package resources, theme, branding, icon and factory
inference smoke checks. The five scientific and FITS replays also passed
from the installed wheel in both dispatch modes.

A local harness compiled the tagged RT4SV++ Desktop 2.10 reader sources at
`ef979aec254ad3bb1f7ef3a2a93d9dc50507891f`. Both old and new FITS from the
four real cases produced byte-identical decoded numeric reports for samples,
velocities, timestamps and RMS. The Desktop reader refused both versions
of the synthetic file because it requires defined Doppler terms. The
existing SALSA reader opened both synthetic products and their scientific
readback matched. This executed Desktop's data reader. Interactive Desktop
and independent physical review are separate verification.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
uv run --locked --no-sync python scripts/verify_salsa_final_reference.py \
  --salsa-source ../ncu-salsa-rt4 \
  --replay ../ncu-salsa-rt4/build/s6d/reference-native \
  --de430 "$DE430_FILE" --output "$NEW_REPLAY_DIRECTORY"
```

For `reference-replay`, select `OPENBLAS_CORETYPE=Haswell` and
`NPY_DISABLE_CPU_FEATURES=X86_V4,AVX512_ICL` as in the S.6E.2 replay.

### Final-stage measurements

Measured on the same Intel Core i5-11400F and locked Linux environment as
S.6E.2 with one BLAS thread. The two real archives were `g30p398_20160517`
(2,048 final channels) and `g111p25_20170318` (4,096). Each stage used four
contributions in order 2, 0, 3, 1, degree four and the same ranges. The
table lookup used two synthetic epochs bracketing each MJD. Calibration
timings use manual factors 2 and 3. `perf_counter_ns` reports medians of
100 calls (40 serialization/publication calls), with setup and reset out
of scope. `tracemalloc` reports median peak Python/NumPy allocation in
separate runs (20 core and 10 FITS calls). Serialization writes to an
unused temporary pathname without the application link/replace step.
Publication measures the complete session-level atomic replacement on
the same local filesystem. These are core timings and exclude Qt rendering.

| Stage | FS ms, before → after | FS peak KiB, before → after | On-off ms, before → after | On-off peak KiB, before → after |
| --- | ---: | ---: | ---: | ---: |
| Ordered stack, cold | 0.010 → 0.023 | 81 → 81 | 0.015 → 0.029 | 161 → 161 |
| Final baseline | 0.154 → 0.159 | 114 → 114 | 0.237 → 0.246 | 225 → 225 |
| Final channel edit | 0.026 → 0.027 | 67 → 67 | 0.034 → 0.036 | 133 → 133 |
| Calibration lookup | 0.004 → 0.011 | 0.42 → 0.85 | 0.004 → 0.011 | 0.42 → 0.85 |
| Apply calibration | 0.007 → 0.017 | 19 → 33 | 0.007 → 0.016 | 37 → 65 |
| Recalibrate | 0.007 → 0.015 | 19 → 33 | 0.007 → 0.031 | 37 → 65 |
| Combined construction | 0.012 → 0.060 | 49 → 66 | 0.017 → 0.119 | 97 → 130 |
| Combined result access, warm | 0.012 → 0.027 | 49 → 4 | 0.017 → 0.034 | 97 → 6 |
| FITS serialization | 4.866 → 4.733 | 207 → 140 | 4.913 → 5.553 | 239 → 156 |
| Complete replacement | 4.904 → 4.843 | 206 → 139 | 5.013 → 5.222 | 238 → 155 |

### S.6E.4 handoff

Keep the staged approach in `DecisionProvider.propose_scans` and
`propose_final` because the final model consumes the accepted stack.
`prepare_reduction` already uses SALSA-backed science through the shared
session operations. Migrate its orchestration and the complete explicit
plan path in `Workspace._reduce_candidate` / `headless.manual_main` without
redoing the numerical migration. Keep failure-to-rejection translation,
original labels and effective review decisions with the app. In
`data/batch.run_batch`, `headless.automatic_main` and GUI worker adoption,
verify checkpoints between model batches and immediately before publication,
single model selection per batch, warning transfer, and ownership adoption
on the GUI thread after success. Preserve sequence and overwrite rules on
collisions, CLI flags and the existing result and review projections.

### Maintainer manual scientific validation

The maintainer independently reduced four real RT4 observations in the
previous release and on the integration branch. The observations were
`cepa_596180666`, `g111p25_596359018`, `g30p398_575259877` and
`g75p76_583310413`, covering different sky directions and observation
epochs. The maintainer reported no noticeable differences in the resulting
spectra. This completes the maintainer's manual scientific and usability
validation for those reductions. Controlled numerical regression remains
the evidence for identical effective decisions. Independent physical
validation of the astronomical algorithms is a separate investigation.

**Controlled comparison.** Reduce one frequency-switch archive and one
on-off archive in the old SSDDR release and the integration branch. Use the
same BBCs, ordered accepted pairs, scan and final continuum regions,
degrees, edge fractions and RFI edits. Record the table generation and
applied factors, including an endpoint case if appropriate, and repeat
with an uncalibrated observation such as the 22 GHz on-off example. Use the
same calibration factors in both runs. Compare circular spectra on their
native axes, line centers and profiles, amplitudes, continuum and noise.
Compare I directly and compare new V with half of old working V. Open
both FITS files in tagged RT4SV++ Desktop 2.10 and compare decoded spectra,
RMS, axis, units, calibration and grid warnings. Save both outputs and the
chosen decisions before investigating any discrepancy.

**Independent manual reduction.** Reduce the same archives with ordinary
independent interactive choices. Check baseline and channel editing,
removal undo, changes to fit order, return to scan editing, and one saved
polarization followed by the other. Revise one confirmed polarization and
verify the peer row and provenance. Exercise uncalibration, a manual trial
factor and final FITS reopening in Desktop. Compare line position, amplitude,
noise, profile shape and polarization. Different legitimate membership or
continuum choices can yield different spectra. Investigate systematic
differences and separate them from choice-dependent changes. Record the
results and any unresolved issues under this heading. Historical agreement
and automatic reader checks establish implementation compatibility.

## S.6E.4 automatic, CLI and programmatic reduction

The integration branch started at `3e1aed07373344e52bc8b31038ac5e4a79777a19`.
The automated baseline used `1ac8829`, the immediately preceding S.6E.3
science commit, with its locked environment. The intervening commit
declared SSDDR 1.40 while the lock still identified the project as 1.31.
Synchronizing that single editable-project entry restored locked installs
with every dependency version retained. The source declaration, lock,
clean SALSA checkout and installed VCS metadata agree on
`9bcfc370b1d8a32a7430aea3436a55be73dcc3ea` with Git LFS enabled. The
independent application reference remains `421f70b80b619b5427fa7eeb2994cce332c99934`.

### Execution and ownership

| Production call site | Operation and owner |
| --- | --- |
| `headless.manual_main`, `Workspace.reduce`, `programmatic.prepare_reduction` | SSDDR interprets the existing one-based CLI pair labels and accepts the legacy per-pair plan in archive order. Both plan and provider paths translate explicit one-based BBC slots and zero-based pair identities through `scan_decision` and `final_decision`. The app retains bounds, labels, validation and rejection policy. |
| `dataContainter.apply_scan_proposal` | An original prepared row uses SALSA `reduce_scan` for repair, fitting and folding. Rejected rows are excluded and can still retain explicitly requested repairs for review. Existing edited rows and injected sessions use the shared SALSA array kernels for sequential edits. |
| `dataContainter.stack_mean` and `apply_final_proposal` | One ordered collection of current typed contributions uses SALSA `stack_scans`. The same cached stack feeds final ONNX inference and SALSA `finish_stack`. `calibrate_final` constructs the saved polarization row from the unscaled result and the app's approved factor or lack of calibration. Custom axes and historical provenance use the shared SALSA kernels when a prepared-grid result cannot represent the application input. |
| `clearStack`, `_science_product`, `exports.publish_reduced_fits` | Confirmation adopts the staged SALSA row. The existing `ReducedProduct` combines the circular rows with `ssddr_working_stokes_v2` and supplies the exclusive SALSA FITS writer. SSDDR retains unit and dimension gates, grid permission and warnings, staging, destination and ownership. |
| `DecisionProvider`, `run_batch`, `headless.automatic_main` and the Qt automation worker | The app pins one bundle per batch, runs scan inference on the original circular pair rows and generates explicit decisions. The final model consumes each accepted circular stack in frequency-switch mode. On-off skips final inference. Thresholds, preprocessing, CPU providers, proposal policies and command-line defaults retain their existing contract. |

Both automatic and explicit-plan execution drive SALSA's staged public
API. Live final-model decisions depend on the accepted stack, and SSDDR
retains a review record for each polarization. This route releases each
scan fit trace as it goes. The complete SALSA `reduce_observation` is used
as an independent composition check on the same prepared input. The
application keeps original model proposals when scientific support causes
automatic rejection or skips final edits. The effective decisions, labels
and reason continue to drive the existing review.

The prepared view borrows the protected RAW pair buffers. The active
proposal phase retains typed contributions and their immutable sample
views. Confirmation retains the accepted samples, applied repairs, original
mean, unscaled final and edited checkpoints, calibrated rows and recorded
decisions. It releases per-scan traces and typed stack bookkeeping. Draft
edits reuse the saved inputs and the peer polarization. Retained automatic
results open for review without RAW preparation or calibration replay.
The GUI worker hands off the published result to the main thread. The
sequential queue drops its reference to each processed entry, so the
headless callback can release a published session while the path and owner
remain in the workspace ledger. No file identity or archive protection
depends on the lifetime of a scientific candidate.

Cancellation checks stay with the app around scan inference batches,
scientific decisions, final polarization confirmation and FITS publication.
The pre-publication check runs after scientific serialization and before
atomic link or replace. A cancelled or failed candidate leaves previous
products and owners available. Batch tests exercise cancellation,
overwrite collisions, isolated candidates, main-thread adoption, manual
review and revision. Individual native calls complete before the next
checkpoint.

### Verification

- The extended [frozen production replay](../scripts/verify_salsa_final_reference.py)
  compares scan masks, coefficients, evaluated and interpolated rows,
  residual diagnostics, membership and ordering, stack means, final fit
  diagnostics, per-pol calibration, typed FITS cards and SALSA readback
  on all five existing S.6D cases. It runs the factory-decision
  fixture through the provider workflow and the other cases through
  explicit plans. Both matched dispatch modes passed. Direct SALSA
  `reduce_observation` on the same prepared inputs produced the same
  circular rows, working Stokes, calibration decisions and FITS bytes as
  SSDDR. The only historical FITS differences were the installed SSDDR
  producer version and the same accepted `DOPP_VSU` variation recorded in
  S.6E.3. All five used the SALSA writer, including the 64-channel
  mismatched-grid case.
- [Live inference capture](../scripts/capture_salsa_automatic_inference.py)
  used the factory 0.1.0 bundle, CPU ONNX Runtime 1.32.0, batch size four,
  BBCs 3/2 and matching locked NumPy, RAW and astronomy inputs. The frozen
  SSDDR source, S.6E.3 and S.6E.4 agreed exactly for raw inference inputs,
  normalized tensors, logits, probabilities, mapped labels, proposed
  bounds, effective decisions, accepted contributions, stack means and
  final spectra on the real frequency-switch and on-off archives. The
  ten tensors per observation came from scan and final models for
  frequency switch and only the scan model for on-off. Accepted memberships
  were 15/15 and 20/20 per polarization, respectively. All four SALSA
  readback rows, native velocities and RMS matched. The working-V check
  used the authorized half-difference. FITS bytes from live runs differed
  only in the SSDDR producer version.
- The compiled tagged RT4SV++ Desktop 2.10 data reader returned identical
  reports for both live historical/new FITS pairs. This exercised the
  data reader. The interactive Desktop application and startup on other
  operating systems remain separate verification.
- Real offscreen GUI automatic and headless automatic runs used the same
  typed stack, finish and calibration operations once per polarization
  and produced the same FITS. Instrumented real explicit headless runs
  prepared RAW once and called the SALSA writer once. Separate processes
  with PyQt6 blocked and no display exercised help, the module
  `--headless` entry point, explicit manual factors, uncalibrated
  frequency-switch and on-off reduction, local strict and endpoint
  table calibration, duplicate input, overwrite and local model selection.
  Real explicit CLI products also matched the frozen source when given the
  same inputs and options, with the producer version card excepted.
  GUI `--nocal`, progress, exit codes and lifecycle remain covered by
  application regression tests. Automatic table modes still require the
  requested table coverage policy. Intentional K processing supports
  missing resources, including 22 GHz.
- The normal locked SSDDR suite passed 398 tests at S.6E.3 and 399 tests
  at S.6E.4, with one PowerShell-dependent skip and 168 established RAW
  ACF warnings on each. All observational prerequisites and the legacy
  numerical revision were available. Both Qt themes were exercised
  offscreen. The fractional-scale geometry observations from S.6E.3
  remain relevant to the platform gate.
- The installed SALSA dependency passed 173 tests with two established
  expected failures and 36 known RAW ACF warnings using the manifest-pinned
  phase-2 RAW boundary files from SSDDR `c44cf546`. Two current-writer
  checks skipped in that fixture tree and both passed separately against
  the integration branch. The two RAW boundary checksum failures observed
  when pointing those tests at newer SSDDR revisions resolved with the
  exact manifest inputs. The expected failures cover RAW pair validation
  and concurrent JSON writing.
- The locked source archive and wheel built, and the wheel installed
  outside the checkout with the same SALSA pin. The installed distribution
  passed dependency checks, CLI help and the existing smoke checks for
  themes, icons, branding, calibration declarations and factory models.
  A Qt-blocked live reduction from the wheel produced the same
  frequency-switch FITS as the editable installation.

Run the live capture from a matched locked environment for each revision.
Point the historical Python import at the archived frozen source and use
`--historical-working-v` only there. Compare `evidence.json` byte for byte
and compare FITS with the producer version exception.

### Automatic and headless measurements

The measurements used CPython 3.12.16, NumPy 2.4.2, Astropy 7.2.0, ONNX
Runtime 1.32.0 and CPU factory bundle 0.1.0. Two warmups preceded five
timed reductions per mode on one pinned Intel Core i5-11400F logical CPU
with one BLAS thread, cached IERS B/DE430 and a reused model snapshot.
The inputs were `g30p398_20160517` in frequency switch and
`g111p25_20170318` in forced on-off, using BBCs 3/2. Automatic used the factory
policy with batch size four and no calibration. Explicit used the first
and last pair, degree one and manual factors of 1 and 1.25. The timings
cover the headless batch or explicit reduction from RAW through atomic
replacement. They exclude GUI rendering, process startup and bundle
loading. Scan science includes the application decision projection.
Stack timing includes cached accesses. The final kernel and factor
application were measured independently of inference and serialization.

| Median stage, ms | Frequency-switch automatic, before → after | On-off automatic, before → after | Frequency-switch explicit, before → after | On-off explicit, before → after |
| --- | ---: | ---: | ---: | ---: |
| RAW load and preparation | 405.46 → 422.15 | 558.64 → 599.74 | 408.42 → 431.09 | 557.79 → 555.94 |
| Scan model | 39.02 → 39.64 | 51.30 → 54.37 | — | — |
| Scan reduction | 28.03 → 29.29 | 36.88 → 38.16 | 1.25 → 1.63 | 1.29 → 1.63 |
| Stack | 0.195 → 0.284 | 0.311 → 0.420 | 0.063 → 0.110 | 0.073 → 0.111 |
| Final model | 1.697 → 1.712 | — | — | — |
| Final science | 0.832 → 0.845 | 0.042 → 0.039 | 0.035 → 0.031 | 0.038 → 0.034 |
| Calibration application | 0.006 → 0.005 | 0.006 → 0.005 | 0.036 → 0.028 | 0.036 → 0.030 |
| FITS serialization | 5.074 → 5.215 | 4.652 → 4.857 | 4.566 → 4.872 | 4.706 → 4.926 |
| Publication excluding serialization | 0.187 → 0.191 | 0.187 → 0.217 | 0.167 → 0.188 | 0.165 → 0.175 |
| Complete observation | 487.95 → 506.66 | 660.95 → 717.43 | 416.08 → 439.52 | 565.66 → 564.33 |

End-to-end variation was concentrated in RAW loading, whose code and call
count were unchanged. A second sequence on the same host measured
frequency-switch automatic at 487.88 → 487.12 ms and on-off explicit at
558.86 → 601.68 ms, with RAW time moving with the total. The staged scan
and stack overhead in the pinned run was about 1.4 ms per automatic
observation. Every run prepared RAW and serialized FITS exactly once.

Separate three-reduction `tracemalloc` sequences measured peaks of
14.66 → 14.63 MiB and 19.89 → 19.82 MiB for automatic frequency switch and
on-off. Explicit peaks were 7.91 and 10.52 MiB in both revisions. Traced
retention after the sequences was 0.09–0.17 MiB, with about 0–8 MiB of
process RSS growth after collection across the four warm profiles.
The timing harness held the model snapshot throughout. All ten candidate
references in each workload became unreachable. A multi-item regression
also verifies that the headless callback's first completed session is
released before loading the next archive and that overwrite still
transfers ownership.

### Compatibility inventory for S.6F

| Remaining code | Callers, SALSA counterpart and removal gate |
| --- | --- |
| `numerics.channel_mask`, `interpolate_channels`, `effective_fit_mask`, `polynomial_baseline`, `fit_scan_residual`, `fit_rms`, `edge_rms` | No SSDDR production numerical caller. Unit plan and reduction tests still exercise the legacy mask/fit control and use the legacy support error. Corresponding functions live in `ncu_salsa_rt4.reduction`. Retire redundant implementation after preserving the independent test control, which includes the frozen source and references. |
| `numerics.DEFAULT_EDGE_FRACTION`, `validate_edge_fraction`, `BaselineSupportError` | `headless`, `review`, `automation`, `dataClass`, `programmatic` and the SALSA adapter use policy, input validation or error translation. Preserve the app default and validation contract. Remove a compatibility alias only after its consumers use an agreed exception and boundary. |
| `observation.frequency_grid_mhz`, `dataClass._frequency_grid` and `__generateVelTab` | Legacy/injected-container and test access, including observational and GUI grid comparisons. Prepared RAW production uses SALSA `reduction_grid` via `prepare_observation`. Remove the equivalent implementation after reviewing direct compatibility callers. |
| `caltabClass.caltab` and `dataClass.findCalCoefficients` | The GUI uses coverage/factor projections and the app uses the band selection, paths and snapshot record. `coefficient`, `findCoeffs`, `provenance`, legacy epoch getters and table save are compatibility utilities also exercised by calibration and session tests. Lookup delegates to SALSA `table_calibration` and parsing to `CalibrationBand`. Keep acquisition, cache, application availability, warnings and resource identity. The legacy `finalFitRes` setter's inverse scaling is limited to new pre-scaled compatibility arrays. |
| `exports.write_fits`, `primary_hdu`, `add_spectral_header`, `format_coordinates` | Reached by `dataClass._write_fits` for rows of 50 channels or fewer, injected non-increasing grids or pre-scaled rows without prepared metadata, and applied table provenance lacking an equivalent original SALSA snapshot or matching coordinate binding. Unit/programmatic and workspace compatibility fixtures exercise these inputs. The public replacement is `write_reduced_fits` for the supported writable profile. Removal requires an explicit support decision or a SALSA interface for those domains. Failed SALSA writes never select this compatibility path. |
| `getFinalPols` and scientific adapters | Normal confirmed rows use `ReducedProduct.stokes`. Compatibility arrays also use the SALSA `stokes_from_circular` kernel. There is no separate Stokes calculation. Retain the grid and K/Jy policies, result projection, ordered proposal application, cancellation, app errors, atomic publication and independent review. |

### S.6E.5 handoff

Verify `WorkspaceHistory` restoration of retained completed entries, file
identity and ownership, and review of live automatic results with saved
provenance, BBCs and independent drafts. Distinguish recent-workspace
metadata restored from disk from review data held by a live session.
Use lock revision `9bcfc370b1d8a32a7430aea3436a55be73dcc3ea` for standalone
packaging. Check the installed wheel and PyInstaller onedir discovery
of SALSA modules and metadata, local IERS B/DE430 readiness, calibration
configuration and cache import, both factory ONNX files, and no-display
headless startup. Exercise the supported Linux, Windows and macOS targets
with their native dependencies, including Intel macOS's ONNX Runtime
1.23.2. Verify reader and app startup, publication and review on a clean
user profile. Cross-platform installer and interactive desktop checks
remain the S.6E.5 gate.

## S.6E.5 session compatibility and installation

This phase started from clean SSDDR `salsa-backend-migration` at
`9a78fbb47b4a14a8532d64ab323f516df241532c` and clean SALSA `main` at
`9bcfc370b1d8a32a7430aea3436a55be73dcc3ea`. The latter matches the
public GitHub branch queried for this phase, the dependency metadata,
the exact `uv.lock` revision and the imported SALSA 0.2.0 distribution.
A fresh-cache locked install fetched that source and barycorrpy
`3251953265fe65344a8fa3e4e8ee374ce883a955` over the declared Git URLs.
The installed VCS metadata records Git LFS enabled. The SSDDR 1.40
declaration, lockfile, dependency versions, scientific fixtures and
independent application reference `421f70b80b619b5427fa7eeb2994cce332c99934`
were preserved. The four-observation maintainer validation remains
[recorded separately](#maintainer-manual-scientific-validation).

### Session and workspace compatibility

| State | Owner and supported restoration |
| --- | --- |
| Active or suspended editing | The workspace entry keeps the same `dataContainter`, prepared RAW and mutable working state. `ViewState` keeps the scan, modes, pending selections, preview and plot ranges. Resumption uses those retained objects. |
| Confirmed LHC or RHC | Each `PolarizationReview` holds accepted membership and contributions, original and effective decisions, edited rows, stack, final unscaled checkpoint and applied calibration. The other polarization can proceed independently. |
| Completed reduction | The live session retains the authoritative SALSA `ReducedProduct`, its two circular rows and corrected Stokes. The workspace owns the current FITS reference and historical ownership ledger. Reopening the combined view reuses the saved product. |
| Revision | Each polarization has its own draft and view state. Dirty drafts require confirmation before publication. Successful staged replacement adopts revised rows. Failed publication preserves the existing product, bytes and owner. Leaving for the workspace suspends the draft. Reset or removal discards retained work and leaves existing files on disk. Reset retains those files as historical outputs. |
| Recent workspace v1 | `workspaces-v1.json` contains workspace options, archive paths, BBC and calibration selections, row status and FITS paths and identities. On restart an existing completed row can be restored without loading RAW, and a missing product remains historical where recorded. Changed identities are excluded, archives can be relocated, and unknown optional metadata is ignored. Damaged or unsupported documents are rejected using the existing recovery behavior. |
| Legacy published FITS and plans | A restored completed row has the published FITS reference. Interactive review requires a live session. The existing reader opens the old FITS and restoration preserves its original bytes. Persistence ends at the workspace metadata and published files. Explicit plans enter through command arguments or the Python API. |

Production tests exercise four resumed scan/summary stages without
refitting or rebuilding the preview, independent drafts and confirmation,
published-product identity after failure, retry, and reset. The automated
review checks retain model identity, proposals and their effective decisions
and reuse existing RAW and calibration. The headless batch check confirms
that releasing completed candidates preserves destination ownership.
Application tests also cover preferences, both themes, calibration cache
imports and refresh, immutable applied factors and provenance, manual
calibration and intentional K output. A discarded or replaced observation
now detaches from a pending calibration worker immediately after the
successful lifecycle transition. A failed reload keeps its live session
and refresh attachment. Focused GUI tests verify natural release of the
old session and its RAW arrays during reset, removal and successful reload.

A separate clean profile was generated by the frozen historical SSDDR
source using its own preference, history and calibration-cache writers and
real reference FITS. The installed wheel restored the completed row,
historical product owner, calibration override, BBC selections, light
theme and disabled calibration checks. It excluded a replaced FITS with
a different identity, recognized the missing output and relocated a moved
archive. The original FITS opened through SALSA and retained its bytes.
The installed app used the previous `caltabs/dataset-v1.json`, with its
original generation and checksum provenance, without network acquisition.
The Linux config, persistent data and cache paths remain the
platformdirs-based `NCU/ssddr` directories, separate from Astropy storage.
Tests used temporary profiles throughout.

### Source and wheel installation

Use Python 3.11 or newer, uv 0.11.7 and Git LFS. Run
`git lfs install`, export `UV_GIT_LFS=true`, and use
`uv lock --check` and `uv sync --locked`. The verified editable
development override used a temporary archive of the exact SALSA source
and lived in its own virtual environment. The portable locked install
uses the Git origin. SSDDR's runtime imports of the SALSA programmatic
and FITS APIs were checked in site-packages and from the standalone
payload.

`uv build` produced an SSDDR wheel and source archive. A fresh
managed CPython 3.12.13 environment outside the checkout received
the locked runtime dependencies and then the wheel using the existing
CI installation sequence. Package and dependency checks, both CLI entry
points, GUI startup offscreen, dark and light themes, icons, branding,
help and calibration configuration passed. Both CPU factory models ran
from their installed resources with manifest 0.1.0 and preprocessing
contract 1. The source archive retained its declared fixtures and build
inputs. The wheel excluded test archives, audit material and generated
documentation. CI now compares the installed SALSA version and Git
revision to the source archive's lock and verifies the API import paths
are inside the clean environment.

### Astronomy and installed science

For a clean interactive account, use `ssddr --headless prepare-astronomy`
with network access before going offline, then test an actual archive.
The command primes the account's Astropy IERS B and JPL DE430 cache.
The verification harness reads `SSDDR_ASTROPY_CACHE` as a directory
containing `astropy/download/url` and copies the cache into an isolated
profile. The installed app then uses its normal Astropy cache with
network access and IERS refresh disabled for the observation. The direct
SALSA worker initialization used for the frozen reference replay verifies
the DE430 checksum and uses the pinned IERS A, IERS B and leap-second
resources with their independent checksums. SSDDR retains its existing
account-cache startup procedure. The native near-conjunction limitation
still applies outside the verified observation domain.

The clean wheel replay passed all five frozen S.6D cases in native and
reference-compatible dispatch. It checked the science, working
`ssddr_working_stokes_v2` half-difference, scientific FITS bytes and
reader output, with the established producer version and `DOPP_VSU`
exceptions. Both the installed wheel and the frozen application also
produced the same six CLI FITS byte-for-byte on the same historical
calibration cache. These cover real frequency-switch and on-off explicit
plans, manual factors, actual factory automatic processing in both modes,
table interpolation and endpoint fallback. Four files matched the S.6E.4
CLI bytes directly. The two table products used their preserved historical
profile's different `CALGENn` value. The other typed cards, Float32
circular payloads, native axes, reader Stokes and RMS matched S.6E.4.
Live ONNX and independently selected maintainer reductions are recorded
under their respective S.6E.4 and S.6E.3 checks.

### Fedora 44 standalone and other targets

The existing native `packaging/linux/build.sh standalone` procedure built
on Fedora 44 x86_64 from isolated source with managed CPython 3.12.13,
PyInstaller 6.21.0 and the locked packaging group. The resulting onedir
was 416,169,118 bytes in apparent size (about 397 MiB). Its inventory
listed 49 distributions and 252 native paths. The SALSA programmatic,
reduction, calibration, product, writer, astronomy and RAW modules were
present in the frozen archive and headless workflows exercised them
outside the checkout. The scientific runtime included NumPy 2.4.2,
SciPy 1.17.0, fitsio 1.4.2, Astropy 7.2.0 and lib-backed ONNX Runtime
1.32.0. SALSA's copied distribution metadata supplies the revision
checked by the frozen smoke test. Both models, calibration and model
configuration, and required branding were available. Observational
archives, test/reference data and the DE430 cache were absent from the
payload.

The existing verifier passed command help, model status, factory
inference, notice inventory, GUI startup offscreen, cached astronomy
preparation and offline RAW-to-FITS. A separate local KDE Wayland
startup showed the frozen application and NCU branding through the
actual compositor, with isolated settings. Interactive reduction and
revision were exercised through offscreen GUI tests.

| Target | S.6E.5 evidence |
| --- | --- |
| Fedora 44 x86_64 | Locked Python source tests, clean wheel, native onedir, offscreen and Wayland startup, and offline science verified locally. RPM build and installation remain separate. |
| Fedora 45 x86_64 | Container package and verifier paths reviewed. Actual RPM build and installation pending. |
| Ubuntu 22.04 x86_64 | Container configuration reviewed, including managed Python for the 3.10 system baseline and the pre-time_t GLib library name. Actual DEB build and installation pending. |
| Ubuntu 24.04 x86_64 | Container configuration and the time_t GLib dependency reviewed. Actual DEB build and installation pending. |
| Ubuntu 26.04 x86_64 | Container configuration and the time_t GLib dependency reviewed. Actual DEB build and installation pending. |
| Windows x86_64 | Native managed Python, Qt, ONNX DLL, application-local CRT and Inno Setup requirements reviewed. Build, upgrade, uninstall and the existing unresolved release CI verification remain pending. |
| macOS arm64 | Native macOS 15+ build, Cocoa and ONNX architecture checks, DMG and ad-hoc signature verification reviewed. Actual build and installation pending. |
| macOS x86_64 | Same native checks, with the existing ONNX Runtime 1.23.2 Intel wheel pin. Actual build and installation pending. |

The shared frozen smoke test now checks the VCS metadata in every target
build. The inspected platform definitions keep their Python 3.12.13,
runtime, resource and platform constraints. No installer matrix ran.
The Fedora build included the pinned SALSA MIT notice, root SSDDR MIT
notice, upstream numerical and Qt notices, factory attribution and the
existing supplemental native notices. The per-distribution notice lists
were populated. The remaining asset, model, data, corresponding-source
and Qt distribution requirements remain in the
[third-party notices](../THIRD_PARTY_NOTICES.md). This verifies installation
and execution for the tested artifacts. Public distribution requires the
existing separate licensing and platform gates.

### Regression and retained memory

The S.6E.4 baseline reproduced 399 passes on Python 3.12.16 with the known
PowerShell-dependent skip and 168 RAW ACF warnings. The final locked
suite passed 401 tests on each of Python 3.11.18 and 3.12.16, with the same
skip and warning count. The installed SALSA dependency passed 173 relevant
tests with two established expected failures and 36 RAW ACF warnings.
Two writer checks skipped in the pinned RAW fixture tree and both passed
against the current integration branch. The two expected failures concern
RAW pair validation and concurrent JSON writers. Ruff, lock checks, the
clean wheel dependency check and the package builds passed. PyInstaller
reported optional OpenGL, pandas styling, parser and SciPy imports,
Windows ctypes libraries on Linux, and the excluded Qt TIFF plugin's
missing libtiff. The tested frozen paths passed with those warnings.

The installed-wheel lifecycle probe alternated the real frequency-switch
and on-off fixtures. After two warmups it loaded, confirmed, opened both
drafts, reset and removed six observations with natural garbage collection.
All weak references to the session, RAW pair, accepted residual, stack
mean, confirmed circular row and draft became unreachable. Published
files and the workspace's ownership record survived reset. Peak traced
allocation reached 10.51 MiB and post-removal traced retention was
0.02–0.08 MiB. RSS varied from 162.07 to 184.07 MiB after a warm
180.50 MiB starting point. RSS includes common astronomy resources and
allocator pages. It measures process residency rather than live
scientific ownership. No forced collection or allocator trim was used.

### Final S.6F removal gates

Use the [S.6E.4 function and caller inventory](#compatibility-inventory-for-s6f)
as the removal baseline. S.6E.5 added storage and packaging checks and kept
those scientific callers and their input domain intact.

1. Retire numerical comparison implementation from the application only
   after moving its independent test use to the frozen historical control
   or retaining that evidence explicitly. Preserve app defaults and error
   mapping. Verify exact masks, ordered scans, folding, edited-row replay,
   final estimates and the corrected working Stokes against all five
   frozen references and both live factory workflows.
2. Audit direct callers of the legacy grid generators, calibration
   compatibility getters and `finalFitRes` setter. Prepared observations
   have SALSA grids, deterministic calibration already uses SALSA, and
   circular Stokes have one SALSA implementation. Preserve coverage
   prompts, available factors, resource history, warnings, injected
   compatibility semantics where required and authoritative unscaled
   rows. Recheck same-BBC revisions, BBC changes and table refresh.
3. Decide the supported domain for the legacy writer before removing it.
   The installed SALSA writer requires more than 50 channels and an
   admissible monotonic product with prepared metadata and a compatible
   applied table decision. Existing direct or synthetic sessions can
   supply shorter rows, non-increasing grids, pre-scaled compatibility
   arrays, or flattened/coordinate-unbound provenance. Document an
   explicit support decision or a SALSA public interface for those cases.
   Preserve exclusive scientific writes, existing failure recovery and
   ownership through the application transaction. Verify no hidden
   fallback on scientific write failures and keep the historical reader
   and fixtures for typed FITS and readback comparisons.
4. Repeat the two-version application suite, locked wheel and
   representative frozen smoke checks after any removal. Keep retained
   workspace behavior, automatic decisions, release metadata and
   scientific inventory independently testable. Leave the cross-platform
   installer and public distribution gates recorded separately.

## S.6F consolidation and closure gate

SSDDR entered on clean `salsa-backend-migration` at
`f74dfd4a9c1e31f44f70a85d82e6b4d3a5609f22`. That is also the final Git
revision. The S.6F changes remain in the worktree for review. The verified
SALSA dependency is `9bcfc370b1d8a32a7430aea3436a55be73dcc3ea`, version
0.2.0. The portable declaration and `uv.lock` still pin that Git source with
LFS enabled. The installed package reported the same revision and imported
from site-packages. SALSA stayed on its clean `main`. SSDDR `main` and the
independent scientific reference remain
`421f70b80b619b5427fa7eeb2994cce332c99934`. The independent comparison
revision `2185bc6be4424ea1a709672a86e43b5456046d79` remained available.

### Prerequisites and source consolidation

The S.6E.1–S.6E.5 records above establish the adapter and exact dependency
pin, interactive scan transitions, final calibration and products,
automatic and CLI decisions, retained workspace compatibility and
installation. The entry source reproduced the S.6E.5 application count
of 401 passes per interpreter on locked CPython 3.11.18 and 3.12.16.
The installed wheel and Fedora 44 verification were repeated with the
S.6F package contents. The maintainer's [four real RT4 reductions](#maintainer-manual-scientific-validation)
remain positive independent practical and usability validation.

The former `data/numerics.py` fit, mask, interpolation, residual, fold and
RMS/SNR comparison code moved to `tests/legacy_numerics.py`. The historical
grid constructor and projection also moved with the injected observation
fixtures. None of these calculations runs in the application. The original
helper code remains independent of SALSA. Golden arrays, FITS files,
historical working V, inference fixtures and numerical tolerances were
preserved. The source archive includes the test helper. The wheel and frozen
runtime omit it and the former production module.

The edge-fraction default and its application-level validation live in
`data/session.py`. The final proposal path uses the public
`finish_stack` or `finalize_spectrum` and catches SALSA's
`BaselineSupportError` when applying the existing automatic fit-support
policy. The interactive final fit still uses the half-open SALSA mask
and SALSA fit, and scan errors retain the app's `ScanFitError` boundary for
proposal review. No copy of the exception or numerical operations is
necessary in the application.

| Workflow and production entry | Authoritative scientific path | SSDDR responsibilities |
| --- | --- | --- |
| Observation load and resume, `dataContainter.__init__`, workspace and GUI view state | `ScanSet`, `prepare_observation` and `observation_diagnostics` own RAW, pairs, timing, coordinates and diagnostics. | Validate load and selection, keep RAW buffers read-only, own working sessions and resume from retained results and view state. |
| Interactive scans, `scan_fit`, `remove_channels`, `addToStack` | `channel_mask`, `interpolate_channels`, `fit_scan_residual`, `fit_rms` and `stack_mean` work on the appropriate original or edited row in acceptance order. | Interpret GUI bounds, keep row edits, undo, ordered acceptance, fit settings and diagnostics presentation. |
| Interactive final editor and review, `fitChebyToFinalSpec`, `removeChansOnFinalSpectrum`, `clearStack` | SALSA grid, mask, interpolation, baseline, edge RMS and peak SNR operate on the retained stack or its edited checkpoint. | Keep per-polarization drafts, current controls and bounds, applied calibration, confirmations and failed-publication recovery. |
| Automatic GUI, headless automatic and sequential batch, `DecisionProvider`, `prepare_reduction`, `run_batch` | `reduce_scan`, `stack_scans`, `finish_stack`, `calibrate_final`. The accepted ordered stack feeds final ONNX inference and scientific execution in frequency switch. | Own the factory and local bundle, CPU inference, preprocessing, labels, proposals, fallbacks and cancellation. On-off skips final inference. Keep proposal and decision review and publication ordering. |
| Explicit plan and CLI, `PolarizationPlan`, `Workspace.reduce`, `headless.manual_main` | The same staged SALSA programmatic operations with the supplied per-pair and final decisions. Direct SALSA `reduce_observation` is the independent composition check. | Translate one-based CLI pair labels into zero-based indices, retain one-based BBC slots and application validation, and report warnings, errors and exit status. |
| Calibration and recalibration, `caltabClass`, `calibration_cache`, `dataContainter.calibrate` | `CalibrationBand`, `table_calibration`, `manual_calibration`, `no_calibration` and `apply_calibration` interpret samples and apply the approved factor once. | Own CALTAB storage and acquisition, band and coverage presentation, nearest-endpoint policy, resource refresh and immutable saved provenance. Existing v1 caches, factor one and uncalibrated K processing retain their behavior. |
| Combined view, publication and revision, `getFinalPols`, `_write_fits`, `publish_reduced_fits` | `ProductPolarization`, `ReducedProduct`, `stokes_from_circular` and `write_reduced_fits` own the working product, v2 Stokes and the normal FITS schema. | Enforce the application grid and unit rules, maintain filename reservations, stage and atomically publish, transfer ownership only after success, and keep the prior product available for review. |

`salsa_backend.py` retains typed decision and result projection and the
historical argument formats needed by the app. Already repaired manual rows
use public SALSA array kernels. The typed proposal path uses public
contribution objects. This fulfills both edit modes without private SALSA
storage or duplicated fitting, interpolation, folding or stacking. Public
compatibility methods on `dataContainter` and `caltab` retain their existing
calling formats. The guarded compatibility paths below are the remaining
exceptions to using SALSA for deterministic execution.

### Retained production blockers

The maintainer directed this phase to preserve these paths pending a
separately authorized SALSA API change. This preserves current callers
and does not authorize an exception to closing the migration.

| Existing compatibility input | Current production path and coverage | Missing SALSA capability |
| --- | --- | --- |
| A circular row with 50 channels or fewer | `dataContainter._write_fits` uses `exports.write_fits` before invoking the SALSA writer. Public `clearStack(export=True)` and `saveReducedDataToFits` are exercised on short rows in the reduction and programmatic tests. | `build_reduced_fits` rejects rows with no channels surviving the reader's two 25-channel edge masks. `ProductPolarization` separately requires two samples. A public legacy-write profile needs to express the accepted short row without changing its samples or promising reader admission. |
| Injected non-increasing frequency or radio-velocity axes | `_product_row` declines the typed product and the compatibility writer preserves row order and historical FITS endpoints and extrema. This applies to directly supplied axes. Normal prepared observations and the 64-channel mismatched-grid fixture use SALSA. | A public import or serialization profile needs to admit the supplied axes and preserve the historical header meaning without reversing, aligning or resampling the working spectra. |
| Previously scaled arrays or replaced grids with no matching confirmed SALSA row | `_science_product` requires a confirmed row with the matching grid and sample storage. The existing direct-session setters and export methods can supply arrays or metadata independently of RAW preparation. Selected BBC, row order and header tests cover that interface. | A public supplied-product projection needs a way to serialize existing circular arrays and metadata independently of RAW, including already calibrated rows whose original unscaled checkpoint is unavailable. Re-applying a factor or synthesizing an original row would change this contract. |
| Applied `CalibrationProvenance` with flattened table fields or a different original coordinate binding | `retains_fits_provenance` and `_matches_calibration` gate typed products. The compatibility writer preserves the factor, method, table/checksum/generation, observation MJD and source epochs from older injected plans. Snapshot-backed CALTAB products already use SALSA. | A public imported provenance representation needs to carry the supplied fields, including unknowns, without manufacturing a valid source snapshot or computing a new factor. |
| Assignment to `finalFitRes` while a calibration factor is applied | The public compatibility setter converts a newly assigned calibrated row with division by the saved factor. Normal recalibration, undo and resumed drafts use the authoritative unscaled checkpoint and do not take this path. | The pinned API exposes forward application only. Preserving assignment semantics requires an explicit supplied-row operation or equivalent public inverse with exactly the original division and rounding. Multiplying by the reciprocal is insufficient for exact parity. |

The writer selection is made before scientific serialization. A SALSA
serialization or filesystem error propagates through the app transaction
and preserves the prior confirmed product. It never selects the legacy
writer. The existing compatibility domains and exact proposed interfaces
above require separate review. Removing them now would change supported
application behavior.

### Final verification

- The five frozen cases passed in both native and reference-compatible
  dispatch. Controlled checks covered acceptance and order, masks,
  coefficients, interpolation, unfolded and folded residuals, stack,
  final spectra, calibration provenance, diagnostics and the v2 working
  Stokes half-difference. SSDDR production used the SALSA writer for all
  five. Typed FITS cards and circular Float32 data matched after the
  producer `VERSION` and accepted last-digit `DOPP_VSU` exceptions. The
  SALSA reader matched samples, grid, RMS, metadata and its edge masking.
- On the clean install, real frequency-switch and on-off explicit CLI
  products, manual session reductions and direct SALSA programmatic
  products were byte-identical with identical decisions. The frozen
  automatic provider and explicit plans matched direct SALSA in the
  independent replay. The real GUI automatic and headless tests
  instrument the actual staged science calls, with publication protected
  against use of the compatibility writer for these inputs.
- Live factory CPU inference matched the historical and S.6E.4 captures
  byte-for-byte for input and preprocessed tensor hashes, logits,
  probabilities, labels, fit masks, decisions, working rows and FITS
  readback for both observation modes. The compiled RT4SV++ Desktop 2.10
  data reader produced identical reports on the four current and frozen
  historical real FITS cases. Its earlier synthetic undefined-Doppler
  limitation and native near-conjunction astronomy limitation remain
  documented. Desktop and Online sources were untouched.
- The complete SSDDR suite passed 401 tests per interpreter before and
  after on CPython 3.11.18 and 3.12.16. Both runs had the PowerShell-related
  skip and 168 known RAW ACF warnings. Qt integration used offscreen
  rendering and exercised both themes. Revision, publication retry,
  cancellation, preferences, calibration cache, resource release and
  automation tests passed. The installed SALSA dependency passed 173
  relevant tests with two established expected failures and 36 RAW
  warnings. Two writer tests skipped against the pinned RAW fixtures
  and passed against the current app, for 175 combined passes. No
  reference fixtures or scientific tolerances changed.
- Locked resolution, Ruff, source archive and wheel builds passed. A
  managed CPython 3.12.13 clean wheel outside the checkout passed API path
  and Git provenance checks, CLI help, package resources and CPU inference
  with both factory models. The Fedora 44 x86_64 onedir was rebuilt and
  passed its installed provenance, license inventory, offscreen startup,
  prepared astronomy and offline FITS smoke checks. The wheel and frozen
  runtime reran the six S.6E.5 CLI cases with the same preserved cache,
  including manual factors, optional calibration, CALTAB interpolation
  and endpoint provenance. All six products in each environment matched
  S.6E.5 byte-for-byte. The frozen build was about 397 MiB and omitted the
  test-only helpers, observation archives and DE430 cache. No new
  dependency or distribution license was added.

### Performance and lifecycle

Matched stage timings used CPython 3.12.16, NumPy 2.4.2, locked astronomy
resources, one pinned logical CPU on the same i5-11400F and one BLAS
thread. Each profile used two warmups, five timed reductions and three
separately traced reductions. Automatic used the factory 0.1.0 bundle,
BBCs 3/2 and batch size four. Manual and explicit used the same two
selected pairs per polarization throughout each profile. The automatic
and headless runs went through the normal batch or publication code,
with no Qt rendering in the timing.

| Median time, ms | Frequency switch, entry → candidate | On-off, entry → candidate |
| --- | ---: | ---: |
| Manual scan acceptance and fit, both polarizations | 1.28 → 1.19 | 0.97 → 1.01 |
| Manual final fit, both polarizations | 0.344 → 0.340 | 0.354 → 0.365 |
| Automatic scan model | 41.41 → 38.39 | 50.54 → 52.18 |
| Automatic final science | 0.961 → 0.836 | 0.037 → 0.046 |
| Automatic FITS serialization | 5.40 → 4.97 | 4.63 → 4.73 |
| Complete manual reduction | 468.50 → 411.60 | 555.68 → 586.00 |
| Complete explicit headless reduction | 550.88 → 412.64 | 569.39 → 589.95 |
| Complete automatic reduction | 531.30 → 478.40 | 673.23 → 686.39 |

RAW loading dominated total variability, with unchanged preparation and
one load per observation. Traced automatic peaks were 14.58 MiB and
19.74 MiB with both trees. Manual and explicit peaks remained between
7.86 and 10.47 MiB. Traced post-run retention was 0.04–0.10 MiB.
The longer-lived process RSS varied by profile and reflects model,
astronomy and allocator state. Ten candidates per profile were released,
and production tests verify ordered two-item batch release with ownership
and failed-revision recovery. Three repeated two-observation batches used
the real `g30p398_20160517` and `cepa_20220208` archives. Both trees released
the first session before the next load, retained both output owners and
released every completed session. The untraced first batch took 1.45 s
at entry and 1.41 s after consolidation. Peak traced allocation over the
next two batches was 64.19 MiB and retention was 0.12 MiB in both trees.
The installed-wheel draft and reset probe also released the session,
RAW rows, contribution, mean, confirmed circular row and draft.
It reached 10.51 MiB traced peak and 0.08 MiB post-removal retention.
No forced collection or allocator trim was used. Fresh-process median
help startup was 56.46 → 54.76 ms for the application and
241.45 → 229.67 ms for the headless entry point.

### Acceptance and handoff

The change removes the production comparison module and obsolete
grid arithmetic, preserves the independent historical implementations,
uses public SALSA fit-support errors, and adds a wheel regression guard for
the removed module. The exact pin, project version, ML files and protocols,
workspace schema and normal scientific conventions remain in force.
The worktree diff covers 17 files with 267 insertions and 77 deletions,
including the test-helper relocation and this report.
At the end of S.6F the compatibility writer and inverse setter still needed
public SALSA APIs and independent regression checks. S.6F.1 delivered those
APIs. [S.6F.2 used them in production](#s6f2-final-integration-and-acceptance).
Full installer builds, legal and asset distribution approvals, deferred
barycentric validation, ASCII AVR and downstream Desktop or Online work
remain separate.

**S.6F BLOCKED — MAINTAINER DECISION REQUIRED.**

## S.6F.2 final integration and acceptance

SSDDR entered on `salsa-backend-migration` at
`2431d9910510ec53164e79bad6e019ff37841fac` in
`/home/michu/git/simpleSingleDishDataReductor`. The maintainer's pending
`pyproject.toml` and `uv.lock` changes already pinned SALSA 0.2.1 to
`f68ea4c5e3d05420b35ca39b388b2f452aa71cfb` in the package requirement, uv
source with Git LFS enabled, and lock. Both files stayed byte-identical to
entry. The read-only reference checkout at `/home/michu/git/ncu-salsa-rt4`
was on `main` at that SHA with an untracked IDE workspace file. SSDDR
1.40 stayed at its entry release. The project's CPython 3.12.16 environment
loaded `ncu_salsa_rt4`, `reduced_product`, `reduced_fits` and
`calibration` from its `.venv/lib64/python3.12/site-packages`. The
distribution reported the full accepted SHA in both `requested_revision`
and `commit_id`, with `git_lfs` enabled. The installed public constructors,
serialization profiles and inverse were verified before changes. The
historical controls remain the SSDDR revisions
`421f70b80b619b5427fa7eeb2994cce332c99934` and
`2185bc6be4424ea1a709672a86e43b5456046d79`.
[Accepted SALSA source](https://github.com/dachshund-ncu/ncu-salsa-rt4/tree/f68ea4c5e3d05420b35ca39b388b2f452aa71cfb)

### Five compatibility blockers resolved

| S.6F blocker | S.6F.2 production path and evidence |
| --- | --- |
| Rows at or below 50 channels | The session supplies the original circular arrays and axes to `SuppliedSpectralProduct`. The explicit `SSDDR_SUPPLIED` profile writes 1, 2, 7, 50 and 51-channel references with exact counts, Float32 circular payloads, signed zero, endpoints and bandwidth. |
| Non-increasing coordinates | Each row carries the selected frequency array in historical FITS order and the velocity array in working order. Descending, repeated, nonmonotonic and Float32 axes matched the historical shared LHC endpoint cards and independent per-polarization extrema. |
| Previously calibrated arrays and replaced grids | The same supplied route carries authoritative circular samples, including Jy values and the applied factor of one. It requires the caller's existing metadata and coordinates. Supplied rows snapshot mutable buffers once and the product holds those immutable rows. |
| Flat or differently bound calibration provenance | `ImportedCalibration` projects factor, method, table, checksum, generation, epoch pair, coverage, observation MJD and independently retained original polarization, tuning and BBC identifiers. Original binding at 6035.092 MHz, MJD 51500 and BBC slot 3, hardware 92 survived export on the current 6668.518 MHz, MJD 58908.6, BBC slot 2 row. Flat unknown fields, manual and explicitly unapplied declarations retain historical FITS semantics. |
| Inverse calibration in the setter | A genuinely different calibrated assignment invokes `unscale_supplied_calibrated_row`. The Float64 equality guard keeps the existing writable unscaled checkpoint for equal assignments. All seven independent division controls matched exactly, including empty and nonfinite assignment, Float32 input, signed zero and overflow. The factor-three case `[0.1, 0.2, 0.7]` preserved checkpoint identity, then recalibrated and undid from the original row. |

The old FITS columns and HDU construction, `primary_hdu`,
`add_spectral_header`, coordinate formatting and calibration-card projection
were removed. The local setter division was removed. `exports.write_fits`
preserves the direct-client signature exercised by SALSA's reader round-trip
tests. It is a thin projection to the same supplied writer and transaction.
Its legacy `matches` argument is accepted and SALSA derives `GRIDMATCH`
from the supplied coordinates. `dataContainter.append0` preserves its
callable string padding behavior.

### Scientific call paths and ownership

Validated rows carry their native BBC grids, saved factor and original
calibration binding through `ReducedProduct`. The session reuses the saved
product when its confirmed row identities, current samples and axes still
match. A prepared result that needs the short-row profile can retain its
validated row in memory. Supplied projection is operation-local. It does
not become a second source of session state. The route is selected before
serialization. Both paths use `write_reduced_fits` on an unused path in the
application's same-filesystem staging directory.

| SSDDR entry and use | Authoritative SALSA operations and product | Publication and representative verification |
| --- | --- | --- |
| Manual frequency-switch and on-off, `addToStack`, `calculateSpectrumFromStack` and `clearStack` | `fit_scan_residual` handles folding or on-off. `stack_mean` preserves order. `ProductPolarization` and `ReducedProduct` use the default strict profile on the real observations. | `saveReducedDataToFits` or workspace publication after RHC confirmation. `test_observational_reduction` spies on the strict writer for both modes. |
| Manual scan and final edits, `remove_channels`, `removeChansOnFinalSpectrum` and `fitChebyToFinalSpec` | SALSA masks, sequential interpolation and baseline fit. Confirmed rows enter the strict product. | The reference compatibility probe checks sequential edits and contribution order. `test_final_science_paths_preserve_confirmed_product_on_failed_revision` verifies final edit and publication stages. |
| Manual factors, table interpolation, endpoint and uncalibrated reduction | `manual_calibration`, `table_calibration`, `apply_calibration` or `calibrate_final` keep original unscaled samples. Validated rows use the strict profile. | GUI confirmation, workspace and CLI publication. Verified by manual GUI instrumentation, the five frozen cases and the installed RAW-to-FITS workflows. |
| Explicit-plan API and CLI, `Workspace.reduce` and `headless.main` | `prepare_observation`, `reduce_scan`, `stack_scans`, `finish_stack`, `calibrate_final` and strict `ReducedProduct`. | Workspace isolated candidate, reservation and publication. `test_headless_actual_archive` and both reference dispatches instrument the writer. |
| Automatic GUI, headless and sequential batch, `run_batch` | SALSA scan/final/stack operations and strict product. SSDDR supplies factory model inference and effective decisions. Frequency-switch uses both models and on-off skips final segmentation. | Batch adoption and release after publication. `test_automatic_gui_and_cli_exact_equivalence`, the live capture and the sequential batch probe cover both modes and repeated output. |
| Completed review and polarization revision, `getFinalPols` and `publish_revisions` | Review consumes the retained `ssddr_working_stokes_v2` result. A revision retains the saved peer row and builds the strict replacement from the confirmed candidates. | Review has no publication. A failing revision retains the original product identity, file and ownership and retries with the same profile. Verified in the instrumented GUI revision test. |
| Direct-session export, `saveReducedDataToFits`, and the direct-client export callable | `ProductObservation`, two `SuppliedPolarization` rows, optional `ImportedCalibration` and `SuppliedSpectralProduct`, with explicit `SSDDR_SUPPLIED`. | The same staged write, callback, collision policy and atomic publication. The independent ten files plus the binding case and supplied failure tests observe this path. |
| Direct previously calibrated row assignment, `finalFitRes` | SALSA Float64 inverse for new values. The session keeps the equal-value guard, checkpoint, revision invalidation and fit trace state. | No publication until the caller confirms or exports. The independent compatibility capture verifies exact assignments and undo. |

Production inventory classifies RAW coordinate generation, masks, fitting,
interpolation, folding, stacking, factor evaluation and application, inverse,
Stokes, RMS and SNR as public SALSA calls. FITS headers, columns and scientific
serialization also reside in SALSA. SSDDR retains metadata and decision
projection, admission and mismatch policy, resource acquisition, UI display,
model inputs and inference, and session, naming, reservations, staging,
cancellation, atomic replacement and ownership. Independent historical
numerics remain in `tests/legacy_numerics.py`. The compatibility and
scientific regression scripts are verification infrastructure. There are no
independent production scientific implementations in the accepted scope.

### Independent and controlled verification

- The S.6F baseline, run with the new SALSA dependency before changing
  production source, passed 401 tests on both CPython 3.11.18 and 3.12.16.
  The final split-process offscreen run exercised both themes and passed
  402 on each. Each run had one established PowerShell-dependent skip and
  168 established RAW ACF warnings.
- The [supplied integration verifier](../scripts/verify_salsa_supplied_reference.py)
  called the actual session exporter, observed its product, explicit
  profile and staging path, and verified the historical files against
  the tracked SHA-256 reference before comparing bytes at producer 1.31.
  All ten and the additional original-binding case matched exactly on
  source and the installed wheel. Reader admission was verified separately.
  The reader still rejects products with 50 channels or fewer and nonpositive
  advertised bandwidth, applies its existing 25-channel edge masks, and
  reconstructs the axes from legacy scalar cards.
  [Independent fixture and capture](https://github.com/dachshund-ncu/ncu-salsa-rt4/tree/f68ea4c5e3d05420b35ca39b388b2f452aa71cfb/tests/reference/ssddr)
- The [five-case production replay](../scripts/verify_salsa_final_reference.py)
  passed with both matched native and reference-compatible dispatch.
  All five calls used `ReducedProduct` and the default profile, including
  the existing 64-channel mismatched case. Membership and order, masks,
  fit coefficients and baselines, interpolation, residuals, stacks,
  unscaled and calibrated rows, axes, calibration, diagnostics, Stokes,
  FITS payload and SALSA readback passed the existing exact checks. The
  historical card comparisons used only the accepted producer `VERSION`
  and last-digit `DOPP_VSU` allowances. The four-observation independent
  maintainer validation remains the S.6E.3 record.
- [Live factory inference](../scripts/capture_salsa_automatic_inference.py)
  on the 15-pair, 2,048-channel frequency-switch archive and the 20-pair,
  4,096-channel on-off archive matched the historical, S.6E.4 and S.6F
  evidence JSON exactly. The evidence includes model identity, raw and
  normalized inputs, logits, probabilities, labels and decisions, accepted
  contributions, stack means, final rows and reader output. Both FITS files
  matched S.6F byte-for-byte. The deterministic frozen references continue
  to exercise explicit decisions.
- The application tests cover lazy initialization, active and suspended
  sessions, resume without refits, independent revisions, saved peer rows,
  calibration and BBC changes, reset/removal, v1 recent-workspace
  restoration and ownership transfer. Strict and supplied write failures
  propagate through the same staging boundary. Injected failures covered
  invalid supplied metadata, overflow, staged writer exceptions, collision,
  explicit overwrite, cancellation and callback failure. The original
  data and file survived failed publication and were available for retry.

### Installed wheel and frozen runtime

`uv lock --check`, `uv pip check`, Ruff 0.15.10 and `uv build` passed.
The installed wheel was exercised outside the checkout with CPython
3.12.13 and the exact SALSA Git provenance. CLI help, Qt-blocked headless
startup, both factory models, calibration resources, themes, icons and
branding were checked. The package excludes the independent numerical and
FITS comparison machinery. The source archive retains the historical
numerical helper and verification scripts.

The Fedora 44 x86_64 onedir runtime was rebuilt using the native PyInstaller
procedure and managed CPython 3.12.13. Its existing private packaging
smoke exercises a supplied one-channel FITS through the session, exact
inverse assignment, the factory models, calibration resources, offscreen GUI
startup and branding. Installed SALSA provenance and the native dependency
and notice inventory were verified. Offline IERS B and DE430 initialization
and RAW-to-FITS passed. Both the wheel and frozen executable reproduced all
six S.6E.5 installed CLI results byte-for-byte, covering explicit and
automatic frequency-switch and on-off, manual factors, table interpolation,
endpoint fallback and intentional K. The wheel's real manual session outputs
also matched the equivalent explicit CLI and direct SALSA results.

### Performance and lifecycle

A lightweight matched run on Fedora 44 and Intel Core i5-11400F used
CPython 3.11.18, SALSA 0.2.1, NumPy 2.4.2, Astropy 7.2.0 and CPU ONNX
Runtime 1.32.0. Both source versions used native numerical dispatch, one
numerical thread and affinity to CPU 10. Times are medians of five warm
whole-pipeline operations, including RAW load, with two prior warm-ups.
Traced peaks cover three separate operations. Timing was collected under
shared-host load. On-off total times were more variable than FITS timings.

| Real workflow | Entry → final end-to-end ms | Entry → final strict serialization ms | Traced peak MiB |
| --- | ---: | ---: | ---: |
| Frequency-switch manual | 428.33 → 460.29 | 4.78 → 5.04 | 7.86 |
| Frequency-switch explicit plan | 436.91 → 421.89 | 4.92 → 4.99 | 7.87 |
| Frequency-switch automatic | 570.00 → 567.17 | 5.51 → 5.61 | 14.58 |
| On-off manual | 716.22 → 602.07 | 5.68 → 5.36 | 10.47 |
| On-off explicit plan | 552.08 → 629.33 | 5.11 → 5.17 | 10.47 |
| On-off automatic | 642.20 → 740.03 | 4.73 → 5.09 | 19.77 |

At 2,048 channels with mutable supplied arrays, the supplied adapter and
product construction took 102 µs and 130 KiB traced peak. The supplied
writer took 5.42 ms and 143 KiB. At 4,096 channels those values were
112 µs and 258 KiB, then 5.12 ms and 159 KiB. The inverse took 3.09 µs
and 16.20 KiB at 2,048 channels and 4.31 µs and 32.20 KiB at 4,096
channels. The 2,048-channel real frequency-switch revision publication
took 5.86 ms and 177 KiB. These medians use 101 warmed assembly/inverse
operations, 41 writes and 31 revision publications. The peak is the median
of three separately traced calls. Publication measurements include its
staging and atomic replacement. No new full-observation copies were
introduced. The only supplied spectra and coordinate copies are the
immutable row snapshots. Three consecutive two-observation headless
batches released each candidate before loading the next and retained
all published files and ownership. The final traced batch peak was
64.19 MiB with 0.11 MiB retained.

The Reset/removal probe released the session, RAW pair rows, contribution,
stack mean, confirmed circular row and draft on each of eight rounds. The
published path and ownership survived Reset. Across the six traced rounds,
peak was 10.51 MiB and final traced retention was 0.08 MiB without forced
collection.

### Backend suites and remaining limitations

The current SALSA suite, excluding the separate frozen Phase 2 astronomy
suite, ran from a fixture-only tree against the installed 0.2.1 distribution.
On CPython 3.11.18 it passed 436 tests in both dispatches, including 38
focused supplied compatibility tests and both SSDDR writer round-trip
checks. Each run had 48 warnings and two established xfails for RAW
pair-semantic admission and same-destination concurrent legacy JSON writes.
An extra current native run on CPython 3.12.16 passed 435 with the same
two xfails and one scientific-streaming weak-reference test failure.
The isolated failure reproduced with both SALSA 0.2.0 and 0.2.1 on that
interpreter. The streaming API in that test is outside SSDDR's production
reduction and publication paths. The complete SSDDR suite passed on both
interpreter versions.

The separate frozen Phase 2 suite passed 88 tests in reference-compatible
dispatch. Native dispatch passed 86 with the two established exact failures
for multi-block corrections and near-conjunction singular masks. Both runs
reported 106 warnings. The fixture tree used the manifest-pinned RAW inputs
and DE430 and set the historical `IERS_Auto` clock to 2025-11-28 only inside
that harness. The reference-compatible runs set `OPENBLAS_CORETYPE=Haswell`
and `NPY_DISABLE_CPU_FEATURES=X86_V4,AVX512_ICL`. Production clock and
resource validity behavior were preserved.

Short or otherwise historically writable supplied products remain subject
to the existing reader admission rules. FITS endpoints and extrema cannot
encode all interior coordinates. Independent barycentric numerical-stability
validation, ASCII AVR, cross-platform installer builds and public
distribution approvals remain outside the acceptance scope.

### Maintainer acceptance

The worktree is ready for maintainer acceptance. The implementation and
verification leave the accepted SALSA revision, the application release,
historical fixtures and the workspace persistence format in place.

## RT4-014 · Checking the final display and FITS round trip

Use the existing test archives and offline astronomy cache. Run with the
SSDDR environment and a fresh destination below a temporary directory.
Repeat with a second SALSA checkout and distinct output directories.

```sh
work=$(mktemp -d)
export QT_QPA_PLATFORM=offscreen
export PYTHONPATH="$salsa_checkout:$PWD/src"
.venv/bin/python scripts/rt4_014_roundtrip.py tests "$work/k"
.venv/bin/python scripts/rt4_014_roundtrip.py tests "$work/jy" --jy
```

The script uses BBC slots 3 and 2, accepts every pair, verifies the final
pyqtgraph x and y arrays and compares reversed FITS rows after Float32
conversion. Frequency arrays increase in file order. Velocity and sample
arrays increase in channel order with decreasing frequency. The shared
FITS header follows LHC. Full-band RAW products use SALSA's
`rt4-full-band-v2` centres, with nominal FRQ_RANG. FS halves the
raw width and channel count once. ON/OFF preserves both. FRQ_MID
is at the one-based RT4REF file row N−N//2. In ascending velocity
it is at channel N//2+1. FRQ_BEG/END and VEL_BEG/END are row centres.
Manual, revision and automatic workflows preserve the legacy numerical
abscissa only for the polynomial fit. TUNGRID and TUNDIFF come from
actual accepted pairs. Both hands keep their own grid. Direct supplied
exports without a verified nominal band carry explicit double-precision
RT4FRQ and RT4VEL columns for each hand. Preserve mismatch warnings.
See `rt4-docs/docs/rt4-014/stage2` for the cross-reader checks.
