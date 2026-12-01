"""Qt-independent observation reduction session and compatibility API."""

import configparser
from dataclasses import replace
import logging
import os
from pathlib import Path

import numpy as np
import platformdirs

from .caltabClass import caltab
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
                 load_calibration: bool = True):
        self.isOnOff = onOff
        self.caltabs = []
        self.DE_CAT = software_path if software_path is not None else str(Path(__file__).parents[1])
        self.configDir = platformdirs.user_config_dir('ssddr')
        if load_calibration:
            self.__load_caltabs_wrapper()

        self.bbcs_used = [None, None]
        self.applied_coefficients = dict(LHC=None, RHC=None)
        self._working_pol = None
        self.noOfBBC = 4
        self._selection = ReductionSelection()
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

    @property
    def caltabsLoaded(self) -> bool:
        return bool(self.caltabs)

    def download_caltabs(self) -> bool:
        previous = self.caltabs
        try:
            self.caltabs = self.__download_tables()
            directory = os.path.join(self.configDir, 'caltabs')
            os.makedirs(directory, exist_ok=True)
            self.__copy_caltabs_to_config(directory)
        except (OSError, ValueError, KeyError, configparser.Error):
            self.caltabs = previous
            logger.exception("Could not update calibration tables")
            return False
        return True

    def __load_caltabs_wrapper(self):
        directory = os.path.join(self.configDir, 'caltabs')
        self.__read_caltabs_from_config(directory)

    def __read_caltabs_from_config(self, directory: str):
        '''
        Simply reads the caltab from config files
        '''
        dirs = []
        for root, subdirectories, _ in os.walk(directory):
            dirs.extend(os.path.join(root, name) for name in subdirectories)
        
        for directory_single in dirs:
            try:
                table = caltab(
                    os.path.basename(directory_single),
                    [os.path.join(directory_single, name) for name in ('CALTAB_L1', 'CALTAB_R1')],
                    np.loadtxt(os.path.join(directory_single, 'freq_ranges')),
                )
            except (OSError, ValueError) as exc:
                logger.warning("Calibration cache entry %s: %s", directory_single, exc)
            else:
                self.caltabs.append(table)

    def __copy_caltabs_to_config(self, directory):
        '''
        Copies the caltabs to the .config/ssddr directory
        '''
        for c in self.caltabs:
            target_dir = os.path.join(directory, c.label)
            if not os.path.exists(target_dir):
                os.mkdir(target_dir)
            c.save_caltab(target_dir)
            with open(os.path.join(target_dir, 'freq_ranges'), 'w+') as freq_file:
                freq_file.write(f"{c.freqRange[0]}\n")
                freq_file.write(f"{c.freqRange[1]}")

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
            self.applied_coefficients[self._working_pol] = None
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
                self._validate_polarizations(*args)
        setattr(self, f"final{pol}", spectrum)
        self.bbcs_used[0 if pol == 'LHC' else 1] = self.actualBBC
        self._working_pol = None   # Keep the applied coefficient with the saved polarization.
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
        self._selection = self.selection.with_bbc(self.selection.polarization, bbc)

    def select_bbc(self, polarization: Polarization, bbc: int) -> None:
        if polarization not in ("LHC", "RHC"):
            raise ValueError(f"Unknown polarization: {polarization}")
        if not isinstance(bbc, (int, np.integer)) or not 1 <= bbc <= len(self.velTab):
            raise ValueError(f"BBC {bbc} is outside the observation.")
        if polarization == self.selection.polarization:
            self.clearStackedData()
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

    def _validate_polarizations(self, lhc, rhc, lhc_bbc, rhc_bbc):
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
        if ((self.applied_coefficients['LHC'] is None) !=
                (self.applied_coefficients['RHC'] is None)):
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
        self._validate_polarizations(lhc, rhc, *self.bbcs_used)
        return lhc / 2.0 + rhc / 2.0, rhc - lhc, lhc, rhc

    def __download_tables(self) -> list[caltab]:
        config = configparser.ConfigParser()
        with open(os.path.join(self.DE_CAT, 'caltabPaths.ini'), encoding='utf-8') as stream:
            config.read_file(stream)
        if not config.sections():
            raise ValueError("The calibration table configuration is empty.")
        return [
            caltab(
                label,
                [config[label]['lhcCaltab'], config[label]['rhcCaltab']],
                [config[label].getfloat('minFreq'), config[label].getfloat('maxFreq')],
            )
            for label in config.sections()
        ]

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

    def calibrate(self, lhc=True, coefficient=None):
        pol = 'LHC' if lhc else 'RHC'
        if coefficient is None:
            coefficient = self.calCoeffLHC if lhc else self.calCoeffRHC
        if coefficient is None or not np.isfinite(coefficient) or coefficient <= 0:
            raise ValueError("Calibration coefficients must be finite and positive.")
        if not self._final_unscaled.size or self._working_pol not in (None, pol):
            raise ValueError(f"No editable {pol} spectrum is available for calibration.")
        scaled = self._final_unscaled * coefficient
        if not np.isfinite(scaled).all():
            raise ValueError("Calibration gives nonfinite spectrum values.")
        self._working_pol = pol
        self.applied_coefficients[pol] = float(coefficient)
        return scaled

    def uncalibrate(self, lhc=True):
        pol = 'LHC' if lhc else 'RHC'
        if self._working_pol == pol:
            self.applied_coefficients[pol] = None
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
    
    def _export_fits(self, lhc, rhc, lhc_bbc, rhc_bbc):
        self._validate_polarizations(lhc, rhc, lhc_bbc, rhc_bbc)
        matches = self._grid_differences(lhc_bbc, rhc_bbc) is None
        return write_fits(
            self.obs, (lhc, rhc), (lhc_bbc, rhc_bbc),
            self.freqTab, self.velTab, self.applied_coefficients, matches,
        )

    def saveReducedDataToFits(self):
        self._export_fits(np.asarray(self.finalLHC), np.asarray(self.finalRHC), *self.bbcs_used)

    def append0(self, napis):
        return pad_coordinate(napis)

    def calculateSNR(self, spectrum=None):
        spectr = self.stack_mean() if spectrum is None else spectrum
        if not spectr.size:
            return 0
        noise = self.alternateRMSCalc(spectr)
        return spectr.max() / noise if noise > 0 else np.nan
