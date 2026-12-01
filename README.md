[![astropy](http://img.shields.io/badge/powered%20by-AstroPy-orange.svg?style=flat)](http://www.astropy.org/)

# simpleSingleDishDataReductor
Single dish radio telescope data reductor. 
Designed to work with data, obtained from 32m NCU radio telescope autocorrelator (in both frequency-switch and on-off mode). It makes use of the QT interface and pyqtgraph plotting library to interactively visualize the data.

### Installation and use

Use Python 3.11 or newer. The development environment selects Python 3.12.
From a checkout, install the locked dependencies with uv and run the GUI.

```bash
uv sync --locked
uv run --locked --no-sync ssddr
uv run --locked --no-sync python -m simpleSingleDishDataReductor --help
```

Open an observation in the GUI or pass a `.tar.bz2` archive. Frequency-switch
is the default. Use `--onoff` for on-off observations or `--nocal` to skip
automatic flux calibration and table access.

```bash
uv run --locked --no-sync ssddr --onoff observation.tar.bz2
```

You can also install the package with `python -m pip install .` and start it
with `ssddr` or `python -m simpleSingleDishDataReductor`. Pip resolves
dependencies from the package metadata. Use uv with the checked-in lock for a
reproducible environment. Both help commands work without a display or
astronomy reference data.

Reduced FITS and optional JSON outputs are written to the current directory.
The FITS filename uses the source name and observation MJD. A successful export
replaces an existing file of the same name.

### Tests

Run the offline unit suite with the locked development dependencies.

```bash
uv sync --locked
uv run --locked --no-sync pytest -q tests/unit
```

Run the bundled observational reductions and the offscreen Qt workflow separately.

```bash
QT_QPA_PLATFORM=offscreen uv run --locked --no-sync pytest -q -rs tests/integration
```

The observational tests require Astropy's cached IERS B table and the JPL DE430
ephemeris used by the locked reader. If either is missing, pytest reports which
cache entry is required and skips the observational cases. All tests block
network access. An existing reference cache can be selected with
`SSDDR_ASTROPY_CACHE` set to an absolute directory containing
`astropy/download/url`. The Qt case needs the Qt offscreen platform plugin. See
[the Phase 1 report](PHASE_1_REPORT.md) for tolerances, regression evidence and
cache details.

### Build and CI

```bash
uv lock --check
uvx ruff@0.15.10 check src tests
uv build
```

GitHub Actions runs fast tests, static checks, builds and installed-wheel
checks on Linux with Python 3.11 and 3.12. Run the observational tests locally
with the cached references and the Git history containing `2185bc6`.
See [the Phase 2 report](PHASE_2_REPORT.md) for reproduction commands.
