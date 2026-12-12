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

S.6E.1 adds the adapter and verification. The existing GUI, CLI and
programmatic workflows still use SSDDR's scientific implementation above
the RAW reader. SALSA's working Stokes convention is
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

Two boundaries need attention before their legacy paths are removed:

- One scan decision describes one interpolation mask on an original pair row.
  Sequential manual edits can change the result of subsequent interpolation.
  The public `reduction` kernels can process an explicitly supplied working
  row, but `programmatic.reduce_scan` only creates a `ScanContribution` from
  the prepared original and a single mask. For the typed incremental stack
  path to admit sequential edits, a public composition API needs to accept an
  independently edited row for the specified observation occurrence, BBC
  and pair, validate its shape and create the corresponding checked
  contribution. Keep the legacy edit branch during the staged cutover until
  that path is verified. For final edits, preserve operation order and undo
  checkpoints. The public final kernels can process a supplied working row,
  and `UnscaledSpectrum` and `ProductPolarization` can carry the result.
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
| S.6E.2 — Interactive scans | Prepare once in `observation.load_observation` / `dataContainter.__init__` and preserve `ObservationEntry.initialize` start/retry behavior. Migrate `fitChebyForScan`, `_scan_contribution` and `__plotScanNo`, `__fitAndPlot`, `_draw_scan_diagnostics` to `reduce_scan`. Wire `addToStack`, `discardFromStack`, `_accept_contribution`, `_remove_contribution` and the corresponding UI slots to ordered identities and reusable contributions. Check fit-support failure, unfolded preview RMS, scan edit/undo, acceptance replacement and isolated sessions. Resolve the sequential RFI boundary before retiring its current path. |
| S.6E.3 — Final spectrum, calibration and FITS | Migrate `stack_mean`, `calculateSpectrumFromStack`, `apply_final_proposal`, `fitChebyToFinalSpec` and final edit/undo methods with `__finishPol`, `__show_final_spectrum` and `__fitToFinalSpectum`. Use the saved unscaled row for calibration and revisions. Route `findCalCoefficients`, `prepare_table_calibration`, `calibrate`, `uncalibrate` and their UI actions through the public calibration API. Keep downloads, availability warnings and prompts with the app. Move `getFinalPols` and `__finishDataReduction` to the SALSA product with the v2 result. In `_export_fits` / `_write_fits`, use `build_reduced_fits` with the SSDDR producer release and the app-owned staged writer. `write_reduced_fits` opens a new path exclusively, while SSDDR's publisher creates its staging file first. Keep workspace reservation, atomic replacement and retry semantics. Verify grid/units checks, FITS headers and circular payloads against independent references. |
| S.6E.4 — Automatic and programmatic | Translate complete plans from `data/programmatic.prepare_reduction`, `Workspace._reduce_candidate` and `headless.manual_main` and validate against `reduce_observation`. In `DecisionProvider.propose_scans` / `propose_final`, `data/batch.run_batch`, `headless.automatic_main` and `doAutoReduction`, use staged results because final segmentation needs the computed stack. Keep inference, labels, rejected/fallback decisions, cancellation and progress with SSDDR. Verify proposal-to-effective decision parity, review projection, batch/CLI output and publication order. |
| S.6E.5 — Session and packaging | Check `_polarization_review`, `open_revision`, `publish_revisions`, `UI/workspace_state.py` and `WorkspaceRecord.restore` for untouched peer results, independent drafts, no-refit resume, stable output identities and retry after failed publication. Verify source install, wheel and the native PyInstaller targets with the locked dependency. Keep the application and SALSA releases independent. |
| S.6F — Final regression and duplicate removal | Run the application and scientific reference suites against the SALSA-backed production paths. Retire duplicated code in `data/numerics.py`, reduction methods, legacy FITS construction and calibration arithmetic only after all callers and regression gates have migrated. Preserve the independent historical SSDDR checkout and fixtures. |

## Verification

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
