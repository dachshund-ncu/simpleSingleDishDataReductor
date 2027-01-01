# SSDDR developer guide

## RT4 VO Git workflow

- Before editing, run `git status --short --branch` and `git fetch origin`. Preserve existing work. Use a separate worktree if switching branches would mix unrelated changes.
- For each new task, create a dedicated branch from the freshly fetched `origin/main` with `git switch --no-track -c <task-branch> origin/main`. If the fetch fails or the remote tip cannot be verified, report the problem before starting from a stale checkout.
- For follow-ups, continue on the existing PR branch. Check it against its remote and fast-forward if behind. Preserve local commits and report any divergence before rewriting history.
- Push the task branch and open or update its PR against `main`. Never push directly to `main`. Merge only after explicit PI approval for that PR.

## Code map

- `src/simpleSingleDishDataReductor/__main__.py` is the GUI entry point (`ssddr` or `python -m simpleSingleDishDataReductor`). Parse CLI arguments before importing Qt or the reader. `headless.py` exposes explicit-plan reduction, automatic batches and model management.
- `data/dataClass.py` owns the Qt-independent reduction session through the `dataContainter` API. Use the explicit polarization and BBC selection methods for new callers and preserve compatibility methods. `session.py` represents the active selection. `observation.py` adapts the reader's `ScanSet` and supplies diagnostics and per-BBC grids. Consult the reader revision in `uv.lock` for parsing, raw-scan processing and pairing.
- SALSA owns RAW preparation, working grids, fitting, interpolation, folding, stacking, calibration, Stokes, diagnostics and FITS serialization. `data/session.py` keeps the SSDDR baseline edge default and validation. Historical numerical controls live in `tests/legacy_numerics.py`. `data/exports.py` owns naming and publication. `data/workspace.py` owns entry identity, lifecycle and output ownership. `UI/mainWindowWidget.py` coordinates the shared reduction interface, and `UI/workspace_state.py` captures its per-entry view state.
- `data/salsa_backend.py` adapts SSDDR's decisions and edited scan rows to the pinned SALSA API. Prepare each initialized observation once from protected RAW pair buffers. Use `dataContainter.scan_samples` for an effective scan row and `scan_fit` for its mask, baseline, unfolded residual and contribution. Keep edits as session-local row replacements. [Current scientific call paths and verification](docs/salsa-backend-migration.md#s6f2-final-integration-and-acceptance)

## Scientific behavior and session isolation

- Keep one-based selected BBC slots, saved BBC slots and persistent BBC preferences distinct. Hardware BBC IDs are separate metadata. Trace each polarization through its actual BBC, channel order, frequency and radio LSR velocity grids, and units. Use its own coordinates for individual plots and final-spectrum fits.
- Preserve the existing Doppler and folding conventions pending independent instrument evidence. Frequency-switch folds the residual as (first half − second half) / 2. On-off uses the unfolded residual. Stack accepted residuals with an equal-weight mean and reject empty stacks.
- Fit finite continuum samples after excluding the configured edge fraction on both sides (default 1%, rounded down with a minimum of one channel per side). Evaluate the baseline on the full axis. Apply clicked bounds to covered channel centers and ignore intervals covering none. Interpolate removed channels from surviving finite samples. Fit-order shortcuts immediately refit with the active bounds.
- Keep scan decisions, accepted residuals, undo buffers, stack means and final edits consistent. A sample-changing scan edit invalidates its decision. Changes to accepted contributions invalidate the affected final edits. Reuse a computed result during one redraw when practical. Invalidate any result reused across redraws when its spectrum, BBC, fit settings or stack membership changes.
- The combined view consumes SALSA's `ssddr_working_stokes_v2` directly. I = (LHC + RHC) / 2 and V = (RHC − LHC) / 2 on the LHC reference grid. Equal-sized grids with different coordinates warn in manual reduction. Programmatic and automatic paths require explicit permission for mismatched grids. Preserve channel order without aligning, shifting or resampling the polarizations. Unequal dimensions or mixed K and Jy block combination and export while preserving the individual spectra. Keep the historical working-V fixtures intact.
- Give each session ownership of its mutable scans, arrays, selections, fit settings, edits and calibration state. Share only read-only inputs or complete calibration snapshots. Verify concurrent work on distinct sessions against sequential results. Concurrent mutation of one session is unsupported. Keep the process working directory and astronomy configuration stable. Concurrency checks cover warm astronomy caches and the reader's default scan mode.

## Workspace, manual reduction and review

