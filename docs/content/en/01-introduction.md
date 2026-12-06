# What SSDDR does {#introduction}

This guide covers version 1.30. Simple Single Dish Data Reductor (SSDDR) turns raw spectral observations from the Nicolaus Copernicus University (NCU) 32-m radio telescope into paired, reduced spectra. The GUI takes NCU raw scan archives in bzip2-compressed tar format (`.tar.bz2`). An archive contains the instrument’s scan files, which the reader processes in pairs. Supply the original observation archive. A reduced FITS file is a downstream product for viewing and analysis.

Choose the observing mode used at the telescope before processing.

- **Frequency-switch** uses spectra from two local-oscillator settings. SSDDR subtracts a fitted baseline and folds the residual. Its convention is `(first half − second half) / 2` in the reader’s channel order. Look for switching artifacts as you assess the line profile. This is the default model of observation, so if you are not sure - leave this setting on.
- **On-off** uses target and reference-pointing pairs. SSDDR subtracts the fitted baseline from the merged spectrum and uses the unfolded residual.

RT4 gathers data, using 4 baseband converters (BBC), in two circular polarizations: LHC (BBC1 and BBC2) and RHC (BBC3 and BBC4). You can select the baseband converter in the app directly, the app will save your choices for future use.

After the data reduction, you can apply flux calibration to convert antenna temperature (K) to flux density (Jy) - this process is generally automated with usage of the calibration tables. Follow the [manual workflow](#manual) for direct control or use an [automatic batch](#automation) and review the proposed reduction.

RT4SV++ is a separate application for viewing and analysing reduced spectral observations, including time series. SSDDR prepares the spectra and writes a FITS product that RT4SV++ can read. [RT4SV++ documentation](https://github.com/dachshund-ncu/rt4svpp#usage)
