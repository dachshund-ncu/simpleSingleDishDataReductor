"""Frozen SSDDR numerical controls for tests using the pre-SALSA implementation."""

from decimal import Decimal
from operator import index

import numpy as np


DEFAULT_EDGE_FRACTION = 0.01


class BaselineSupportError(ValueError):
    """Selected samples cannot support the requested polynomial."""


def channel_mask(size, ranges, *, offset=0, inclusive=True):
    """Build the union of validated integer ranges in array index order."""
    mask = np.zeros(size, dtype=bool)
    for first, last in ranges:
        try:
            start, end = sorted((index(first) - offset, index(last) - offset))
        except TypeError as exc:
            raise ValueError("Channel bounds must be integer indices.") from exc
        stop = end + int(inclusive)
        if not 0 <= start < size or stop > size:
            raise ValueError(f"Channel range is outside the {size}-channel spectrum.")
        mask[start:stop] = True
    return mask


def interpolate_channels(spectrum, mask):
    """Replace selected samples using surviving finite samples as anchors."""
    if not mask.any():
        return spectrum.copy()
    anchors = np.flatnonzero(~mask & np.isfinite(spectrum))
    if not anchors.size:
        raise ValueError("Channel removal needs at least one finite channel outside the selection.")
    selected = np.flatnonzero(mask)
    result = spectrum.copy()
    result[selected] = np.interp(selected, anchors, spectrum[anchors])
    return result


def validate_edge_fraction(fraction):
    if not 0 <= fraction < 0.5:
        raise ValueError("The baseline edge fraction must be at least zero and less than 0.5 per side.")


def effective_fit_mask(spectrum, continuum, edge_fraction):
    """Keep finite continuum samples outside the mandatory edge windows."""
    validate_edge_fraction(edge_fraction)
    # Decimal arithmetic keeps whole-channel boundaries exact for decimal settings.
    width = max(1, int(spectrum.size * Decimal(str(float(edge_fraction)))))
    samples = continuum & np.isfinite(spectrum)
    samples[:width] = False
    samples[-width:] = False
    return samples


def polynomial_baseline(axis, spectrum, mask, order, *, edge_fraction=DEFAULT_EDGE_FRACTION, return_mask=False):
    """Return the polynomial over the full axis, optionally with its effective fit mask."""
    if axis.ndim != 1 or axis.shape != spectrum.shape or not np.isfinite(axis).all():
        raise ValueError("The baseline axis must be finite and match the spectrum.")
    if order < 0:
        raise ValueError("The baseline fit order must be nonnegative.")
    samples = effective_fit_mask(spectrum, mask, edge_fraction)
    if np.unique(axis[samples]).size <= order:
        raise BaselineSupportError(
            f"Baseline order {order} needs at least {order + 1} distinct finite samples after edge exclusion."
        )
    try:
        coefficients, _, rank, _, _ = np.polyfit(axis[samples], spectrum[samples], order, full=True)
    except np.linalg.LinAlgError as exc:
        raise BaselineSupportError(f"Baseline order {order} could not be solved on the selected samples.") from exc
    if rank != order + 1:
        raise BaselineSupportError(f"Baseline order {order} is rank deficient on the selected samples.")
    baseline = np.polyval(coefficients, axis)
    if not np.isfinite(baseline).all():
        raise BaselineSupportError("The fitted baseline is nonfinite.")
    return (baseline, samples) if return_mask else baseline


def fit_scan_residual(
    spectrum: np.ndarray, ranges, order: int, *, on_off: bool, edge_fraction=DEFAULT_EDGE_FRACTION
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fit one-based channel centers and fold frequency-switch residuals."""
    channels = np.arange(1, len(spectrum) + 1, dtype=float)
    mask = channel_mask(len(spectrum), ranges, offset=1)
    baseline = polynomial_baseline(channels, spectrum, mask, order, edge_fraction=edge_fraction)
    residual = spectrum - baseline
    if not on_off:
        first, second = np.split(residual, 2)
        residual = (first - second) / 2.0
    return channels, baseline, residual


def fit_rms(residual: np.ndarray) -> float:
    squared_sum = 0.0
    for sample in residual:
        squared_sum += sample * sample
    return np.sqrt((1.0 / len(residual)) * squared_sum)


def edge_rms(spectrum: np.ndarray) -> float:
    """Estimate noise from the established edge windows on full-size spectra."""
    if len(spectrum) < 1024:
        return -1
    squared_sum = 0.0
    count = 0.0
    for start, stop in ((20, 400), (len(spectrum) - 400, len(spectrum) - 20)):
        window = spectrum[start:stop]
        squared_sum += np.sum(window * window)
        count += stop - start
    return np.sqrt((1.0 / count) * squared_sum)


def install_legacy_grids(session):
    """Supply the historical grid inputs to fixtures that inject a RAW scan."""
    scan = session.obs.scans[0]
    divisor = 1 if session.isOnOff else 2
    frequencies = []
    for rest, bandwidth, velocity in zip(scan.rest, scan.bw, scan.vlsr, strict=True):
        half_bandwidth = (bandwidth / divisor) / 2
        beta = velocity / 299792.458
        center = rest * ((1.0 / np.sqrt(1.0 - beta**2)) * (1.0 - beta))
        frequencies.append(np.linspace(center - half_bandwidth, center + half_bandwidth, scan.NNch // divisor))
    session.freqTab = np.array(frequencies)
    session.velTab = -299792.458 * (session.freqTab[:, ::-1] / np.asarray(scan.rest)[:, None] - 1.0)