- Identify entries by stable IDs and deduplicate by canonical archive path. Keep unstarted entries lazy and retain failed entries for retry. Show the archive name and an indeterminate loading indicator before the synchronous reader runs, then clear it before showing any failure. A failed replacement leaves the active session intact. A single CLI archive opens directly. GUI additions wait for Start reduction.
- Initialize the workspace calibration default from `--nocal`. Unstarted entries inherit the current default or use a per-entry override. Freeze the effective value on successful initialization. Keep both that default and the CLI observing mode run-local.
- Preserve three lifecycle states and the completed-with-warning presentation. A completed entry has a published FITS product. Surface grid and calibration warnings beside the affected row and show details on selection. Resume retained sessions without loading, refitting or reapplying calibration. Restore the scan, pending selections, interaction modes and plot ranges.
- Finalize each polarization with its scan decisions, accepted residuals, fit settings, stack mean, unscaled final edits, edited scan copies and saved calibration. Return from a summary to scan editing without automatically reopening the summary on Add or Discard. During initial RHC reduction, confirm before clearing RHC work on Return to LHC. Keep the saved LHC result until its replacement is confirmed.
- Open completed results in the combined view. Editing either polarization opens an independent draft and preserves completed status until a scientific change. Confirm every dirty polarization before publication. Keep the other polarization's saved result and provenance. Retain the applied factor for a rebuilt stack on the same BBC. A BBC change requires a new stack and calibration. Back to workspace and Ctrl+Shift+W leave sessions open. P does the same from combined and revision views, as does End data reduction from the combined view.
- Confirm reset and removal of initialized entries and closing with unfinished sessions. Reset clears session and view state, unlocks configuration and retains published files and ownership as historical exports. Detach refresh callbacks from discarded sessions. Recent workspace metadata can restore completed rows with existing FITS files. Review records and drafts live in memory.
- Keep recent-workspace v1 restoration metadata-only. A restored completed row retains its published FITS path and file identity. Interactive review requires a live session. Ignore unrecognized optional fields while restoring known settings. A failed reload keeps the old session and its refresh attachment until a replacement succeeds.

## FITS and JSON publication

- Validate both polarizations before publishing. Initial manual reduction publishes on RHC confirmation. Revisions publish after the last dirty confirmation and default to the previous destination. Keep the published pair and file until replacement succeeds. Failed publication preserves previous files and leaves manual candidates available for retry.
- Pass confirmed SALSA reductions as `ReducedProduct` with the default strict profile. Use `SuppliedSpectralProduct` with `SSDDR_SUPPLIED` for direct supplied rows, replaced grids or calibration bindings, and rows too short for the strict profile. Both use the same exclusive SALSA writer at an unused path in SSDDR's same-filesystem staging directory. Retain the published product and its calibration snapshots across draft edits. Propagate writer failures through the existing publication boundary.
- Use the shared export filename function for manual, automatic and CLI workflows. Format observation MJD with four decimal places, including trailing zeros, then remove the decimal point. Capture the GUI default output directory at launch. Use explicit destinations for batch work. Legacy core exports without a destination use relative paths and replacement behavior.
- Protect input archive paths independently of output ownership. Force overwrite defaults to off. Explicit replacement can replace an existing regular FITS file, including another entry's current or historical product. Manual export prompts for collisions, with same-entry manual revisions keeping their existing replacement behavior. Process a shared batch destination in queue order. Without force the first publication keeps the path, and with force the last successful publication owns it. Transfer ownership only after publication succeeds, retain displaced reductions for review and republication, and ignore stale ownership when the file is absent. Check saved file identities when restoring recent workspace products.
- Preserve FITS columns and use the LHC grid for shared legacy axes. Record Boolean `HIERARCH GRIDMATCH` and describe index-wise combination and the LHC reference in mismatch HISTORY. Suffixes `1` and `2` identify LHC and RHC. Store rest frequency in Hz (`FREQn`), frequency bounds in MHz (`FRQ_MINn`, `FRQ_MAXn`) and velocity bounds in km/s (`VEL_MINn`, `VEL_MAXn`).
- Preserve the RT4SV++ extension header types. Write numeric `DOPP_VTO` as a zero residual for the already LSR-corrected grid. Write the first raw scan's solar LSR and barycentric correction terms in km/s as `DOPP_VSU` and `DOPP_VOB`. Leave unavailable terms undefined. Use a string for `MOLECULE`, with `UNKNOWN` for an unrecognized transition. Omit unavailable `TSYSn` cards so the reader can use its missing-key fallback.
- Write the saved factor in Jy/K as `CALCOEFn`, with an undefined value for uncalibrated spectra. `CALMETHn` records the method. Table calibration records table identity, checksum and generation (`CALTABn`, `CALSHAn`, `CALGENn`), observation MJD (`CALOBSn`) and source epochs (`CALMJDnA`, `CALMJDnB`). Keep unknown provenance explicit.

