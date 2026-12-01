"""Qt-independent observation reduction session and compatibility API."""

from dataclasses import replace
import logging
from pathlib import Path

import numpy as np
import platformdirs

from .calibration_cache import CalibrationCache
from .caltabClass import CalibrationProvenance
from .exports import observation_stem, pad_coordinate, write_fits, write_json
from .numerics import channel_mask, edge_rms, fit_rms, fit_scan_residual, interpolate_channels, polynomial_baseline
from .observation import diagnostics, frequency_grid_mhz, load_observation, validate_observation
from .session import Polarization, ReductionSelection

logger = logging.getLogger(__name__)


class dataContainter:
    def __init__(self,
                 software_path: str | None,
                 target_filename: str | None = None,
                 onOff: bool = False,
                 load_calibration: bool = True, *, bbcs=(1, 2), calibration_cache=None):
        self.isOnOff = onOff
        self.caltabs = []
        self.DE_CAT = software_path if software_path is not None else str(Path(__file__).parents[1])
        self.configDir = platformdirs.user_config_dir('ssddr')
        self.calibration_cache = calibration_cache

        self.bbcs_used = [None, None]
        self.applied_coefficients = dict(LHC=None, RHC=None)
        self._working_pol = None
        self.noOfBBC = 4
        if len(bbcs) != 2 or any(type(bbc) is not int or not 1 <= bbc <= self.noOfBBC for bbc in bbcs):
            raise ValueError("Two one-based BBC selections between 1 and 4 are required.")
        self._selection = ReductionSelection(tuple(bbcs))
        self.applied_provenance = dict(LHC=None, RHC=None)
        self.available_calibration = {}
        self.saved_calibration = {}
        self.fitOrder = 10
        self.fitBoundsChannels = [ 
            [10, 824],
            [1224, 2872],
            [3272, 4086]
        ]
        if target_filename is not None:
            self.obs = load_observation(target_filename, self.isOnOff)
            validate_observation(self.obs, self.noOfBBC, self.isOnOff)
            diagnostic = diagnostics(self.obs, self.noOfBBC)
            self.zTab = diagnostic.zenith_deg
            self.tsysTab = diagnostic.system_temperature_k
            self.totalFluxTab = diagnostic.total_amplitude
            self.startEpoch = diagnostic.start_mjd
            self.timeTab = diagnostic.scan_hours
            self.mergedTimeTab = diagnostic.pair_hours
            self.velTab = self.__generateVelTab()
            self.scans_proceed = self.__makeScansProceedTable()

        
        self.finalFitBoundChannels = [
            [10,900],
            [1100, 2038]
        ]
        self.stack = []
        self.scansInStack = []
        
        self.meanStack = np.empty(0)
        self._final_unscaled = np.empty(0)
        self.finalRHC = []
        self.finalLHC = []
        self.calCoeffLHC = None
        self.calCoeffRHC = None
        if load_calibration:
            self.__load_caltabs_wrapper()

    @property
    def caltabsLoaded(self) -> bool:
        return bool(self.caltabs)

    def _calibration_service(self):
        if self.calibration_cache is None:
            self.calibration_cache = CalibrationCache(
                Path(self.configDir) / "caltabs", Path(self.DE_CAT) / "caltabPaths.ini"
            )
        return self.calibration_cache

    def replace_calibration_tables(self, tables):
        """Adopt a stable collection of table objects treated as read-only."""
        self.caltabs = tuple(tables)
        for pol in self.available_calibration:
            setattr(self, f"calCoeff{pol}", None)
        self.available_calibration.clear()

    def download_caltabs(self) -> bool:
        try:
            self.replace_calibration_tables(self._calibration_service().refresh())
        except (OSError, ValueError):
            logger.exception("Could not update calibration tables")
            return False
        return True

    def __load_caltabs_wrapper(self):
        self.replace_calibration_tables(self._calibration_service().load())

    def export_scans(self) -> str:
        payload = [
            {f"BBC_{bbc}": spectrum.tolist() for bbc, spectrum in enumerate(scan.pols, start=1)}
            for scan in self.obs.mergedScans
        ]
        return write_json(observation_stem(self.obs) + "_scans.json", payload)

    def export_final_spectrum(self) -> str:
        label = f"BBC_{self.actualBBC}"
        return write_json(f"{observation_stem(self.obs)}_{label}.json", {label: self.finalFitRes.tolist()})

    def save_scans_to_json(self) -> str | None:
        try:
            return self.export_scans()
        except (OSError, ValueError, TypeError):
            logger.exception("Could not export scans")
            return None

    def save_final_spectrum_to_json(self) -> str | None:
        try:
            return self.export_final_spectrum()
        except (OSError, ValueError, TypeError):
            logger.exception("Could not export final spectrum")
            return None

    def fitChebyForScan(self, bbc: int, order: int, scannr: int, ranges=None):
        spectrum = self.obs.mergedScans[scannr].pols[bbc - 1]
        if ranges is None:
            ranges = self.fitBoundsChannels
        return fit_scan_residual(spectrum, ranges, order, on_off=self.isOnOff)

    def calculateFitRMS(self, data):
        return fit_rms(data)

    def alternateRMSCalc(self, data):
        return edge_rms(data)

    def _scan_contribution(self, scan_index):
        if not 0 <= scan_index < len(self.scans_proceed):
            raise ValueError("Scan index is outside the observation.")
        _, _, residuals = self.fitChebyForScan(self.actualBBC, self.fitOrder, scan_index)
        if residuals.shape != self.velTab[self.actualBBC - 1].shape:
            raise ValueError("Scan residuals do not match the selected BBC grid.")
        if not residuals.size or not np.isfinite(residuals).all():
            raise ValueError("Cannot stack a scan with empty or nonfinite residuals.")
        return residuals.copy()

    def addToStack(self, scan_index: int) -> None:
        """Accept or replace this scan using its current data and fit settings."""
        residuals = self._scan_contribution(scan_index)
        if scan_index in self.scansInStack:
            self.stack[self.scansInStack.index(scan_index)] = residuals
        else:
            self.stack.append(residuals)
            self.scansInStack.append(scan_index)
        self.scans_proceed[scan_index] = 'ADDED'
        self._reset_working_spectrum()

    def discardFromStack(self, scanIndex):
        self._remove_contribution(scanIndex, 'DISCARDED')

    def _remove_contribution(self, scan_index, status):
        if not 0 <= scan_index < len(self.scans_proceed):
            raise ValueError("Scan index is outside the observation.")
        if scan_index in self.scansInStack:
            position = self.scansInStack.index(scan_index)
            self.scansInStack.pop(position)
            self.stack.pop(position)
            self._reset_working_spectrum()
        self.scans_proceed[scan_index] = status

    def stack_mean(self):
        """Return the accepted mean without changing the editable spectrum."""
        if not self.stack:
            return np.empty(0)
        return np.mean(self.stack, axis=0)

    def calculateSpectrumFromStack(self, pol=None):
        mean = self.stack_mean()
        if not mean.size or not np.isfinite(mean).all():
            raise ValueError("A finite, nonempty stack is required to finish a polarization.")
        self._reset_working_spectrum()
        self._working_pol = pol
        if pol is not None:
            self.applied_coefficients[pol] = self.applied_provenance[pol] = None
        self.meanStack = mean
        self._final_unscaled = mean.copy()
        return self.finalFitRes

    def deleteFromStack(self, scanIndex):
        self.discardFromStack(scanIndex)

    def auto_select(self, threshold):
        """Replace decisions using the original merged-scan amplitude diagnostic."""
        if not np.isfinite(threshold):
            raise ValueError("Automatic selection needs a finite threshold.")
        selected = self.totalFluxTab[self.actualBBC - 1] < threshold
        indices = np.flatnonzero(selected).tolist()
        contributions = [self._scan_contribution(scan) for scan in indices]
        self.stack = contributions
        self.scansInStack = indices
        self.scans_proceed = ['ADDED' if keep else 'DISCARDED' for keep in selected]
        self._reset_working_spectrum()
        return bool(indices)

    def setLHCTab(self):
        self.LHCTab = np.mean(self.stack, axis=0)
    def setRHCTab(self):
        self.RHCTab = np.mean(self.stack, axis=0)

    def __generateVelTab(self):
        scan = self.obs.scans[0]
        self.freqTab = np.array([
            self._frequency_grid(bbc) for bbc in range(1, len(scan.rest) + 1)
        ])
        # FITS rows run in increasing frequency. The working spectrum is reversed.
        return -299792.458 * (self.freqTab[:, ::-1] / np.asarray(scan.rest)[:, None] - 1.0)

    def _frequency_grid(self, bbc: int) -> np.ndarray:
        return frequency_grid_mhz(self.obs.scans[0], bbc, self.isOnOff)

    def remove_channels(self, bbc_index, scan_index, remove_tab):
        scan = self.obs.mergedScans[scan_index]
        spectrum = scan.pols[bbc_index - 1]
        mask = channel_mask(len(spectrum), remove_tab, offset=1)
        interpolated = interpolate_channels(spectrum, mask)
        if not np.array_equal(interpolated, spectrum, equal_nan=True):
            self._remove_contribution(scan_index, 'NOT_PROCEEDED')
            spectrum[:] = interpolated

    def cancel_removal(self, bbc_index, scan_index):
        scan = self.obs.mergedScans[scan_index]
        if not np.array_equal(scan.pols[bbc_index - 1], scan.backupPols[bbc_index - 1], equal_nan=True):
            self._remove_contribution(scan_index, 'NOT_PROCEEDED')
            scan.cancel_remove(bbc_index)

    @property
    def finalFitRes(self):
        coefficient = self.applied_coefficients.get(self._working_pol)
        if coefficient is None:
            return self._final_unscaled.copy()
        return self._final_unscaled * coefficient

    @finalFitRes.setter
    def finalFitRes(self, spectrum):
        coefficient = self.applied_coefficients.get(self._working_pol)
        self._final_unscaled = np.array(spectrum, dtype=float, copy=True)
        if coefficient is not None:
            self._final_unscaled /= coefficient

    def fitChebyToFinalSpec(self, BBC, ranges=None):
        axis = self.velTab[BBC - 1]
        spectrum = self._final_unscaled
        if ranges is None:
            ranges = self.finalFitBoundChannels
        mask = channel_mask(len(axis), ranges, inclusive=False)
        self._final_unscaled = spectrum - polynomial_baseline(axis, spectrum, mask, self.fitOrder)

    def convertVelsToChannels(self, BBC, velTab):
        """Map physical intervals to inclusive, zero-based indices in array order."""
        axis = self.velTab[BBC]
        differences = np.diff(axis)
        if not len(axis) or not np.isfinite(axis).all() or not (
            (differences > 0).all() or (differences < 0).all()
        ):
            raise ValueError("The velocity grid must be finite and strictly monotonic.")
        channels = []
        for bounds in velTab:
            if len(bounds) != 2 or not np.isfinite(bounds).all():
                raise ValueError("Velocity bounds must be finite pairs.")
            lower, upper = sorted(bounds)
            selected = np.flatnonzero((axis >= lower) & (axis <= upper))
            if selected.size:
                channels.append([int(selected[0]), int(selected[-1])])
        return channels

    def removeChansOnFinalSpectrum(self, channelsToRemove):
        mask = channel_mask(len(self._final_unscaled), channelsToRemove)
        self._final_unscaled = interpolate_channels(self._final_unscaled, mask)

    def cancelChangesFinal(self):
        self._final_unscaled = self.meanStack.copy()

    def _reset_working_spectrum(self):
        if self._working_pol is not None:
            pol = self._working_pol
            self.applied_coefficients[pol], self.applied_provenance[pol] = self.saved_calibration.get(pol, (None, None))
        self._working_pol = None
        self.meanStack = np.empty(0)
        self._final_unscaled = np.empty(0)

    def clearStack(self, pol='LHC', *, export=False):
        spectrum = self.finalFitRes
        if spectrum.shape != self.velTab[self.actualBBC - 1].shape or not np.isfinite(spectrum).all():
            raise ValueError(f"A finite {pol} spectrum on the selected grid is required.")
        if self._working_pol not in (None, pol):
            raise ValueError("The editable spectrum belongs to the other polarization.")
        if pol == 'RHC':
            args = (np.asarray(self.finalLHC), spectrum, self.bbcs_used[0], self.actualBBC)
            if export:
                self._export_fits(*args)
            else:
                coefficients, _ = self._result_calibration("RHC")
                self._validate_polarizations(*args, coefficients=coefficients)
        setattr(self, f"final{pol}", spectrum)
        self.bbcs_used[0 if pol == 'LHC' else 1] = self.actualBBC
        self.saved_calibration[pol] = (self.applied_coefficients[pol], self.applied_provenance[pol])
        self._working_pol = None
        self.clearStackedData()

    def clearStackedData(self):
        self._reset_working_spectrum()
        self.stack = []
        self.scansInStack = []
        self.scans_proceed = self.__makeScansProceedTable()

    @property
    def selection(self) -> ReductionSelection:
        return self._selection

    @property
    def actualBBC(self) -> int:
        return self.selection.bbcs[self.selection.index]

    @actualBBC.setter
    def actualBBC(self, bbc: int) -> None:
        if not hasattr(self, "_selection"):
            self._selection = ReductionSelection()
        pol = self.selection.polarization
        if self.available_calibration.pop(pol, None) is not None:
            setattr(self, f"calCoeff{pol}", None)
        self._selection = self.selection.with_bbc(pol, bbc)

    def select_bbc(self, polarization: Polarization, bbc: int) -> None:
        if polarization not in ("LHC", "RHC"):
            raise ValueError(f"Unknown polarization: {polarization}")
        if not isinstance(bbc, (int, np.integer)) or not 1 <= bbc <= len(self.velTab):
            raise ValueError(f"BBC {bbc} is outside the observation.")
        if polarization == self.selection.polarization:
            self.clearStackedData()
        if self.available_calibration.pop(polarization, None) is not None:
            setattr(self, f"calCoeff{polarization}", None)
        self._selection = self.selection.with_bbc(polarization, bbc)

    def select_polarization(self, polarization: Polarization) -> None:
        if polarization not in ("LHC", "RHC"):
            raise ValueError(f"Unknown polarization: {polarization}")
        if polarization != self.selection.polarization:
            self.clearStackedData()
            self._selection = replace(self.selection, polarization=polarization)

    def setActualBBC(self, BBC):
        if BBC != self.actualBBC:
            self.clearStackedData()
            self.actualBBC = BBC

    def _validate_polarizations(self, lhc, rhc, lhc_bbc, rhc_bbc, *, coefficients=None):
        if lhc_bbc is None or rhc_bbc is None:
            raise ValueError("Both polarizations must be reduced before combining them.")
        lhc_grid, rhc_grid = self.velTab[lhc_bbc - 1], self.velTab[rhc_bbc - 1]
        if lhc.shape != rhc.shape:
            raise ValueError(
                f"Polarization dimensions differ (LHC {lhc.shape}, RHC {rhc.shape}). "
                "Channel-wise Stokes and the shared FITS table require equal dimensions."
            )
        if (lhc.ndim != 1 or not lhc.size or lhc.shape != lhc_grid.shape
                or rhc.shape != rhc_grid.shape
                or lhc.shape != self.freqTab[lhc_bbc - 1].shape
                or rhc.shape != self.freqTab[rhc_bbc - 1].shape
                or not np.isfinite(lhc).all() or not np.isfinite(rhc).all()):
            raise ValueError("Both polarizations need finite spectra matching their BBC grid dimensions.")
        coefficients = self.applied_coefficients if coefficients is None else coefficients
        if (coefficients['LHC'] is None) != (coefficients['RHC'] is None):
            raise ValueError("Both polarizations must have the same calibration units (K or Jy).")

    def final_grid_differences(self):
        """Return max coordinate differences for a mismatch, or None for a match."""
        return self._grid_differences(*self.bbcs_used)

    def _grid_differences(self, lhc_bbc, rhc_bbc):
        lhc, rhc = lhc_bbc - 1, rhc_bbc - 1
        velocity_difference = float(np.max(np.abs(self.velTab[lhc] - self.velTab[rhc])))
        frequency_difference = float(np.max(np.abs(self.freqTab[lhc] - self.freqTab[rhc])))
        rest = self.obs.scans[0].rest
        if rest[lhc] == rest[rhc] and velocity_difference <= 1e-9 and frequency_difference <= 1e-9:
            return None
        return velocity_difference, frequency_difference

    def getFinalPols(self):
        lhc, rhc = np.asarray(self.finalLHC), np.asarray(self.finalRHC)
        coefficients, _ = self._result_calibration()
        self._validate_polarizations(lhc, rhc, *self.bbcs_used, coefficients=coefficients)
        return lhc / 2.0 + rhc / 2.0, rhc - lhc, lhc, rhc

    def findProperCaltabIndex(self, bbc=None):
        bbc = self.actualBBC if bbc is None else bbc
        frequency = self.obs.scans[0].rest[bbc - 1] / 1000.0
        matches = [i for i, table in enumerate(self.caltabs) if table.inRange(frequency)]
        if len(matches) > 1:
            raise ValueError(f"Multiple calibration tables cover BBC {bbc} at {frequency:g} GHz.")
        return matches[0] if matches else None

    def findCalCoefficients(self, lhc=True, *, use_nearest=False, bbc=None):
        """Return the table and valid coefficient for the active BBC and polarization."""
        bbc = self.actualBBC if bbc is None else bbc
        table_index = self.findProperCaltabIndex(bbc)
        if table_index is None:
            raise ValueError(f"No calibration table covers BBC {bbc}.")
        table = self.caltabs[table_index]
        return table, table.coefficient(self.obs.mjd, lhc, use_nearest=use_nearest)

    def prepare_table_calibration(self, lhc=True, *, use_nearest=False):
        pol = 'LHC' if lhc else 'RHC'
        self.available_calibration.pop(pol, None)
        setattr(self, f"calCoeff{pol}", None)
        bbc = self.selection.bbcs[0 if lhc else 1]
        table, coefficient = self.findCalCoefficients(lhc, use_nearest=use_nearest, bbc=bbc)
        source = table.provenance(self.obs.mjd, lhc)
        self.available_calibration[pol] = (coefficient, source)
        setattr(self, f"calCoeff{pol}", coefficient)
        if source.method == "ENDPOINT":
            logger.warning("%s %s BBC %s uses factor %g from MJD %g for observation MJD %g",
                           table.label, pol, bbc, coefficient, source.epochs[0], self.obs.mjd)
        return table, source

    def calibrate(self, lhc=True, coefficient=None):
        pol = 'LHC' if lhc else 'RHC'
        source = CalibrationProvenance("MANUAL")
        if coefficient is None:
            coefficient = self.calCoeffLHC if lhc else self.calCoeffRHC
            available = self.available_calibration.get(pol)
            if available is not None and available[0] == coefficient:
                source = available[1]
        if coefficient is None or not np.isfinite(coefficient) or coefficient <= 0:
            raise ValueError("Calibration coefficients must be finite and positive.")
        if not self._final_unscaled.size or self._working_pol not in (None, pol):
            raise ValueError(f"No editable {pol} spectrum is available for calibration.")
        scaled = self._final_unscaled * coefficient
        if not np.isfinite(scaled).all():
            raise ValueError("Calibration gives nonfinite spectrum values.")
        self._working_pol = pol
        self.applied_coefficients[pol] = float(coefficient)
        self.applied_provenance[pol] = source
        return scaled

    def uncalibrate(self, lhc=True):
        pol = 'LHC' if lhc else 'RHC'
        if self._working_pol == pol:
            self.applied_coefficients[pol] = None
            self.applied_provenance[pol] = None
        return self.finalFitRes

    def __makeScansProceedTable(self) -> list[str]:
        return ["NOT_PROCEEDED"] * len(self.obs.mergedScans)
    
    def checkIfAllScansProceeded(self):
        if 'NOT_PROCEEDED' in self.scans_proceed:
            return False
        else:
            return True
    
    def setFitOrder(self, fitOrder):
        self.fitOrder = fitOrder
    
    def _result_calibration(self, pending=None):
        coefficients = self.applied_coefficients.copy()
        provenance = self.applied_provenance.copy()
        for pol, (factor, source) in self.saved_calibration.items():
            if pol != pending:
                coefficients[pol], provenance[pol] = factor, source
        return coefficients, provenance

    def _export_fits(self, lhc, rhc, lhc_bbc, rhc_bbc, *, pending="RHC"):
        coefficients, provenance = self._result_calibration(pending)
        self._validate_polarizations(lhc, rhc, lhc_bbc, rhc_bbc, coefficients=coefficients)
        matches = self._grid_differences(lhc_bbc, rhc_bbc) is None
        return write_fits(
            self.obs, (lhc, rhc), (lhc_bbc, rhc_bbc),
            self.freqTab, self.velTab, coefficients, matches, provenance,
        )

    def saveReducedDataToFits(self):
        self._export_fits(np.asarray(self.finalLHC), np.asarray(self.finalRHC), *self.bbcs_used, pending=None)

    def append0(self, napis):
        return pad_coordinate(napis)

    def calculateSNR(self, spectrum=None):
        spectr = self.stack_mean() if spectrum is None else spectrum
        if not spectr.size:
            return 0
        noise = self.alternateRMSCalc(spectr)
        return spectr.max() / noise if noise > 0 else np.nan
