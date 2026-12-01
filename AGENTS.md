# Repository instructions

## Project map

- This Python application reduces NCU 32 m radio telescope observations in frequency-switch and on-off modes. The installed GUI command is `ssddr`. The module entry point is `python -m simpleSingleDishDataReductor`.
- Under `src/simpleSingleDishDataReductor/`, `__main__.py` launches Qt, `UI/mainWindowWidget.py` coordinates the workflow, and the other `UI/` modules implement PyQt6 and PyQtGraph views.
- `data/dataClass.py` adapts `ncu-salsa-rt4`'s `ScanSet`, derives diagnostic and velocity arrays, manages stacks and edits, applies calibration, and exports FITS and JSON. `data/caltabClass.py` loads and interpolates calibration tables.
- The upstream reader owns archive parsing, raw-scan processing and pairing. Consult the revision recorded in `uv.lock` when checking upstream behavior.
- See [AUDIT.md](AUDIT.md) for the architecture, known defects, measured performance and modernization priorities. Check each finding against the current code before acting on it.

## Scientific behavior

- Keep changes incremental and preserve existing workflows, defaults and export compatibility unless the task calls for a behavior change. Document intentional changes to numerical results or file metadata.
- Trace each spectrum through its selected BBC, polarization, channel order, velocity grid and units. Check that the fit, display and exported metadata describe the same samples. Verify grid and unit compatibility before combining polarizations.
- Preserve the FITS table columns and shared legacy axis keywords. Record converter and calibration metadata per column with suffix `1` for LHC and `2` for RHC. `FREQn` is the rest frequency in Hz, `FRQ_MINn` and `FRQ_MAXn` are in MHz, and `VEL_MINn` and `VEL_MAXn` are in km/s. Store the applied Jy/K factor in `CALCOEFn` and use an undefined FITS value for uncalibrated spectra.
- Keep scan decisions, accepted residuals and final edits consistent. Check add, edit, discard, automatic selection, empty stacks, undo and polarization changes when modifying workflow state.
- Keep calibration explicit per polarization. Check coefficient validity, frequency-band selection, epoch coverage and repeated application. Treat missing calibration and an explicitly applied coefficient of one as distinct states.
- Sort calibration rows by MJD and retain the last row in the input file for repeated epochs, independently for LHC and RHC.
- When opening or reloading an observation, check coverage for both selected BBCs and show one combined prompt when needed. The prompt may offer an update. Finishing a polarization applies the factor without repeating the coverage prompt. Apply calibration when finishing each polarization. Interpolate within the selected BBC table's coverage. If a finite observation MJD precedes or follows the table, warn and apply its closest endpoint coefficient for the affected polarization. Show the table coverage, coefficient and its epoch. Keep the low-level fallback explicit through `use_nearest=True`. Missing tables, invalid dates and ambiguous frequency bands block automatic calibration. `--nocal` skips automatic table access and prompts. Manual calibration remains available.
- Accept clicked fit and removal bounds beyond the observed data. Apply only to channel centers inside the selected interval and ignore intervals with zero covered channels. Fit-order shortcuts immediately run the fit with the active bounds in both the scan and final-spectrum views.
- Preserve established Doppler, folding and Stokes conventions until a change has analytical or instrument-approved reference evidence. Use exact assertions for scan membership and metadata fields, and documented tolerances for numerical results. Existing output can characterize legacy behavior, while scientific validation requires an independent reference.

## Build and verification

- `pyproject.toml` declares Python 3.11 or newer and the Hatchling build backend. `.python-version` selects 3.12. Use `uv.lock` for locked development and verification. The legacy `requirements.txt` omits the upstream reader.
- Use `uv lock --check` when validating dependency metadata. When the necessary packages are available, build from a temporary source copy and check the wheel entry point and packaged resources. Report missing dependencies, Qt plugins or astronomy reference data when they block a check.
- `tests/sample_data/` and `tests/sample_data_k/` hold observational archives. For smoke tests, the audit exercised `sample_data/g30p398_20160517.tar.bz2` in frequency-switch mode and `sample_data_k/g111p25_20170318.tar.bz2` in on-off mode. These runs verified execution and FITS readability. Expected scientific outputs still need independent validation.
- Use small synthetic spectra for focused numerical regressions, especially differing BBC grids, channel boundaries, invalid calibration and empty stacks. When workflow code changes, exercise the relevant Qt path, using `QT_QPA_PLATFORM=offscreen` if a display is unavailable.
- Run fast checks with `uv run --locked --no-sync pytest -q tests/unit` after syncing dependencies. Run observational and Qt checks separately with `QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration`. Integration tests require cached IERS B and DE430 references. See [PHASE_1_REPORT.md](PHASE_1_REPORT.md) for cache setup and verified results.
- The legacy numerical comparison loads the original modules at Git revision `2185bc6` and runs both reducers against the same locked reader and archives. Run it with `uv run --locked --no-sync pytest -q -rs tests/integration -k numerical_comparison`. Keep tests offline and report explicitly when Git history or astronomy data is missing.
- Use temporary working, output and config directories for sample reductions. FITS and JSON exports can overwrite same-named files in the current directory. Preserve the tracked archives and record the use of cached astronomy data or calibration tables when it affects reproducibility.
- For performance changes, measure the affected stage and record the input, mode, dependency versions and timing method. The audit found decompression, parsing and per-scan processing dominated its two sample runs. Interactive redraw costs need separate measurements.
