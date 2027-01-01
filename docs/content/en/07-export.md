# Read and export the results {#export}

## Spectral axes and polarization combination {#spectral-grids}

The combined view offers LHC, RHC, I and V. The individual reductions, summaries and LHC/RHC curves use the grids of their own BBCs. The radio convention expresses velocity in terms of a frequency shift relative to the transition’s rest frequency, with lower frequency corresponding to positive recession velocity. The reader supplies the correction to the Local Standard of Rest (LSR).

SSDDR computes these combinations at matching channel indices on the **LHC reference grid**.

- **Stokes I = (LHC + RHC) / 2**
- **Stokes V = (RHC − LHC) / 2**

For identical circular spectra, the working V amplitude and any RMS calculated from it are half those in older SSDDR versions that displayed `RHC − LHC`. The FITS columns continue to contain the two circular spectra.

Use the SSDDR sign and normalization when comparing V with another reduction. For two equal-length grids with different coordinates, manual reduction warns and can still publish. Automatic reduction requires **Allow index-wise pairing of different grids** before it will do the same. Index-wise pairing keeps the original channel correspondence, with no frequency or velocity alignment, shifting or resampling. A displaced line can create structure in the difference spectrum, so inspect individual grids and prefer matched BBCs for polarization measurements. Unequal array lengths or mixed K and Jy block combination and FITS export. You can still inspect individual spectra.

![Final Cep A spectra in K on the radio LSR velocity axis. The strongest component is near −2.4 km/s. The screenshot uses the earlier V scale.](../../screenshots/combined-polarization-view.png)

## FITS files, destinations and revisions {#fits-export}

- **Confirm RHC** in the initial RHC summary publishes one FITS file with LHC (`Pol 1`) and RHC (`Pol 2`). The combined plots derive I and V from the pair. The FITS stores the shared legacy axes on the LHC grid, plus per-polarization rest frequencies, frequency and velocity bounds, and calibration information. `HIERARCH GRIDMATCH` records whether the grids match. If they differ, the HISTORY entries identify the reference grid and explain the channel pairing.
- The default file name is `<source>_<MJD-without-the-decimal-point>.fits`. The MJD is rounded and written to four decimal places, including trailing zeros. For example, MJD `60000.1200` for source `target` yields `target_600001200.fits`. Manual initial exports and GUI batches default to the directory from which SSDDR was launched. **Choose FITS destination…** selects a different path in the RHC or revision summary.
- For a path collision, the manual destination prompt offers **Choose another destination…**, **Replace existing file**, or **Cancel**. A revision of a manually reduced observation can replace that observation’s own FITS at the previous path. In a batch without **Force overwrite**, the first successful publication at a shared path keeps it. With **Force overwrite**, the last successful publication at that path owns it. Input archives are protected.
- To revise a completed result, open it with **Review reduction** and select **Edit LHC** or **Edit RHC**. Finish the affected summaries with **Confirm LHC or Confirm RHC**. The previous destination is the default. If another entry replaced the file and your result is still retained, reopen it and use **Publish FITS…** to save it to a new path or explicitly replace a file.
- To leave the combined view while keeping the result in the workspace, use **End data reduction**, **Back to workspace** or **P**. For merged-scan data for all BBCs, use **Advanced → Save scans to json** during reduction. That JSON contains the scan spectra. The summary’s **Save to JSON** exports the current polarization spectrum.

In the FITS spectral header, suffix `1` identifies LHC and `2` identifies RHC. For example, `FREQ1` is the LHC rest frequency in Hz, `FRQ_MIN1` and `FRQ_MAX1` are its bounds in MHz, and `VEL_MIN1` and `VEL_MAX1` are its bounds in km/s. `CALCOEF1` is the factor in Jy/K when applied, and `CALMETH1` records the method. Table calibration also records the table identity, generation, observation MJD and source epochs.

For a full band with N channels, the channel spacing in frequency is the nominal bandwidth divided by N. The optional `RT4TUNE` table records tuning for accepted pairs. Do not apply a second Doppler or sideband correction.

## Open a reduced FITS in RT4SV++ {#rt4sv}

1. Note the path under **Exported FITS** in SSDDR’s combined view.
2. [Install RT4SV++](#rt4sv-install) if needed and start it. On its welcome screen, use **Get started → Open FITS files…** and select the exported file. You can also launch `rt4sv++ /path/to/observation.fits` from a terminal. [RT4SV++ usage](https://github.com/dachshund-ncu/rt4svpp#usage)
3. Check that the source, velocity scale and amplitude units are appropriate. For unmatched grids, retain SSDDR’s warnings with your analysis and inspect the per-polarization metadata before interpreting I or V.
