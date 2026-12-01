# Phase 5.1 — Multi-observation workspace

## 1. Executive summary

One application window can hold several independent reductions. It loads an archive when the operator first enters it, retains work across observation switches, publishes each FITS result when RHC is confirmed, and opens completed reductions for inspection and independent polarization revision. Both observing modes can coexist in one workspace.

## 2. Initial repository and test baseline

The working tree was clean at `6ca062f`. The unmodified suite passed 113 tests, including 99 unit tests and 14 integration tests, with 66 warnings from the locked reader. The baseline was run on Python 3.12 with cached IERS B and DE430 references. The default uv cache was read-only under the sandbox. A writable temporary cache and the existing local environment resolved that startup issue.

## 3. Workspace architecture

`data/workspace.py` owns registration, stable UUIDs, canonical archive paths, observing mode, automatic-calibration settings, lifecycle, stage, errors and export destinations. The archive path defines identity, so observations with the same source name remain independent. Each initialized entry owns one `dataContainter`. Scientific arrays, BBC selections, calibration and polarization results remain in that session. The main window reuses one set of reduction widgets. The Qt workspace table reopens retained polarization data in the shared editing views.

## 4. Lazy loading

Registration records paths and defaults without constructing a reader or opening an archive. Selecting **Start reduction** displays a loading panel with the specific archive filename and an indeterminate indicator before invoking the synchronous loader. The status bar and wait cursor provide additional feedback. The panel closes after the load attempt and before any error dialog. Successful processing adds the source metadata and an independent session. A loading failure leaves the entry available for retry. Explicit reload and mode changes use the same feedback and replace the active session only after a candidate loads successfully. Entering a suspended or completed session uses the retained observation.

## 5. Lifecycle model

| Workspace status | Color | Meaning and action |
| --- | --- | --- |
| Not started | Orange | The entry awaits successful initialization. Start the reduction or retry loading. |
| In progress | Blue | A session is initialized. Resume at the stored stage or retry FITS publication. |
| Completed | Green | Both polarizations are finalized and FITS publication succeeded. Review the saved results. |
| Completed with warning | Red | FITS publication succeeded. Review the results and the warning reasons listed beside the archive. |

The completed presentations share the same internal `COMPLETED` lifecycle state. The workspace counts them separately and lists calibration coverage and spectral grid warnings directly in the table. Selecting the entry exposes full warning details and the exported path. Icons and text identify the states in both themes. Scan selection, final-spectrum editing and final spectra describe the current stage. The list also shows load and export errors where applicable.

## 6. Multiple archive selection and CLI compatibility

The file chooser and CLI accept multiple archives. A single initial entry opens directly. Multiple initial entries open the workspace, where mode can be set before processing each archive. The CLI flags still supply initial observing and calibration defaults. A canonical duplicate, including a symlink alias, keeps the original entry and reports the duplicate. Adding archives retains existing reductions.

## 7. Session switching and GUI-state restoration

The same session supplies the active polarization, selected and saved BBCs, fit order and bounds, scan decisions, accepted residuals, scan edits and backups, working and saved spectra, grids, units and calibration state. The view state retains the stage, scan index, manual-summary flags, interaction modes, threshold and diagnostic marker colors, pending complete and half-selected ranges, marker positions, calibration display, properties scroll and plot ranges with per-axis auto-range flags. Completed polarization review retains its scan index and plot ranges for each polarization. Switching reuses the active scan fit and stack preview, with no reread, refit, recalibration or publication.

Modeless fit-order and manual-calibration dialogs close when leaving the observation. Unapplied form values, crosshair positions, tooltips and dialog focus are transient. Properties scroll is restored when reopened. A completed entry always opens on its combined spectrum. **Back to workspace** and **Ctrl+Shift+W** return to the list. **End data reduction** on the combined spectra and **P** also return to the list and keep the application open. **P** works in polarization revision views.

## 8. Per-polarization review data

Each confirmed polarization retains its BBC, all scan decisions, accepted scan indices and residuals, the fit settings used to accept each scan, committed scan-baseline settings, the last surviving final-baseline fit and the stack mean. Normal scan spectra reuse the reader's backups. Edited scan spectra are copied only where needed to retain the finalization state, including when both polarizations use the same BBC. The session keeps the final spectra and saved calibration provenance alongside those review records.

## 9. Completed observation review

The final view displays LHC, RHC, I and V, calibration and grid warnings, and the published path. **Edit LHC** and **Edit RHC** reopen the saved polarization in the shared scan and summary views. Opening a saved state leaves its lifecycle unchanged. The scan toolbar, zoom and pending selections remain available along with the editing controls. Observation properties are available throughout.

## 10. Immediate FITS export

Confirming the RHC summary validates both polarization products and invokes the existing FITS writer. Successful publication records the FITS path and moves the entry to Completed. A write failure retains the saved LHC and editable RHC, including its current edits and calibration. The operator can correct a validation issue, select a different path, or retry after suspending the session. FITS column schema, legacy axis keywords, grid mismatch treatment and calibration metadata follow the existing rules.

