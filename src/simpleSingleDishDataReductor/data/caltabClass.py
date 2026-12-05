"""Amplitude calibration tables with independent coverage per polarization."""

from dataclasses import dataclass, field
import os
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class CalibrationProvenance:
    method: str
    table: str | None = None
    checksum: str | None = None
    generation: str | None = None
    epochs: tuple[float, float] | None = None
    observation_mjd: float | None = None
    coverage: tuple[float, float] | None = None
    # Keep read-only samples from the applied snapshot available for review after a refresh.
    table_samples: tuple[np.ndarray, np.ndarray] | None = field(default=None, compare=False, repr=False)


def frequency_bounds(bounds):
    limits = np.asarray(bounds, dtype=float)
    if limits.shape != (2,) or not np.isfinite(limits).all() or not 0 < limits[0] < limits[1]:
        raise ValueError("Calibration frequency bounds must be finite, positive and increasing.")
    return tuple(float(value) for value in limits)


class caltab:
    def __init__(self, label=None, filename=None, freqRange=None):
        if filename is not None:
            self.filenames = filename
            self._initialize(label, freqRange, [(self._read_source(path), str(path)) for path in filename])

    @staticmethod
    def _read_source(path):
        if str(path).startswith(("https://", "http://")):
            from .calibration_cache import download_table

            return download_table(path).decode("utf-8")
        return Path(path).read_text(encoding="utf-8")

    @classmethod
    def from_text(cls, label, bounds, members, generation):
        table = cls()
        table._initialize(label, bounds, [
            (member["text"], f"{label} {member['name']} ({member['url'] or member.get('local_path') or 'cached table'})")
            for member in members
        ])
        table.identities = tuple(f"{label}/{member['name']}" for member in members)
        table.checksums = tuple(member["sha256"] for member in members)
        table.generation = generation
        return table

    def _initialize(self, label, bounds, sources):
        if len(sources) != 2:
            raise ValueError("A complete LHC and RHC calibration pair is required")
        self.label = label
        self.freqRange = frequency_bounds(bounds)
        self.lhcMJDTab, self.lhcCoeffsTab = self._load_polarization(*sources[0])
        self.rhcMJDTab, self.rhcCoeffsTab = self._load_polarization(*sources[1])
        self.identities = (None, None)
        self.checksums = (None, None)
        self.generation = None

    @staticmethod
    def _load_polarization(content, filename):
        rows = [line for line in content.splitlines() if line.split('#', 1)[0].strip()]
        if not rows:
            raise ValueError(f"Empty calibration table: {filename}")
        try:
            epochs, coefficients = np.loadtxt(rows, usecols=(0, 1), unpack=True, ndmin=2)
        except ValueError as exc:
            raise ValueError(f"Calibration parsing failed for {filename}: {exc}") from exc
        epochs += 50000.
        if not np.isfinite(epochs).all():
            raise ValueError(f"Calibration epochs must be finite: {filename}")
        if not np.isfinite(coefficients).all() or not (coefficients > 0).all():
            raise ValueError(f"Calibration coefficients must be finite and positive: {filename}")
        order = np.argsort(epochs, kind="stable")
        epochs = epochs[order]
        coefficients = coefficients[order]
        # Stable sorting keeps the original row order within each epoch.
        keep = np.r_[epochs[:-1] != epochs[1:], True]
        result = epochs[keep], coefficients[keep]
        for values in result:
            values.setflags(write=False)
        return result

    def save_caltab(self, directory: str):
        np.savetxt(os.path.join(directory, 'CALTAB_L1'), np.column_stack((self.lhcMJDTab - 50000., self.lhcCoeffsTab)))
        np.savetxt(os.path.join(directory, 'CALTAB_R1'), np.column_stack((self.rhcMJDTab - 50000., self.rhcCoeffsTab)))

    def samples(self, lhc):
        if lhc:
            return self.lhcMJDTab, self.lhcCoeffsTab
        return self.rhcMJDTab, self.rhcCoeffsTab

    def coefficient(self, date, lhc, *, use_nearest=False):
        epochs, coefficients = self.samples(lhc)
        if not np.isfinite(date):
            raise ValueError(f"{self.label}: observation MJD must be finite.")
        if not epochs[0] <= date <= epochs[-1]:
            if use_nearest:
                return float(coefficients[0 if date < epochs[0] else -1])
            pol = 'LHC' if lhc else 'RHC'
            raise ValueError(
                f"{self.label} {pol}: observation MJD {date} is outside calibration "
                f"coverage [{epochs[0]}, {epochs[-1]}]."
            )
        coefficient = float(np.interp(date, epochs, coefficients))
        if not np.isfinite(coefficient) or coefficient <= 0:
            raise ValueError(f"{self.label}: evaluated calibration coefficient must be finite and positive.")
        return coefficient

    def provenance(self, date, lhc):
        epochs, coefficients = self.samples(lhc)
        if date < epochs[0] or date > epochs[-1]:
            method = "ENDPOINT"
            lower = upper = epochs[0] if date < epochs[0] else epochs[-1]
        else:
            index = np.searchsorted(epochs, date)
            upper = epochs[index]
            method = "EXACT" if upper == date else "INTERP"
            lower = upper if method == "EXACT" else epochs[index - 1]
        pol = 0 if lhc else 1
        return CalibrationProvenance(method, self.identities[pol], self.checksums[pol],
                                     self.generation, (float(lower), float(upper)), float(date),
                                     (float(epochs[0]), float(epochs[-1])), table_samples=(epochs, coefficients))

    def findCoeffs(self, date):
        return self.coefficient(date, True), self.coefficient(date, False)

    def inRange(self, frequency):
        return self.freqRange[0] < frequency < self.freqRange[1]

    def getMinEpoch(self) -> float:
        return float(min(self.lhcMJDTab[0], self.rhcMJDTab[0]))

    def getMaxEpoch(self) -> float:
        return float(max(self.lhcMJDTab[-1], self.rhcMJDTab[-1]))
