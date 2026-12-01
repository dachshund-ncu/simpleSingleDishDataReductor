# Phase 3 calibration infrastructure and provenance

## 1. Executive summary

Calibration refresh validates and publishes a complete dataset as one
transaction. The GUI refreshes in the background, retains working spectra and
saved results, and makes refreshed coefficients available for explicit
application. BBC choices persist independently of observation state. FITS
records the source and epoch information of the coefficient applied to each
completed spectrum.

## 2. Initial repository and test baseline

The working tree was clean at `82fc324` (application 1.16). With uv 0.11.7,
Git LFS 3.7.1, Python 3.12 and cached astronomy references, the baseline
passed 57 unit tests and five integration tests. The dependency lock check
passed. The Linux Python 3.11 and 3.12 CI matrix runs locked unit tests,
Ruff, builds and installed-wheel checks.

The Phase 1 report was read from Git history at
`96dcd1d:PHASE_1_REPORT.md`. The current checkout contains neither Phase 1
nor Phase 2 reports, and the available Git history contains no Phase 2 report.
The 62-test Phase 2 count supplied in the brief matches the measured baseline.

## 3. Calibration downloads

`CalibrationCache.refresh()` uses the packaged `caltabPaths.ini` with its
existing URLs and bands. `download_table()` accepts an injectable
Requests-compatible GET callable. It checks for a successful, complete HTTP
200 response and limits the connection timeout to 5 seconds, the idle read
timeout to 10 seconds, and the decoded table body to 2 MiB. It checks a
30-second elapsed budget while reading the body. Responses with interrupted
transfers or inconsistent available length information fail. Failures
identify the URL, band and polarization table. A refresh attempt makes one
request per source, subject to normal HTTP redirects.

## 4. Calibration validation

One parser handles local, migrated and downloaded tables. It requires the
first two columns (MJD offset from 50000 and Jy/K factor), finite epochs, and
finite positive coefficients. LHC and RHC are sorted independently, with the
last input row at each duplicate epoch retained. Fractional epochs are
preserved. The service requires both members of each published band and
rejects invalid bounds or overlapping band interiors. Frequency matching
continues to use open intervals and the selected BBC's actual rest frequency.

## 5. Cache transaction design

The active dataset lives at `caltabs/dataset-v1.json` under the platformdirs
user configuration directory for `ssddr`. One JSON file contains a schema
version, generation UUID, UTC download timestamp, band bounds in GHz, and
both polarization members per band. Each member has a filename identity,
source URL, SHA-256 digest of its original bytes, original text, and MJD
coverage. Loading verifies checksums, coverage and table structure.

Downloads stay in memory until all required pairs validate. The writer stages
the complete dataset in a uniquely named file beside the active cache,
flushes and syncs it, then publishes with `os.replace`. A process interrupted
before replacement leaves the former dataset visible. When multiple
refreshes succeed, the last atomic publication wins. Readers observe one
complete file and hold their parsed snapshot in memory. An older reader
continues using its snapshot after publication.

Normal attempts remove their staging files. Startup ignores any staging
files left by interrupted processes, so they may be removed when all writers
have stopped. Guarantees rely on atomic same-filesystem replacement. The
containing directory is not synced, so persistence across sudden power loss
depends on the filesystem.

## 6. Legacy cache migration

On startup without a usable active dataset, complete legacy directories
containing `CALTAB_L1`, `CALTAB_R1` and `freq_ranges` are validated. Invalid
or incomplete pairs are skipped and logged. Overlap prevents adoption of
the ambiguous dataset. Local bytes can be hashed and coverage recalculated.
Historical source URLs and download timestamps are represented as JSON
`null`.

Migration publishes via an atomic create-if-absent hard link. A concurrent
refresh therefore takes precedence over migration. Existing legacy files
are retained. On a filesystem without hard links, or when a corrupt active
file occupies the destination, the application can load validated legacy
data into memory and report the migration issue. An explicit successful
refresh replaces the corrupt file.

## 7. Offline operation and failure recovery

Opening an observation reads local tables. The combined coverage prompt
offers a refresh when calibration is missing or outside table coverage.
A refresh requires an explicit action. It preserves any usable snapshot and
reports the failure if a server, parser or cache write fails. A corrupt
active file with no usable legacy data leaves automatic calibration
unavailable. The operator can retry the update or continue with manual
calibration. Download age is independent of scientific coverage.

Within coverage the reducer interpolates, and at exact epochs it uses
the table sample. For an observation outside coverage, the GUI shows the
range, closest epoch and factor. Finishing that polarization uses the
endpoint, while low-level callers must opt in with `use_nearest=True`.
`--nocal` skips automatic cache access, downloads, prompts and automatic
application. Manual calibration and undo remain available.

## 8. Persistent BBC preferences

The GUI stores one-based BBCs under `BBC/LHC` and `BBC/RHC` in
`preferences.ini` in the same platformdirs configuration directory.
QSettings provides synchronized, atomic INI writes. Values from 1 through 4
are supported, with independent defaults of LHC 3 and RHC 2. Unreadable
settings use defaults. An explicitly selected BBC applies to future
observations and is saved immediately.

## 9. Configuration and session ownership

The GUI owns preferences and passes `bbcs=(lhc, rhc)` when constructing
a reduction session. Headless callers can supply that argument and inject
a `CalibrationCache`. Each session owns its selections, accepted scans,
edits, available calibration and applied calibration. Completing a
polarization records its actual BBC, factor and provenance with the
completed result. The application preferences contain only BBC selections.

Headless callers can use `CalibrationCache.load()` or `refresh()` directly.
`prepare_table_calibration(lhc, use_nearest=...)` evaluates the selected
polarization's BBC and makes the factor available. `calibrate(lhc)` applies
the prepared factor to the working spectrum. Supplying an explicit
coefficient to `calibrate` records manual calibration.

