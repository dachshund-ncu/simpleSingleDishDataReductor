"""Numerical operations shared by scan and final spectrum editing."""

from operator import index

import numpy as np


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


def polynomial_baseline(axis, spectrum, mask, order):
    """Fit the legacy power-basis polynomial to the selected finite samples."""
    if axis.ndim != 1 or axis.shape != spectrum.shape or not np.isfinite(axis).all():
        raise ValueError("The baseline axis must be finite and match the spectrum.")
    if order < 0:
        raise ValueError("The baseline fit order must be nonnegative.")
    samples = mask & np.isfinite(spectrum)
    if np.unique(axis[samples]).size <= order:
        raise ValueError(f"Baseline order {order} needs at least {order + 1} distinct finite samples.")
    coefficients, _, rank, _, _ = np.polyfit(axis[samples], spectrum[samples], order, full=True)
    if rank != order + 1:
        raise ValueError(f"Baseline order {order} is rank deficient on the selected samples.")
    baseline = np.polyval(coefficients, axis)
    if not np.isfinite(baseline).all():
        raise ValueError("The fitted baseline is nonfinite.")
    return baseline
