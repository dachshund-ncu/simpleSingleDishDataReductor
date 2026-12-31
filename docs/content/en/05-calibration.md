# Calibrate the spectra {#calibration}

## Automatic table calibration in manual reduction {#table-calibration}

X-band observations (including 12.2 GHz methanol) start in K even with automatic table calibration enabled. To export in Jy, enter your own Jy/K factor for each polarization. Remove explicit table requests from saved jobs. SSDDR ignores `CALTAB_X` in older configuration files, local imports and caches. You can keep these files. Refreshing the cache still updates `CALTAB_M`. Existing FITS products retain their original units and calibration metadata.

By default, unstarted archives inherit automatic calibration from the workspace. **Disable automatic calibration** sets the workspace default for unstarted entries. The **Auto calibration** column allows a per-archive override, with a checked box enabling calibration, and **Use workspace calibration default** restores inheritance. The effective setting is fixed when an archive starts. `--nocal` changes the initial default for the current run.

When an archive opens or reloads, SSDDR checks table availability and date coverage independently for each selected BBC within a configured frequency range. Other BBCs stay in K without a download prompt unless you apply a manual Jy/K factor. If **Calibration coverage** opens, choose **Download caltabs** to try refreshing the cache or **Skip calibration download** to continue with the available data. **Esc** selects Skip. On opening a polarization summary SSDDR uses the following rules to apply a table factor automatically.

- Within the covered MJD range, SSDDR interpolates the Jy/K coefficient.
- For a finite MJD outside coverage, SSDDR uses the nearest table endpoint in manual reduction. The warning identifies the source epoch. Compare it with the observation date before using the calibrated flux.
- Missing tables, invalid dates or a selected BBC that cannot be assigned uniquely to a table band prevent automatic application.

Read the summary’s calibration plot, status text and warnings. Review the applied factor and units for both polarizations. When using an endpoint, record the observation date and the calibration epoch in your reduction notes.

![Combined calibration coverage prompt with an empty table cache](../../screenshots/calibration-coverage.png)

## Download or import tables {#calibration-tables}

- **Advanced → Download caltabs** refreshes tables from the configured sources. An in-progress observation can receive refreshed factors. In its summary use **Use calibrations** to apply the available table factor. A refresh leaves a factor already applied to the spectrum and its provenance in place until you explicitly apply another factor.
- For an offline import, choose **Advanced → Load caltabs manually…**. Select a parent folder containing `CALTAB_M`, or select the band folder directly. Each imported band needs both `CALTAB_L1` and `CALTAB_R1`. Each data row starts with MJD minus 50000, followed by the coefficient in Jy/K. Read the coverage preview for both polarizations and confirm the import. Other valid cached bands are retained.

## Enter a factor or work in kelvins {#manual-calibration}

In the summary, **Set cal coeff manually** opens **Manual calibration**. Enter a positive **Coefficient (Jy/K)** from your calibration reference and click **Set**. Repeat as needed for the other polarization with its own coefficient. Record the source of each manual factor. SSDDR applies each factor to the uncalibrated spectrum, so applying a different factor replaces the previous scaling.

Use **Cancel calibrations** to restore antenna temperature (K). When automatic calibration is disabled, opening the observation bypasses automatic table loading, the coverage prompt and automatic application. You can still enter a manual coefficient. A factor of 1 is calibrated and counts as Jy. Before FITS publication, both polarizations must be in K or both in Jy.

![Manual entry of a coefficient in Jy/K](../../screenshots/manual-calibration.png)