## Calibration and preferences

- `directories.py` resolves the sole default storage paths through platformdirs for the GUI, CLI and standalone builds. Linux defaults are `~/.config/NCU/ssddr/` for preferences, recent workspace metadata and application release checks, `~/.local/share/NCU/ssddr/` for `caltabs/` and `models/`, and `~/.cache/NCU/ssddr/` for temporary downloads and other regenerable artifacts. Keep Astropy's paths independent.
- `data/calibration_cache.py` loads and atomically publishes complete snapshots at `caltabs/dataset-v1.json` under persistent application data. Validate each band's LHC/RHC pair and retain source, checksum, MJD coverage, timestamps and generation. Ignore abandoned staging files. Rebuild derived coverage without downloading or overwriting a usable concurrent publication. `caltabClass.py` projects each immutable SALSA calibration band for the app. SALSA sorts by MJD and keeps the last input row for duplicate epochs.
- Local import previews both tables' coverage and merges confirmed pairs with the other valid cached bands. Record local source paths and import time. Remote refresh uses the packaged `caltabPaths.ini`, HTTP validators and persisted successful check times. Identical table contents and band definitions keep the same generation. Run automatic checks on a worker when due at startup, daily thereafter, and hourly after failures. Scheduled checks update disk only.
- On opening or reloading a manual reduction, check both selected BBCs and offer one combined coverage prompt. Esc selects Skip calibration download. Apply calibration on finishing each polarization without repeating the prompt. Interpolate within coverage and use the nearest endpoint for a finite epoch outside coverage, displaying the factor, coverage and source epoch. Keep low-level endpoint fallback explicit through `use_nearest=True`. Missing tables, invalid dates and ambiguous bands prevent automatic application.
- Disabling automatic calibration skips automatic table loading, coverage prompts and application for the observation. Manual calibration and uncalibrated export remain available. Distinguish missing calibration from an applied factor of one. Scale from the uncalibrated spectrum so repeated application and undo stay consistent. For direct assignment of a genuinely new calibrated row, use the SALSA inverse with the saved factor. Keep the original checkpoint on equal-value reassignment.
- Route completed manual downloads and imports to the originating in-progress session by identity, including suspended sessions. Ignore replaced, removed or completed sessions. Refresh available factors without changing applied factors or saved provenance. Keep the update preference independent of observing calibration defaults.
- `UI/preferences.py` owns versioned QSettings in `preferences.ini`. Use the shared defaults of BBC 3 for LHC and BBC 4 for RHC when the corresponding preference is invalid or missing, or when a workspace or headless workflow has no explicit BBC selection. Preserve valid stored preferences and honor explicit CLI and session selections. Default to the dark theme and the application’s default window geometry when those settings are invalid or missing. Preserve unknown keys during ordinary saves, leave newer schemas read-only, and back up damaged files before atomic recovery.

## Automatic reduction and model bundles

- `data/programmatic.py` applies explicit decisions or proposals, `data/automation.py` builds model-assisted proposals, and `data/batch.py` runs the sequential pipeline shared by the GUI worker and headless CLI. Use isolated candidates and adopt GUI results on the main thread after publication. Check cancellation between stages, inference batches and before publication. Keep original proposals, labels, effective masks and model identity in memory for review.
- For one-shot proposals on prepared RAW, use SALSA's staged `reduce_scan`, `stack_scans`, `finish_stack` and `calibrate_final` through the session. Reuse the same ordered stack for final inference and final science. Keep typed scan contributions only while preparing the active polarization, and retain their immutable samples and editable checkpoints for review. Keep original fit-support fallback proposals with the effective decisions. Headless batch reporting can release each published session while retaining output ownership. [S.6E.4 automatic integration record](docs/salsa-backend-migration.md#s6e4-automatic-cli-and-programmatic-reduction)
- Use CPU ONNX Runtime with the versioned NumPy preprocessing in `ml/segmentation.py`. Translate model-index labels to SSDDR class IDs. Frequency-switch uses both models and on-off skips final segmentation. Keep inference initialization outside manual reduction and resolve one model snapshot per batch. Verify inference against the export contract and reference inference. Use explicit decisions for scientific numerical regressions.
- `ml/bundles.py` validates and atomically publishes the complete model pair under persistent application data, retaining a previous selection for rollback. Local ZIPs or directories supply `manifest.json`, `scan_annotator.onnx` and `final_scan_annotator.onnx` at the root. Validate schema and preprocessing contract 1, including the original schema 1 export. Preserve the packaged factory fallback and attribution.
- `ml/repository.py` reads the schema 1 release catalog configured in `modelPaths.ini`. Offer stable SemVer releases with inference compatibility 1 and the supported filenames. Verify archive size and SHA-256, use the catalog's bundle version and preserve the original manifest checksum. Keep checks, transfers and validation on workers. Require GUI confirmation for remote or local installation, rollback and factory restoration.

