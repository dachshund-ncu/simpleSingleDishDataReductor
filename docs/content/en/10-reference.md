# Quick reference {#reference}

## Manual reduction checklist {#manual-checklist}

1. Add the archive, set the observing mode and calibration policy, then **Start reduction**.
2. Verify the BBCs against the setup. Start with BBC 3 for LHC and BBC 4 for RHC when those slots match the observation.
3. For each polarization, navigate the scans, fit line-free regions, repair narrow artifacts only where justified, and accept usable residuals into the stack.
4. Open **Finish LHC** or **Finish RHC**, inspect or refine the averaged spectrum, and verify the applied calibration.
5. Confirm LHC with **Finish polarization**. Set the destination if needed and confirm RHC with **Finish reduction**.
6. Check the exported path, units, grid warnings and the I/V profiles.

## Automatic reduction checklist {#automatic-checklist}

1. Check the mode for every queued archive and group observations by appropriate BBC slots.
2. Choose **Auto reduce selected** or **Auto reduce all**. Verify the batch BBCs, calibration policy, overwrite choice and output folder.
3. Start the batch, then check every row for a failure or warning.
4. Open each **Review reduction** and verify model decisions, accepted scans, fits, RFI repairs, units and spectra.
5. Correct issues in **Edit LHC** or **Edit RHC**, use **Finish revision** for every changed polarization, and verify the published file.

## Keyboard shortcuts {#shortcuts}

SSDDR lists the core bindings under **Help → Keyboard shortcuts…**. The table uses Ctrl as displayed on Linux and Windows. **Open** is the platform’s standard shortcut, usually **⌘O** on macOS.

| Shortcut | View | Action |
| --- | --- | --- |
| **Ctrl+O** | Main window | **Add observation archives…** |
| **Ctrl+Shift+W** | Active reduction, summary or review | **Back to workspace** |
| **Enter** | Focused workspace table | Start, resume or review the selected row |
| **← / →** | Scan selection and scan review | Previous / next scan, wrapping at either end |
| **K** | Scan selection and scan review | **Add to stack** |
| **D** | Scan selection and scan review | **Discard from stack** |
| **F** | Scan or polarization summary | Baseline fit mode |
| **R** | Scan or polarization summary | Channel removal mode |
| **I** | Scan selection | **Automatic mode** for threshold selection |
| **I** | Polarization summary | **Zoom** |
| **A** | Scan selection in **Automatic mode** with a threshold set | **Process scans** |
| **1–9**, **T** | Scan or polarization summary | Refit at order 1–9 or 10 |
| **B** | Polarization summary | **Set default range** |
| **N** | Polarization summary | Finish the polarization, reduction or revision, or retry publication when offered |
| **P** | Combined or revision view | **Back to workspace** |
| **Esc** | **Calibration coverage** prompt | **Skip calibration download** |

## Glossary {#glossary}

| Term | Meaning in SSDDR |
| --- | --- |
| **Antenna temperature** | Signal on a temperature scale, in kelvins (K). Multiplying by the Jy/K coefficient gives flux density. |
| **Baseline / continuum regions** | The smooth component modelled by a polynomial, and the line-free spectral intervals used to constrain it. |
| **BBC** | Baseband converter. The numbered slot selects a spectral stream with its own channel, frequency and velocity grids. |
| **Channel / spectral grid** | One spectral sample, and the ordered coordinates of all samples. A clicked interval affects the centers it covers. |
| **FITS** | Flexible Image Transport System. SSDDR publishes both reduced polarizations and their metadata in one FITS file. |
| **Flux density / Jy** | Signal per unit bandwidth. One jansky is 10⁻²⁶ W m⁻² Hz⁻¹. |
| **Frequency-switch / folding** | Alternating receiver frequency settings, followed by combining the two residual halves with SSDDR’s signed half-difference. |
| **IERS B / DE430** | Earth orientation reference data and a JPL Solar System ephemeris used in the astronomical corrections. |
| **LHC / RHC** | Left-hand and right-hand circular polarization. SSDDR reduces each independently before combination. |
| **MJD** | Modified Julian Date, equal to Julian Date minus 2400000.5. Used for observation epochs, calibration coverage and filenames. |
| **On-off** | Target/reference pointing pairs. SSDDR uses an unfolded baseline-subtracted residual. |
| **Radio LSR velocity** | Doppler velocity in the radio convention and Local Standard of Rest reference frame, plotted in km/s. |
| **Residual / stack** | Spectrum after baseline subtraction, and the equal-weight average of the accepted residuals for one polarization. |
| **Rest frequency** | Laboratory frequency of the transition used for interpreting the velocity axis. |
| **RFI** | Radio-frequency interference. Narrow contaminated samples may be interpolated across. Strong or overlapping effects may require rejecting a scan. |
| **RMS / SNR** | Root-mean-square scatter and signal-to-noise ratio. Scan diagnostics help identify problematic measurements. |
| **Stokes I / V** | In SSDDR, I is the mean of LHC and RHC, and V is RHC minus LHC. |
| **Tsys** | System temperature, a diagnostic of receiver and environmental noise. |
