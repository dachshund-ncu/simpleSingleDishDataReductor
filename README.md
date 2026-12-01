[![astropy](http://img.shields.io/badge/powered%20by-AstroPy-orange.svg?style=flat)](http://www.astropy.org/)

# simpleSingleDishDataReductor
Single dish radio telescope data reductor. 
Designed to work with data, obtained from 32m NCU radio telescope autocorrelator (in both frequency-switch and on-off mode). It makes use of the QT interface and pyqtgraph plotting library to interactively visualize the data.

### Requirements
This package requires AT LEAST python 3.10

### Installation
Can be installed via pip

```bash
# in repository main directory
python3 -m pip install .
```
or via [UV](https://docs.astral.sh/uv)
```bash
# in repository main directory
uv sync
uv tool install .
```
### Running
When installed via pip
```bash
# anywhere
python3 -m pip simpleSingleDishDataReductor
```

when installed via UV
```bash
# anywhere
sdred
```


### Help
```
usage: sdred [-h] [-n] [-f] [filename]

Data reduction tool for 32-m NCU RT spectral data. Version 1.14.

positional arguments:
  filename     .tar.bz2 archive filename

options:
  -h, --help   show this help message and exit
  -n, --nocal  do not use calibration tables
  -f, --onoff  do an on-off reduction instead of a frequency-switch
```

### Output ###
Files that go outside are in .fits format. Filename: sourcename_MJD.fits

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