## 11. Output destination and collision handling

The GUI captures the launch directory. Default filenames retain the source and rounded MJD convention. **Choose FITS destination…** permits an explicit path. A path already published for another workspace entry is reserved, including after entry removal. Archive paths are protected. Other existing targets require an explicit replace decision, an alternate file, or cancellation. JSON uses the same policy. The exporter stages files beside their destination. It links a complete file into an unoccupied destination and uses atomic replacement when explicitly authorized. Filesystems that reject hard links may require choosing another destination. Core callers that omit a destination retain the legacy working-directory paths and default replacement policy.

## 12. Calibration isolation and asynchronous callback routing

Initialization loads the available shared cache for that session unless automatic calibration is disabled. A refresh completion identifies the requesting session object within the workspace. An in-progress origin can adopt the new snapshot while suspended, including available factors for a suspended summary. Applied and saved calibration remain intact. A replaced, removed or completed origin does not adopt the result. The cache remains available to future sessions. Astronomy configuration follows the existing reader requirements and is held stable during interactive use.

The highlighted point in the polarization summary plots the applied factor at the observation MJD. For observations before or after a table's range, the summary shows the coverage and identifies the endpoint coefficient and its source epoch when applied. The applied endpoint remains part of calibration provenance and FITS metadata. Coverage warnings are retained separately for LHC and RHC when their results are finalized.

## 13. Workspace lifecycle and memory considerations

Suspended sessions stay in memory until explicit removal or workspace closure. Removal of an initialized entry and closing with any unfinished sessions require confirmation. Archived inputs and exported files remain on disk. A close request during calibration refresh finishes after the worker reaches a consistent state. Unstarted entries use only lightweight metadata. Session resumption and scan review are available for the lifetime of the running application.

## 14. Visual verification

Captured on Linux with Qt's offscreen platform. The included captures use 100% scaling. Additional captures at 125% scaling were inspected offscreen. The workspace captures illustrate the original three lifecycle presentations using frequency-switch and on-off observations plus an unopened archive. Follow-up offscreen checks inspected the four current status presentations, the loading panel and the shared scan view in both themes at 100% scaling. The linked scan-review capture shows the current shared widget. The failure capture uses a missing archive. A first pass exposed insufficient contrast on the selected status row, so the final styles use theme-specific selection colors. Interactive desktop rendering was outside these checks.

- [Light workspace](docs/screenshots/workspace-list-light.png)
- [Dark workspace](docs/screenshots/workspace-list-dark.png)
- [Active on-off reduction](docs/screenshots/workspace-active-dark.png)
- [Completed spectra](docs/screenshots/workspace-final-dark.png)
- [Completed LHC scan review](docs/screenshots/workspace-scan-review-dark.png)
- [Failed initialization and retry action](docs/screenshots/workspace-load-failure-light.png)

## 15. Observational numerical comparisons

`test_mixed_mode_workspace_matches_independent_reductions` interleaves reductions of `g30p398_20160517.tar.bz2` (frequency-switch) and `g111p25_20170318.tar.bz2` (on-off) with LHC BBC 3, RHC BBC 2 and automatic calibration disabled. Each polarization accepts scan pairs 1 and 3, rejects pair 2 and leaves the rest unclassified. The test suspends both LHC summaries, resumes them in reverse order, and checks that each FITS file appears on RHC confirmation.

Independent single-session controls use the same manual decisions and final fit. Membership, BBCs, saved calibration state, FITS units and FITS table headers match exactly. Residuals, stack means and final spectra agree at absolute tolerance `1e-12` and relative tolerance `1e-10`. Grid tolerance is absolute `1e-9` in the respective grid units. FITS amplitudes agree at absolute tolerance `1e-12` and relative tolerance `6e-8`. This checks workflow equivalence against the reducer's existing calculations with the locked reader.

## 16. Test and build results

Tests and the build ran offline on Linux x86-64 with Python 3.12.16, Qt and PyQt 6.11.0, PyQtGraph 0.14.0, NumPy 2.4.2, Astropy 7.2.0 and the locked `ncu-salsa-rt4` 0.1.4 revision. IERS B and DE430 were cached. Verification used uv 0.11.7, Ruff 0.15.10, Git LFS 3.7.1 and a temporary tool cache. The isolated build used cached build requirements from a local wheel directory.

| Initial Phase 5.1 check | Result |
| --- | --- |
| Locked sync and lock metadata | Passed |
| Unit suite | 102 passed |
| Integration suite | 21 passed |
| Full suite | 123 passed |
| Focused workspace and session isolation | 18 passed |
| Legacy numerical comparison | 2 passed, 19 deselected |
| Mixed-mode workspace comparison | 1 passed, 20 deselected |
| Ruff and patch whitespace check | Passed |
| Source distribution and wheel | Passed |
| Installed CLI and module help, both themes, branding, guide, calibration INI and all 23 SVG icons | Passed outside the checkout |