## GUI and verification

- `UI/application_updates.py` checks the GitHub repository from distribution metadata asynchronously for newer stable SSDDR releases. Automatic checks run at most once every 24 hours and persist the last successful check. Help offers an on-demand check. The compact Updates menu shows installed and available versions and opens the official release page or the existing Model bundles dialog. Keep release checks, versioning and installation independent of the model protocol.
- Replace `UI/icons/deathstardeleter.svg` to change the application icon. The welcome screen, Qt and Linux packaging share that asset. Preserve the existing desktop entry IDs and Science category.
- Style both `UI/styles/light.qss` and `dark.qss` through `appearance.py`. Keep workspace colors orange, blue, green and red for not started, in progress, completed and completed with warning. Use `reductionSidebar` for reduction panels, preserving control states and configured 20 px button and 26 px toolbar icons. Bind icons through `UI/icons.bind_icon()` and load themes, icons and the original NCU branding through package resources.
- Use `UI/plot_style.py` and `templateFigurePG` to restyle existing plot items on transparent canvases. Preserve zoom, pending selections and all reduction state when switching themes. Keep `UI/help_dialog.py` and `UI/help/reduction.html` consistent with actual actions and shortcuts.
- Use Python 3.11 or newer, Git and uv 0.11.7. Keep `lfs = false` for SALSA and use ordinary Git for both SALSA and barycorrpy. Declare dependencies in `pyproject.toml` and preserve the locked revisions unless the task calls for changing them.
- Run `uv sync --locked` and `uv run --locked --no-sync pytest -q tests/unit`. For integration and GUI checks run `QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration`. Exercise both themes for GUI changes. Inspect at normal and fractional scaling when feasible, distinguishing offscreen checks from desktop checks.
- Keep tests offline with mocked HTTP and temporary config, cache, working and output directories. Observational tests require cached IERS B and DE430. Set `SSDDR_ASTROPY_CACHE` to a directory containing `astropy/download/url` if needed. The legacy numerical comparison also needs Git revision `2185bc6`. Report missing prerequisites. Use exact membership and metadata assertions and documented numerical tolerances. Legacy equivalence and readable FITS characterize behavior. Scientific validation requires independent evidence.
- Run `uv lock --check`, `uvx ruff@0.15.10 check src tests` and `uv build` as applicable. CI verifies Python 3.11 and 3.12. Check CLI help and themes, branding, icons, calibration configuration and factory models from an installed wheel outside the checkout. For performance changes, record the affected stage, input, observing mode, dependency versions and timing method.

## User documentation

- Maintain matching English and Polish chapters in `docs/content/` with stable
  heading IDs. Update both languages with user-facing changes and preserve
  English GUI labels in the Polish guide. Verify commands, labels and scientific
  conventions against the implementation.
- Keep shared instructions in the chapters, optional S255-chan commentary in
  `docs/commentary/`, and real captures and sprites at the inventoried paths.
  Preserve the original sprite sheet. Keep documentation tools and assets out
  of the application wheel and standalone installers.
- Follow `docs/README.md` and build all four variants after documentation
  changes. Check links and visually inspect representative PDF pages. Track
  source files and images. Keep generated builds and the documentation
  environment out of Git.

## Standalone packaging

