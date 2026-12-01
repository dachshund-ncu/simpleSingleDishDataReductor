'''
Class, that holds the whole data
'''

import tarfile
from .caltabClass import caltab
from .numerics import channel_mask, interpolate_channels, polynomial_baseline
import os
import numpy as np
import configparser
from astropy.io import fits
import platformdirs

class dataContainter:
    def __init__(self,
                 software_path: str,
                 target_filename: str | None = None,
                 onOff: bool = False,
                 load_calibration: bool = True):
        self.isOnOff = onOff
        '''
        CHECK CONFIGURATION FILES
        '''
        self.caltabs = []
        self.DE_CAT = software_path
        self.configDir = platformdirs.user_config_dir('ssddr')
        self.caltabsLoaded = False
        if load_calibration:
            self.__load_caltabs_wrapper()

        '''
        Initializes dataContainer class
        '''
        self.bbcs_used = [None, None]
        self.applied_coefficients = dict(LHC=None, RHC=None)
        self._working_pol = None
        self.noOfBBC = 4
        self.actualBBC = 1
        self.fitOrder = 10
        self.tmpDirName = '.tmpSimpleDataReductor'
        self.fitBoundsChannels = [ 
            [10, 824],
            [1224, 2872],
            [3272, 4086]
        ]
        if target_filename is not None:
            from ncu_salsa_rt4 import ScanSet

            self.obs = ScanSet(target_filename, self.isOnOff, debug=True)
            self.zTab = self.__getZData()
            self.tsysTab = self.__getTsysData()
            self.totalFluxTab = self.__getTotalFluxData()
            self.timeTab = self.__getTimeData()
            self.mergedTimeTab = self.__getMergedTimeData()
            self.velTab = self.__generateVelTab()
            self.scans_proceed = self.__makeScansProceedTable()

        
        # -- FINAL SPECTRUM --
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
        # --------------------
        # --- calibration ---
        self.calCoeffLHC = None
        self.calCoeffRHC = None

    def download_caltabs(self):
        '''
        Downloads caltabs from the server
        '''
        self.caltabs_backup = self.caltabs
        self.caltabs = []
        if self.__tryToLoadCaltabs():
            directory = os.path.join(self.configDir, 'caltabs')
            os.makedirs(directory, exist_ok=True)
            self.__copy_caltabs_to_config(directory)
            return True
        else:
            self.caltabs = self.caltabs_backup
            self.caltabsLoaded = bool(self.caltabs)
            return False
        
    def __load_caltabs_wrapper(self):
        '''
        Loads the caltab files upon startup
        '''
        self.caltabs = []
        caldir = os.path.join(self.configDir, 'caltabs')
        if not os.path.exists(caldir):
            os.makedirs(caldir, exist_ok=True)
        print(f"-----> Searching for caltabs in {os.path.join(self.configDir, 'caltabs')}...")
        self.__read_caltabs_from_config(os.path.join(self.configDir, 'caltabs'))
        if len(self.caltabs) == 0:
            self.caltabsLoaded = False
            print(f"-----> No caltabs found. I suggest to try download them.")
            print(f"--------> Just go to advanced -> download caltabs")
        else:
            self.caltabsLoaded = True
        print("-----------------------------------------")

    def __read_caltabs_from_config(self, directory: str):
        '''
        Simply reads the caltab from config files
        '''
        dirs = []
        for root, dir, file in os.walk(directory):
            for dir_single in dir:
                dirs.append(os.path.join(directory, dir_single))
        
        for directory_single in dirs:
            try:
                table = caltab(
                    os.path.basename(directory_single),
                    [os.path.join(directory_single, name) for name in ('CALTAB_L1', 'CALTAB_R1')],
                    np.loadtxt(os.path.join(directory_single, 'freq_ranges')),
                )
            except (OSError, ValueError) as exc:
                print(f"Calibration cache entry {directory_single}: {exc}")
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

    def save_scans_to_json(self) -> str | None:
        """
        Simply save opened and processed scans to the .json file
        Returns saved filename (if succesful) or None (if failed)
        """
        try:
            import json
            data_to_save: list[dict] = []
            for scan_index, scan_pair in enumerate(self.obs.mergedScans):
                dict_to_save = {}
                for bbc_index, singular_scan in enumerate(scan_pair.pols):
                    dict_to_save[f"BBC_{bbc_index+1}"] = singular_scan.tolist()
                data_to_save.append(dict_to_save)
            fname = self.obs.scans[0].sourcename + '_' + str(round(self.obs.mjd,3)).replace(".", "") + "_scans.json"
            with open(fname, 'w') as json_file:
                json.dump(data_to_save, json_file, indent=4)
            return fname
        except:
            return None

    def save_final_spectrum_to_json(self) -> str | None:
        try:
            import json
            save_dict = {
                f"BBC_{self.actualBBC}": self.finalFitRes.tolist(),
            }
            fname = self.obs.scans[0].sourcename + '_' + str(round(self.obs.mjd,3)).replace(".", "") + f"_BBC_{self.actualBBC}.json"
            with open(fname, "w") as json_file:
                json.dump(save_dict, json_file, indent=4)
            return fname
        except Exception as e:
            print(e)
            return None

    def fitChebyForScan(self, bbc, order, scannr, ranges=None):
        spectrum = self.obs.mergedScans[scannr].pols[bbc - 1]
        channels = np.arange(1, len(spectrum) + 1, dtype=float)
        if ranges is None:
            ranges = self.fitBoundsChannels
        mask = channel_mask(len(spectrum), ranges, offset=1)
        baseline = polynomial_baseline(channels, spectrum, mask, order)
        residuals = spectrum - baseline
        if not self.isOnOff:
            first, second = np.split(residuals, 2)
            residuals = (first - second) / 2.0
        return channels, baseline, residuals

    def __openTheArchive(self, tarName):
        '''
        Opens the archive and lists the insides of it
        '''
        print("-----> Loading archive \"" + tarName + "\"...")
        archive = tarfile.open(tarName, 'r')
        # ---- securing from odd number of scans ---
        self.scansList = archive.getnames()
        self.fullScansList = self.scansList
        if len(self.scansList) % 2 != 0:
            self.scansList = self.scansList[:-1]
        # ------------------------------------------
        # --- securing from an event, where temporary dir was not removed ---
        try:
            os.mkdir(self.tmpDirName)
        except FileExistsError:
            for i in os.listdir(self.tmpDirName):
                os.remove(os.path.join(self.tmpDirName, i))
        # ------------------------------------------
        archive.extractall(path='./' + self.tmpDirName)

    def calculateFitRMS(self, data):
        sum = 0.0
        no = 0
        '''
        for i in self.fitBoundsChannels:
            sum += np.sum( data[i[0]:i[1]] * data[i[0]:i[1]])
            no += (i[1] - i[0])
        '''
        for i in data:
            sum += i*i
        no = len(data)      
        return np.sqrt( (1.0 / no) * sum)

    def alternateRMSCalc(self, data):
        if len(data) < 1024:
            return -1
        sum = 0.0
        no = 0.0
        bounds = [ [20, 400], [len(data) - 400, len(data) - 20]]
        for i in bounds:
            sum += np.sum( data[i[0]:i[1]] * data[i[0]:i[1]])
            no += (i[1] - i[0])
        return np.sqrt( (1.0 / no) * sum)


    def __getZData(self):
        ztb = [90.0 - scan.EL for scan in self.obs.scans]
        #print(ztb)
        return np.asarray(ztb)
    
    def __getTsysData(self):
        tsystb = []
        for i in range(self.noOfBBC):
            tsystb.append([scan.tsys[i] / 1000.0 for scan in self.obs.scans])
        return np.asarray(tsystb)

    def __getTotalFluxData(self):
        totalFlux = []
        for i in range(self.noOfBBC):
            totalFlux.append( [np.sum(np.sqrt(scan.pols[i] * scan.pols[i])) for scan in self.obs.mergedScans])
        return np.asarray(totalFlux)

    def __getTimeData(self):
        time = np.asarray([i.mjd for i in self.obs.scans])
        self.startEpoch = time.min()
        return (time - self.startEpoch) * 24.0

    def __getMergedTimeData(self):
        time = np.asarray([i.mjd for i in self.obs.mergedScans])
        time -= self.startEpoch
        time *= 24
        return time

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
            self._reset_working_spectrum()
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

    def _frequency_grid(self, bbc):
        scan = self.obs.scans[0]
        i = bbc - 1
        divisor = 1 if self.isOnOff else 2
        bandwidth = scan.bw[i] / divisor
        beta = scan.vlsr[i] / 299792.458
        center = scan.rest[i] * ((1.0 / np.sqrt(1.0 - beta**2)) * (1.0 - beta))
        return np.linspace(center - bandwidth / 2, center + bandwidth / 2, scan.NNch // divisor)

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

    def clearStack(self, pol='LHC'):
        spectrum = self.finalFitRes
        if spectrum.shape != self.velTab[self.actualBBC - 1].shape or not np.isfinite(spectrum).all():
            raise ValueError(f"A finite {pol} spectrum on the selected grid is required.")
        if self._working_pol not in (None, pol):
            raise ValueError("The editable spectrum belongs to the other polarization.")
        if pol == 'RHC':
            self._validate_polarizations(
                self.finalLHC, spectrum, self.bbcs_used[0], self.actualBBC,
            )
        setattr(self, f"final{pol}", spectrum)
        self.bbcs_used[0 if pol == 'LHC' else 1] = self.actualBBC
        self._working_pol = None   # Keep the applied coefficient with the saved polarization.
        self.clearStackedData()

    def clearStackedData(self):
        self._reset_working_spectrum()
        self.stack = []
        self.scansInStack = []
        self.scans_proceed = self.__makeScansProceedTable()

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
        lhc, rhc = (bbc - 1 for bbc in self.bbcs_used)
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

    def __tryToLoadCaltabs(self):
        '''
        Tries to load caltab from a server
        adresses are loaded from the config file
        '''
        try:
            confile = configparser.ConfigParser()
            confile.read(os.path.join(self.DE_CAT,'caltabPaths.ini'))
            for i in confile.sections():
                tab_paths = [confile[i]['lhcCaltab'], confile[i]['rhcCaltab']]
                freq_ranges = [ float(confile[i]['minFreq']), float(confile[i]['maxFreq'])]
                self.caltabs.append(caltab(i, tab_paths, freq_ranges))
            self.caltabsLoaded = True
            return True
        except:
            self.caltabsLoaded = False
            return False
    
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

    def __makeScansProceedTable(self):
        returned_tab = []
        for i in range(len(self.obs.mergedScans)):
            returned_tab.append('NOT_PROCEEDED')
        return returned_tab
    
    def checkIfAllScansProceeded(self):
        if 'NOT_PROCEEDED' in self.scans_proceed:
            return False
        else:
            return True
    
    def setFitOrder(self, fitOrder):
        self.fitOrder = fitOrder
        print("-----> Fit order changed to", fitOrder)
    
    def saveReducedDataToFits(self):
        # -- filename --
        fname = self.obs.scans[0].sourcename + '_' + str(round(self.obs.mjd,3)).replace(".", "") + ".fits"
        print(f"-----> Saving results to file {fname}...")
        # -- data tables --
        _, _, polLHC, polRHC = self.getFinalPols()
        unit = 'K' if self.applied_coefficients['LHC'] is None else 'Jy'
        columnPol1 = fits.Column(name='Pol 1', format='E', unit=unit, array=polLHC[::-1])
        columnPol2 = fits.Column(name='Pol 2', format='E', unit=unit, array=polRHC[::-1])
        # -- headers --
        primaryHeader = self.__constructPrimaryHeader()
        dataHeader = fits.BinTableHDU.from_columns([columnPol1, columnPol2])
        self.__addToSecondaryHeader(dataHeader.header)
        # -- filesave --
        hdul = fits.HDUList([primaryHeader, dataHeader])
        hdul.writeto(fname, overwrite=True)

    '''
    Methods to help generate FITS file
    '''
    def __constructPrimaryHeader(self):
        hdr = fits.Header()
        hdr['ORIGIN']   = ('TCfA    '             , "Torun Centre for Astronomy" )                                                                 
        hdr['SOFTWARE'] = ('MYLOVE  '             , "16k channel Autocorrelator Spectrometer")              
        hdr['VERSION']  = ('1.0  '             , "Software release version.")                
        hdr['AUTHOR']   = ('Michal Durjasz (TCfA)', "Software author.")                         
        hdr['CONTACT']  = ('md@astro.umk.pl'    , "Contact to software author.")
        primaryHDU = fits.PrimaryHDU(header=hdr)
        return primaryHDU
    
    def __addToSecondaryHeader(self, hdr):
        fscan = self.obs.scans[0]
        hdr['AUTHOR'] = ('Michal Durjasz')
        hdr['INSTRUME'] = ('MYLOVE')
        hdr['TELESCOP'] = ('RT4     ')
        hdr['ORIGIN'] = ('TRAO    ')
        hdr['OBSERVER'] = ('Michal Durjasz')
        hdr['OBJECT'] = (fscan.sourcename, 'Name of the observed object')
        hdr['EQUINOX'] = (2000.0, 'Equinox of celestial coordinate system')
        strRA, strDEC = self.__makeRAandDECstring(fscan)
        hdr['SRC_RA'] = (strRA, 'RA of source')
        hdr['SRC_DEC'] = (strDEC, 'DEC of source')
        hdr['DATE-OBS'] = (fscan.isotime, 'Format: \'yyyy-mm-ddTHH:MM:SS[.sss]\'')
        bbc_index = self.bbcs_used[0] - 1
        rest = float(fscan.rest[bbc_index])
        frequencies = self.freqTab[bbc_index]
        velocities = self.velTab[bbc_index, ::-1]
        matches = self.final_grid_differences() is None
        hdr['HIERARCH GRIDMATCH'] = (matches, 'LHC and RHC spectral grids match')
        if not matches:
            hdr.add_history('Shared spectral coordinates use the LHC reference grid.')
            hdr.add_history('No spectral alignment or resampling was performed.')
        hdr['FREQ'] = (rest * 1e6, 'Rest frequency in Hz')
        hdr['FRQ_BEG'] = (frequencies[0], 'Frequency of first FITS row [MHz]')
        hdr['FRQ_MID'] = ((frequencies[0] + frequencies[-1]) / 2, 'Center frequency [MHz]')
        hdr['FRQ_END'] = (frequencies[-1], 'Frequency of last FITS row [MHz]')
        hdr['FRQ_RANG'] = (frequencies[-1] - frequencies[0], 'Bandwidth [MHz]')
        hdr['VEL_BEG'] = (velocities[0], 'Radio LSR velocity of first FITS row [km/s]')
        hdr['VEL_END'] = (velocities[-1], 'Radio LSR velocity of last FITS row [km/s]')
        hdr['VSYS'] = (float(fscan.vlsr[bbc_index]), 'System velocity in km/s.')
        hdr['DOPP_VSU'] = (0.0, 'Suns velocity')
        hdr['DOPP_VOB'] = (0.0, 'Observers velocity.')
        hdr['DOPP_VTO'] = (0.0, 'Finall Doppler velocity for source')
        hdr['RESTFRQ'] = rest * 1e6
        # --------------- UWAGI MOLEKUŁY ---------
        if rest < 6034.0:
            hdr['MOLECULE'] = 'exOH 6031'
        elif rest > 6034.0 and rest < 6100.0:
            hdr['MOLECULE'] = 'exOH 6035'
        elif rest > 6100.0 and rest < 7000.0:
            hdr['MOLECULE'] = 'CH3OH 6668'
        elif rest > 7000.0 and rest < 13000.0:
            hdr['MOLECULE'] = 'CH3OH 12178'
        else:
            hdr['MOLECULE'] = 'H20 22235'   
        # -------------------------------------------------
        hdr['TIME'] = fscan.isotime,
        hdr['AZ'] = round(fscan.AZ,4)
        hdr['Z'] = round(90.0 - fscan.EL,4)
        hdr['SCAN_TYP'] = 'FINAL   '
        for column, (pol, bbc) in enumerate(zip(('LHC', 'RHC'), self.bbcs_used), start=1):
            index = bbc - 1
            frequency = self.freqTab[index]
            velocity = self.velTab[index]
            hdr[f'BBC{column}'] = (bbc, f'{pol} converter number (one-based)')
            hdr[f'FREQ{column}'] = (float(fscan.rest[index]) * 1e6, f'{pol} rest frequency [Hz]')
            hdr[f'FRQ_MIN{column}'] = (float(frequency.min()), f'{pol} minimum frequency [MHz]')
            hdr[f'FRQ_MAX{column}'] = (float(frequency.max()), f'{pol} maximum frequency [MHz]')
            hdr[f'VEL_MIN{column}'] = (float(velocity.min()), f'{pol} minimum radio LSR velocity [km/s]')
            hdr[f'VEL_MAX{column}'] = (float(velocity.max()), f'{pol} maximum radio LSR velocity [km/s]')
            hdr[f'CALCOEF{column}'] = (self.applied_coefficients[pol], f'{pol} calibration factor [Jy/K]')
        hdr['TSYS1'] = (float(fscan.tsys[self.bbcs_used[0]-1]) / 1000.0, 'Measured Tsys pol 1')
        hdr['TSYS2'] = (float(fscan.tsys[self.bbcs_used[1]-1]) / 1000.0, 'Measured Tsys pol 2')
    

    def __makeRAandDECstring(self, fscan):
        str_rah = self.append0(str(fscan.rah))
        str_ram = self.append0(str(fscan.ram))
        str_ras = self.append0(str(fscan.ras))

        str_decd = self.append0(str(fscan.decd))
        str_decm = self.append0(str(fscan.decm))
        str_decs = self.append0(str(fscan.decs))
        # '06h08m53s'
        # '21d38m29s'
        strRA = str_rah + 'h' + str_ram + 'm' + str_ras + 's'
        strDEC = str_decd + 'd' + str_decm + 'm' + str_decs + 's'
        return strRA, strDEC
    
    def append0(self, napis):
        if napis[0] != '-':
            if len(napis) == 1:
                napis = '0' + napis
            return napis
        else:
            if len(napis) == 2:
                napis = napis[0] + '0' + napis[1]
            return napis
    
    def calculateSNR(self):
        spectr = self.stack_mean()
        if not spectr.size:
            return 0
        noise = self.alternateRMSCalc(spectr)
        return spectr.max() / noise if noise > 0 else np.nan
