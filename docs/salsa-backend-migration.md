# SALSA backend integration in SSDDR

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

The legacy writer remains reachable for application inputs the pinned
writer cannot faithfully express. These include short legacy rows of 50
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
and independent physical review are covered by the pending manual validation.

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

### Maintainer manual scientific validation — pending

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
and automatic reader checks establish implementation compatibility. The
maintainer's independent reductions remain pending.