## 10. FITS calibration provenance

The FITS table adds these per-column keys. Suffix `n` is 1 for LHC and 2
for RHC.

| Keyword | Meaning |
| --- | --- |
| `CALMETHn` | `NONE` for K, `MANUAL` for an explicit factor, `EXACT` for a table sample, `INTERP` for interpolation, and `ENDPOINT` for closest-endpoint fallback |
| `CALTABn` | Local band and member identity for table calibration, or `UNKNOWN` when unavailable |
| `CALSHAn` | SHA-256 of table content, or `UNKNOWN` when unavailable |
| `CALGENn` | Cache generation UUID, or `UNKNOWN` when unavailable |
| `CALOBSn` | Observation epoch used in the coefficient lookup, in MJD |
| `CALMJDnA`, `CALMJDnB` | Lower and upper calibration epochs in MJD. Exact and endpoint application store the same epoch in both. |

Table-specific fields are omitted for manual and uncalibrated spectra.
The applied factor remains in `CALCOEFn` in Jy/K. Uncalibrated spectra
retain an undefined factor and `TUNITn=K`. The existing `DATE-OBS` field still reports the first scan time.
Calibration table coverage and download timestamp belong to cache metadata.

Applying or replacing calibration records provenance at the time of
application using the unchanged unscaled edited spectrum. Undo removes
the working factor and provenance. Exports of completed spectra use
their saved records, including after a refresh or an edit to a replacement
spectrum.

## 11. GUI responsiveness

A Qt worker performs download, validation and publication. Status feedback
shows progress and the result, and the download action is disabled while
the worker runs. Refreshing leaves accepted scans and the edited final
spectrum intact. To use a newly available factor on a spectrum that
already has one, select **Use calibrations**. A refresh that completes
after observation replacement updates the disk cache for future sessions.
Closing the window waits asynchronously for the worker to finish.

## 12. Dependency and CI compatibility

Application 1.16, the reader pin, `pyproject.toml`, `uv.lock` and the
CI workflow retain their previous configuration. The implementation uses
the standard library, existing Requests, NumPy, platformdirs and PyQt6.
Git LFS support remains enabled. The sandbox blocked local LFS
reinitialization because `.git/config` was read-only. The checkout already
had all four LFS filter settings, and verification used `UV_GIT_LFS=true`.

## 13. Automated verification

The fast suite covers transfer and response failures, malformed sources,
cache migration, interrupted and concurrent publication, corruption,
checksums, preference validation, and FITS calibration provenance. Offscreen
tests exercise preference restoration, a refresh while final edits and
accepted scans exist, failed refresh, explicit coefficient replacement,
observation replacement during a refresh, deferred window closure,
coverage prompts and grid mismatch warnings.

| Check | Result |
| --- | --- |
| Dependency lock | Passed |
| Unit suite | 89 passed |
| Integration suite | 6 passed |
| Full suite | 95 passed |
| Legacy numerical comparison | 2 passed, 4 deselected |
| Ruff 0.15.10 and patch whitespace | Passed |
| Wheel, source distribution and installed-wheel smoke | Passed |

All suites ran offline on Python 3.12 with no calibration server access. The integration
suite used cached IERS B and JPL DE430 references and the Qt offscreen
plugin. There were no failed or skipped final tests. The full run reported
42 existing upstream reader warnings from autocorrelation processing across
the seven archive loads. Both observational numerical comparisons against
`2185bc6` passed using the existing Phase 1 tolerances.

Reproduce from the repository root with uv 0.11.7 and the cached astronomy
references. Set `SSDDR_ASTROPY_CACHE` if those references live outside
the default Astropy cache.

```bash
git lfs install
export UV_GIT_LFS=true
uv sync --locked
uv lock --check
uv run --locked --no-sync pytest -q tests/unit
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration -k numerical_comparison
uvx ruff@0.15.10 check src tests
uv build
git diff --check
```

For the installed-wheel smoke test, run the wheel-check step in
`.github/workflows/verify.yml` or install the wheel in a temporary environment
with `uv pip install --offline --no-deps`. Run `ssddr --help` and
`python -m simpleSingleDishDataReductor --help` with display variables unset.
The wheel contains `caltabPaths.ini`, the packaged icons and the
`ssddr` GUI entry point. Local verification used writable temporary uv
cache and tool directories populated from cached artifacts.

## 14. Backward compatibility

The numerical tests verify the established selected-BBC axes, scan
membership, folding, scaling, undo and FITS amplitudes. The FITS table
retains its legacy columns, row order, float32 precision, shared LHC axis
keywords, per-polarization spectral metadata and Boolean `GRIDMATCH`.
Astropy verified and read the output. The RT4SV++ application was not run
locally. The existing `dataContainter` calibration wrappers remain available.

## 15. Remaining technical debt

C-08 is addressed for calibration refresh. Platform DNS resolution and
HTTP headers run under Requests and OS timeout behavior, so the body
deadline cannot enforce a universal end-to-end wall-clock ceiling. A
syntactically valid prefix of a response framed only by connection closure
cannot be detected as truncated without a trusted length or server digest.
Cache
publication retains only the current downloaded dataset on disk, with
legacy files available as fallback where present.

C-09 is addressed for per-polarization calibration provenance. Output
naming and overwrite policy, full reduction recipes, externally verified
instrument conventions and independent scientific validation remain outside
Phase 3.

## 16. Subsequent phases

Use independent reference spectra and RT4SV++ to verify interoperability
and scientific tolerances. A future reduction recipe can reuse explicit
BBC selections and saved calibration provenance. Any batch runner should
accept a calibration snapshot and make its output and overwrite policy
explicit.
