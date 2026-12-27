# SSDDR 1.44

[Changes since 1.40](https://github.com/dachshund-ncu/simpleSingleDishDataReductor/compare/v1.40...v1.44) · [Installation](../README.md#install-and-run) · [Source and notices](../THIRD_PARTY_NOTICES.md)

**For historical comparisons**, keep the original RAW archives and FITS files.
Recheck negative-video-frequency observations from RAW and recompute
velocity-dependent measurements when switching axis conventions. Record
the software versions, BBCs, accepted pairs, fit and flag intervals,
calibration factors, astronomy tables and model version for each run.

## RAW processing

- SALSA corrects a one-bin error in the autocorrelation modulation for
  negative effective video frequency. This can change the spectrum. USB
  phase is unchanged. At zero video frequency the first half is used and
  no physical sideband is assigned. Independent instrumental validation
  of the LSB correction remains pending.
- Line identification and numerical REST correction are separate. The
  default bounded policy maps only 6,668,516,000–6,668,520,000 Hz
  (inclusive) to 6,668,518,000 Hz. Other declarations retain their value.
  Earlier integer-MHz matching could change more settings. The retained
  methanol monitoring frequency is 1,200 Hz below the laboratory central
  value. Account for this in absolute velocity comparisons.
- The transition registry recognizes additional settings including
  12.2 GHz methanol and distinguishes formaldehyde transitions.
  An unidentified line can still be exported. Check the numerical
  rest frequency for each hand even when the molecule label is familiar.

## Spectral coordinates and FITS

Frequency switching and ON/OFF now use the same full-band convention for
plots and FITS. For N final channels the frequency step is nominal bandwidth
divided by N. In increasing radio LSR velocity, tuning is at zero-based
index N // 2. In increasing frequency, `RT4REF` is the one-based tuning row.
`FRQ_MID` gives the tuning frequency and `FRQ_RANG` the nominal bandwidth.
The first and last channel centers span only N−1 steps. Preserve each
hand’s native grid. The baseline solver retains its earlier coordinates
for identical channel selections.

The circular spectra remain in the first extension. When mixer settings
and accepted pairs are available, a further `RT4TUNE` table records both
scans of each accepted pair separately for LHC and RHC. It includes the
declared and effective local oscillator frequencies, BBC frequency and
signed video frequency in Hz. Sideband summaries can include mixed or
zero settings. Treat missing tuning as unknown. Do not apply a second
Doppler or sideband correction using this information.

## UTC and astronomy data

RAW input retains fractional UTST to microseconds and checks the four-digit
year and day of year against the calendar date. RAW leap seconds remain
unsupported. FITS UTC validation rejects invalid leap seconds. The first
scan supplies the product timestamp. The filename still rounds MJD to
four decimals, so nearby observations can share a name. Choose distinct
destinations to preserve both.

Batched barycentric projections use the scalar reference’s order of
operations. A time outside UT1 coverage stops RAW correction. If only
polar motion coverage is exceeded, a warning indicates endpoint use.
Refresh IERS B and verify the result before scientific use. Prepare IERS B
and DE430 online with `ssddr --headless prepare-astronomy` before going offline.

## Reduction and diagnostics

Scan review distinguishes **Fit residual RMS** from **Stack SNR**, the
running stack peak divided by its historical edge RMS. Final review shows
**Pooled noise σ** within the two edge windows in K or Jy. Unavailable
values are identified explicitly. These readouts leave scan selection,
baseline operations, calibration, ONNX inputs and exported samples unchanged.
Manual reduction, **Reduce all** and headless workflows share the backend.

## SALSA 0.5.0 and downstream analysis

SSDDR advances from SALSA 0.2.1 to [0.5.0](https://github.com/dachshund-ncu/ncu-salsa-rt4/releases/tag/v0.5.0).
In a comparison of **0.4.4 and 0.5.0 only**, all 12 corresponding FITS
files matched byte for byte. The two fixtures covered frequency switching
and ON/OFF, manual and automatic plans in K and Jy, and repeated model
runs. This does not establish equivalence with SSDDR 1.40.

When reading reduced FITS, SALSA 0.5.0 zeros 24 channels per edge in
memory, includes both interval endpoints and defaults to regional 3σ
clipping before pooling noise. Downstream integrals and uncertainties
can therefore change on the same file. For exact replay retain the
original reader and settings. Opening a file leaves its bytes intact.

## Installation

Choose the matching Ubuntu 22.04, 24.04 or 26.04, Fedora 44 or 45, or
Windows installer for x86_64. macOS 15 and later has separate Intel and
Apple Silicon images. Compare the installer SHA-256 with `SHA256SUMS.txt`
before installing. Start a fresh session after upgrading. For a checkout,
enable Git LFS, set `UV_GIT_LFS=true` and use `uv sync --locked`.
