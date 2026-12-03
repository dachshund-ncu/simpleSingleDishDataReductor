# Phase 2 — Programmatic reduction and in-memory review

## Interfaces

- `data/review.py` defines `ScanProposal` and `FinalProposal`. Each polarization plan supplies one decision per merged pair in archive order. Scan and final operations reuse the existing interpolation, polynomial fit, fold, stack, calibration and FITS code. The session exposes `apply_scan_proposal()` and `apply_final_proposal()` alongside the existing manual operations. Each proposal is validated before its stage commits.
- `Workspace.reduce(entry, (lhc_plan, rhc_plan), destination=...)` builds an independent candidate for an uninitialized row. It attaches the session only after both polarizations validate and FITS publication succeeds. The destination must be explicit and unoccupied. Grid mismatch requires `allow_grid_mismatch=True` and retains the workspace warning. Each polarization starts from its own raw samples when the plans select the same BBC.
- The GUI entry point for callers supplying plans is `mainWindowWidget.reduce_observation()`. The existing **Review** action opens the retained session. **Edit LHC** and **Edit RHC** expose scan and final review, including rejected scans, original reasons and optional proposed segmentation points on the zoomed plot. The scan detail and final summary tooltips expose the fit and edit ranges. Existing Add, Discard, fit and removal controls update the draft. Changing accepted contributions clears the affected final edits, keeps same-BBC calibration, and preserves the other polarization. An existing FITS destination requires explicit confirmation during programmatic review.
- Review retains scan status, reasons, optional labels in merged-channel order, per-scan accepted fit settings and residuals, ordered RFI edits, stack mean, final processing and calibration, original proposals and manual overrides. Scan ranges are one-based inclusive. Final RFI ranges are zero-based inclusive and final fit ranges are zero-based half-open. Plot labels 0–3 correspond to continuum, RFI, emission and edge. Labels provide visual context and are independent of the applied masks.

## Transient CLI

```sh
python -m simpleSingleDishDataReductor.headless \
  tests/sample_data/g30p398_20160517.tar.bz2 /tmp/ssddr-example.fits \
  --bbcs 3 2 --accept 1 4 7 --baseline 10 824 --baseline 1224 2872
```

The example accepts the explicit one-based pair list in both polarizations. Use `--onoff` for on-off data and `--factors LHC RHC` for explicit Jy/K coefficients. Omitting factors publishes K. The CLI logs the result, exits with 0 for success or 1 for reduction or publication failure, and releases its session on exit. Argument errors use argparse's exit code 2.

## Verification and limits

- Linux x86-64, Python 3.12.13, uv 0.11.7 and the locked SALSA 0.1.4, with cached IERS B and DE430. **139 unit tests and 50 offscreen integration tests passed**. Ruff 0.15.10 and `git diff --check` passed. The integration run emitted 120 SALSA autocorrelation warnings of the types documented in Phase 1.
- Regressions compare manual and programmatic decisions, residuals, final arrays, FITS headers and columns exactly in both modes. They exercise same-BBC isolation, exact masks, invalid proposals, failed publication, grid policy, GUI inspection and correction, downstream invalidation and explicit replacement handling. CLI tests use both reference archives and verify that an existing destination survives a failed run.
- Plans are caller-supplied in memory. The GUI has a callable entry point for a future decision provider. The CLI intentionally exposes a common pair list and baseline for the two polarizations, while the Python interface accepts independent plans. Plans support K or explicit manual calibration factors. Existing core table-calibration operations remain available separately. Instrument-specific uncertainties from Phase 1 still govern scientific qualification. There is no cross-process session restoration.