- `packaging/pyinstaller/ssddr.spec` and its Astropy hook define the shared
  onedir bundle. The native package scripts use managed Python 3.12.13 and the
  locked `packaging` group. Install Git and uv 0.11.7.
  Intel macOS uses the last available native
  ONNX Runtime wheel, 1.23.2. Both factory models are exercised in the frozen
  runtime smoke test on every target. The wheel and frozen smoke tests
  verify the installed SALSA version and Git revision against `uv.lock`.
  The existing frozen smoke also exports a one-channel supplied FITS through
  the session and checks inverse calibration.
  [S.6F.2 installation record](docs/salsa-backend-migration.md#installed-wheel-and-frozen-runtime)
- On Linux x86_64 with rootless Podman and Python 3.11 or newer, run one target
  at a time. The wrapper builds as an unprivileged user in the matching image
  and installs the result into a second disposable container for verification.

  ```sh
  bash packaging/linux/container.sh ubuntu22.04
  bash packaging/linux/container.sh ubuntu24.04
  bash packaging/linux/container.sh ubuntu26.04
  bash packaging/linux/container.sh fedora44
  bash packaging/linux/container.sh fedora45
  ```

  For a native build on the target distribution, run
  `./packaging/linux/build.sh standalone` then
  `./packaging/linux/build.sh rpm` on Fedora or
  `./packaging/linux/build.sh deb` on Ubuntu. The native Linux scripts put
  outputs in `dist/<target>/` and require that distribution's build tools
  (compiler, binutils, desktop-file-utils and rpm-build or dpkg-deb) and runtime
  libraries. Consult `packaging/linux/container-entry.sh` for the package lists.
- On a disposable native Windows x86_64 system with PowerShell 7 and Inno
  Setup 6, run `pwsh -File packaging/windows/build.ps1`. The script installs
  the resulting package in a temporary location and verifies its uninstaller.
- On macOS 15 or newer with native Apple Silicon or Intel and Xcode command-line
  tools, run `bash packaging/macos/build.sh arm64` or
  `bash packaging/macos/build.sh x86_64` on the corresponding host. The script
  verifies the mounted DMG and its ad-hoc bundle signature.
- Each verified target lands in `dist/installers/`. On resumption, build only
  missing targets. If just the Linux verification stage failed, rerun with
  `--verify-only` to reuse its pending package in `dist/<target>/pending/`.
  Rebuild if the package inputs changed. Set `SSDDR_ASTROPY_CACHE` to the
  parent of a populated `astropy/download/url` tree for offline smoke tests.
  Build verification covers metadata, startup, CLI help and factory inference.
  It also covers offline reduction and FITS export when IERS B and DE430
  are available. Test desktop integration separately on clean user systems.
  Check the Windows x86_64 installation and uninstallation logs for each release.

- Preserve the root MIT license for SSDDR's original source and the distinct
  licenses of all bundled components. Keep
  [Third-party notices and source availability](THIRD_PARTY_NOTICES.md) current.
  The PyInstaller build collects notices from the analyzed payload, adds
  supplemental notices and records the component versions and native paths.
  Native installer verification checks those resources at the installed
  locations. Check the source archive, wheel and relevant installer inventories
  whenever packaging inputs change.

## Tagged installer builds

- `.github/workflows/release.yml` uses the RT4SV++ tag convention with two or
  three numeric components and optional `v`. The tag must match the project
  version in `pyproject.toml`. Push a new tag on a committed revision containing
  the workflow. With authorization to create and push the tag, run

  ```sh
  version=$(python3 packaging/release_assets.py version)
  git tag -a "v$version" -m "SSDDR $version"
  git push origin "refs/tags/v$version"
  ```

- Once the workflow is on the default branch, use **Actions → Release
  installers → Run workflow** to test a branch.
  Eight parallel jobs upload verified installers individually. The checksum
  job requires every package and the source test job to succeed. Retrieve
  the eight installers and `SHA256SUMS.txt` from the successful run. Use
  **Re-run failed jobs** to retain successful target artifacts.
- Before public distribution, obtain the license and asset decisions listed in
  the third-party notices. Reconcile each final artifact's native inventory
  with its notices and matching source. Verify the Qt replacement procedure,
  finalize the combined GPLv3 distribution notice, and prepare the exact
  corresponding source with the inputs and scripts needed to rebuild and
  install the covered binaries. Keep the source download accessible alongside
  the binaries. The [distribution workflow](packaging/compliance/README.md)
  prepares a review report, SBOM, notices, source archives and checksums.
  Preserve the content-addressed source pins and evidence-based decisions.
- Tag pushes stage an unpublished GitHub draft. Branch dispatches only produce
  artifacts. Resolve findings, include any withheld resources after clearance
  and confirm all public source directions before manual publication.
  Never overwrite a conflicting asset on a rerun.

## E.4.1 scan and final noise diagnostics

Scan review delegates fit residual RMS and running-stack peak SNR to SALSA's
historical stage APIs. The E.4.1 scan-stack estimator selector was removed.
Final polarization review displays the pooled noise standard deviation of the
current final working row, in K or Jy according to the existing calibration,
using SALSA's `final_spectrum_noise`. The same stage policy applies to the
scientific final product. SSDDR does not choose estimators from sample counts
or amplitudes. RMS used by baseline processing or scaling is a fixed
reduction operation. Keep its sample domain and order, including any
caller-selected central window. Keep checkpoint decisions, FITS samples, automatic rejection
and ONNX preprocessing independent of these diagnostics. [Reduction contract](README.md#noise-diagnostics).
