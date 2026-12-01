# Phase 3.1 concurrent reduction session isolation

## 1. Executive summary

Independent headless sessions can load and reduce the same or different
observations in one Python process. The tested threaded reductions matched
their sequential counterparts. Calibration adoption now snapshots the table
collection, protecting sessions from later changes to a caller-owned list.
The pinned reader's first import changes process-wide astronomy configuration,
and legacy export filenames can collide.

## 2. Initial test baseline

The working tree was clean at `b87f5aa`. Before changes, 89 unit tests and six
integration tests passed, matching the Phase 3 total of 95. There were no
failed or skipped baseline tests. Integration emitted 42 existing
autocorrelation warnings from the reader.

Existing coverage included independent LHC/RHC calibration, concurrent
publication of complete cache generations, reuse of a previous cache snapshot
and offscreen observation replacement during a calibration refresh. Those
tests covered pieces of isolation. The new tests exercise several live
reduction cores and compare the results of overlapping reductions.

## 3. Audit of shared mutable state

| Component | Ownership and sharing |
| --- | --- |
| `dataClass.py`, `session.py` | Selection values are frozen, with an immutable default BBC tuple. Per-session construction creates the fit bounds, membership, residual list, edit state, working and saved spectra and calibration maps. The module logger has no reduction state. |
| `observation.py`, `numerics.py` | The adapter creates diagnostics and grids from the loaded observation. Fits and masks use explicit arrays and local intermediates. Each accepted residual is copied. The working unscaled spectrum is copied from the mean and scaled outputs are computed on demand. |
| `calibration_cache.py`, `caltabClass.py` | The disk cache is intentionally shared. Generations are staged under unique temporary names and published atomically. Parsed epoch and coefficient arrays are read-only and provenance records are frozen. Parsed table objects are treated as read-only after construction. |
| `exports.py` | Each write builds its own payload or HDU and stages it in a unique directory on the destination filesystem. Relative destinations depend on the process working directory. |
| Pinned `ScanSet`, `Scan`, `MergedScan` | Each load creates its own raw and merged scans. Pair arrays are allocated per pair and the undo buffer is a copy. Pair temperature references point to raw scans in the same observation. The reducer uses the reader's default sequential scan processing within each load. |
| Astronomy dependencies | The reader imports barycorrpy, which initializes shared IERS configuration and table state. The tested reductions reuse prepared reference data. The reduction core and inspected reader paths do not set warning filters or change directories. The GUI has separate warning handling and is outside this concurrency guarantee. |

The audit found no reduction-state singleton or mutable function default in the
core. Sessions intentionally share code, logging and astronomy reference data.
Concurrent modification of process configuration or warning filters is outside
the tested workflow.

## 4. Reduction session ownership

The unit tests create three live sessions with independent BBC selections,
polarizations, observations and fit settings, including two loads of one
synthetic observation. Frequency-switch and on-off sessions coexist. All
reduction operations use the Qt-independent `dataContainter` interface and
require no QApplication.

## 5. Interleaved execution

State snapshots bracket edits to another session. The comparisons include
observation identity and diagnostics, grids, scan decisions, accepted residuals,
fit order and bounds, velocity masks, stack means, original and edited scans,
working and completed spectra, BBCs, available and applied calibration and saved
provenance. One session is exported and checked for the originating source,
BBCs and factors while another retains its work and can finish later.

## 6. Concurrent execution

Three synthetic workers run in each of three repetitions with different BBCs
and manual factors. Barriers coordinate construction, polarization processing
and export. Each worker fits and stacks scans, edits and restores channels,
applies and undoes calibration, finalizes both polarizations and round-trips
working and merged-scan JSON and completed FITS. Sequential runs use a separate
temporary directory to ensure an earlier product cannot satisfy a threaded
read-back. Coordination has timeouts and futures propagate worker exceptions.

## 7. NumPy memory isolation

Pairwise `numpy.shares_memory` checks cover merged spectra, undo buffers,
accepted residuals, stack means, unscaled working spectra, returned calibrated
spectra and completed polarizations. The tests mutate each array from one
session and check the other sessions' values. The archive comparison
additionally edits and restores actual upstream merged spectra. The
calibration collection fix keeps the existing read-only sample arrays shared
when sessions adopt the same table objects.

## 8. Calibration snapshot isolation

Synthetic tables and mocked HTTP exercise three sessions across two cache
generations. While the refresh worker is waiting for the second member of a
pair, readers still see the previous complete generation. The older sessions
retain their available and applied state when the new generation publishes.
A session explicitly adopts the replacement and uses it for the unfinished
polarization. A failed refresh preserves the published dataset and leaves
active sessions usable. Independent undo preserves another session's saved
spectrum. FITS records the earlier factor and generation for the completed LHC
and the refreshed factor and generation for RHC.

## 9. Observation loading and temporary resources

The archive tests synchronize real extraction and the start of raw-scan
processing. Both extraction directories exist at the same time. The second
reader checks that its files are still available after the first reader has
removed its directory. Both paths disappear at the end of their loads.
A corrupt archive raises `tarfile.ReadError` and its extraction directory is
removed, while an existing session retains its arrays and can still fit.
The process working directory is stable throughout worker execution.

