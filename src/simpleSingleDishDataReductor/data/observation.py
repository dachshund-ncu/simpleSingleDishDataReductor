"""Adapt the locked reader's scan metadata and diagnostic arrays."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ObservationDiagnostics:
    zenith_deg: np.ndarray
    system_temperature_k: np.ndarray
    total_amplitude: np.ndarray
    start_mjd: float
    scan_hours: np.ndarray
    pair_hours: np.ndarray


def load_observation(filename: str, on_off: bool):
    from ncu_salsa_rt4 import ScanSet

    return ScanSet(filename, on_off, debug=False, compact_memory=True)



def validate_observation(observation, bbc_count: int, on_off: bool) -> None:
    scans = observation.scans
    pairs = observation.mergedScans
    if not pairs or len(scans) != 2 * len(pairs):
        raise ValueError("The observation must contain two raw scans per merged scan.")
    first_scan = scans[0]
    channels = first_scan.NNch
    if channels < 2 or (not on_off and channels % 2):
        raise ValueError("The observation does not have a usable channel count for this mode.")
    for label, values in (("rest frequency", first_scan.rest), ("bandwidth", first_scan.bw),
                          ("system velocity", first_scan.vlsr)):
        values = np.asarray(values)
        if values.shape != (bbc_count,) or not np.isfinite(values).all():
            raise ValueError(f"Every BBC needs a finite {label}.")
        if label != "system velocity" and (values <= 0).any():
            raise ValueError(f"Every BBC needs a positive {label}.")
        if label == "system velocity" and (np.abs(values) >= 299792.458).any():
            raise ValueError("System velocities must be below the speed of light in magnitude.")
    for index, pair in enumerate(pairs, start=1):
        if pair.pols.shape != (bbc_count, channels):
            raise ValueError(f"Merged scan {index} does not match the observation's BBC and channel counts.")


def diagnostics(observation, bbc_count: int) -> ObservationDiagnostics:
    scans = observation.scans
    pairs = observation.mergedScans
    time = np.asarray([scan.mjd for scan in scans])
    start = time.min()
    pair_hours = np.asarray([scan.mjd for scan in pairs])
    pair_hours -= start
    pair_hours *= 24
    return ObservationDiagnostics(
        zenith_deg=np.asarray([90.0 - scan.EL for scan in scans]),
        system_temperature_k=np.asarray([
            [scan.tsys[i] / 1000.0 for scan in scans] for i in range(bbc_count)
        ]),
        # Keep the original amplitude diagnostic and reduction order for auto-selection.
        total_amplitude=np.asarray([
            [np.sum(np.sqrt(scan.pols[i] * scan.pols[i])) for scan in pairs]
            for i in range(bbc_count)
        ]),
        start_mjd=start,
        scan_hours=(time - start) * 24.0,
        pair_hours=pair_hours,
    )


def frequency_grid_mhz(scan, bbc: int, on_off: bool) -> np.ndarray:
    """Return one converter's frequency grid in increasing FITS row order."""
    index = bbc - 1
    divisor = 1 if on_off else 2
    bandwidth = scan.bw[index] / divisor
    beta = scan.vlsr[index] / 299792.458
    center = scan.rest[index] * ((1.0 / np.sqrt(1.0 - beta**2)) * (1.0 - beta))
    return np.linspace(center - bandwidth / 2, center + bandwidth / 2, scan.NNch // divisor)