The initial suites had zero failures and zero skips. Integration and full runs emitted 96 autocorrelation warnings from the existing reader. The isolated CLI help checks ran with display variables unset. The installed workspace and packaged resources were checked with the Qt offscreen plugin.

The follow-up full suite passed 125 tests with zero failures and zero skips after the loading feedback, calibration warnings and shared scan review changes. After the final toolbar icon fix, the focused workspace and appearance suite passed all 10 tests. Coverage includes the **P** return shortcut, loading feedback before the reader and after an error, observation epochs on either side of the calibration table, separate completed presentations, reuse of the scan widget, and preservation of review scan indices and zoom. Ruff and `git diff --check` passed. The build and installed-wheel results above are from the initial Phase 5.1 verification.

```bash
export UV_GIT_LFS=true
uv lock --check
uv run --locked --no-sync pytest -q tests/unit
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration -k numerical_comparison
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/unit/test_workspace.py tests/unit/test_session_isolation.py tests/integration/test_workspace_gui.py
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration -k mixed_mode_workspace
uvx ruff@0.15.10 check src tests
uv build
git diff --check
```

## 17. Remaining limitations

Closing the application discards the workspace. FITS files outlive it, while scan decisions and review records do not. Archive initialization is synchronous. Memory use grows with initialized observations and retained scan residuals. The review shows finalized scan and fit state. It has no history of earlier edits. The verification covered the locked reader and Linux offscreen Qt at two scales.

## 18. Recommendations for automated and batch reduction

Use the Qt-independent session and explicit export destinations as the batch boundary. Reserve paths before dispatch and define collision rules across processes. Initialize astronomy references before independent workers begin and validate worker isolation against sequential results. Retain the interactive workspace lifecycle for manual reduction.

## 19. Phase 5.1.1 — Editable completed reductions

Completed observations open on the combined spectra. **Edit LHC** and **Edit RHC** restore the corresponding scan edits, accepted residuals, fit settings, BBC, stack, final-spectrum edits and calibration in the shared reducers. The GUI retains per-polarization scan positions, plot ranges and pending selections. Navigation and inspection preserve completed status. A scientific change starts an in-progress revision. Changing accepted contributions invalidates that polarization's editable final spectrum. Rebuilding the stack preserves the applied calibration for the same BBC. Selecting a different BBC starts a new stack and evaluates calibration for that BBC.

Each modified polarization requires confirmation. Finishing the last revision validates the pair and publishes FITS immediately, using the previous destination by default. The other polarization's published arrays, metadata and calibration are reused when its reduction is unchanged. The previous file and published results remain available if validation or atomic replacement fails. The workspace protects other observations' products. Drafts remain available for retry or further editing after a failure.

Idle action buttons and scan toolbar controls retain their border width with transparent borders and backgrounds. The palette and QSS share accent values based on the local RT4SV++ reference at `e0f2c94`. The dark accent uses the reference selection magenta. The light accent uses a more saturated shade of the reference primary hue. The calibration plot uses its axes and observation marker to identify the displayed data. Ordinary calibration details show the BBC, factor, method, epochs and coverage. FITS retains the table checksum, generation and applied provenance.

The focused regressions exercise LHC and RHC independently, two drafts with the same BBC, a change to both polarization units, stack invalidation, failed replacement with an intact original file, destination ownership, workspace isolation, transparent controls in both themes and FITS calibration provenance. The offscreen checks inspected the scan, summary and combined views using a bundled archive with synthetic verification coefficients.

| Phase 5.1.1 verification | Result |
| --- | --- |
| Locked environment sync and lock metadata | Passed |
| Unit suite | 103 passed |
| Integration suite | 28 passed |
| Full suite | 131 passed, zero skipped |
| Legacy numerical comparison | 2 passed |
| Ruff 0.15.10 and patch whitespace check | Passed |
| Source distribution, wheel, installed CLI help and resources | Passed outside the checkout |

The full suite emitted the same 96 warnings from the locked reader. The visual checks used Linux Qt offscreen at 100% and 125% scaling in both themes. The updated completed and scan-view captures use the real bundled frequency-switch archive and synthetic endpoint factors. The RT4SV++ checkout, FITS schema, application version and dependency lock remained unchanged.

## 20. Follow-up GUI refinements

- The main window saves its position, size and maximized state in `preferences.ini` under `Appearance/windowGeometry` when the close is accepted. Startup restores the geometry before showing the window, with the default layout available when the setting is missing or invalid.
- **End data reduction** returns from the combined spectra to the observation list through the same action as **P**. The completed reduction remains available to reopen and its published FITS stays on disk.
- **Skip calibration download** dismisses the calibration coverage prompt. **Esc** selects the same action. Reduction continues with the currently available calibration data.

The focused preference and appearance checks passed 14 tests, including reopening both a normal and a maximized window. The workspace GUI suite passed 11 tests, including the end-of-reduction button and keyboard navigation. The calibration prompt check passed in both themes and verified that skipping leaves the download action inactive. These counts describe the individual follow-up runs.