The installed reader identifies commit
`401ff26360ce2358d5ebc1b7147a6e92bcafdb09` with Git LFS enabled. A fresh
offline Python process with cached IERS B data reproduced a first-import side
effect. Setting `iers.conf.auto_max_age` to 41 and importing `ScanSet` changed
the value to 15 and populated `iers.IERS.iers_table` with an IERS B table.
The assignments occur in barycorrpy 0.4.4's `PINT_erfautils.py`. This can
change the age policy and table used by other astronomy code in the host
process. Applications that manage astronomy configuration should initialize
the reader before starting workers and coordinate process-wide reference
configuration outside reductions. The overlapping archive tests use an
initialized reader and warm, offline references. No reader lock or configuration
override was introduced.

## 10. Concurrent export behavior

Concurrent FITS and JSON products at distinct paths were read back and
associated with their originating sessions. Injected FITS serialization and
publication failures preserve the previous destination byte for byte while
another session publishes and reads its product. Staging directories are
removed. The shared-path test stages both payloads independently, controls
publication order and verifies that the final complete file belongs to the
last publisher.

Legacy filenames derive from the source and rounded observation MJD. Final
spectrum JSON also includes the BBC. Equal names resolve to one path and
successful publication replaces the prior file. Atomic publication avoids
partially serialized products. A batch interface needs a per-call destination
and an explicit collision policy to preserve both results. Same-archive
integration tests export the second completed product to an isolated directory
after the workers join.

## 11. Session lifecycle and failure isolation

Releasing one session allows its object to be reclaimed under CPython without
explicit garbage collection. Another live session continues and a replacement
starts with empty membership. Failed fitting, invalid calibration, empty
stacks, corrupt archive loading and failed FITS export leave independent
sessions usable.

## 12. Sequential versus concurrent numerical comparisons

The observational cases use `g30p398_20160517.tar.bz2` in frequency-switch mode
and `g111p25_20170318.tar.bz2` in on-off mode. One case loads both archives
together. The other loads the frequency-switch archive twice. Both select LHC
BBC 3 and RHC BBC 2 explicitly and disable amplitude calibration. The cases
have 15 and 20 merged scan pairs and 2,048 and 4,096 output channels,
respectively. Membership, decisions, saved BBCs and FITS headers are compared
exactly. Residuals, stack means and final spectra use absolute tolerance
`1e-12` and relative tolerance `1e-10`. Grid tolerance is absolute `1e-9`.
FITS float32 values use absolute `1e-12` and relative `6e-8`. These follow
the Phase 1 comparisons. The legacy numerical regressions also passed.

## 13. Discovered defects and corrections

The initial collection-adoption regression failed with “No calibration table
covers BBC 3” after clearing a list supplied to two sessions. Construction via
an injected cache and explicit adoption both retained the caller's mutable
collection. Both paths now use the same adoption method and store a tuple.
The test verifies continued coefficient lookup and confirms that the
underlying table objects can still be shared. The cold-import IERS behavior
belongs to the pinned reader's dependency and is documented in section 9.

## 14. Test and build results

Verification ran on Linux x86-64 with CPython 3.12.13, uv 0.11.7, Git LFS 3.7.1,
NumPy 2.4.2, Astropy 7.2.0 and barycorrpy 0.4.4. The sandbox default uv cache
and Git global configuration were read-only. Verification used a writable
populated uv cache, an existing checkout with LFS filters configured and a
temporary configuration for the LFS initialization check. The online Ruff
and build attempts encountered DNS restrictions. Both checks passed offline
using cached packages.

| Check | Result |
| --- | --- |
| Locked sync and lock check | Passed |
| Unit suite | 98 passed |
| Integration suite | 8 passed, 54 existing reader warnings |
| Full suite | 106 passed, 54 existing reader warnings |
| Legacy numerical comparison | 2 passed, 6 deselected |
| Focused synthetic isolation and concurrency | 9 passed |
| Focused observational concurrency | 2 passed, 6 deselected |
| Ruff 0.15.10 and patch whitespace | Passed |
| Source distribution, wheel and installed-wheel smoke | Passed from a temporary source copy |

There were no failed or skipped final tests. The archive tests used cached
IERS B and DE430 references. The integration suite used the Qt offscreen
plugin for the existing GUI checks. The wheel verified both help entry
points, the packaged calibration configuration and 23 icons.

With cached dependencies and offline astronomy references, reproduce from the
repository root. Set `SSDDR_ASTROPY_CACHE` if the reference files are outside
the default Astropy cache. Set `UV_CACHE_DIR` to a writable populated uv cache
when needed.

```bash
git lfs install
export UV_GIT_LFS=true
export UV_OFFLINE=true
uv sync --locked
uv lock --check
uv run --locked --no-sync pytest -q tests/unit
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration -k numerical_comparison
uv run --locked --no-sync pytest -q tests/unit/test_session_isolation.py
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration -k concurrent_observations
uvx ruff@0.15.10 check src tests
uv build
git diff --check
```

## 15. Confirmed concurrency guarantees

The tests establish isolation and numerical equivalence for the exercised
independent sessions with stable process configuration, warm astronomy
references and distinct output paths when retaining multiple products.
Validated cache generations can be shared without recalibrating active or
completed spectra. A failure in a tested session or publication leaves the
other sessions usable.

## 16. Remaining limitations and implications for batch reduction

Concurrent mutation of one session is unsupported. Cold astronomy cache
population, external changes to Astropy configuration, platforms beyond the
verified Linux environment and the reader's internal multithreaded scan mode
were outside these tests. The tests characterize numerical equivalence to
the same software run sequentially. Performance scalability and independent
scientific accuracy need separate evidence. Future batch work needs explicit
output destinations and should keep astronomy and calibration reference
configuration stable throughout a job.
