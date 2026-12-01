"""Amplitude calibration tables with independent coverage per polarization."""

import logging
import os
from io import StringIO

import numpy as np
import requests
import validators


logger = logging.getLogger(__name__)


class caltab:
    def __init__(self, label=None, filename=None, freqRange=None):
        if filename is not None:
            self.freqRange = np.asarray(freqRange, dtype=float)
            if (self.freqRange.shape != (2,) or not np.isfinite(self.freqRange).all()
                    or not 0 < self.freqRange[0] < self.freqRange[1]):
                raise ValueError("Calibration frequency bounds must be finite, positive and increasing.")
            self.filenames = filename
            self.label = label
            self.lhcMJDTab, self.lhcCoeffsTab = self._load_polarization(filename[0])
            self.rhcMJDTab, self.rhcCoeffsTab = self._load_polarization(filename[1])
            logger.debug("Loaded calibration table %s (%s–%s GHz)", self.label, *self.freqRange)

    @staticmethod
    def _load_polarization(filename):
        if validators.url(str(filename)):
            response = requests.get(filename, allow_redirects=True)
            response.raise_for_status()
            source = StringIO(response.text)
        else:
            source = open(filename)
        with source:
            rows = [line for line in source if line.split('#', 1)[0].strip()]
        if not rows:
            raise ValueError(f"Empty calibration table: {filename}")
        epochs, coefficients = np.loadtxt(rows, usecols=(0, 1), unpack=True, ndmin=2)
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
        return epochs[keep], coefficients[keep]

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
        return float(np.interp(date, epochs, coefficients))

    def findCoeffs(self, date):
        return self.coefficient(date, True), self.coefficient(date, False)

    def inRange(self, frequency):
        return self.freqRange[0] < frequency < self.freqRange[1]

    def getMinEpoch(self) -> float:
        return float(min(self.lhcMJDTab[0], self.rhcMJDTab[0]))

    def getMaxEpoch(self) -> float:
        return float(max(self.lhcMJDTab[-1], self.rhcMJDTab[-1]))
