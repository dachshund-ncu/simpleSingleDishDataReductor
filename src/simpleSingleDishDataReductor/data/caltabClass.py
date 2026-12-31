"""Amplitude calibration tables with independent coverage per polarization."""

from dataclasses import dataclass, field
import os
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np

if TYPE_CHECKING:
    from ncu_salsa_rt4.calibration import Calibration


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
    scientific: "Calibration | None" = field(default=None, compare=False, repr=False)
    polarization: Literal["LHC", "RHC"] | None = None
    bbc_slot: int | None = None
    hardware_id: int | None = None
    rest_mhz: float | None = None


def frequency_bounds(bounds):
    limits = np.asarray(bounds, dtype=float)
    if limits.shape != (2,) or not np.isfinite(limits).all() or not 0 < limits[0] < limits[1]:
        raise ValueError("Calibration frequency bounds must be finite, positive and increasing.")
    return tuple(float(value) for value in limits)


X_RETIRED = "CALTAB_X is retired. Reduce in K or enter a manual Jy/K coefficient for each polarization."


def covers_frequency(bounds_ghz, frequency_ghz):
    return bounds_ghz[0] < frequency_ghz < bounds_ghz[1]


def is_x_band(rest_mhz):
    return 8000 < rest_mhz < 14000


def retired_table(label, bounds=None):
    if isinstance(label, str) and label.split("/", 1)[0].strip().upper() == "CALTAB_X":
        return True
    if bounds is None:
        return False
    low, high = frequency_bounds(bounds)
    return 8 <= low < high <= 14


def check_provenance(source):
    if source is None:
        return
    decision = getattr(source, "scientific", None)
    table = getattr(decision, "table", None)
    if retired_table(getattr(source, "table", None)) or (
        table is not None and retired_table(table.band.label, table.band.bounds_ghz)
    ):
        raise ValueError(X_RETIRED)


class caltab:
    def __init__(self, label=None, filename=None, freqRange=None):
        if filename is not None:
            if retired_table(label, freqRange):
                raise ValueError(X_RETIRED)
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
        ], generation=generation)
        table.identities = tuple(f"{label}/{member['name']}" for member in members)
        table.checksums = tuple(member["sha256"] for member in members)
        table.generation = generation
        return table

    def _initialize(self, label, bounds, sources, *, generation=None):
        from ncu_salsa_rt4.calibration import CalibrationBand, InvalidCalibrationError

        if retired_table(label, bounds):
            raise ValueError(X_RETIRED)
        if len(sources) != 2:
            raise ValueError("A complete LHC and RHC calibration pair is required")
        self.label = label
        self.freqRange = frequency_bounds(bounds)
        band_label = label or "UNKNOWN"
        try:
            self.band = CalibrationBand(band_label, self.freqRange, lhc=sources[0][0], rhc=sources[1][0],
                                        generation=generation)
        except InvalidCalibrationError as exc:
            message = str(exc)
            for name, (_, origin) in zip(("CALTAB_L1", "CALTAB_R1"), sources, strict=True):
                message = message.replace(f"{band_label}/{name}", origin)
            raise ValueError(message) from exc
        self.lhcMJDTab, self.lhcCoeffsTab = self.band.lhc.samples
        self.rhcMJDTab, self.rhcCoeffsTab = self.band.rhc.samples
        self.identities = (None, None)
        self.checksums = (None, None)
        self.generation = None

    def save_caltab(self, directory: str):
        np.savetxt(os.path.join(directory, 'CALTAB_L1'), np.column_stack((self.lhcMJDTab - 50000., self.lhcCoeffsTab)))
        np.savetxt(os.path.join(directory, 'CALTAB_R1'), np.column_stack((self.rhcMJDTab - 50000., self.rhcCoeffsTab)))

    def samples(self, lhc):
        if lhc:
            return self.lhcMJDTab, self.lhcCoeffsTab
        return self.rhcMJDTab, self.rhcCoeffsTab

    def evaluate(self, date, lhc, *, use_nearest=False, rest_mhz=None):
        from ncu_salsa_rt4.calibration import table_calibration

        if rest_mhz is None:
            low, high = self.freqRange
            rest_mhz = (low / 2 + high / 2) * 1000
        if is_x_band(rest_mhz) or retired_table(self.label):
            raise ValueError(X_RETIRED)
        return table_calibration((self.band,), rest_mhz=rest_mhz, observation_mjd=date,
                                 polarization="LHC" if lhc else "RHC", use_nearest=use_nearest)

    def coefficient(self, date, lhc, *, use_nearest=False):
        return self.evaluate(date, lhc, use_nearest=use_nearest).factor

    def provenance(self, date, lhc):
        return self.provenance_for(self.evaluate(date, lhc, use_nearest=True), lhc)

    def provenance_for(self, decision, lhc):
        source = decision.table
        pol = 0 if lhc else 1
        return CalibrationProvenance(decision.method, self.identities[pol], self.checksums[pol],
                                     self.generation, source.epochs, source.observation_mjd,
                                     source.curve.coverage_mjd, self.samples(lhc), decision)

    def findCoeffs(self, date):
        return self.coefficient(date, True), self.coefficient(date, False)

    def inRange(self, frequency):
        return covers_frequency(self.freqRange, frequency)

    def getMinEpoch(self) -> float:
        return float(min(self.lhcMJDTab[0], self.rhcMJDTab[0]))

    def getMaxEpoch(self) -> float:
        return float(max(self.lhcMJDTab[-1], self.rhcMJDTab[-1]))
